"""Görev koordinatörü saf mantığı, izleme ve görev kaydı birim testleri (ROS 2 gerekmez). Çalıştırma: python3
suru/swarm_gcs/test/test_gorev_mantik.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_gcs"))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_vehicle"))
from swarm_gcs import gorev_mantik as gm  # noqa: E402
from swarm_gcs.gorev_kayit import GorevKaydi  # noqa: E402
from swarm_gcs.izleme import DurumIzleyici  # noqa: E402

A = [1, 2, 3]
BARIYER, TAMAM = 2, 5


def hazir_et(k, araclar=A, t=100):
    for a in araclar:
        k.durum_geldi(a, BARIYER, t + a)


class Koordinasyon(unittest.TestCase):
    def test_bariyer_yalniz_uc_hazir_ve_eslesme(self):
        k = gm.Koordinasyon(A, "G1")
        hazir_et(k, [1, 2])
        k.eslesme_guncelle(3)
        self.assertIsNone(k.sonraki())                        # üçüncü araç hazır değil
        k.durum_geldi(3, BARIYER, 200)
        self.assertEqual(k.sonraki(), "scan_start")
        k2 = gm.Koordinasyon(A, "G1")
        hazir_et(k2)
        k2.eslesme_guncelle(2)
        self.assertIsNone(k2.sonraki())                       # hazır ama eşleşme eksik: bariyer açılmaz
        k2.eslesme_guncelle(3)
        self.assertEqual(k2.sonraki(), "scan_start")

    def test_hazir_olayi_bir_kez_ve_bilinmeyen_arac(self):
        k = gm.Koordinasyon(A, "G1")
        self.assertEqual(k.durum_geldi(1, BARIYER, 5), [{"olay": "hazir", "arac_kimligi": 1}])
        self.assertEqual(k.durum_geldi(1, BARIYER, 6), [])    # yinelenen hazır bildirimi sayılmaz
        o = k.durum_geldi(9, BARIYER, 7)
        self.assertEqual((o[0]["olay"], o[0]["neden"]), ("yok_sayildi", "bilinmeyen_arac"))
        self.assertNotIn(9, k.hazir)

    def _taramaya_gec(self):
        k = gm.Koordinasyon(A, "G1")
        hazir_et(k)
        k.eslesme_guncelle(3)
        k.scan_start_yapildi(1000, 5)
        return k

    def test_arac_cikti_t0_oncesi_hata_faza_gecer(self):
        k = gm.Koordinasyon(A, "G1")
        o = k.arac_cikti(2, 1)
        self.assertEqual(o, [{"olay": "hata", "neden": "arac_erken_cikti", "arac_kimligi": 2, "ayrinti": "cikis_kodu=1 evre=t0_oncesi"}])
        self.assertEqual(k.faz, gm.FAZ_HATA)
        self.assertIn("araç 2", k.hata_nedeni)
        self.assertIsNone(k.sonraki())                        # hata fazında scan_start ve complete yok
        self.assertEqual(k.arac_cikti(3, 0), [])              # ikinci çıkış tekrar bildirilmez

    def test_arac_cikti_t0_sonrasi_cikis_kodu_ne_olursa_olsun(self):
        for kod in (0, 1, 143):
            k = self._taramaya_gec()
            o = k.arac_cikti(3, kod)
            self.assertEqual(o[0]["ayrinti"], f"cikis_kodu={kod} evre=t0_sonrasi")
            self.assertEqual(k.faz, gm.FAZ_HATA)
            k.bitis_geldi(1, "G1", True, 10, 400, 2000)       # hatadan sonra gelen bitişler yok sayılır, COMPLETE hiç yayımlanmaz
            k.sonuclar_guncelle(True)
            self.assertIsNone(k.sonraki())

    def test_arac_cikti_complete_sonrasi_olagan_cikis_kurala_girmez(self):
        k = self._taramaya_gec()
        for a in A:
            k.bitis_geldi(a, "G1", True, 10, 400, 2000)
        k.sonuclar_guncelle(True)
        k.complete_yapildi(3000, 9)
        self.assertEqual(k.arac_cikti(1, 0), [])
        self.assertEqual(k.faz, gm.FAZ_COMPLETE_VERILDI)
        k.kapatildi()
        self.assertEqual(k.arac_cikti(2, 0), [])
        self.assertEqual(k.faz, gm.FAZ_BITTI)

    def test_arac_cikti_bilinmeyen_arac_yok_sayilir(self):
        k = gm.Koordinasyon(A, "G1")
        self.assertEqual(k.arac_cikti(9, 1), [])
        self.assertEqual(k.faz, gm.FAZ_HAZIR_BEKLE)

    def test_arac_cikislari_dosyalardan(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(gm.arac_cikislari(d, A), {})
            for ad, ic in (("arac_2.cikis", "134\n"), ("arac_3.cikis", "")):
                with open(os.path.join(d, ad), "w", encoding="ascii") as f:
                    f.write(ic)
            self.assertEqual(gm.arac_cikislari(d, A), {2: 134, 3: -1})     # boş ya da yarım dosya: çıkış kesin, kod bilinmiyor
            self.assertEqual(gm.arac_cikislari(d, [11, 12, 13]), {12: 134, 13: -1})   # dosya adı sıra numarasıdır (1..N), sonuç İHA kimliğiyle verilir

    def test_t1_iki_kosul(self):
        k = self._taramaya_gec()
        for a in (1, 2):
            k.bitis_geldi(a, "G1", True, 10, 400, 2000)
        k.sonuclar_guncelle(True)
        self.assertIsNone(k.sonraki())                        # üçüncü bitiş yok
        k.bitis_geldi(3, "G1", True, 10, 400, 2100)
        k.sonuclar_guncelle(False)
        self.assertIsNone(k.sonraki())                        # bütün bitişler var ama sonuçlar tamam değil
        k.sonuclar_guncelle(True)
        self.assertEqual(k.sonraki(), "birlestir")             # üçüncü koşul: nihai hedef birleştirme, COMPLETE ondan sonra gelir
        self.assertEqual(k.sonraki(), "birlestir")             # birleştirme bitmeden COMPLETE'e geçilmez (koordinatör eylemi bir kez uygular ve hemen sonucunu bildirir)
        k.birlestirme_bitti()
        self.assertEqual(k.sonraki(), "complete")              # birleştirme bitince bir daha 'birlestir' dönmez
        self.assertEqual(k.sonraki(), "complete")
        k.complete_yapildi(3000, 9)
        self.assertEqual(k.faz, gm.FAZ_COMPLETE_VERILDI)

    def test_birlestirme_hatasi_complete_yok(self):
        k = self._taramaya_gec()
        for a in A:
            k.bitis_geldi(a, "G1", True, 10, 400, 2000)
        k.sonuclar_guncelle(True)
        self.assertEqual(k.sonraki(), "birlestir")
        o = k.birlestirme_hatasi("UretimBulunamadi: araç 1 kare 7")
        self.assertEqual((o[0]["olay"], o[0]["neden"]), ("hata", "birlestirme_hatasi"))
        self.assertEqual(k.faz, gm.FAZ_HATA)
        self.assertIsNone(k.sonraki())                        # hata fazında COMPLETE yok
        self.assertIn("hedef birleştirme hatası", k.hata_nedeni)

    def test_erken_yinelenen_yanlis_kimlikli_olaylar_akisi_degistirmez(self):
        k = gm.Koordinasyon(A, "G1")
        o = k.bitis_geldi(1, "G1", True, 10, 20, 1)           # bariyer açılmadan gelen bitiş
        self.assertEqual(o[0]["neden"], "tarama_fazinda_degil")
        hazir_et(k)
        k.eslesme_guncelle(3)
        k.scan_start_yapildi(1000, 5)
        self.assertEqual(k.bitis_geldi(1, "YANLIS", True, 10, 20, 2)[0]["neden"], "mission_id_uyusmuyor")
        self.assertEqual(k.bitis_geldi(1, "G1", True, 10, 20, 3)[0]["olay"], "tarama_bitisi")
        self.assertEqual(k.bitis_geldi(1, "G1", True, 10, 20, 4)[0]["neden"], "tekrar_bitis")
        self.assertEqual(k.bitis[1], (10, 20, 3))             # ilk bildirim kalır
        self.assertEqual(k.bitis_geldi(7, "G1", True, 10, 20, 5)[0]["neden"], "bilinmeyen_arac")
        self.assertEqual(k.faz, gm.FAZ_TARAMA)
        # TAMAMLANDI COMPLETE'ten önce sayılmaz
        self.assertEqual(k.durum_geldi(1, TAMAM, 6), [])

    def test_yedek_yol_acik_hata(self):
        k = self._taramaya_gec()
        o = k.bitis_geldi(2, "G1", False, 0, 0, 1)
        self.assertEqual((o[0]["olay"], o[0]["neden"]), ("hata", "yedek_yol_desteklenmiyor"))
        self.assertEqual(k.faz, gm.FAZ_HATA)
        k.sonuclar_guncelle(True)
        self.assertIsNone(k.sonraki())                        # hata fazında COMPLETE yok

    def test_kapat_uc_tamamlandi(self):
        k = self._taramaya_gec()
        for a in A:
            k.bitis_geldi(a, "G1", True, 10, 400, 2000)
        k.sonuclar_guncelle(True)
        k.complete_yapildi(3000, 9)
        for a in (1, 2):
            self.assertEqual(k.durum_geldi(a, TAMAM, 3100)[0]["olay"], "tamamlandi")
        self.assertIsNone(k.sonraki())
        k.durum_geldi(3, TAMAM, 3200)
        self.assertEqual(k.sonraki(), "kapat")

    def test_zaman_asimi_complete_yok(self):
        k = self._taramaya_gec()
        k.bitis_geldi(1, "G1", True, 10, 400, 2000)
        k.sonuclar_guncelle(False)
        neden = k.zaman_asimi()
        self.assertIn("tarama bitişi [2, 3]", neden)
        self.assertEqual(k.faz, gm.FAZ_HATA)
        k.sonuclar_guncelle(True)
        self.assertIsNone(k.sonraki())

    def test_zaman_asimi_hazir_fazinda(self):
        k = gm.Koordinasyon(A, "G1")
        hazir_et(k, [1])
        self.assertIn("hazır bildirimi [2, 3]", k.zaman_asimi())


class Izleme(unittest.TestCase):
    def test_degisim_ve_ozet(self):
        z = DurumIzleyici(A, 5, 10)
        o = z.durum_geldi(1, 1, (0, 0), -1, 10 ** 9)
        self.assertEqual(o[0]["olay"], "durum_degisti")
        self.assertEqual(z.durum_geldi(1, 1, (0, 0), -1, 2 * 10 ** 9), [])     # aynı durum: yazılmaz
        self.assertEqual(z.durum_geldi(1, 3, (1, 4), 7, 3 * 10 ** 9)[0]["durum"], "TARAMA")
        self.assertEqual(z.durum_geldi(1, 3, (2, 4), 9, 4 * 10 ** 9)[0]["ilerleme"], [2, 4])
        self.assertIn("özet", DurumIzleyici.satir(z.kontrol(4 * 10 ** 9)[-1]))

    def test_kapanis_ozeti_bayat_uyarisi_uretmez(self):
        z = DurumIzleyici(A, 5, 1)
        z.durum_geldi(1, 5, (4, 4), 9, 1)
        o = z.kontrol(100 * 10 ** 9, yalniz_ozet=True)
        self.assertEqual([x["olay"] for x in o], ["ozet"])        # çok eski son durum olsa da yalnız özet verilir, kapanış bayat uyarısı doğurmaz
        self.assertEqual(z.bayat_sayisi[1], 0)

    def test_bayat_uyarisi_bir_kez_ve_bitisi(self):
        z = DurumIzleyici(A, 5, 100)
        z.durum_geldi(1, 3, (1, 4), 7, 0 + 1)
        z.durum_geldi(2, 3, (1, 4), 7, 0 + 1)
        self.assertEqual([o for o in z.kontrol(4 * 10 ** 9) if o["olay"] == "bayat_uyari"], [])
        u = [o for o in z.kontrol(7 * 10 ** 9) if o["olay"] == "bayat_uyari"]
        self.assertEqual(sorted(o["arac_kimligi"] for o in u), [1, 2])           # İHA 3'ten hiç durum gelmedi, ilk durum gelmeden uyarı verilmez
        self.assertEqual([o for o in z.kontrol(9 * 10 ** 9) if o["olay"] == "bayat_uyari"], [])    # aynı dönem için ikinci uyarı yok
        o = z.durum_geldi(1, 3, (2, 4), 8, 10 * 10 ** 9)
        self.assertEqual(o[0]["olay"], "bayat_bitti")
        self.assertEqual(z.bayat_sayisi[1], 1)


class Kayit(unittest.TestCase):
    def test_gecerli_satirlar_dogrulayicidan_gecer(self):
        klasor = tempfile.mkdtemp()
        yol = os.path.join(klasor, "yer_istasyonu_gorev.jsonl")
        g = GorevKaydi(yol)
        g.yaz("gorev_atandi", arac_kimligi=1, mission_id="G1")
        g.yaz("hazir", sim_ns=5, arac_kimligi=1)
        g.yaz("t0", sim_ns=6, mission_id="G1")
        g.yaz("tarama_bitisi", arac_kimligi=1, n_ilk=10, n_son=20, t_s_ns=None, t_b_ns=None)
        g.yaz("son_sonuc")
        g.yaz("birlestirme_tamam", rapor_sayisi=2, konumsuz_rapor_sayisi=1, girdi_tespit_sayisi=5, sure_ms=1.5)
        g.yaz("t1", sim_ns=9, mission_id="G1", t1_eksi_son_bitis_ns=1000)
        monos = [d["mono_ns"] for d in g.satirlar]
        self.assertEqual(monos, sorted(monos))
        r = subprocess.run([sys.executable, "-I", os.path.join(KOK, "kosu", "yardimci", "sozlesme_dogrula.py"), yol], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_gecersiz_olay_ve_alan(self):
        g = GorevKaydi(None)
        with self.assertRaises(ValueError):
            g.yaz("bariyer_acildi")
        with self.assertRaises(ValueError):
            g.yaz("hazir", arac_kimligi=1, rastgele=1)

    def test_mono_geriye_gitmez(self):
        g = GorevKaydi(None)
        a = g.yaz("hazir", arac_kimligi=1, mono_ns=500)
        b = g.yaz("hazir", arac_kimligi=2, mono_ns=100)
        self.assertGreaterEqual(b["mono_ns"], a["mono_ns"])

    def test_json_satiri_okunur(self):
        yol = os.path.join(tempfile.mkdtemp(), "x.jsonl")
        g = GorevKaydi(yol)
        g.yaz("zaman_asimi", neden="x")
        with open(yol, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.read())["olay"], "zaman_asimi")


NS = 10 ** 9


class OrtakZamanAsimiH(unittest.TestCase):
    """t0'dan sayılan H. Zaman dışarıdan verilir (mono_ns doğrudan geçilir)."""
    T0 = 1000 * NS
    H = 60.0

    def _tarama(self, h=H):
        k = gm.Koordinasyon(A, "G1", h_sn=h)
        hazir_et(k)
        k.eslesme_guncelle(3)
        k.scan_start_yapildi(self.T0, 77)
        return k

    def _complete_hazir(self, h=H):
        k = self._tarama(h)
        for a in A:
            k.bitis_geldi(a, "G1", True, 10, 400, self.T0 + NS)
        k.sonuclar_guncelle(True)
        self.assertEqual(k.sonraki(), "birlestir")
        k.birlestirme_bitti()
        self.assertEqual(k.sonraki(), "complete")
        return k

    def test_t_kucuk_h_complete(self):
        k = self._complete_hazir()
        t1 = self.T0 + int(59.999 * NS)
        self.assertFalse(k.h_asildi(t1))
        self.assertTrue(k.complete_izinli(t1))
        k.complete_yapildi(t1, 99)
        self.assertEqual(k.faz, gm.FAZ_COMPLETE_VERILDI)

    def test_t_esit_h_complete(self):
        k = self._complete_hazir()
        t1 = self.T0 + 60 * NS                                 # T = H tam: aşım değildir
        self.assertFalse(k.h_asildi(t1))
        self.assertTrue(k.complete_izinli(t1))

    def test_t_buyuk_h_t1_aninda_complete_yok(self):
        k = self._complete_hazir()                             # birleştirme H dolmadan bitmiş gibi, t1 anı H'den 1 ns sonra (ör. birleştirme sürerken H doldu)
        t1 = self.T0 + 60 * NS + 1
        self.assertTrue(k.h_asildi(t1))
        self.assertFalse(k.complete_izinli(t1))
        o = k.h_asimi(t1, "t1_ani", {1: {"beklenen": 391, "eksik": 0}})
        self.assertEqual((o["olay"], o["neden"], o["mono_ns"]), ("zaman_asimi", "h_asimi", t1))
        a = json.loads(o["ayrinti"])
        self.assertEqual((a["evre"], a["h_sn"], a["t0_mono_ns"], a["t0_sim_ns"], a["asim_mono_ns"], a["gecen_ns"]), ("t1_ani", 60.0, self.T0, 77, t1, 60 * NS + 1))
        self.assertEqual(a["sayilar"], {"1": {"beklenen": 391, "eksik": 0}})
        self.assertEqual(k.faz, gm.FAZ_HATA)
        self.assertIsNone(k.sonraki())                         # hata fazında COMPLETE yok
        self.assertIsNone(k.t1)
        self.assertIn("H aşıldı", k.hata_nedeni)

    def test_dongude_h_asimi_bitisler_eksikken(self):
        k = self._tarama()
        k.bitis_geldi(1, "G1", True, 10, 400, self.T0 + NS)
        simdi = self.T0 + 61 * NS
        self.assertTrue(k.h_asildi(simdi))
        o = k.h_asimi(simdi, "dongu", {})
        a = json.loads(o["ayrinti"])
        self.assertEqual(a["evre"], "dongu")
        self.assertIn("[2, 3]", a["bekleyen"])                 # tarama bitişi gelmeyen İHA'lar
        self.assertEqual(k.faz, gm.FAZ_HATA)
        for b in (2, 3):                                       # sonradan gelen bitişler akışı geri açmaz
            k.bitis_geldi(b, "G1", True, 10, 400, simdi + NS)
        k.sonuclar_guncelle(True)
        self.assertIsNone(k.sonraki())
        self.assertFalse(k.h_asildi(simdi + NS))               # hata fazında ikinci kez bildirilmez

    def test_t0_yokken_h_sayilmaz(self):
        k = gm.Koordinasyon(A, "G1", h_sn=self.H)
        self.assertFalse(k.h_asildi(10 ** 6 * NS))             # hazırlık ne kadar sürerse sürsün H t0'dan önce işlemez (yalnız üst süre geçerlidir)
        with self.assertRaises(ValueError):
            k.h_asimi(10 ** 6 * NS, "dongu")
        self.assertEqual(k.faz, gm.FAZ_HAZIR_BEKLE)

    def test_complete_sonrasi_h_islemez(self):
        k = self._complete_hazir()
        k.complete_yapildi(self.T0 + 30 * NS, 99)
        self.assertFalse(k.h_asildi(self.T0 + 600 * NS))       # T kesinleşti, TAMAMLANDI beklemesi yalnız üst süreyle sınırlıdır

    def test_h_tanimsiz_denetim_yok(self):
        k = self._tarama(h=None)
        self.assertFalse(k.h_asildi(self.T0 + 10 ** 6 * NS))

    def test_h_okuma(self):
        self.assertEqual(gm.zaman_asimi_h_oku({}, {"ZAMAN_ASIMI_H_SN": "1140"}), (1140.0, "yapilandirma"))
        self.assertEqual(gm.zaman_asimi_h_oku({"ZAMAN_ASIMI_H_SN": "60"}, {"ZAMAN_ASIMI_H_SN": "1140"}), (60.0, "ortam"))
        self.assertEqual(gm.zaman_asimi_h_oku({"ZAMAN_ASIMI_H_SN": ""}, {"ZAMAN_ASIMI_H_SN": "1140"}), (1140.0, "yapilandirma"))   # boş ortam = verilmemiş
        for ortam, ham in (({}, {}), ({}, {"ZAMAN_ASIMI_H_SN": ""}), ({}, {"ZAMAN_ASIMI_H_SN": "  "}), ({}, {"ZAMAN_ASIMI_H_SN": "0"}), ({}, {"ZAMAN_ASIMI_H_SN": "-5"}),
                           ({}, {"ZAMAN_ASIMI_H_SN": "abc"}), ({}, {"ZAMAN_ASIMI_H_SN": "nan"}), ({}, {"ZAMAN_ASIMI_H_SN": "inf"}), ({"ZAMAN_ASIMI_H_SN": "-1"}, {"ZAMAN_ASIMI_H_SN": "1140"})):
            with self.assertRaises(ValueError, msg=f"{ortam} {ham}"):
                gm.zaman_asimi_h_oku(ortam, ham)

    def test_ust_sure_uyarisi(self):
        self.assertIsNone(gm.ust_sure_uyarisi(1800, 1140))
        self.assertIsNotNone(gm.ust_sure_uyarisi(1140, 1140))
        self.assertIsNotNone(gm.ust_sure_uyarisi(150, 1140))
        self.assertIsNone(gm.ust_sure_uyarisi(1800, 1140, kalan_sn=1730))           # 70 s hazırlık sonrası kalan süre H'den küçük değil
        self.assertIsNotNone(gm.ust_sure_uyarisi(1800, 1140, kalan_sn=1100))


