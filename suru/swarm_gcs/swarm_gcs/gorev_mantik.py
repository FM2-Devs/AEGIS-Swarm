"""Görev koordinatörünün saf mantığı: bariyer, t0, tarama bitişleri, kare koşulu, hedef birleştirme, t1 ve bitiş kararı.

Akış:
  1. Faz `hazir_bekle`: N İHA'nın BARIYER_BEKLE bildirimi gelir ve kare sonucu konusunda N yayımcıyla eşleşme olur.
  2. `scan_start` eylemi yapılır (t0 = yayımlama anı), faz `tarama` olur.
  3. N tarama bitişi gelir ve sonuç defteri tamamlanır. Defter, her İHA'nın [n_ilk, n_son] aralığındaki her kare
     numarası için tam bir sonuç (dört durumdan biri) bulunduğunda tamamdır.
  4. `birlestir` eylemiyle nihai hedef birleştirme yapılır. COMPLETE'in üçüncü koşuludur ve t1'e dahildir.
  5. Birleştirme bitince `complete` eylemi yapılır (t1 = yayımlama anı), faz `complete_verildi` olur.
  6. N İHA'nın TAMAMLANDI durumu gelince `kapat` yapılır, faz `bitti` olur.

Ortak zaman aşımı H, t0'ın monotonik anından sayılır. Tarama fazında geçen süre H'yi aşarsa (T = H iken COMPLETE
yayımlanır) COMPLETE yayımlanmaz, `zaman_asimi` olayı (`neden: h_asimi`) döner ve faz `hata` olur. t0 yokken H sayılmaz.
Üst süre (`GCS_UST_SN`) H değildir. Ana döngünün başından sayılan bekleme sınırıdır, aşılırsa COMPLETE yayımlanmaz ve
faz `hata` olur. Erken, yinelenen, yanlış kimlikli ve bilinmeyen İHA'dan gelen olaylar sayılır, `yok_sayildi` olayıyla
bildirilir ve akışı değiştirmez. Kare numaralandırmanın yedek yolu (NUMBERING_FALLBACK) desteklenmez ve açık hata verir.
Her yöntem, dışarıda kaydedilecek olay sözlüklerinin listesini döndürür (`olay`, `arac_kimligi` gibi anahtarlarla).
Modül ROS'a bağlı değildir. """

import json
import math
import os

H_ANAHTARI = "ZAMAN_ASIMI_H_SN"
STATE_BARIYER_BEKLE = 2
STATE_TAMAMLANDI = 5

FAZ_HAZIR_BEKLE, FAZ_TARAMA, FAZ_COMPLETE_VERILDI, FAZ_BITTI, FAZ_HATA = "hazir_bekle", "tarama", "complete_verildi", "bitti", "hata"


def arac_cikislari(klasor, arac_kimlikleri):
    """Koşu klasöründeki `arac_<k>.cikis` dosyalarından, çıkmış İHA süreçlerini verir: {araç kimliği: çıkış kodu}.

    `kosu/kosu.sh` her İHA sürecini bir sarmalayıcıyla başlatır. Süreç çıkınca sarmalayıcı çıkış kodunu bu dosyaya yazar
    (k = 1..N, `arac_kimlikleri` sırasıyla). Dosya yoksa İHA yaşıyor sayılır.
    Yarım yazılmış ya da okunamayan dosya çıkış kodu -1 sayılır, çünkü İHA'nın çıktığı kesindir."""
    cikan = {}
    for sira, kimlik in enumerate(arac_kimlikleri, 1):
        yol = os.path.join(klasor, f"arac_{sira}.cikis")
        if not os.path.isfile(yol):
            continue
        try:
            with open(yol, encoding="ascii") as f:
                cikan[int(kimlik)] = int(f.read().strip())
        except (OSError, ValueError):
            cikan[int(kimlik)] = -1
    return cikan


def baslatma_hatasi_olayi(hata):
    """Merkezi mod dinlemesi başlatılamadığında (port aralığı ihlali ya da bağlama hatası) görev kaydına yazılacak
    `hata` olayı. Koşu başlamaz."""
    return {"olay": "hata", "neden": "merkezi_baslatma_hatasi", "ayrinti": str(hata)}


