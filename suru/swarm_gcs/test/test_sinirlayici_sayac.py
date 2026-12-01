"""Sınırlayıcı bayt kaydı (`swarm_gcs/sinirlayici_sayac.py`) birim testleri. ROS 2 ve tc gerekmez, tc çıktısı sahtedir.

Çalıştırma: python3 suru/swarm_gcs/test/test_sinirlayici_sayac.py Denetlenenler: tc metninin ayrıştırılması, tamamlanan
koşu kaydı (d_bayt, complete_bayt, okuma-yayım farkı), COMPLETE sonrası okuma yokken complete_bayt'ın null olması,
COMPLETE'siz bitişte `son` okuması, okuma hatası ve zaman aşımı (koşu bozulmaz, kayıt yazılmaz, günlüğe hata yazılır),
t0 yoksa kaydın yazılmaması ve yazılan kaydın şema doğrulayıcısından geçmesi. """
import json
import os
import subprocess
import sys
import tempfile
import unittest

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_gcs"))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_vehicle"))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
from swarm_gcs import sinirlayici_sayac as ss  # noqa: E402
import sozlesme_dogrula as sd  # noqa: E402

TC_METNI = """class htb 1:10 parent 1:1 leaf 10: prio 0 rate 25Mbit ceil 25Mbit burst 128Kb cburst 128Kb
 Sent {bayt} bytes {paket} pkt (dropped {dusen}, overlimits 5 requeues 0)
 backlog 3028b {bekleyen}p requeues 0
 lended: 1 borrowed: 0 giants: 0

class htb 1:1 root rate 100Gbit ceil 100Gbit burst 2400b cburst 2400b
 Sent 999999 bytes 999 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
"""


class SahteTc:
    """Sırayla verilen sayaç değerleriyle `tc -s class show` çıktısı üretir. None hata anlamına gelir."""

    def __init__(self, degerler):
        self.degerler = list(degerler)
        self.komutlar = []

    def __call__(self, komut, **kw):
        self.komutlar.append((komut, kw))
        d = self.degerler.pop(0)
        if d is None:
            raise subprocess.TimeoutExpired(komut, kw.get("timeout"))
        return subprocess.CompletedProcess(komut, 0, stdout=TC_METNI.format(**d), stderr="")


def deger(bayt, paket=10, dusen=0, bekleyen=0):
    return {"bayt": bayt, "paket": paket, "dusen": dusen, "bekleyen": bekleyen}


class Okuma(unittest.TestCase):
    def test_ayristirma(self):
        tc = SahteTc([deger(12345, 67, 2, 1)])
        o, hata, sure = ss.oku(calistir=tc)
        self.assertIsNone(hata)
        self.assertEqual({k: o[k] for k in ("gonderilen_bayt", "gonderilen_paket", "dusen_paket", "bekleyen_talep")}, {"gonderilen_bayt": 12345, "gonderilen_paket": 67, "dusen_paket": 2, "bekleyen_talep": 1})
        self.assertGreater(o["mono_ns"], 0)
        self.assertEqual(tc.komutlar[0][0], ["tc", "-s", "class", "show", "dev", "lo"])
        self.assertEqual(tc.komutlar[0][1]["timeout"], ss.ZAMAN_ASIMI_SN)          # kısa zaman aşımı: ana döngü bloke olmaz
        self.assertGreaterEqual(sure, 0)

    def test_zaman_asimi(self):
        o, hata, _ = ss.oku(calistir=SahteTc([None]))
        self.assertIsNone(o)
        self.assertIn("TimeoutExpired", hata)

    def test_sinif_yok(self):
        o, hata, _ = ss.oku(sinif="1:99", calistir=SahteTc([deger(1)]))
        self.assertIsNone(o)
        self.assertIn("bulunamadı", hata)


