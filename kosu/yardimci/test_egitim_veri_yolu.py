"""Eğitim kaydındaki veri kümesi yolu denetimi birim testleri (ROS 2 gerekmez).
Çalıştırma: python3 kosu/yardimci/test_egitim_veri_yolu.py

Eğitim çıktıları veri kümesi yeniden adlandırılmadan önce üretildi. Doğrulayıcı yalnız iki tarihsel yolu yeni adlı
karşılığına çevirir; başka her yol hâlâ hata vermelidir."""
import os
import sys
import unittest

KOK = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
import sozlesme_dogrula as SD  # noqa: E402

ALANLAR = ["surum", "tur", "ad", "kip", "durum", "hata", "baslangic_iso", "bitis_iso", "tohum", "resume", "ayarlar",
           "ultralytics_varsayilanlari", "etkin_ayarlar", "model_sha256", "veri_kumesi", "veri_yaml", "args_yaml", "surumler",
           "epochlar", "son_dogrulama", "son_agirliklar", "nms_dogrulama", "gizlilik", "izleyici", "hazirlik_s", "toplam_sure_s"]


def yol_hatalari(c, yol):
    """Yalnız veri_kumesi.yol hatalarını döndürür. Diğer alanlar yer tutucudur; onların hataları burada sayılmaz."""
    d = {k: None for k in ALANLAR}
    d.update({"surum": SD.SURUM, "tur": "egitim_kaydi",
              "veri_kumesi": {"yol": yol, "sha256_listesi_sha256": "0" * 64, "egitim": 0, "dogrulama": 0}})
    return [x for x in SD.dogrula_egitim_kaydi(c, d) if x.startswith("veri_kumesi.yol:")]


class EgitimVeriYolu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = SD.Yapilandirma(SD.yapilandirma_yukle(os.path.join(KOK, "yapilandirma", "deney.env")))
        cls.kume = cls.c.h["EGITIM_VERI_KUMESI"]

    def test_guncel_yol_gecer(self):
        self.assertEqual(yol_hatalari(self.c, self.kume), [])

    def test_tarihsel_yol_gecer(self):
        eski = [k for k, v in SD.EGITIM_VERI_TARIHSEL_YOLLAR.items() if v == self.kume]
        self.assertEqual(eski, [".generated/veri/a4b"])
        self.assertEqual(yol_hatalari(self.c, eski[0]), [])

    def test_baska_yol_hata_verir(self):
        for yol in (".generated/veri/a4b_kontrol", ".generated/veri/a4b/", ".generated/veri/eski", "veri/a4b",
                    ".generated/egitim/veri/a4b.yaml", None):
            with self.subTest(yol=yol):
                self.assertEqual(len(yol_hatalari(self.c, yol)), 1)

    def test_cevirme_yalniz_iki_deger(self):
        self.assertEqual(len(SD.EGITIM_VERI_TARIHSEL_YOLLAR), 2)
        self.assertEqual(SD.egitim_veri_guncel_yol(".generated/egitim/veri/a4b.yaml"), ".generated/egitim/veri/egitim_veri.yaml")
        self.assertEqual(SD.egitim_veri_guncel_yol(".generated/veri/a4b"), ".generated/veri/egitim_veri")
        for yol in (".generated/veri/a4b_kontrol", ".generated/egitim/veri/a4b_kontrol.yaml", "a4b", None, 3):
            self.assertEqual(SD.egitim_veri_guncel_yol(yol), yol)


if __name__ == "__main__":
    unittest.main()
