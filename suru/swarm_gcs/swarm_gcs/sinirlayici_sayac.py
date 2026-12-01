"""Sınırlayıcı bayt kaydı (`kayit/sayac_kaydi.json`, `tur: "sayac_kaydi"`): koşu boyunca sınırlayıcıdan geçen bayt
sayısı.

D, sınırlayıcının t0 ve t1 anlarında okunan gönderilmiş bayt sayaçlarının farkıdır. Her gönderim sınırlayıcı çıkışında
bir kez sayılır. Kuyruktan çıkmadan düşen paketler D'ye girmez, düşme sayısı ve bekleyen talep ayrı sayaçlardan
raporlanır. t1 sayacı COMPLETE gönderilmeden okunur. COMPLETE baytları D'ye girmez ve ayrıca kaydedilir.

Okuma `tc -s class show dev lo` çıktısından yapılır (htb sınıfı 1:10, ayrıştırıcı `tc_izle.py`). Bu bir netlink
sorgusudur, ölçülen ağa trafik üretmez, sudo gerektirmez ve hiçbir ayarı değiştirmez. Okuma yer istasyonu
koordinatörünün kendi sürecinde, olayın hemen önünde yapılır (iki modda aynı kod yolu). t0 okuması ScanStart'tan, t1
okuması COMPLETE'ten hemen önce yapılır. `complete_sonrasi` okuması bütün İHA'lar TAMAMLANDI bildirdiğinde yapılır.
COMPLETE yayımlanmadan biten koşuda kapanışta `son` okuması yapılır. Okuma ile yayım arasındaki fark `yayim_farki_ns`
alanına yazılır, T'ye düzeltme uygulanmaz. Okuma başarısız olursa ya da zaman aşımına uğrarsa koşu bozulmaz. Okuma
`None` kalır, günlüğe `sayac_okunamadi` yazılır ve kayıt yazılmaz, böylece koşunun ölçüm özeti üretilemez.

Sayaç eşlemesi (htb sınıfı 1:10):
  - gonderilen_bayt ve gonderilen_paket: `Sent` bayt ve paket sayısı (sınıf çıkışında, kuyruktan çıkarken sayılır).
  - dusen_paket: `dropped` (bfifo yaprağına giremeyen paketler).
  - bekleyen_talep: `backlog` paket sayısı (okuma anında kuyrukta bekleyen).
"""
import json
import os
import subprocess
import sys
import time

CIHAZ = "lo"                   # ölçülen sürü ağının aygıtı
SINIF = "1:10"                 # ortak kapasite sınırlayıcı sınıfı
ZAMAN_ASIMI_SN = 0.5           # okuma üst süresi: koordinatör ana döngüsü bundan uzun beklemez
DOSYA = os.path.join("kayit", "sayac_kaydi.json")


def _tc_izle():
    """`tc_izle` modülünü verir. Depo kökü çalışma anında bulunur."""
    try:
        import tc_izle  # noqa: PLC0415
        return tc_izle
    except ImportError:
        from swarm_vehicle import rota  # noqa: PLC0415
        sys.path.insert(0, os.path.join(rota.KOK, "kosu", "yardimci"))
        import tc_izle  # noqa: PLC0415
        return tc_izle


def oku(cihaz=CIHAZ, sinif=SINIF, zaman_asimi_sn=ZAMAN_ASIMI_SN, calistir=subprocess.run):
    """Tek okuma yapar. Dönen: (okuma, hata, okuma süresi ns).

    `okuma` = {mono_ns, gonderilen_bayt, gonderilen_paket, dusen_paket, bekleyen_talep} ya da None. `mono_ns`, tc
    döndükten hemen sonraki andır, sayaç anlık görüntüsü bundan önce alınmıştır. `hata` None ya da hata metnidir."""
    a = time.monotonic_ns()
    try:
        c = calistir(["tc", "-s", "class", "show", "dev", cihaz], capture_output=True, text=True, check=True, timeout=zaman_asimi_sn)
        s = _tc_izle().sinif_ayristir(c.stdout, sinif)
    except Exception as e:  # noqa: BLE001 — her okuma hatası ölçüm hatası olarak bildirilir, koşuyu bozmaz
        return None, f"{type(e).__name__}: {e}", time.monotonic_ns() - a
    b = time.monotonic_ns()
    if not s:
        return None, f"sınıf {sinif} {cihaz} üzerinde bulunamadı", b - a
    return {"mono_ns": b, "gonderilen_bayt": s["bayt"], "gonderilen_paket": s["paket"], "dusen_paket": s["dusen"], "bekleyen_talep": s["backlog_paket"]}, None, b - a


