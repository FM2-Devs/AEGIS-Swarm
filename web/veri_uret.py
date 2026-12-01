#!/usr/bin/env python3
"""Sonuç tablolarını (markdown) site için JSON dosyalarına çevirir.

Yalnız standart kütüphane kullanır; tekrar çalıştırılabilir. Kaynaktaki sayılar
aynen taşınır: yuvarlama, hesaplama ya da düzeltme yapılmaz. Ayrıştırılamayan
bir hücre görülürse betik hata verip durur.

Kullanım: python3 web/veri_uret.py
"""
import json
import re
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
SONUC = KOK / "sonuclar"
TABLO = SONUC / "tablolar"
CIKTI = Path(__file__).resolve().parent / "veri"

UYARI_SAYISI = 0


def bilgi(m):
    print(f"(i) {m}")


def tamam(m):
    print(f"(+) {m}")


def uyari(m):
    global UYARI_SAYISI
    UYARI_SAYISI += 1
    print(f"(!) {m}")


def hata(m):
    print(f"(-) {m}")
    sys.exit(1)


# ---------------------------------------------------------------- sayı ayrıştırma

SAYI_RE = re.compile(r"^[-−+]?(\d+|\d{1,3}(?:\.\d{3})+)(,\d+)?$")


def sayi(metin, baglam=""):
    """Türkçe biçimli sayıyı (16,51 / 1.088,28 / −6,67 / %98,48) sayıya çevirir."""
    s = metin.strip()
    if s.startswith("%"):
        s = s[1:].strip()
    if not SAYI_RE.match(s):
        hata(f"Sayı ayrıştırılamadı: {metin!r} ({baglam})")
    isaret = -1 if s[0] in "-−" else 1
    s = s.lstrip("+-−")
    tam, _, kesir = s.partition(",")
    tam = tam.replace(".", "")
    if kesir:
        return isaret * float(f"{tam}.{kesir}")
    return isaret * int(tam)


# ---------------------------------------------------------------- markdown tablo

def tablo_oku(yol):
    """İlk tabloyu (başlık, satırlar) olarak okur; hücreler ham metindir."""
    satirlar = yol.read_text(encoding="utf-8").splitlines()
    tablo = [s for s in satirlar if s.lstrip().startswith("|")]
    if len(tablo) < 2:
        hata(f"Tablo bulunamadı: {yol}")
    return tablo_coz(tablo, str(yol))


def tablo_coz(tablo, ad):
    def hucreler(s):
        s = s.strip()
        if not (s.startswith("|") and s.endswith("|")):
            hata(f"Tablo satırı bozuk ({ad}): {s!r}")
        return [h.strip() for h in s[1:-1].split("|")]

    baslik = hucreler(tablo[0])
    ayirac = hucreler(tablo[1])
    if not all(re.match(r"^:?-+:?$", a) for a in ayirac) or len(ayirac) != len(baslik):
        hata(f"Tablo ayracı bozuk ({ad})")
    satirlar = []
    for s in tablo[2:]:
        h = hucreler(s)
        if len(h) != len(baslik):
            hata(f"Hücre sayısı başlıkla uyuşmuyor ({ad}): {s!r}")
        satirlar.append(h)
    return baslik, satirlar


# Metin olarak kalan sütunlar; ötekilerin tamamı sayı olmak zorundadır.
EVET_HAYIR = {"evet": True, "hayır": False}
METIN_SUTUN = {
    "sahne_kimligi", "mod", "kosu_kimligi", "neden", "tablo", "olcut",
    "kaynak_tablo", "tur", "birim", "karar", "karar_metni", "not", "kapsam",
    "ucta", "merkezi", "sinif", "hedef_kimligi",
}
KIPLI_SUTUN = {"tamamlandi", "ciftte", "kosullu"}  # evet / hayır


def tipli(baslik, satirlar, ad, ekstra_metin=()):
    """Satırları sözlüğe çevirir; sayı sütunlarını gerçek sayıya dönüştürür."""
    metin = METIN_SUTUN | set(ekstra_metin)
    cikti = []
    for h in satirlar:
        d = {}
        for k, v in zip(baslik, h):
            if k in KIPLI_SUTUN:
                if v not in EVET_HAYIR:
                    hata(f"evet/hayır beklenirken {v!r} ({ad}, {k})")
                d[k] = EVET_HAYIR[v]
            elif k in metin:
                d[k] = v if v != "" else None
            else:
                d[k] = sayi(v, f"{ad}, sütun {k}")
        cikti.append(d)
    return cikti