def zaman_asimi_h_oku(ortam, ham):
    """Ortak zaman aşımı H'yi (s) ve kaynağını verir.

    Aynı adlı ortam değişkeni doluysa o kullanılır (yalnız o çağrı için, kaynak `ortam`), değilse yapılandırma değeri
    (`yapilandirma`). Eksik, boş, sayı olmayan, sonlu olmayan ya da pozitif olmayan değer yapılandırma hatasıdır
    (ValueError, koordinatör 2 ile çıkar)."""
    o = (ortam.get(H_ANAHTARI) or "").strip()
    kaynak, metin = ("ortam", o) if o else ("yapilandirma", (ham.get(H_ANAHTARI) or "").strip())
    if not metin:
        raise ValueError(f"{H_ANAHTARI} yapılandırmada eksik ya da boş: ortak zaman aşımı H tanımsızken koşu başlamaz")
    try:
        h = float(metin)
    except ValueError:
        raise ValueError(f"{H_ANAHTARI}={metin!r} ({kaynak}): sayı değil") from None
    if not (math.isfinite(h) and h > 0):
        raise ValueError(f"{H_ANAHTARI}={metin!r} ({kaynak}): pozitif sonlu sayı olmalı")
    return h, kaynak


def ust_sure_uyarisi(ust_sn, h_sn, kalan_sn=None):
    """Üst süre (`GCS_UST_SN`, ana döngü başından sayılır) H'nin dolmasına yer bırakıyor mu diye bakar.

    Başlangıçta (`kalan_sn` yok): üst süre H'den büyük değilse H hiçbir koşuda devreye giremez.
    t0 anında (`kalan_sn` = üst süre − t0 öncesi hazırlık süresi): kalan süre H'den küçükse üst süre H'den önce dolar.
    Dönen: uyarı metni ya da None."""
    if kalan_sn is None:
        return f"üst süre ({ust_sn:g} s) ≤ H ({h_sn:g} s): t0 öncesi hazırlık dahil sayıldığından H sınırı devreye girmeden üst süre dolar" if ust_sn <= h_sn else None
    return f"t0 anında üst süreye kalan {kalan_sn:.1f} s < H ({h_sn:g} s): koşu H dolmadan üst süreyle kesilebilir" if kalan_sn < h_sn else None