class Kayit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sayac_test_")
        os.makedirs(os.path.join(self.tmp, "kayit"))
        self.gunluk = []
        self.c = sd.Yapilandirma(sd.yapilandirma_yukle(os.path.join(KOK, "yapilandirma", "deney.env")))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def kayit(self, degerler):
        tc = SahteTc(degerler)
        return ss.SayacKaydi("kosu_20261126_120000", "ucta", lambda olay, **kv: self.gunluk.append((olay, kv)), okuyucu=lambda: ss.oku(calistir=tc))

    def oku_dosya(self):
        with open(os.path.join(self.tmp, ss.DOSYA), encoding="utf-8") as f:
            return json.load(f)

    def test_tamamlanan(self):
        k = self.kayit([deger(1000, 10), deger(2_001_000, 2000, 1, 3), deger(2_001_640, 2004, 1, 0)])
        o0 = k.oku("t0")
        k.yayimlandi("t0", o0["mono_ns"] + 1_000)
        o1 = k.oku("t1")
        k.yayimlandi("t1", o1["mono_ns"] + 2_000)
        k.oku("complete_sonrasi")
        self.assertIsNotNone(k.yaz(self.tmp))
        d = self.oku_dosya()
        self.assertEqual((d["d_bayt"], d["complete_bayt"]), (2_000_000, 640))
        self.assertEqual(d["yayim_farki_ns"], {"t0": 1_000, "t1": 2_000})
        self.assertEqual(d["t1"]["bekleyen_talep"], 3)
        self.assertNotIn("son", d)
        self.assertEqual(sd.dogrula_sayac_kaydi(self.c, d), [])
        self.assertIsNone(k.yaz(self.tmp))                     # ikinci yazım yapılmaz

    def test_complete_sonrasi_yok(self):
        k = self.kayit([deger(1000), deger(5000)])
        k.oku("t0")
        k.oku("t1")
        k.yaz(self.tmp)
        d = self.oku_dosya()
        self.assertIsNone(d["complete_sonrasi"])
        self.assertIsNone(d["complete_bayt"])
        self.assertEqual(sd.dogrula_sayac_kaydi(self.c, d), [])

    def test_complete_siz_bitis_son(self):
        k = self.kayit([deger(1000), deger(41_251_000, 30000, 3, 12)])
        k.oku("t0")
        k.oku("son")
        k.yaz(self.tmp)
        d = self.oku_dosya()
        self.assertEqual([d[x] for x in ("t1", "complete_sonrasi", "d_bayt", "complete_bayt")], [None] * 4)
        self.assertEqual(d["son"]["gonderilen_bayt"] - d["t0"]["gonderilen_bayt"], 41_250_000)
        self.assertEqual(sd.dogrula_sayac_kaydi(self.c, d), [])

    def test_t1_iptal_h_asimi_son_okumasi(self):
        """t1 okundu ama t1 anında H aşıldığı için COMPLETE yayımlanmadı. t1 okuması geri alınır, kapanışta `son` okunur
        ve kayıt COMPLETE'siz biçimde yazılır (koordinatörün `finally` akışı)."""
        k = self.kayit([deger(1000), deger(5000), deger(7000)])
        k.oku("t0")
        k.oku("t1")
        k.iptal("t1")
        self.assertNotIn("t1", k.okumalar)
        if "t1" not in k.okumalar and "t1" not in k.hatalar:   # gorev_koordinatoru'ndaki `finally` ile aynı koşul
            k.oku("son")
        k.yaz(self.tmp)
        d = self.oku_dosya()
        self.assertEqual([d[x] for x in ("t1", "complete_sonrasi", "d_bayt", "complete_bayt")], [None] * 4)
        self.assertEqual(d["son"]["gonderilen_bayt"], 7000)
        self.assertEqual(d["yayim_farki_ns"]["t1"], None)
        self.assertEqual(sd.dogrula_sayac_kaydi(self.c, d), [])
        self.assertIn("sayac_okuma_iptal", [o for o, _ in self.gunluk])

    def test_t1_okunamadi(self):
        k = self.kayit([deger(1000), None, deger(9000)])
        k.oku("t0")
        self.assertIsNone(k.oku("t1"))                         # hata koşuyu bozmaz: None döner
        k.oku("complete_sonrasi")
        self.assertIsNone(k.yaz(self.tmp))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, ss.DOSYA)))
        olaylar = [o for o, _ in self.gunluk]
        self.assertIn("sayac_okunamadi", olaylar)
        self.assertIn("sayac_kaydi_yazilmadi", olaylar)

    def test_t0_yok(self):
        k = self.kayit([None])
        k.oku("t0")
        self.assertIsNone(k.kayit())
        self.assertIsNone(k.yaz(self.tmp))


if __name__ == "__main__":
    unittest.main()