def dosya_tablosu(altklasor, ad, ekstra_metin=()):
    yol = TABLO / altklasor / f"{ad}.md"
    baslik, satirlar = tablo_oku(yol)
    return tipli(baslik, satirlar, f"{altklasor}/{ad}.md", ekstra_metin)


def yaz(ad, veri):
    CIKTI.mkdir(parents=True, exist_ok=True)
    yol = CIKTI / ad
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return yol


# ---------------------------------------------------------------- özet tablo

DEGER_RE = re.compile(
    r"^(?P<yuzde>%)?(?P<sayi>[-−+]?[\d.,]+)\s*(?P<birim>MB|Mbit/s|s|puan)?"
    r"(?:\s*\[(?P<alt>[-−+]?[\d.,]+);\s*(?P<ust>[-−+]?[\d.,]+)\])?"
    r"(?:\s*\(eşik (?P<esik>[-−+]?[\d.,]+)\))?$"
)

OLCUT_KODU = [
    ("D,", "D"),
    ("B,", "B"),
    ("T,", "T"),
    ("L, uçtan uca tepki süresi, ortanca", "L_ortanca"),
    ("L, 95. yüzdelik", "L_p95"),
    ("R,", "R"),
]
# Özet kodunun istatistik/karar.md içindeki karşılığı.
KARAR_ANAHTARI = {
    "D": "d_iyilesme_yuzde", "B": "b_iyilesme_yuzde", "T": "t_iyilesme_yuzde",
    "L_ortanca": "l_ortanca_fark", "L_p95": "l_p95_fark", "R": "r_fark",
}


def deger_coz(hucre, baglam):
    m = DEGER_RE.match(hucre.strip())
    if not m:
        hata(f"Özet hücresi ayrıştırılamadı: {hucre!r} ({baglam})")
    birim = "%" if m["yuzde"] else m["birim"]
    d = {"deger": sayi(m["sayi"], baglam), "birim": birim, "gosterim": hucre.strip()}
    if m["alt"] is not None:
        d["ga_alt"] = sayi(m["alt"], baglam)
        d["ga_ust"] = sayi(m["ust"], baglam)
    if m["esik"] is not None:
        d["esik"] = sayi(m["esik"], baglam)
    return d


def ozet_oku():
    metin = (SONUC / "sonuc_raporu.md").read_text(encoding="utf-8")
    bolum = re.search(r"^## Sonuçlar\s*$(.*?)^## ", metin, re.S | re.M)
    if not bolum:
        hata("sonuc_raporu.md içinde 'Sonuçlar' bölümü bulunamadı")
    tablo = [s for s in bolum[1].splitlines() if s.lstrip().startswith("|")]
    baslik, satirlar = tablo_coz(tablo, "sonuc_raporu.md")
    if len(baslik) != 5:
        hata(f"Özet tablosunun sütun sayısı beklenenden farklı: {baslik}")
    ozet = []
    for h in satirlar:
        olcut, uc, mer, fark, karar = h
        kod = next((k for on, k in OLCUT_KODU if olcut.startswith(on)), None)
        if kod is None:
            hata(f"Bilinmeyen ölçüt: {olcut!r}")
        ad = olcut.split(",", 1)[1].strip()
        satir = {
            "kod": kod,
            "olcut_metni": olcut,
            "ad": ad,
            "ucta": deger_coz(uc, f"{kod} uçta"),
            "merkezi": deger_coz(mer, f"{kod} merkezi"),
            "fark": deger_coz(fark, f"{kod} fark"),
            "karar_metni": karar,
        }
        satir["birim"] = satir["ucta"]["birim"]
        if satir["ucta"]["birim"] != satir["merkezi"]["birim"]:
            hata(f"Uçta ve merkezi birimleri farklı: {kod}")
        satir["fark_turu"] = (
            "yuzde_iyilesme" if kod in ("D", "B", "T")
            else "saniye_fark_merkezi_eksi_ucta" if kod.startswith("L")
            else "puan_fark"
        )
        ozet.append(satir)
    if [s["kod"] for s in ozet] != ["D", "B", "T", "L_ortanca", "L_p95", "R"]:
        hata("Özet tablosundaki ölçüt sırası beklenenden farklı")
    return ozet


