#!/usr/bin/env python3
"""Eğitim, doğrulama ve test sahne listelerini (60 / 10 / 30) tohumdan üretir, SHA-256 özetlerini ve bölümler arası
ayrıklığı denetler.

Bölüm planı (yapilandirma/deney.env):
  Bölümün i. sahnesi (i = 1…N) için tohum SAHNE_TOHUM_TABAN_<BÖLÜM> + i, kimlik S-<BÖLÜM>-<i, 4 hane> olur.
  N, eğitim ve doğrulamada SAHNE_<BÖLÜM>_SAYISI, testte KOSU_TEST_SAHNE_SAYISI değeridir.
  Bir tohum üretim hatası verirse başka tohum seçilmez, açık hata ile durulur.
Ayrıklık denetimleri (iki komutta da):
  (a) Tohumlar tekil ve kendi bölüm aralığındadır.
  (b) Kimlikler tekildir.
  (c) Yalnız-test varyantları (SAHNE_TEST_OZEL_*) eğitim ve doğrulamada hiç kullanılmaz, test bölümünde her biri en az
      bir sahnede kullanılır.
  (d) İki sahnenin hedef yerleşimi ((sınıf, x, y) kümesi) aynı değildir ve sahne özetleri tekildir.
  (e) Her sahne doğrulayıcıdan geçer (testte 15 insan + 15 enkaz, merkezler en az SAHNE_MERKEZ_MESAFE_TEST_M uzakta).
Paralel iş sayısı öntanımlı olarak çalışma anındaki mantıksal CPU sayısıdır. Yalnız standart kitaplık kullanılır.
Çıktı LC_NUMERIC'ten bağımsızdır.

Kullanım:
  dunya/uretim/sahne_listesi.py uret    [--yapilandirma yapilandirma/deney.env] [--liste yapilandirma/sahne_listesi.json]
                                        [--klasor .generated/sahneler] [--is N]
        Bütün sahneleri dunya/uretim/sahne_uret.py ile üretir (her biri doğrulayıcıdan geçer), hedef listelerini ve
        sahne listesini yazar. Dosyalar <klasör>/<bölüm>/<kimlik>.json, <kimlik>.sdf, <kimlik>_hedefler.json olarak
        yazılır (depoya girmez). Liste dosyası depoya girer.
  dunya/uretim/sahne_listesi.py dogrula [--yapilandirma ...] [--liste ...] [--klasor ...] [--is N] [--yeniden]
        Listeyi doğrular. Kaynak özetlerini (sahne üreticisi, doğrulayıcı, yapılandırma, varlık listesi) günceliyle
        karşılaştırır. <klasör> altındaki dosyaların SHA-256'larını listeyle karşılaştırır.
        --yeniden: sahneler geçici klasörde tohumdan yeniden üretilir ve bayt eşitliği (SHA-256) denetlenir.
        Bu durumda <klasör> okunmaz, dosyaları olmayan bir kopyada da çalışır.
Çıkış: 0 başarılı, 1 üretim ya da doğrulama hatası, 2 kullanım ya da okuma hatası.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
import sahne_uret as SU  # noqa: E402
import sozlesme_dogrula as SD  # noqa: E402

URETICI = os.path.join(KOK, "dunya", "uretim", "sahne_uret.py")
DOGRULAYICI = os.path.join(KOK, "kosu", "yardimci", "sozlesme_dogrula.py")
LISTE_VARSAYILAN = os.path.join(KOK, "yapilandirma", "sahne_listesi.json")
KLASOR_VARSAYILAN = os.path.join(KOK, ".generated", "sahneler")
YAPILANDIRMA_VARSAYILAN = os.path.join(KOK, "yapilandirma", "deney.env")
# Yapılandırma özeti: SAHNE_ ile başlayan bütün anahtarlar, sahne üretimini etkileyen diğer anahtarlar (alan, kalkış
# noktaları, kamera görüş açısı, PX4 dünyası) ve test sahnesi sayısı. Rota hızı, ağ, çıkarım gibi sahneyi etkilemeyen
# anahtarlar özete girmez.
YAPILANDIRMA_EK = ("ALAN_MERKEZ_X_M", "ALAN_MERKEZ_Y_M", "ALAN_GENISLIK_M", "ALAN_YUKSEKLIK_M", "ALAN_KENAR_PAYI_M", "ROTA_IRTIFA_M",
                   "CAM_WIDTH", "CAM_HEIGHT", "CAM_HFOV_DEG", "CAM_HFOV_RAD", "UAV_START_POSES", "SIM_WORLD", "KOSU_TEST_SAHNE_SAYISI")


def sha256_bayt(b):
    return hashlib.sha256(b).hexdigest()


def sha256_dosya(yol):
    with open(yol, "rb") as f:
        return sha256_bayt(f.read())


def yapilandirma_anahtarlari(ham):
    return sorted({k for k in ham if k.startswith("SAHNE_")} | set(YAPILANDIRMA_EK))


def yapilandirma_ozeti(ham):
    """Sahneyi etkileyen anahtarların ayrıştırılmış değerlerinin özeti ("ANAHTAR=değer\\n", ada göre sıralı).
    Yorum ya da sıra değişikliği özeti değiştirmez."""
    anahtarlar = yapilandirma_anahtarlari(ham)
    eksik = [k for k in anahtarlar if k not in ham]
    if eksik:
        raise ValueError("yapılandırmada eksik anahtar: " + ", ".join(eksik))
    return sha256_bayt("".join(f"{k}={ham[k]}\n" for k in anahtarlar).encode("utf-8"))


def kaynak_ozetleri(c):
    return {"uretici_sha256": sha256_dosya(URETICI),
            "dogrulayici_sha256": sha256_dosya(DOGRULAYICI),
            "yapilandirma_sha256": yapilandirma_ozeti(c.h),
            "varlik_listesi_sha256": sha256_dosya(os.path.join(KOK, c.h["SAHNE_VARLIK_LISTESI"]))}


def alan_nesnesi(c):
    return {"cerceve": "yerel_ENU", "merkez_m": [c.merkez[0], c.merkez[1]], "genislik_m": c.genislik, "yukseklik_m": c.yukseklik}


def bolum_plani(c):
    """[(bölüm, i, tohum, kimlik)] listesini sırasıyla döndürür (önce SAHNE_BOLUMLER sırası, sonra kimlik)."""
    plan = SD.sahne_bolum_plani(c)
    return [(b, i, plan[b][1] + i, SD.sahne_listesi_kimligi(b, i)) for b in c.bolumler for i in range(1, plan[b][0] + 1)]


def hedef_listesi_metni(sahne):
    return json.dumps(SD.hedef_listesi_uret(sahne), ensure_ascii=False, indent=2) + "\n"


def dosya_yollari(klasor, bolum, kimlik):
    k = os.path.join(klasor, bolum, kimlik)
    return k + ".json", k + ".sdf", k + "_hedefler.json"


def yaz_bayt(yol, b):
    os.makedirs(os.path.dirname(os.path.abspath(yol)), exist_ok=True)
    gecici = yol + ".part"
    with open(gecici, "wb") as f:
        f.write(b)
    os.replace(gecici, yol)


# İşçi süreçleri (her süreç yapılandırmayı bir kez okur)
_YAP = {}


def _yapilandirma(yol):
    if yol not in _YAP:
        _YAP[yol] = SD.Yapilandirma(SD.yapilandirma_yukle(yol))
    return _YAP[yol]


def _ozet(c, sahne, sb, db, hb, hatalar):
    hed = sahne.get("hedefler", []) if isinstance(sahne, dict) else []
    say = {s: sum(1 for t in hed if isinstance(t, dict) and t.get("sinif") == s) for s in c.siniflar}
    ozel = {v: sum(1 for t in hed if isinstance(t, dict) and t.get("sinif") == s and t.get("gorunum_varyanti") == v)
            for s in c.siniflar for v in c.test_ozel.get(s, [])}       # yalnız-test varyantı: kullanıldığı hedef sayısı
    yerlesim = sorted((t.get("sinif"), t.get("x"), t.get("y")) for t in hed if isinstance(t, dict))
    return {"sahne_kimligi": sahne.get("sahne_kimligi") if isinstance(sahne, dict) else None,
            "bolum": sahne.get("bolum") if isinstance(sahne, dict) else None,
            "tohum": sahne.get("tohum") if isinstance(sahne, dict) else None,
            "sahne_sha256": sha256_bayt(sb), "dunya_sha256": sha256_bayt(db), "hedef_listesi_sha256": sha256_bayt(hb),
            "insan": say.get("insan", 0), "enkaz": say.get("enkaz", 0), "ozel": ozel, "yerlesim": yerlesim, "hatalar": hatalar}


def uret_bir(yap_yolu, klasor, bolum, tohum, kimlik):
    """Tek sahneyi sahne_uret ile üretir, doğrulayıcıdan geçirir, sahne, dünya ve hedef listesini yazar. Özet
    döndürür."""
    c = _yapilandirma(yap_yolu)
    try:
        sahne = SU.Uretici(c, bolum, tohum, kimlik).uret()
    except SU.SigmadiHatasi as e:
        return {"hatalar": [f"{kimlik}: yerleşim sığmadı (bölüm {bolum}, tohum {tohum}): {e}"]}
    except (OSError, ValueError, KeyError) as e:
        return {"hatalar": [f"{kimlik}: sahne üretilemedi (bölüm {bolum}, tohum {tohum}): {e}"]}
    hatalar = SD.dogrula_sahne(c, sahne)
    if hatalar:
        return {"hatalar": [f"{kimlik}: üretilen sahne doğrulayıcıdan geçmedi: {h}" for h in hatalar]}
    try:
        sb, db, hb = SU.sahne_metni(sahne).encode("utf-8"), SU.dunya_uret(sahne, c).encode("utf-8"), hedef_listesi_metni(sahne).encode("utf-8")
    except (OSError, ValueError, KeyError) as e:
        return {"hatalar": [f"{kimlik}: dünya dosyası üretilemedi: {e}"]}
    for yol, b in zip(dosya_yollari(klasor, bolum, kimlik), (sb, db, hb)):
        yaz_bayt(yol, b)
    return _ozet(c, sahne, sb, db, hb, [])


def incele_bir(yap_yolu, klasor, bolum, kimlik):
    """Tek sahnenin diskteki dosyalarını okur, sahneyi ve hedef listesini doğrular. Özet döndürür."""
    c = _yapilandirma(yap_yolu)
    yollar = dosya_yollari(klasor, bolum, kimlik)
    try:
        sb, db, hb = (open(y, "rb").read() for y in yollar)
    except OSError as e:
        return {"hatalar": [f"{kimlik}: dosya okunamadı: {e}"]}
    try:
        sahne, hl = json.loads(sb.decode("utf-8")), json.loads(hb.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return {"hatalar": [f"{kimlik}: JSON okunamadı: {e}"]}
    hatalar = [f"{kimlik}: sahne: {h}" for h in SD.dogrula_sahne(c, sahne)]
    if not hatalar:
        hatalar += [f"{kimlik}: hedef listesi: {h}" for h in SD.dogrula_hedef_listesi(c, hl, sahne)]
    return _ozet(c, sahne, sb, db, hb, hatalar)


def paralel(is_sayisi, isler):
    """isler: [(işlev, argümanlar)]. Sonuçlar aynı sırada döner."""
    with concurrent.futures.ProcessPoolExecutor(max_workers=is_sayisi) as ex:
        gelecekler = [ex.submit(f, *a) for f, a in isler]
        return [g.result() for g in gelecekler]


# Denetimler
def girdi_ozet_denetle(c, girdiler, ozetler):
    """Listedeki her girdinin sahnesiyle tutarlılığını ((e) ve SHA-256 eşitliği) ve ayrıklığı (c, d) denetler.
    (a) ve (b) liste düzeyinde SD.dogrula_sahne_listesi ile denetlenir."""
    hatalar = []
    for g, o in zip(girdiler, ozetler):
        k = g["kimlik"]
        if o.get("hatalar"):
            hatalar += o["hatalar"]
            continue
        for alan, liste_degeri in (("sahne_kimligi", k), ("bolum", g["bolum"]), ("tohum", g["tohum"])):
            if o[alan] != liste_degeri:
                hatalar.append(f"{k}: sahne dosyasında {alan} {o[alan]!r}, listede {liste_degeri!r}")
        for alan in ("sahne_sha256", "dunya_sha256", "hedef_listesi_sha256", "insan", "enkaz"):
            if o[alan] != g[alan]:
                hatalar.append(f"{k}: {alan} listeyle aynı değil (liste {g[alan]}, bulunan {o[alan]})")
    if any(o.get("hatalar") for o in ozetler):
        return hatalar
    # (c) yalnız-test varyantları: eğitim ve doğrulamada hiç, testte her biri en az bir sahnede
    for g, o in zip(girdiler, ozetler):
        if g["bolum"] != "test":
            for v, n in o["ozel"].items():
                if n:
                    hatalar.append(f"(c) {g['kimlik']}: {g['bolum']} bölümünde yalnız-test varyantı {v} {n} hedefte kullanılmış (0 olmalı)")
    for s in c.siniflar:
        for v in c.test_ozel.get(s, []):
            if not any(g["bolum"] == "test" and o["ozel"][v] > 0 for g, o in zip(girdiler, ozetler)):
                hatalar.append(f"(c) yalnız-test varyantı {v} test bölümünde hiçbir sahnede kullanılmamış")
    # (d) yerleşim: iki sahnenin (sınıf, x, y) kümesi aynı olamaz (bölümler arasında ve bölüm içinde)
    gorulen = {}
    for g, o in zip(girdiler, ozetler):
        imza = tuple(tuple(t) for t in o["yerlesim"])
        if imza in gorulen:
            ilk = gorulen[imza]
            hatalar.append(f"(d) {g['kimlik']} ({g['bolum']}) ile {ilk['kimlik']} ({ilk['bolum']}) hedef yerleşimi aynı")
        else:
            gorulen[imza] = g
    return hatalar


def istatistik(c, girdiler, ozetler):
    """Bölüm başına hedef sayısı (min–ortalama–max) ve yalnız-test varyantı kullanımı (satırlar)."""
    satirlar = []
    for b in c.bolumler:
        sec = [(g, o) for g, o in zip(girdiler, ozetler) if g["bolum"] == b]
        if not sec:
            continue
        parca = []
        for s in c.siniflar:
            v = [o[s] for _, o in sec]
            parca.append(f"{s} {min(v)}–{sum(v) / len(v):.1f}–{max(v)}")
        ozel = []
        for v in sorted(sec[0][1]["ozel"]):
            hedef = sum(o["ozel"][v] for _, o in sec)
            sahne = sum(1 for _, o in sec if o["ozel"][v] > 0)
            ozel.append(f"{v} {hedef} hedef/{sahne} sahne")
        satirlar.append(f"{b}: {len(sec)} sahne; hedef (min–ort–max) {', '.join(parca)}; yalnız-test varyantı: {', '.join(ozel)}")
    return satirlar


def liste_metni(liste):
    return SU.json_bicim(liste) + "\n"


def uret(ns, c, yap_yolu):
    t0 = time.monotonic()
    plan = bolum_plani(c)
    kaynak = kaynak_ozetleri(c)
    klasor = os.path.abspath(ns.klasor)
    os.makedirs(klasor, exist_ok=True)
    gecici = tempfile.mkdtemp(prefix=".uretim-", dir=klasor)
    try:
        print(f"(i) {len(plan)} sahne üretiliyor ({', '.join(f'{b} {sum(1 for p in plan if p[0] == b)}' for b in c.bolumler)}; {ns.is_sayisi} iş)")
        ozetler = paralel(ns.is_sayisi, [(uret_bir, (yap_yolu, gecici, b, t, k)) for b, _, t, k in plan])
        hatalar = [h for o in ozetler for h in o.get("hatalar", [])]
        if hatalar:
            for h in hatalar:
                print(f"(-) {h}", file=sys.stderr)
            print(f"(-) Üretim hatası ({len(hatalar)}); başka tohum seçilmedi, liste yazılmadı", file=sys.stderr)
            return 1
        girdiler = [{"kimlik": k, "bolum": b, "tohum": t, **{a: o[a] for a in ("sahne_sha256", "dunya_sha256", "hedef_listesi_sha256", "insan", "enkaz")}}
                    for (b, _, t, k), o in zip(plan, ozetler)]
        liste = {"surum": SD.SURUM, "tur": "sahne_listesi", "alan": alan_nesnesi(c), **kaynak, "sahneler": girdiler}
        hatalar = SD.dogrula_sahne_listesi(c, liste) + girdi_ozet_denetle(c, girdiler, ozetler)
        if hatalar:
            for h in hatalar:
                print(f"(-) {h}", file=sys.stderr)
            print(f"(-) Ayrıklık/biçim denetimi geçmedi ({len(hatalar)} hata); liste yazılmadı", file=sys.stderr)
            return 1
        # Yeni bölüm klasörleri eskilerinin yerine geçer (yalnız bu klasörün altında)
        for b in c.bolumler:
            hedef = os.path.join(klasor, b)
            if os.path.exists(hedef):
                os.replace(hedef, os.path.join(gecici, f"eski-{b}"))
            os.replace(os.path.join(gecici, b), hedef)
    finally:
        shutil.rmtree(gecici, ignore_errors=True)
    yaz_bayt(ns.liste, liste_metni(liste).encode("utf-8"))
    for s in istatistik(c, girdiler, ozetler):
        print(f"(i) {s}")
    print(f"(+) Sahne listesi yazıldı: {ns.liste} ({len(girdiler)} sahne; dosyalar {klasor}/<bölüm>/; {time.monotonic() - t0:.1f} s)")
    return 0


def dogrula(ns, c, yap_yolu):
    t0 = time.monotonic()
    try:
        liste = SD.json_oku(ns.liste)
    except (OSError, json.JSONDecodeError) as e:
        print(f"(-) Sahne listesi okunamadı ({ns.liste}): {e}", file=sys.stderr)
        return 2
    if not isinstance(liste, dict):
        print(f"(-) {ns.liste}: nesne (sözlük) olmalı")
        return 1
    hatalar = SD.dogrula_sahne_listesi(c, liste)
    if hatalar:
        for h in hatalar:
            print(f"(-) {ns.liste}: {h}")
        print(f"(-) Sahne listesi sözleşmeye uymuyor ({len(hatalar)} hata)")
        return 1
    print(f"(+) Liste biçimi ve liste düzeyi ayrıklık (a, b): {len(liste['sahneler'])} sahne")
    try:
        guncel = kaynak_ozetleri(c)
    except (OSError, ValueError) as e:
        print(f"(-) Kaynak özetleri hesaplanamadı: {e}", file=sys.stderr)
        return 2
    eski = [k for k in guncel if liste[k] != guncel[k]]
    for k in eski:
        print(f"(-) {k}: liste eski (liste {liste[k][:12]}…, güncel {guncel[k][:12]}…); listeyi 'sahne_listesi.py uret' ile yeniden üretin")
    if not eski:
        print("(+) Kaynak özetleri (sahne üreticisi, doğrulayıcı, yapılandırma, varlık listesi) güncel")
    girdiler = liste["sahneler"]
    gecici = None
    try:
        if ns.yeniden:
            gecici = tempfile.mkdtemp(prefix="sahne_listesi_")
            print(f"(i) {len(girdiler)} sahne geçici klasörde tohumdan yeniden üretiliyor ({ns.is_sayisi} iş)")
            ozetler = paralel(ns.is_sayisi, [(uret_bir, (yap_yolu, gecici, g["bolum"], g["tohum"], g["kimlik"])) for g in girdiler])
            kaynak_ad = "yeniden üretilen"
        else:
            klasor = os.path.abspath(ns.klasor)
            ozetler = paralel(ns.is_sayisi, [(incele_bir, (yap_yolu, klasor, g["bolum"], g["kimlik"])) for g in girdiler])
            kaynak_ad = f"diskteki ({klasor})"
            beklenen = {os.path.basename(y) for g in girdiler for y in dosya_yollari(klasor, g["bolum"], g["kimlik"])}
            for b in c.bolumler:
                d = os.path.join(klasor, b)
                fazla = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if f not in beklenen)
                if fazla:
                    print(f"(!) {d}: listede olmayan {len(fazla)} dosya (ör. {fazla[0]})")
    finally:
        if gecici:
            shutil.rmtree(gecici, ignore_errors=True)
    hatalar = girdi_ozet_denetle(c, girdiler, ozetler)
    for h in hatalar:
        print(f"(-) {h}")
    if not hatalar:
        print(f"(+) {kaynak_ad} {len(girdiler)} sahne: sahne/dünya/hedef listesi SHA-256'ları listeyle aynı; her sahne doğrulayıcıdan geçti (e); "
              f"yalnız-test varyantları (c) ve yerleşim ayrıklığı (d) geçti")
        for s in istatistik(c, girdiler, ozetler):
            print(f"(i) {s}")
    sure = time.monotonic() - t0
    if hatalar or eski:
        print(f"(-) SONUÇ: GEÇERSİZ ({len(hatalar) + len(eski)} hata; {sure:.1f} s)")
        return 1
    print(f"(+) SONUÇ: GEÇERLİ ({ns.liste}; {kaynak_ad} sahneler; {sure:.1f} s)")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("komut", choices=("uret", "dogrula"))
    ap.add_argument("--yapilandirma", default=YAPILANDIRMA_VARSAYILAN)
    ap.add_argument("--liste", default=LISTE_VARSAYILAN)
    ap.add_argument("--klasor", default=KLASOR_VARSAYILAN)
    ap.add_argument("--is", dest="is_sayisi", type=int, default=None, help="paralel iş sayısı (öntanımlı: mantıksal CPU sayısı)")
    ap.add_argument("--yeniden", action="store_true", help="dogrula: sahneleri geçici klasörde tohumdan yeniden üretip bayt eşitliğini denetle")
    ns = ap.parse_args(argv)
    if ns.yeniden and ns.komut != "dogrula":
        print("(-) --yeniden yalnız dogrula ile kullanılır", file=sys.stderr)
        return 2
    if ns.is_sayisi is None:
        ns.is_sayisi = os.cpu_count() or 1
    if ns.is_sayisi < 1:
        print("(-) --is ≥ 1 olmalı", file=sys.stderr)
        return 2
    yap_yolu = os.path.abspath(ns.yapilandirma)
    try:
        c = SD.Yapilandirma(SD.yapilandirma_yukle(yap_yolu))
        if ns.komut == "uret":
            bolum_plani(c)
            yapilandirma_ozeti(c.h)
    except (OSError, ValueError) as e:
        print(f"(-) Yapılandırma okunamadı/tutarsız ({yap_yolu}): {e}", file=sys.stderr)
        return 2
    return uret(ns, c, yap_yolu) if ns.komut == "uret" else dogrula(ns, c, yap_yolu)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