class Koordinasyon:
    """Koşunun fazlarını ve bekleyen koşulları izleyen durum makinesi. Zaman bilgisini dışarıdan alır."""

    def __init__(self, arac_kimlikleri, mission_id, h_sn=None):
        self.arac_kimlikleri = [int(a) for a in arac_kimlikleri]
        self.mission_id = mission_id
        self.faz = FAZ_HAZIR_BEKLE
        self.hazir = {}                      # araç -> ilk BARIYER_BEKLE alım anı (mono_ns)
        self.bitis = {}                      # araç -> (n_ilk, n_son, mono_ns)
        self.tamamlandi = {}                 # araç -> TAMAMLANDI alım anı (yalnız COMPLETE'ten sonra sayılır)
        self.eslesen = 0
        self.sonuclar_tamam = False
        self.birlestirme_tamam = False       # nihai hedef birleştirme bitti (COMPLETE'in üçüncü koşulu)
        self.hata_nedeni = None
        self.t0 = self.t1 = None             # (mono_ns, sim_ns)
        self.yok_sayilan = []                # (neden, araç, ayrıntı)
        self.h_sn = h_sn                     # ortak zaman aşımı H (s, t0'dan sayılır) ya da None (H denetimi yok)
        self.h_ns = None if h_sn is None else int(round(float(h_sn) * 10 ** 9))

    # --- olaylar ---
    def _yok(self, neden, arac_kimligi=None, **ayrinti):
        self.yok_sayilan.append((neden, arac_kimligi, ayrinti))
        o = {"olay": "yok_sayildi", "neden": neden}
        if arac_kimligi is not None:
            o["arac_kimligi"] = arac_kimligi
        if ayrinti:
            o["ayrinti"] = " ".join(f"{k}={v}" for k, v in ayrinti.items())
        return [o]

    def durum_geldi(self, arac, durum, mono_ns):
        """VehicleState alındı (durum: STATE_* tam sayısı)."""
        arac = int(arac)
        if arac not in self.arac_kimlikleri:
            return self._yok("bilinmeyen_arac", arac_kimligi=arac)
        if durum == STATE_BARIYER_BEKLE and arac not in self.hazir and self.faz == FAZ_HAZIR_BEKLE:
            self.hazir[arac] = int(mono_ns)
            return [{"olay": "hazir", "arac_kimligi": arac}]
        if durum == STATE_TAMAMLANDI and self.faz == FAZ_COMPLETE_VERILDI and arac not in self.tamamlandi:
            self.tamamlandi[arac] = int(mono_ns)
            return [{"olay": "tamamlandi", "arac_kimligi": arac}]
        return []

    def eslesme_guncelle(self, sayi):
        """Eşleşen sayısını günceller (uçta mod: kare sonucu konusunda eşleşmiş yayımcı, merkezi mod: kanalı bağlı ve
        işçisi hazır İHA). Sayı değişirse (artış ya da azalış) `eslesme` olayı döner."""
        sayi = int(sayi)
        if sayi == self.eslesen:
            return []
        self.eslesen = sayi
        return [{"olay": "eslesme", "yayimci": sayi}]

    def bitis_geldi(self, arac, mission_id, izgara_yolu, n_ilk, n_son, mono_ns):
        """ScanFinished alındı. Yedek yol hatadır. Yanlış görev kimliği, bilinmeyen İHA ve ikinci bildirim yok
        sayılır."""
        arac = int(arac)
        if arac not in self.arac_kimlikleri:
            return self._yok("bilinmeyen_arac", arac_kimligi=arac)
        if mission_id != self.mission_id:
            return self._yok("mission_id_uyusmuyor", arac_kimligi=arac, alinan=mission_id)
        if self.faz != FAZ_TARAMA:
            return self._yok("tarama_fazinda_degil", arac_kimligi=arac, faz=self.faz)
        if not izgara_yolu:
            self.faz, self.hata_nedeni = FAZ_HATA, "kare numaralandırmanın yedek yolu (NUMBERING_FALLBACK) desteklenmiyor"
            return [{"olay": "hata", "neden": "yedek_yol_desteklenmiyor", "arac_kimligi": arac, "ayrinti": self.hata_nedeni}]
        if arac in self.bitis:
            return self._yok("tekrar_bitis", arac_kimligi=arac)
        self.bitis[arac] = (int(n_ilk), int(n_son), int(mono_ns))
        return [{"olay": "tarama_bitisi", "arac_kimligi": arac, "n_ilk": int(n_ilk), "n_son": int(n_son)}]

    def arac_cikti(self, arac, cikis_kodu):
        """Bir İHA süreci çıktı (çıkış kodu ne olursa olsun).

        COMPLETE yayımlanmadan önceyse (faz `hazir_bekle` ya da `tarama`) COMPLETE koşulu sağlanamaz.
        Faz `hata` olur ve `hata` olayı (`neden: arac_erken_cikti`) döner. COMPLETE'ten sonraki çıkış olağandır.
        Faz zaten `hata` ise tekrar bildirilmez."""
        arac = int(arac)
        if arac not in self.arac_kimlikleri or self.faz not in (FAZ_HAZIR_BEKLE, FAZ_TARAMA):
            return []
        evre = "t0_oncesi" if self.t0 is None else "t0_sonrasi"
        self.faz, self.hata_nedeni = FAZ_HATA, f"araç {arac} süreci COMPLETE'ten önce çıktı (çıkış kodu {cikis_kodu}, {evre})"
        return [{"olay": "hata", "neden": "arac_erken_cikti", "arac_kimligi": arac, "ayrinti": f"cikis_kodu={cikis_kodu} evre={evre}"}]

    def birlestirme_bitti(self):
        """Nihai hedef birleştirme tamamlandı. `complete` eylemi artık yapılabilir."""
        self.birlestirme_tamam = True

    def birlestirme_hatasi(self, neden):
        """Birleştirme hata verdi. COMPLETE yayımlanmaz, faz `hata` olur. Dönen: `hata` olayı listesi."""
        self.faz, self.hata_nedeni = FAZ_HATA, f"hedef birleştirme hatası: {neden}"
        return [{"olay": "hata", "neden": "birlestirme_hatasi", "ayrinti": str(neden)}]

    def sonuclar_guncelle(self, tamam):
        """Sonuç defterinin `hepsi_tamam` durumunu (kare koşulu) kaydeder."""
        self.sonuclar_tamam = bool(tamam)

    # --- karar ---
    def hepsi_hazir(self):
        return all(a in self.hazir for a in self.arac_kimlikleri)

    def hepsi_bitirdi(self):
        return all(a in self.bitis for a in self.arac_kimlikleri)

    def sonraki(self):
        """Yapılması gereken eylemi verir: 'scan_start', 'birlestir', 'complete', 'kapat' ya da None."""
        if self.faz == FAZ_HAZIR_BEKLE and self.hepsi_hazir() and self.eslesen >= len(self.arac_kimlikleri):
            return "scan_start"
        if self.faz == FAZ_TARAMA and self.hepsi_bitirdi() and self.sonuclar_tamam:
            return "complete" if self.birlestirme_tamam else "birlestir"
        if self.faz == FAZ_COMPLETE_VERILDI and all(a in self.tamamlandi for a in self.arac_kimlikleri):
            return "kapat"
        return None

    def scan_start_yapildi(self, mono_ns, sim_ns):
        assert self.faz == FAZ_HAZIR_BEKLE
        self.faz, self.t0 = FAZ_TARAMA, (int(mono_ns), sim_ns)

    def complete_yapildi(self, mono_ns, sim_ns):
        assert self.faz == FAZ_TARAMA
        self.faz, self.t1 = FAZ_COMPLETE_VERILDI, (int(mono_ns), sim_ns)

    def kapatildi(self):
        self.faz = FAZ_BITTI

    def h_asildi(self, mono_ns):
        """t0'dan sayılan H aşıldı mı? Yalnız tarama fazında (t0 yayımlandı, COMPLETE henüz yayımlanmadı) `mono_ns − t0
        > H` ise doğrudur. Eşitlik aşım değildir. t0 yoksa, COMPLETE'ten sonra, faz `hata` ya da `bitti` iken ve H
        tanımsızsa yanlıştır. Ana döngü her yinelemede ve COMPLETE yayımından hemen önce (t1 anı) çağırır."""
        return self.h_ns is not None and self.faz == FAZ_TARAMA and self.t0 is not None and int(mono_ns) - self.t0[0] > self.h_ns

    def complete_izinli(self, t1_mono_ns):
        """COMPLETE bu t1 anında yayımlanabilir mi (T = t1 − t0 ≤ H)."""
        return not self.h_asildi(t1_mono_ns)

    def h_asimi(self, mono_ns, evre, sayilar=None):
        """H aşıldı (`h_asildi` doğru olmalı). COMPLETE yayımlanmaz, faz `hata` olur.

        `evre`: `dongu` (ana döngü denetimi) ya da `t1_ani` (COMPLETE yayımından hemen önce).
        `sayilar`: sonuç defterinin İHA başına sayıları (eksik kareler).
        Dönen: `zaman_asimi` olay sözlüğü (`mono_ns` aşımın saptandığı an, `neden: h_asimi`, `ayrinti` JSON metni)."""
        mono_ns = int(mono_ns)
        if not self.h_asildi(mono_ns):
            raise ValueError("h_asimi: H aşılmadı (ya da tarama fazında değil)")
        gecen = mono_ns - self.t0[0]
        bekleyen = (f"tarama bitişi {sorted(set(self.arac_kimlikleri) - set(self.bitis))}, kare sonuçları tamam={self.sonuclar_tamam}, "
                    f"birleştirme tamam={self.birlestirme_tamam}")
        self.faz, self.hata_nedeni = FAZ_HATA, (f"ortak zaman aşımı H aşıldı ({evre}): t0'dan {gecen / 10 ** 9:.3f} s > H {self.h_sn:g} s; COMPLETE yayımlanmadı; "
                                                f"bekleyen: {bekleyen}")
        ayrinti = {"h_sn": self.h_sn, "evre": evre, "t0_mono_ns": self.t0[0], "t0_sim_ns": self.t0[1], "asim_mono_ns": mono_ns, "gecen_ns": gecen,
                   "bekleyen": bekleyen, "sayilar": {str(a): v for a, v in (sayilar or {}).items()}}
        return {"olay": "zaman_asimi", "mono_ns": mono_ns, "neden": "h_asimi", "ayrinti": json.dumps(ayrinti, ensure_ascii=False)}

    def zaman_asimi(self):
        """Üst süre (`GCS_UST_SN`, H değil) doldu. COMPLETE yayımlanmaz, faz `hata` olur. Dönen: neden metni."""
        if self.faz in (FAZ_BITTI, FAZ_HATA):
            return self.hata_nedeni
        bekleyen = {FAZ_HAZIR_BEKLE: f"hazır bildirimi {sorted(set(self.arac_kimlikleri) - set(self.hazir))}, eşleşen yayımcı {self.eslesen}/{len(self.arac_kimlikleri)}",
                    FAZ_TARAMA: f"tarama bitişi {sorted(set(self.arac_kimlikleri) - set(self.bitis))}, kare sonuçları tamam={self.sonuclar_tamam}, birleştirme tamam={self.birlestirme_tamam}",
                    FAZ_COMPLETE_VERILDI: f"TAMAMLANDI {sorted(set(self.arac_kimlikleri) - set(self.tamamlandi))}"}[self.faz]
        self.faz, self.hata_nedeni = FAZ_HATA, f"üst süre doldu; bekleyen: {bekleyen}"
        return self.hata_nedeni