# ---------------------------------------------------------------- sahne ve koşu

# Sahne tablosundaki sütun -> (grup, alan). Grup: ucta / merkezi / fark.
SAHNE_ESLEME = {
    "d_ucta": ("ucta", "d_mb"), "d_merkezi": ("merkezi", "d_mb"),
    "d_iyilesme_yuzde": ("iyilesme", "d_yuzde"),
    "b_ucta": ("ucta", "b_mbit_s"), "b_merkezi": ("merkezi", "b_mbit_s"),
    "b_iyilesme_yuzde": ("iyilesme", "b_yuzde"),
    "t_ucta": ("ucta", "t_s"), "t_merkezi": ("merkezi", "t_s"),
    "t_iyilesme_yuzde": ("iyilesme", "t_yuzde"),
    "l_ortanca_ucta": ("ucta", "l_ortanca_s"), "l_ortanca_merkezi": ("merkezi", "l_ortanca_s"),
    "l_ortanca_fark": ("iyilesme", "l_ortanca_fark_s"),
    "l_p95_ucta": ("ucta", "l_p95_s"), "l_p95_merkezi": ("merkezi", "l_p95_s"),
    "l_p95_fark": ("iyilesme", "l_p95_fark_s"),
    "r_ucta": ("ucta", "r_yuzde"), "r_merkezi": ("merkezi", "r_yuzde"),
    "r_fark": ("iyilesme", "r_fark_puan"),
    "insan_r_ucta": ("ucta", "insan_r_yuzde"), "insan_r_merkezi": ("merkezi", "insan_r_yuzde"),
    "insan_r_fark": ("iyilesme", "insan_r_fark_puan"),
    "enkaz_r_ucta": ("ucta", "enkaz_r_yuzde"), "enkaz_r_merkezi": ("merkezi", "enkaz_r_yuzde"),
    "enkaz_r_fark": ("iyilesme", "enkaz_r_fark_puan"),
    "fp_ucta": ("ucta", "fp"), "fp_merkezi": ("merkezi", "fp"),
    "precision_ucta": ("ucta", "precision"), "precision_merkezi": ("merkezi", "precision"),
}


def sahne_birlestir():
    kaynaklar = [
        dosya_tablosu("ag_ve_sure", "iyilesme_sahne"),
        dosya_tablosu("tespit", "eslestirme_sahne"),
    ]
    sahneler = {}
    sira = []
    for tablo in kaynaklar:
        for satir in tablo:
            sid = satir["sahne_kimligi"]
            if sid not in sahneler:
                sahneler[sid] = {"sahne_kimligi": sid, "ucta": {}, "merkezi": {}, "iyilesme": {}}
                sira.append(sid)
            for k, v in satir.items():
                if k == "sahne_kimligi":
                    continue
                if k not in SAHNE_ESLEME:
                    hata(f"Sahne tablosunda eşlemesi tanımsız sütun: {k}")
                grup, alan = SAHNE_ESLEME[k]
                if alan in sahneler[sid][grup]:
                    hata(f"Aynı alan iki tabloda var: {sid} {grup}.{alan}")
                sahneler[sid][grup][alan] = v
    if len(sira) != 30:
        hata(f"30 sahne beklenirken {len(sira)} bulundu")
    ilk = None
    for sid in sira:
        anahtarlar = {g: sorted(sahneler[sid][g]) for g in ("ucta", "merkezi", "iyilesme")}
        if ilk is None:
            ilk = anahtarlar
        elif anahtarlar != ilk:
            hata(f"Sahne alanları tutarsız: {sid}")
    return [sahneler[s] for s in sira]