class KoordinatorHYapilandirmaHatasi(unittest.TestCase):
    """Koordinatör H eksik, boş ya da pozitif değilken ROS başlatmadan 2 koduyla çıkar (gerçek giriş noktası, rclpy içe
    aktarımından önce)."""

    def _calistir(self, h_satiri, ortam_h=None):
        with tempfile.TemporaryDirectory() as d:
            env_yol = os.path.join(d, "deney.env")
            with open(os.path.join(KOK, "yapilandirma", "deney.env"), encoding="utf-8") as f:
                satirlar = [x for x in f if not x.startswith("ZAMAN_ASIMI_H_SN=")]
            with open(env_yol, "w", encoding="utf-8") as f:
                f.writelines(satirlar + ([h_satiri + "\n"] if h_satiri is not None else []))
            ortam = {k: v for k, v in os.environ.items() if k not in ("ZAMAN_ASIMI_H_SN", "GCS_UST_SN")}
            ortam.update(DENEY_ENV=env_yol, FASTRTPS_DEFAULT_PROFILES_FILE=os.path.join(d, "yok.xml"), PYTHONPATH=os.pathsep.join([os.path.join(KOK, "suru", "swarm_gcs"), os.path.join(KOK, "suru", "swarm_vehicle")]))
            if ortam_h is not None:
                ortam["ZAMAN_ASIMI_H_SN"] = ortam_h
            kod = "import sys; from swarm_gcs import gorev_koordinatoru as g; sys.exit(g.ana(['--arac', '1']))"
            return subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, env=ortam, cwd=d, timeout=60, check=False)

    def test_bos_eksik_negatif_cikis_2(self):
        for satir, ortam_h in (('ZAMAN_ASIMI_H_SN=""', None), (None, None), ('ZAMAN_ASIMI_H_SN="-1"', None), ('ZAMAN_ASIMI_H_SN="0"', None), ('ZAMAN_ASIMI_H_SN="1140"', "-3")):
            r = self._calistir(satir, ortam_h)
            self.assertEqual(r.returncode, 2, f"{satir} {ortam_h}: {r.stdout} {r.stderr}")
            self.assertIn("ZAMAN_ASIMI_H_SN", r.stderr)
            self.assertIn("yapılandırma hatası", r.stderr)


class BaslatmaHatasi(unittest.TestCase):
    def test_gorev_kaydina_hata_olayi_yazilir(self):
        o = gm.baslatma_hatasi_olayi(OSError("port kullanımda"))
        self.assertEqual((o["olay"], o["neden"], o["ayrinti"]), ("hata", "merkezi_baslatma_hatasi", "port kullanımda"))
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "gorev.jsonl")
            o = dict(o)
            GorevKaydi(yol).yaz(o.pop("olay"), sim_ns=None, **o)
            with open(yol, encoding="utf-8") as f:
                k = json.loads(f.read())
        self.assertEqual((k["olay"], k["neden"]), ("hata", "merkezi_baslatma_hatasi"))


if __name__ == "__main__":
    unittest.main()
