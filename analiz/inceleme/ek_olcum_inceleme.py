#!/usr/bin/env python3
"""Ana deney koşularında RTF, kare sayısı, rota sapması, konum hatası ve birleştirme hatalarını inceler.

Betik yalnız okur ve ölçer. Yapılandırma değerleri, eşleştirme kuralı ve koşu kayıtları değişmez, karar üretmez.
Eşleştirme `analiz/degerlendirme/eslestirme.py` (`degerlendir`), tablo biçimi `analiz/degerlendirme/tablo.py`,
NED → ENU dönüşümü `swarm_vehicle.konum_hesap.ned_den_enu` ile yapılır. Bu araçlar değiştirilmeden içe aktarılır.

Kullanım (önce `source kurulum/ortam.sh`, numpy ve scipy kilitli Python ortamındadır):
  python3 -I analiz/inceleme/ek_olcum_inceleme.py --cikti <klasör> [--otomasyon-kaydi <jsonl>] [--kosu-kok <klasör>]
                                            [--hedef-listeleri <klasör>] [--rota yapilandirma/bolge_rota.json]
                                            [--yapilandirma yapilandirma/deney.env]
Öntanımlılar: otomasyon kaydı `.generated/kosu_otomasyon/test/kosu_otomasyon_kaydi.jsonl`, koşu kökü
`.generated/kosular`, hedef listeleri `dunya/dunyalar/test/<sahne>/hedefler.json` (yoksa `.generated/sahneler/test`).
Çıkış: 0 başarılı, 1 girdi tutarsız (eksik ya da yinelenen koşu, rota özeti uyuşmuyor), 2 kullanım hatası.

Çıktı tabloları (CSV ve Markdown, aynı veriden, biçim tablo.py):
  kosu            koşu başına: RTF, hazırlık süresi, beklenen kare, sonuç oranı, kare alınamadı oranı, konum hatası,
                     COMPLETE baytı
  kosu_ozet       mod başına kosu ölçütlerinin özeti
  kare_farki      sahne başına iki modun beklenen kare sayısı ve farkı (uç − merkez)
  rota            koşu × İHA başına: geçerli pozlu görev karesi, rotaya yatay uzaklık (ortanca, p95, en büyük),
                     irtifa sapması
  rota_ozet       mod başına rota ölçütlerinin özeti
  fp_sinif        mod başına FP sınıflaması (aşağıda) ve toplam
  aday            mod ve sınıf başına: hedef başına aday sayısı dağılımı (5 m içinde aynı sınıftan rapor)
  fn              eşleşmeyen (kaçırılan) her hedef: sahne, mod, hedef, sınıf, aynı sınıftan en yakın raporun uzaklığı
  hedef_arasi     sahne başına en yakın iki hedefin merkez uzaklığı (birleştirme aralığıyla karşılaştırma için)

Tanımlar:
  Rota sapması: geçerli pozlu her görev karesinde (kayit/kare_poz_<araç>.jsonl, gecerli = true) İHA'nın ENU yatay
    konumunun, o İHA'nın planlı rota çizgisine (yapilandirma/bolge_rota.json, noktalar arası doğru parçaları)
    en kısa uzaklığıdır. İrtifa sapması |z − irtifa_m| değeridir. NED → ENU dönüşümü x = x0 + doğu, y = y0 + kuzey,
    z = z0 − aşağı biçimindedir (x0, y0, z0 = UAV_START_POSES). Görev kareleri yalnız taramada üretildiği için
    ölçüm tarama penceresini kapsar.
  FP sınıflaması: FP kümesi eslestirme.degerlendir atamasından alınır, burada yeniden atama yapılmaz.
    Uzaklık hedefin merkezine göre ölçülür.
    ayni_hedefe_fazla_aday  aynı sınıftan bir hedefin merkezine ≤ eşleşme eşiği (5 m) uzaklıkta. Hedefin fazladan
                            adayıdır (birleştirilememiş tespit).
    diger_sinif_hedefe_yakin  aynı sınıftan hedefe > eşik, diğer sınıftan bir hedefe ≤ eşik (sınıf karışıklığı)
    uzak_5_10, uzak_10_15, uzak_15_ustu  her hedefe > eşik. Aynı sınıftan en yakın hedef merkezine uzaklık aralığıdır.
    konumsuz  konumu olmayan rapor
    Sınırlama: sahne dosyası okunmaz, bu yüzden arka plan nesneleri bilinmez ve arka plan türü (bina, yol, moloz)
    ayrımı yapılmaz. Büyük enkaz hedefinin (çökmüş yapı ≈ 8–9 m) merkezden 5 m'den uzak kısımlarına düşen fazla
    adaylar "uzak" sınıflarına düşer.
  Aday sayısı: bir hedefin merkezine ≤ eşik uzaklıktaki aynı sınıftan rapor sayısıdır (TP dahil).
"""
import argparse
import collections
import hashlib
import json
import math
import os
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))     # analiz/inceleme
KOK = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, os.path.join(KOK, "analiz", "degerlendirme"))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_vehicle"))