def kosu_birlestir():
    a = dosya_tablosu("ag_ve_sure", "iyilesme_kosu")
    b = dosya_tablosu("tespit", "eslestirme_kosu")
    anahtar = lambda r: (r["sahne_kimligi"], r["mod"], r["kosu_kimligi"])
    bd = {anahtar(r): r for r in b}
    if len(bd) != len(b) or len(bd) != len(a) or {anahtar(r) for r in a} != set(bd):
        hata("iyilesme_kosu ve eslestirme_kosu satır kümeleri uyuşmuyor")
    cikti = []
    for r in a:
        s = dict(r)
        for k, v in bd[anahtar(r)].items():
            if k in s:
                if s[k] != v:
                    hata(f"Ortak sütun çelişiyor: {anahtar(r)} {k}")
                continue
            s[k] = v
        cikti.append(s)
    if len(cikti) != 60:
        hata(f"60 koşu beklenirken {len(cikti)} bulundu")
    return cikti


# ---------------------------------------------------------------- tutarlılık

def ondalik(gosterim):
    m = re.search(r",(\d+)", gosterim)
    return len(m[1]) if m else 0


def tutarlilik(ozet, sahneler, istat_ozet, karar):
    bilgi("Tutarlılık denetimi başlıyor")
    ESLE = {
        "D": ("d_mb", "d_yuzde"), "B": ("b_mbit_s", "b_yuzde"), "T": ("t_s", "t_yuzde"),
        "L_ortanca": ("l_ortanca_s", "l_ortanca_fark_s"), "L_p95": ("l_p95_s", "l_p95_fark_s"),
        "R": ("r_yuzde", "r_fark_puan"),
    }
    n = len(sahneler)
    sorun = 0

    def ort(grup, alan):
        return sum(s[grup][alan] for s in sahneler) / n

    def karsilastir(ad, hesap, deger, gosterim, sahne_ondalik=2):
        nonlocal sorun
        pay = 0.5 * 10 ** -ondalik(gosterim) + 0.5 * 10 ** -sahne_ondalik
        if abs(hesap - deger) > pay + 1e-9:
            sorun += 1
            uyari(f"{ad}: sahnelerden hesaplanan {hesap:.4f}, rapor {gosterim} (pay {pay:.4f})")

    for s in ozet:
        k = s["kod"]
        uc_a, fark_a = ESLE[k]
        karsilastir(f"{k} uçta ortalama", ort("ucta", uc_a), s["ucta"]["deger"], s["ucta"]["gosterim"])
        karsilastir(f"{k} merkezi ortalama", ort("merkezi", uc_a), s["merkezi"]["deger"], s["merkezi"]["gosterim"])
        karsilastir(f"{k} fark ortalaması", ort("iyilesme", fark_a), s["fark"]["deger"], s["fark"]["gosterim"])
        # Karar tablosuyla (karar.md) karşılaştırma: aynen eşit olmalı.
        kr = karar.get(KARAR_ANAHTARI[k])
        if kr is None:
            sorun += 1
            uyari(f"{k}: karar.md içinde satır yok")
            continue
        for ad_o, ad_k in (("deger", "ortalama"), ("ga_alt", "ga_alt"), ("ga_ust", "ga_ust")):
            if s["fark"][ad_o] != kr[ad_k]:
                sorun += 1
                uyari(f"{k} fark {ad_o}: rapor {s['fark'][ad_o]}, karar.md {kr[ad_k]}")
        if s["fark"].get("esik", kr["esik"]) != kr["esik"] and k == "R":
            sorun += 1
            uyari("R eşiği rapor ile karar.md arasında farklı")
        if s["karar_metni"] != kr["karar_metni"]:
            sorun += 1
            uyari(f"{k} karar metni rapor ile karar.md arasında farklı")
    # Sahne ortalamalarını özet tablolarındaki 'ortalama' ile de karşılaştır.
    ozet_ort = {r["olcut"]: r["ortalama"] for t in istat_ozet.values() for r in t}
    ters = {v: k for k, v in SAHNE_ESLEME.items()}
    for grup in ("ucta", "merkezi", "iyilesme"):
        for alan in sahneler[0][grup]:
            sutun = ters[(grup, alan)]
            if sutun not in ozet_ort:
                sorun += 1
                uyari(f"{sutun}: özet tablosunda satır yok")
                continue
            karsilastir(f"{sutun} (özet tablosu)", ort(grup, alan), ozet_ort[sutun], f"{ozet_ort[sutun]:.2f}".replace(".", ","))
    if sorun == 0:
        tamam("Tutarlılık denetimi: sahne ortalamaları rapordaki değerlerle (yuvarlama payıyla) uyuşuyor")
    return sorun