class SayacKaydi:
    """Koşunun sınırlayıcı okumaları. `oku` çağrıları okumayı yapıp günlüğe yazar, `kayit()` kayıt nesnesini kurar,
    `yaz()` dosyaya bir kez yazar."""

    def __init__(self, kosu_kimligi, mod, log=None, okuyucu=oku):
        self.kosu_kimligi, self.mod, self.log, self.okuyucu = kosu_kimligi, mod, log or (lambda *a, **k: None), okuyucu
        self.okumalar = {}           # ad -> okuma
        self.hatalar = {}            # ad -> hata metni
        self.yayim_farki_ns = {}     # t0/t1 -> yayım anı − okuma anı
        self.yazildi = False
        try:
            _tc_izle()                   # ayrıştırıcı önceden yüklenir, böylece ilk okuma (t0) içe aktarma süresini taşımaz
        except ImportError as e:
            self.log("sayac_ayristirici_yok", seviye="(-)", hata=str(e).replace(" ", "_"))

    def oku(self, ad):
        o, hata, sure = self.okuyucu()
        if o is None:
            self.hatalar[ad] = hata
            self.log("sayac_okunamadi", seviye="(-)", okuma=ad, hata=str(hata).replace(" ", "_"), sure_ms=f"{sure / 1e6:.3f}")
        else:
            self.okumalar[ad] = o
            self.log("sayac_okuma", okuma=ad, bayt=o["gonderilen_bayt"], paket=o["gonderilen_paket"], dusen=o["dusen_paket"], bekleyen=o["bekleyen_talep"], sure_ms=f"{sure / 1e6:.3f}")
        return o

    def yayimlandi(self, ad, yayim_mono_ns):
        """t0 ya da t1 yayım anı (`gorev_olay` mono_ns), okumadan sonra bildirilir. Fark kayda geçer, T düzeltilmez."""
        o = self.okumalar.get(ad)
        if o is not None:
            self.yayim_farki_ns[ad] = int(yayim_mono_ns) - o["mono_ns"]
            self.log("sayac_yayim_farki", okuma=ad, fark_ms=f"{self.yayim_farki_ns[ad] / 1e6:.3f}")

    def iptal(self, ad):
        """Yayımı yapılmayan olayın okumasını geri alır.

        Örnek: t1 okundu ama t1 anında ortak zaman aşımı H aşıldığı için COMPLETE yayımlanmadı. Kayıt COMPLETE'siz
        biçime düşer ve kapanışta `son` okuması yapılır. Okuma günlükte kalır, iptal ayrıca günlüğe yazılır."""
        if ad in self.okumalar or ad in self.hatalar:
            self.okumalar.pop(ad, None)
            self.hatalar.pop(ad, None)
            self.yayim_farki_ns.pop(ad, None)
            self.log("sayac_okuma_iptal", okuma=ad)

    def kayit(self):
        """Kayıt nesnesini verir. t0 okunmadıysa ya da gerekli okuma eksikse None döner (kayıt yazılmaz, ölçüm
        hatasıdır)."""
        t0, t1, cs, son = (self.okumalar.get(k) for k in ("t0", "t1", "complete_sonrasi", "son"))
        if t0 is None:
            return None
        if "t1" in self.okumalar or "t1" in self.hatalar:
            if t1 is None:
                return None
            d = {"t0": t0, "t1": t1, "complete_sonrasi": cs, "d_bayt": t1["gonderilen_bayt"] - t0["gonderilen_bayt"],
                 "complete_bayt": (cs["gonderilen_bayt"] - t1["gonderilen_bayt"]) if cs else None}
        else:                                        # COMPLETE yayımlanmadan bitiş: yalnız `son` okuması (kısmi trafik)
            if son is None:
                return None
            d = {"t0": t0, "t1": None, "complete_sonrasi": None, "d_bayt": None, "complete_bayt": None, "son": son}
        return {"surum": 1, "tur": "sayac_kaydi", "kosu_kimligi": self.kosu_kimligi, "mod": self.mod, "sinirlayici": {"cihaz": CIHAZ, "sinif": SINIF}, **d,
                "yayim_farki_ns": {k: self.yayim_farki_ns.get(k) for k in ("t0", "t1")}}

    def yaz(self, klasor):
        """Kaydı geçici dosya üzerinden yazar (bir kez). Dönen: yazılan yol ya da None."""
        if self.yazildi or not klasor:
            return None
        d = self.kayit()
        if d is None:
            self.log("sayac_kaydi_yazilmadi", seviye="(-)", neden=("t0_yok" if "t0" not in self.okumalar else "okuma_eksik"), hatalar=json.dumps(self.hatalar, ensure_ascii=False).replace(" ", "_"))
            return None
        yol = os.path.join(klasor, DOSYA)
        gecici = yol + ".gecici"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(gecici, yol)
        self.yazildi = True
        self.log("sayac_kaydi_yazildi", d_bayt=d["d_bayt"], complete_bayt=d["complete_bayt"])
        return yol