try:
    import numpy as np  # noqa: E402
except ImportError as e:
    print(f"(-) Python paketi içe aktarılamadı ({e.name or e}): önce `source kurulum/ortam.sh`", file=sys.stderr)
    sys.exit(2)

import eslestirme as es  # noqa: E402
import sozlesme_dogrula as sd  # noqa: E402
import tablo  # noqa: E402
from swarm_vehicle.konum_hesap import ned_den_enu  # noqa: E402

MODLAR = ("ucta", "merkezi")
FP_SINIFLARI = ("ayni_hedefe_fazla_aday", "diger_sinif_hedefe_yakin", "uzak_5_10", "uzak_10_15", "uzak_15_ustu", "konumsuz")


class GirdiHatasi(ValueError):
    pass


def hedef_yolu(klasor, sahne):
    """Sahnenin hedef listesi: klasör verildiyse <klasör>/<sahne>_hedefler.json. Verilmediyse önce dunya/dunyalar
    altına, yoksa .generated/sahneler/test altına bakılır."""
    if klasor:
        return os.path.join(klasor, f"{sahne}_hedefler.json")
    yeni = os.path.join(KOK, "dunya", "dunyalar", "test", sahne, "hedefler.json")
    return yeni if os.path.isfile(yeni) else os.path.join(KOK, ".generated", "sahneler", "test", f"{sahne}_hedefler.json")


def jsonl(yol):
    with open(yol, encoding="utf-8") as f:
        return [json.loads(s) for s in f if s.strip()]