# ---------------------------------------------------------------- ana akış

BIRIMLER = {
    "d_mb": "MB", "b_mbit_s": "Mbit/s", "t_s": "s", "l_ortanca_s": "s", "l_p95_s": "s",
    "r_yuzde": "% (görev düzeyinde hedef tespit oranı)", "insan_r_yuzde": "%", "enkaz_r_yuzde": "%",
    "fp": "adet (yanlış pozitif)", "precision": "oran (0-1)", "tp": "adet", "fn": "adet", "n": "adet (hedef)",
    "d_yuzde": "% iyileşme = 100 x (merkez - uç) / merkez",
    "b_yuzde": "% iyileşme", "t_yuzde": "% iyileşme",
    "l_ortanca_fark_s": "s (merkezi eksi uçta)", "l_p95_fark_s": "s (merkezi eksi uçta)",
    "r_fark_puan": "yüzde puanı (uçta eksi merkezi)",
    "insan_r_fark_puan": "yüzde puanı", "enkaz_r_fark_puan": "yüzde puanı",
    "kare_alinamadi": "adet", "islem_hatasi": "adet", "gec_geldi": "adet",
    "sonuc_orani": "oran (0-1)", "kare_alinamadi_orani": "oran (0-1)",
    "rtf": "gerçek zaman faktörü", "hazirlik_s": "s",
    "konum_hatasi_ort_m": "m", "konum_hatasi_ortanca_m": "m", "konum_hatasi_en_buyuk_m": "m",
    "complete_bayt": "bayt",
}


