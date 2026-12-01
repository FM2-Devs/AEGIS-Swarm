"""Yer istasyonu sonuç defteri: her İHA için, tarama bitişinde bildirilen [n_ilk, n_son] aralığındaki her kare
numarasına tam bir sonuç geldiğini sayar.

Kurallar:
  1. Aynı İHA ve numara ikinci kez gelirse ilki kabul kalır. İkincisi `tekrar` olarak sayılır ve kaydedilir.
  2. Aralık dışı numara sayılır ve kaydedilir, aralığı tamamlamaz.
  3. Tarama bitişinden önce gelen sonuçlar tutulur ve aralık bilinince sınıflanır. Sıra garanti değildir, çünkü
     reliable DDS farklı yayımcıların iletileri arasında sıra vermez.
  4. Bir numara dört durumdan biriyle (tespit, tespit_yok, islem_hatasi, kare_alinamadi) geldiğinde tamam sayılır.
     İşlem hatası COMPLETE'i engellemez. Durumlar ayrı sayılır ve birbirine çevrilmez.
İş parçacığı güvenlidir (Condition). Sorgular ve bekleme aynı kilidi kullanır.
"""
import threading
import time

DURUMLAR = ("tespit", "tespit_yok", "islem_hatasi", "kare_alinamadi")


class SonucDefteri:
    def __init__(self, arac_kimlikleri):
        self.arac_kimlikleri = [int(a) for a in arac_kimlikleri]
        self._k = threading.Condition()
        self.beklenen = {}                                      # araç -> (n_ilk, n_son)
        self._gelen = {a: {} for a in self.arac_kimlikleri}      # araç -> {n: kayıt}. Aralık bilinmiyorsa hepsi burada
        self._aralik_disi = {a: {} for a in self.arac_kimlikleri}
        self.tekrarlar = []                                     # (araç, n, durum, mono_ns): ikinci ve sonraki gelişler
        self.bilinmeyen_arac = []                               # (araç, n, durum, mono_ns): beklenen araçlar dışından
        self.tamam_mono_ns = None                               # hepsi_tamam'ın ilk doğru olduğu an (son kabul edilen sonucun alım anı ya da son aralığın bildirildiği an, hangisi geçse)

    # --- yazma ---
    def aralik_ayarla(self, arac, n_ilk, n_son, mono_ns=None):
        """Tarama bitişinden gelen aralığı kaydeder. Daha önce gelmiş aralık dışı sonuçlar ayrılır. Aynı İHA için ikinci
        bildirim aralığı değiştirmez (False döner)."""
        arac = int(arac)
        with self._k:
            if arac not in self._gelen or arac in self.beklenen:
                return False
            self.beklenen[arac] = (int(n_ilk), int(n_son))
            for n in [n for n in self._gelen[arac] if not n_ilk <= n <= n_son]:
                self._aralik_disi[arac][n] = self._gelen[arac].pop(n)
            self._tamam_guncelle(mono_ns)
            self._k.notify_all()
            return True

    def ekle(self, arac, n, durum, mono_ns, **ek):
        """Sonucu deftere ekler. Dönen: 'kabul', 'tekrar', 'aralik_disi' ya da 'bilinmeyen_arac'.

        Aralık henüz bilinmiyorsa numara tutulur ('kabul'), aralık dışı olduğu sonradan anlaşılabilir."""
        arac, n = int(arac), int(n)
        if durum not in DURUMLAR:
            raise ValueError(f"bilinmeyen durum: {durum!r}")
        kayit = {"arac": arac, "n": n, "durum": durum, "mono_ns": int(mono_ns), **ek}
        with self._k:
            if arac not in self._gelen:
                self.bilinmeyen_arac.append((arac, n, durum, int(mono_ns)))
                return "bilinmeyen_arac"
            if n in self._gelen[arac] or n in self._aralik_disi[arac]:
                self.tekrarlar.append((arac, n, durum, int(mono_ns)))
                return "tekrar"
            ar = self.beklenen.get(arac)
            if ar is not None and not ar[0] <= n <= ar[1]:
                self._aralik_disi[arac][n] = kayit
                return "aralik_disi"
            self._gelen[arac][n] = kayit
            self._tamam_guncelle(mono_ns)
            self._k.notify_all()
            return "kabul"

    def _tamam_guncelle(self, mono_ns):
        if self.tamam_mono_ns is None and self._hepsi_tamam_kilitli():
            self.tamam_mono_ns = int(mono_ns) if mono_ns is not None else time.monotonic_ns()

    # --- sorgular ---
    def _eksikler_kilitli(self, arac):
        ar = self.beklenen.get(arac)
        if ar is None:
            return None
        return [n for n in range(ar[0], ar[1] + 1) if n not in self._gelen[arac]]

    def eksikler(self, arac):
        """Aralığı bilinen İHA'nın eksik numaraları. Aralık bilinmiyorsa None."""
        with self._k:
            return self._eksikler_kilitli(int(arac))

    def aralik_disi(self, arac):
        with self._k:
            return sorted(self._aralik_disi[int(arac)])

    def arac_tamam(self, arac):
        with self._k:
            e = self._eksikler_kilitli(int(arac))
            return e is not None and not e

    def _hepsi_tamam_kilitli(self):
        return all(self._eksikler_kilitli(a) == [] for a in self.arac_kimlikleri)

    def hepsi_tamam(self):
        with self._k:
            return self._hepsi_tamam_kilitli()

    def bekle_hepsi_tamam(self, sure_sn):
        sinir = time.monotonic() + sure_sn
        with self._k:
            while not self._hepsi_tamam_kilitli():
                kalan = sinir - time.monotonic()
                if kalan <= 0:
                    return False
                self._k.wait(min(kalan, 0.2))
            return True

    def kayit(self, arac, n):
        with self._k:
            return self._gelen[int(arac)].get(int(n))

    def kabul_edilenler(self):
        """Aralıkta kabul edilmiş bütün sonuç kayıtları, İHA ve numara sırasıyla (hedef birleştirme girdisi). Aralık
        dışı sonuçlar ve tekrarlar yoktur."""
        with self._k:
            return [self._gelen[a][n] for a in sorted(self._gelen) for n in sorted(self._gelen[a])]

    def sayilar(self):
        """İHA başına {'beklenen', 'gelen', 'eksik', 'tekrar', 'aralik_disi', 'durumlar': {...}}. Aralık bilinmiyorsa
        beklenen ve eksik None olur."""
        with self._k:
            cikti = {}
            for a in self.arac_kimlikleri:
                ar = self.beklenen.get(a)
                d = {x: 0 for x in DURUMLAR}
                for k in self._gelen[a].values():
                    d[k["durum"]] += 1
                cikti[a] = {"beklenen": None if ar is None else ar[1] - ar[0] + 1, "gelen": len(self._gelen[a]), "eksik": None if ar is None else len(self._eksikler_kilitli(a)),
                            "tekrar": sum(1 for t in self.tekrarlar if t[0] == a), "aralik_disi": len(self._aralik_disi[a]), "durumlar": d}
            return cikti