def sha256(yol):
    with open(yol, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def kosulari_bul(otomasyon_kaydi):
    """Otomasyon kaydından (sahne, mod) → koşu kimliği eşlemesini çıkarır. Her (sahne, mod) için tam bir koşu
    olmalıdır."""
    eslem = collections.defaultdict(set)
    for d in jsonl(otomasyon_kaydi):
        k, s, m = d.get("kosu_kimligi"), d.get("sahne_kimligi"), d.get("mod")
        if k and s and m:
            eslem[(s, m)].add(k)
    yinelenen = {a: b for a, b in eslem.items() if len(b) != 1}
    if yinelenen:
        raise GirdiHatasi(f"(sahne, mod) başına tek koşu bekleniyordu: {sorted(yinelenen)[:3]}")
    sahneler = sorted({s for s, _ in eslem})
    eksik = [(s, m) for s in sahneler for m in MODLAR if (s, m) not in eslem]
    if eksik:
        raise GirdiHatasi(f"eksik koşu: {eksik[:3]}")
    return {a: next(iter(b)) for a, b in eslem.items()}, sahneler


def nokta_parca_uzaklik(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    uzunluk2 = dx * dx + dy * dy
    t = 0.0 if uzunluk2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / uzunluk2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def rotaya_uzaklik(px, py, noktalar):
    return min(nokta_parca_uzaklik(px, py, *noktalar[i], *noktalar[i + 1]) for i in range(len(noktalar) - 1))


def yuzdelik(degerler, q):
    return float(np.percentile(np.asarray(degerler, dtype=float), q)) if degerler else None


def mod_ozeti(satirlar, olcutler):
    """Mod başına her ölçütün özeti. tablo.ozet ile aynı istatistikler hesaplanır, sütun adı `ornek_sayisi` olur
    (satırlar koşu ya da koşu × İHA'dır)."""
    cikti = []
    for m in MODLAR:
        for o in olcutler:
            ozet = tablo.ozet(o, [r[o] for r in satirlar if r["mod"] == m])
            cikti.append({"mod": m, "olcut": o, "ornek_sayisi": ozet["cift_sayisi"], "tanimli_sayisi": ozet["tanimli_sayisi"],
                          "ortalama": ozet["ortalama"], "medyan": ozet["medyan"], "en_kucuk": ozet["en_kucuk"], "en_buyuk": ozet["en_buyuk"]})
    return cikti


def ana(argv):
    p = argparse.ArgumentParser(description="Ek ölçü incelemesi (yalnız okur)")
    p.add_argument("--cikti", required=True)
    p.add_argument("--otomasyon-kaydi", default=os.path.join(KOK, ".generated/kosu_otomasyon/test/kosu_otomasyon_kaydi.jsonl"))
    p.add_argument("--kosu-kok", default=os.path.join(KOK, ".generated/kosular"))
    p.add_argument("--hedef-listeleri", default=None)   # verilmezse hedef_yolu içindeki öntanımlı yerlere bakılır
    p.add_argument("--rota", default=os.path.join(KOK, "yapilandirma/bolge_rota.json"))
    p.add_argument("--yapilandirma", default=os.path.join(KOK, "yapilandirma/deney.env"))
    a = p.parse_args(argv)

    c, esik = es.yapilandirma_yukle(a.yapilandirma)
    ham = sd.yapilandirma_yukle(a.yapilandirma)
    arac_kimlikleri = [int(v) for v in ham["UAV_SYS_IDS"].split()]
    baslangic = {k: tuple(float(v) for v in poz.split(",")) for k, poz in zip(arac_kimlikleri, ham["UAV_START_POSES"].split())}
    rota = json.load(open(a.rota, encoding="utf-8"))
    rota_sha = sha256(a.rota)
    rotalar = {r["arac_kimligi"]: [tuple(n) for n in r["noktalar"]] for r in rota["rotalar"]}
    irtifa = float(rota["irtifa_m"])

    kosular, sahneler = kosulari_bul(a.otomasyon_kaydi)
    kosu_satir, rota_satir, fn_satir, hedef_arasi = [], [], [], []
    fp_say = {m: collections.Counter() for m in MODLAR}
    aday = {m: collections.defaultdict(collections.Counter) for m in MODLAR}   # mod → sınıf → aday sayısı → hedef sayısı
    beklenen = collections.defaultdict(dict)

    for s in sahneler:
        hedef_listesi = json.load(open(hedef_yolu(a.hedef_listeleri, s), encoding="utf-8"))
        hedefler = hedef_listesi["hedefler"]
        en_yakin = min(math.hypot(h1["x"] - h2["x"], h1["y"] - h2["y"]) for i, h1 in enumerate(hedefler) for h2 in hedefler[i + 1:])
        hedef_arasi.append({"sahne_kimligi": s, "hedef_sayisi": len(hedefler), "en_yakin_iki_hedef_m": en_yakin,
                            "birlestirme_araligi_m": float(ham["BIRLESTIRME_ARALIK_M"])})
        for m in MODLAR:
            k = kosular[(s, m)]
            d = os.path.join(a.kosu_kok, k)
            olcum = json.load(open(os.path.join(d, "kosu_olcum.json"), encoding="utf-8"))
            rapor = json.load(open(os.path.join(d, "nihai_rapor.json"), encoding="utf-8"))
            kosu_json = json.load(open(os.path.join(d, "kosu.json"), encoding="utf-8"))
            if (olcum["sahne_kimligi"], olcum["mod"]) != (s, m) or (rapor["sahne_kimligi"], rapor["mod"]) != (s, m):
                raise GirdiHatasi(f"{k}: sahne/mod kayıtla uyuşmuyor")
            if kosu_json.get("rota_sha256") not in (None, rota_sha):
                raise GirdiHatasi(f"{k}: kosu.json rota_sha256 verilen rota dosyasıyla uyuşmuyor")
            ek = olcum["ek_ciktilar"]
            kh = ek.get("konum_hatasi") or {}
            beklenen[s][m] = olcum["kare_sayilari"]["beklenen"]
            kosu_satir.append({"sahne_kimligi": s, "mod": m, "kosu_kimligi": k, "rtf": ek.get("rtf"), "hazirlik_s": ek.get("hazirlik_s"),
                               "beklenen_kare": olcum["kare_sayilari"]["beklenen"], "sonuc_orani": olcum.get("sonuc_orani"),
                               "kare_alinamadi_orani": olcum.get("kare_alinamadi_orani"), "konum_hatasi_ort_m": kh.get("ortalama_m"),
                               "konum_hatasi_ortanca_m": kh.get("ortanca_m"), "konum_hatasi_en_buyuk_m": kh.get("en_buyuk_m"),
                               "complete_bayt": olcum.get("complete_bayt")})

            # Rota sapması: geçerli pozlu görev kareleri üzerinden
            for arac in arac_kimlikleri:
                x0, y0, z0 = baslangic[arac]
                yatay, dikey = [], []
                for r in jsonl(os.path.join(d, "kayit", f"kare_poz_{arac}.jsonl")):
                    if not r.get("gecerli") or r.get("konum_ned_m") is None:
                        continue
                    x, y, z = ned_den_enu(*r["konum_ned_m"], x0=x0, y0=y0, z0=z0)
                    yatay.append(rotaya_uzaklik(x, y, rotalar[arac]))
                    dikey.append(abs(z - irtifa))
                rota_satir.append({"sahne_kimligi": s, "mod": m, "kosu_kimligi": k, "arac_kimligi": arac, "gecerli_poz": len(yatay),
                                   "yatay_ortanca_m": yuzdelik(yatay, 50), "yatay_p95_m": yuzdelik(yatay, 95),
                                   "yatay_en_buyuk_m": max(yatay) if yatay else None, "irtifa_ortanca_m": yuzdelik(dikey, 50),
                                   "irtifa_en_buyuk_m": max(dikey) if dikey else None})

            # Birleştirme hataları: FP kümesi eşleştirme sonucundan alınır
            sonuc = es.degerlendir(c, esik, rapor, hedef_listesi)
            raporlar = {x["rapor_kimligi"]: x for x in rapor["raporlar"]}
            for e in sonuc["eslesmeyen_raporlar"]:
                x = raporlar[e["rapor_kimligi"]]
                if x["konum"] is None:
                    fp_say[m]["konumsuz"] += 1
                    continue
                px, py = x["konum"]["x_m"], x["konum"]["y_m"]
                d_ayni = min((math.hypot(px - h["x"], py - h["y"]) for h in hedefler if h["sinif"] == x["sinif"]), default=math.inf)
                d_diger = min((math.hypot(px - h["x"], py - h["y"]) for h in hedefler if h["sinif"] != x["sinif"]), default=math.inf)
                if d_ayni <= esik:
                    fp_say[m]["ayni_hedefe_fazla_aday"] += 1
                elif d_diger <= esik:
                    fp_say[m]["diger_sinif_hedefe_yakin"] += 1
                elif d_ayni <= 10:
                    fp_say[m]["uzak_5_10"] += 1
                elif d_ayni <= 15:
                    fp_say[m]["uzak_10_15"] += 1
                else:
                    fp_say[m]["uzak_15_ustu"] += 1
            for h in hedefler:
                n_aday = sum(1 for x in rapor["raporlar"] if x["sinif"] == h["sinif"] and x["konum"] is not None
                             and math.hypot(x["konum"]["x_m"] - h["x"], x["konum"]["y_m"] - h["y"]) <= esik)
                aday[m][h["sinif"]][n_aday] += 1
            for e in sonuc["eslesmeyen_hedefler"]:
                h = next(t for t in hedefler if t["kimlik"] == e["hedef_kimligi"])
                uz = [math.hypot(x["konum"]["x_m"] - h["x"], x["konum"]["y_m"] - h["y"]) for x in rapor["raporlar"]
                      if x["sinif"] == h["sinif"] and x["konum"] is not None]
                fn_satir.append({"sahne_kimligi": s, "mod": m, "kosu_kimligi": k, "hedef_kimligi": h["kimlik"], "sinif": h["sinif"],
                                 "en_yakin_ayni_sinif_rapor_m": min(uz) if uz else None})
            kosu_satir[-1]["fp"] = sonuc["fp"]

    # Çapraz kontrol: FP sınıflarının toplamı eşleştirmenin FP toplamına eşit olmalı
    for m in MODLAR:
        toplam_fp = sum(r["fp"] for r in kosu_satir if r["mod"] == m)
        if sum(fp_say[m].values()) != toplam_fp:
            raise GirdiHatasi(f"{m}: FP sınıflarının toplamı ({sum(fp_say[m].values())}) eşleştirme FP toplamına ({toplam_fp}) eşit değil")

    kare_farki = [{"sahne_kimligi": s, "beklenen_ucta": beklenen[s]["ucta"], "beklenen_merkezi": beklenen[s]["merkezi"],
                   "fark": beklenen[s]["ucta"] - beklenen[s]["merkezi"]} for s in sahneler]
    fp_tablo = []
    for m in MODLAR:
        toplam = sum(fp_say[m].values())
        satir = {"mod": m, "fp_toplam": toplam}
        for f in FP_SINIFLARI:
            satir[f] = fp_say[m][f]
        satir["fazla_aday_orani"] = fp_say[m]["ayni_hedefe_fazla_aday"] / toplam if toplam else None
        fp_tablo.append(satir)
    en_cok = max((n for m in MODLAR for s_ in aday[m].values() for n in s_), default=0)
    aday_tablo = []
    for m in MODLAR:
        for sinif in sorted(aday[m]):
            satir = {"mod": m, "sinif": sinif, "hedef_sayisi": sum(aday[m][sinif].values())}
            for n in range(en_cok + 1):
                satir[f"aday_{n}"] = aday[m][sinif][n]
            aday_tablo.append(satir)

    kosu_olcutleri = ["rtf", "hazirlik_s", "beklenen_kare", "sonuc_orani", "kare_alinamadi_orani", "konum_hatasi_ort_m",
                      "konum_hatasi_ortanca_m", "konum_hatasi_en_buyuk_m", "complete_bayt", "fp"]
    rota_olcutleri = ["gecerli_poz", "yatay_ortanca_m", "yatay_p95_m", "yatay_en_buyuk_m", "irtifa_ortanca_m", "irtifa_en_buyuk_m"]
    ozet_sutun = ["mod", "olcut", "ornek_sayisi", "tanimli_sayisi", "ortalama", "medyan", "en_kucuk", "en_buyuk"]
    tablolar = {
        "kosu": (["sahne_kimligi", "mod", "kosu_kimligi"] + kosu_olcutleri, kosu_satir),
        "kosu_ozet": (ozet_sutun, mod_ozeti(kosu_satir, kosu_olcutleri)),
        "kare_farki": (["sahne_kimligi", "beklenen_ucta", "beklenen_merkezi", "fark"], kare_farki),
        "rota": (["sahne_kimligi", "mod", "kosu_kimligi", "arac_kimligi"] + rota_olcutleri, rota_satir),
        "rota_ozet": (ozet_sutun, mod_ozeti(rota_satir, rota_olcutleri)),
        "fp_sinif": (["mod", "fp_toplam"] + list(FP_SINIFLARI) + ["fazla_aday_orani"], fp_tablo),
        "aday": (["mod", "sinif", "hedef_sayisi"] + [f"aday_{n}" for n in range(en_cok + 1)], aday_tablo),
        "fn": (["sahne_kimligi", "mod", "kosu_kimligi", "hedef_kimligi", "sinif", "en_yakin_ayni_sinif_rapor_m"], fn_satir),
        "hedef_arasi": (["sahne_kimligi", "hedef_sayisi", "en_yakin_iki_hedef_m", "birlestirme_araligi_m"], hedef_arasi),
    }
    for yol in tablo.yaz(tablolar, a.cikti):
        print(f"(i) yazıldı: {os.path.relpath(yol, KOK)}")
    print(f"(+) {len(kosu_satir)} koşu, {len(sahneler)} sahne, eşleşme eşiği {esik:g} m; FP sınıfları eşleştirme toplamıyla tutarlı")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(ana(sys.argv[1:]))
    except GirdiHatasi as e:
        print(f"(-) {e}", file=sys.stderr)
        sys.exit(1)