def main():
    bilgi(f"Kaynak: {SONUC}")
    ozet = ozet_oku()
    tamam(f"Özet tablosu okundu ({len(ozet)} ölçüt)")
    sahneler = sahne_birlestir()
    tamam(f"Sahne tabloları birleştirildi ({len(sahneler)} sahne)")
    kosular = kosu_birlestir()
    tamam(f"Koşu tabloları birleştirildi ({len(kosular)} koşu)")

    ek_adlar = ["kosu_ozet", "rota_ozet", "fp_sinif", "fn", "hedef_arasi", "kare_farki",
                "aday", "kosu", "rota"]
    ek = {ad: dosya_tablosu("ek_olcumler", ad) for ad in ek_adlar}
    tamam(f"Ek ölçü tabloları okundu ({len(ek)} tablo)")

    istat = {ad: dosya_tablosu("istatistik", ad)
             for ad in ["bootstrap_ga", "karar", "sansurlu_ozet", "sansurlu_cift", "sansurlu_kosu"]}
    istat["iyilesme_ozet"] = dosya_tablosu("ag_ve_sure", "iyilesme_ozet")
    istat["eslestirme_ozet"] = dosya_tablosu("tespit", "eslestirme_ozet")
    dislanan = {"iyilesme_dislanan": dosya_tablosu("ag_ve_sure", "iyilesme_dislanan"),
                "eslestirme_dislanan": dosya_tablosu("tespit", "eslestirme_dislanan")}
    tamam("İstatistik tabloları okundu")

    karar = {r["olcut"]: r for r in istat["karar"]}
    tutarlilik(ozet, sahneler,
               {"iyilesme_ozet": istat["iyilesme_ozet"], "eslestirme_ozet": istat["eslestirme_ozet"]},
               karar)

    kaynak = lambda *p: "/".join(p)
    yaz("ozet.json", {
        "kaynak": "sonuclar/sonuc_raporu.md (Sonuçlar bölümü)",
        "aciklama": "Ana karşılaştırma tablosu; uçta ve merkezi sütunları 30 sahnenin ortalamasıdır.",
        "sahne_sayisi": len(sahneler), "kosu_sayisi": len(kosular),
        "olcutler": ozet,
    })
    yaz("sahne.json", {
        "kaynak": ["sonuclar/tablolar/ag_ve_sure/iyilesme_sahne.md",
                   "sonuclar/tablolar/tespit/eslestirme_sahne.md"],
        "sahneler": sahneler,
    })
    yaz("kosu.json", {
        "kaynak": ["sonuclar/tablolar/ag_ve_sure/iyilesme_kosu.md",
                   "sonuclar/tablolar/tespit/eslestirme_kosu.md"],
        "kosular": kosular,
    })
    yaz("ek_olcumler.json", {
        "kaynak": ["sonuclar/ek_olcumler.md"] + [f"sonuclar/tablolar/ek_olcumler/{a}.md" for a in ek_adlar],
        "tablolar": ek,
    })
    yaz("istatistik.json", {
        "kaynak": [f"sonuclar/tablolar/istatistik/{a}.md" for a in
                   ["bootstrap_ga", "karar", "sansurlu_ozet", "sansurlu_cift", "sansurlu_kosu"]]
                  + ["sonuclar/tablolar/ag_ve_sure/iyilesme_ozet.md",
                     "sonuclar/tablolar/tespit/eslestirme_ozet.md",
                     "sonuclar/tablolar/ag_ve_sure/iyilesme_dislanan.md",
                     "sonuclar/tablolar/tespit/eslestirme_dislanan.md"],
        "tablolar": istat,
        "dislanan": dislanan,
    })
    yaz("index.json", {
        "aciklama": "Sonuç tablolarının siteye uygun JSON hâli. Sayılar kaynaktaki değerlerle aynıdır "
                    "(yuvarlama ya da yeniden hesap yok); kaynaktaki gösterim hassasiyeti korunur.",
        "ureten": "web/veri_uret.py",
        "kaynak_dosyalar": {
            "rapor": "sonuclar/sonuc_raporu.md",
            "ek_olcumler": "sonuclar/ek_olcumler.md",
            "tablolar": "sonuclar/tablolar/{tespit,ag_ve_sure,istatistik,ek_olcumler}/*.md",
        },
        "dosyalar": {
            "ozet.json": "Ana karşılaştırma tablosu: olcutler[] içinde kod (D, B, T, L_ortanca, L_p95, R), ad, "
                         "birim, ucta, merkezi, fark (deger, gosterim, ga_alt, ga_ust, varsa esik), karar_metni.",
            "sahne.json": "30 sahne; her sahnede ucta, merkezi ve iyilesme grupları.",
            "kosu.json": "60 koşu (30 sahne x 2 mod); iyilesme_kosu ve eslestirme_kosu birleşimi.",
            "ek_olcumler.json": "Ek ölçü tablolarının ham içeriği (tablolar altında tablo adıyla).",
            "istatistik.json": "Bootstrap GA, karar, sansürlü koşu özeti, sahne ortalama özetleri, dışlananlar.",
        },
        "gruplar": {
            "ucta": "Uçta mod değeri", "merkezi": "Merkezi mod değeri",
            "iyilesme": "Sahne düzeyi fark: D, B, T için % iyileşme (100 x (merkez - uç) / merkez); "
                        "L için saniye farkı (merkezi eksi uçta); R için yüzde puanı farkı (uçta eksi merkezi).",
        },
        "birimler": BIRIMLER,
        "modlar": {"ucta": "Uçta (İHA üzerinde) işleme", "merkezi": "Merkezi (yer istasyonunda) işleme"},
        "olcut_kodlari": {
            "D": "toplam ağ veri yükü", "B": "ortalama ağ trafik hızı", "T": "toplam görev süresi",
            "L_ortanca": "uçtan uca tepki süresi, ortanca", "L_p95": "uçtan uca tepki süresi, 95. yüzdelik",
            "R": "görev düzeyinde hedef tespit oranı",
        },
        "notlar": [
            "Booleans: kaynaktaki evet/hayır değerleri true/false olarak yazıldı (tamamlandi, ciftte, kosullu).",
            "Boş hücreler null olarak yazıldı.",
            "Sahne ve koşu değerleri kaynak tablolardaki 2 ondalıkla verilir; ham koşu verisi depoda yer almaz.",
        ],
    })
    for ad in ["ozet", "sahne", "kosu", "ek_olcumler", "istatistik", "index"]:
        yol = CIKTI / f"{ad}.json"
        json.loads(yol.read_text(encoding="utf-8"))
        tamam(f"{yol.relative_to(KOK)} yazıldı ({yol.stat().st_size} bayt)")
    if UYARI_SAYISI:
        uyari(f"{UYARI_SAYISI} uyarı var")
    else:
        tamam("Tamamlandı, uyarı yok")


if __name__ == "__main__":
    main()
