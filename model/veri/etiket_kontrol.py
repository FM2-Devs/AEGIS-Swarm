#!/usr/bin/env python3
"""Etiketlerin sahne ve sınıf bazında tabakalı bir örneklemini görsel kontrole hazırlar ve kontrol sonucunu kaydeder.

Nasıl çalışır:
  1. `orneklem`: Her (sahne, sınıf) tabakasından ETIKET_KONTROL_ORAN oranında kutu seçilir. Ayrıca kaçak hedef
     kontrolü için kareler seçilir: etiketi boş olan bütün hedef merkezli kareler ve her sahneden tohumla bir kare.
  2. `pafta`: Seçilen kutular kırpıntı olarak, kareler tam görüntü olarak paftalara dizilir (PNG). Kontrol bu
     paftalara bakılarak yapılır.
  3. `kayit`: Kontrol kararlarını içeren CSV dosyasından kontrol kaydı üretilir. Kayıtta tabaka, sınıf ve hata
     türü bazında hatalı oranları bulunur. Bir hata türü ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE ya da daha fazla farklı
     sahnede görülürse sistematik hata adayı sayılır.
  Araç küme dosyalarını yalnız okur, çıktıyı ayrı bir klasöre yazar. Örneklem belirlenimcidir. Tohum, sabit bir
  önek (ETIKET_KONTROL_TOHUM_ONEK), kümenin sha256_listesi_sha256 değeri ve tabakadan oluşur. Aynı küme ve aynı ayar
  aynı örneklemi verir.

Kullanım:
  model/veri/etiket_kontrol.py orneklem <küme> --cikti <klasör>
        Tabakalı kutu örneklemini (sahne × sınıf) ve kaçak hedef kontrolü kare listesini orneklem.json'a yazar.
  model/veri/etiket_kontrol.py pafta <klasör> [--kume <küme>]
        Kutu paftalarını ve kaçak kontrol paftalarını (PNG) üretir, paftalar.json'a yazar.
  model/veri/etiket_kontrol.py kayit <klasör> --kararlar <karar.csv>
        Karar dosyasından kontrol_kaydi.json dosyasını üretir.
"""
import csv
import hashlib
import json
import math
import os
import random
import sys
from fractions import Fraction

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
import sozlesme_dogrula as SD  # noqa: E402

HATA_TURLERI = SD.ETIKET_KONTROL_HATA_TURLERI
ILK_GECIS = ("dogru", "hatali", "belirsiz")
ONAY = ("dogru", "hatali", "bos")
# Bir hata türü bu sayıda ya da daha fazla farklı sahnede görülürse sistematik hata adayı sayılır.
SISTEMATIK_MIN_SAHNE = SD.ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE
KUTU_PAYI = 1.5                    # kırpıntı penceresi: kutunun uzun kenarının 1,5 katı
KIRPINTI_MIN_PX = 96               # pencerenin en küçük kenarı (piksel)
KIRPINTI_OLCEK = 2.0               # kırpıntı yakınlaştırması (pencere KIRPINTI_KUTU_PX'e sığmazsa küçülür, ölçek etikette yazılır)
KIRPINTI_KUTU_PX = 256             # kırpıntı karesinin kenarı
PAFTA_KUTU = 20                    # pafta başına kırpıntı (5 sütun × 4 satır)
PAFTA_KARE = 4                     # pafta başına tam kare (2 × 2)
SINIF_RENK = {"insan": (255, 64, 64), "enkaz": (64, 200, 255)}


def ayar(env_yolu=None):
    ham = SD.yapilandirma_yukle(env_yolu or os.path.join(KOK, "yapilandirma", "deney.env"))
    for k in ("ETIKET_KONTROL_ORAN", "ETIKET_KONTROL_TOHUM_ONEK"):
        if not ham.get(k):
            raise ValueError(f"yapılandırmada {k} yok")
    oran = Fraction(ham["ETIKET_KONTROL_ORAN"])
    if not 0 < oran <= 1:
        raise ValueError(f"ETIKET_KONTROL_ORAN (0, 1] aralığında olmalı: {ham['ETIKET_KONTROL_ORAN']}")
    return {"oran": ham["ETIKET_KONTROL_ORAN"], "oran_kesir": oran, "onek": ham["ETIKET_KONTROL_TOHUM_ONEK"]}


def ust_tavan(oran, n):
    """ceil(oran × n) değerini kesirle hesaplar, ondalık yuvarlama hatası olmaz."""
    return math.ceil(oran * n)


def sha_dosya(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def json_yaz(yol, d):
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")


def kume_oku(kume):
    """(küme üst verisi, [kare kaydı]) döndürür. Kayıtlar bölüm, sahne ve kare sırasındadır."""
    with open(os.path.join(kume, "veri_kumesi.json"), encoding="utf-8") as f:
        ust = json.load(f)
    kareler = []
    for b in sorted(ust["bolumler"]):
        for s in ust["bolumler"][b]["sahneler"]:
            with open(os.path.join(kume, b, "kayit", s + ".jsonl"), encoding="utf-8") as f:
                for ln in f:
                    if ln.strip():
                        kareler.append(json.loads(ln))
    kareler.sort(key=lambda r: (r["bolum"], r["sahne_kimligi"], r["kare_no"]))
    return ust, kareler


def tohum(onek, sha_listesi, *parca):
    return int(hashlib.sha256("|".join([onek, sha_listesi, *parca]).encode()).hexdigest(), 16)


def kutu_kimligi(r, satir):
    return f"{r['dosya_adi']}#{satir}"


def orneklem_uret(ust, kareler, a):
    """Tabakalı kutu örneklemini ve kaçak hedef kontrolü karelerini üretir. Saf işlevdir, dosya yazmaz."""
    sha = ust["sha256_listesi_sha256"]
    tabaka = {}
    for r in kareler:
        for e in r["etiketler"]:
            tabaka.setdefault((r["sahne_kimligi"], e["sinif"]), []).append({
                "kimlik": kutu_kimligi(r, e["satir"]), "bolum": r["bolum"], "sahne": r["sahne_kimligi"], "kare": r["dosya_adi"],
                "sinif": e["sinif"], "kutu_px": e["kutu_px"], "hedef_kimligi": e["hedef_kimligi"]})
    tabakalar, kutular = [], []
    for (sahne, sinif) in sorted(tabaka):
        havuz = sorted(tabaka[(sahne, sinif)], key=lambda k: (k["kare"], int(k["kimlik"].rpartition("#")[2])))
        n = len(havuz)
        k = ust_tavan(a["oran_kesir"], n)
        sec = random.Random(tohum(a["onek"], sha, "kutu", sahne, sinif)).sample(range(n), k)
        secilen = [havuz[i] for i in sorted(sec)]
        tabakalar.append({"sahne": sahne, "bolum": havuz[0]["bolum"], "sinif": sinif, "n": n, "secilen": k})
        kutular.extend(secilen)
    # Kaçak hedef kontrolü: (a) hedef merkezli ve etiketi boş olan bütün kareler, (b) her sahneden (a) dışında tohumla
    # bir kare
    bos = [r for r in kareler if r["poz_turu"] == "hedef_merkezli" and not r["etiketler"]]
    bos_adlar = {r["dosya_adi"] for r in bos}
    kare_kaydi = [{"kimlik": r["dosya_adi"], "bolum": r["bolum"], "sahne": r["sahne_kimligi"], "kare_no": r["kare_no"], "tur": "bos_hedef_merkezli",
                   "plan_hedefleri": r["plan_hedefleri"]} for r in bos]
    sahneler = {}
    for r in kareler:
        if r["dosya_adi"] not in bos_adlar:
            sahneler.setdefault(r["sahne_kimligi"], []).append(r)
    for s in sorted(sahneler):
        havuz = sahneler[s]
        r = havuz[random.Random(tohum(a["onek"], sha, "kare", s)).randrange(len(havuz))]
        kare_kaydi.append({"kimlik": r["dosya_adi"], "bolum": r["bolum"], "sahne": s, "kare_no": r["kare_no"], "tur": "sahne_rastgele",
                           "plan_hedefleri": r["plan_hedefleri"]})
    kare_kaydi.sort(key=lambda k: (k["tur"] != "bos_hedef_merkezli", k["bolum"], k["sahne"], k["kare_no"]))
    return tabakalar, kutular, kare_kaydi


def komut_orneklem(kume, cikti):
    a = ayar()
    ust, kareler = kume_oku(kume)
    tabakalar, kutular, kare_kaydi = orneklem_uret(ust, kareler, a)
    os.makedirs(cikti, exist_ok=True)
    d = {"surum": 1, "tur": "etiket_orneklem", "kume": os.path.relpath(kume, cikti), "sha256_listesi_sha256": ust["sha256_listesi_sha256"],
         "oran": a["oran"], "tohum_onek": a["onek"], "tabakalar": tabakalar, "kutular": kutular, "kareler": kare_kaydi}
    json_yaz(os.path.join(cikti, "orneklem.json"), d)
    n = [t["n"] for t in tabakalar]
    print(f"(+) örneklem: {len(tabakalar)} tabaka (n en az {min(n)}, en çok {max(n)}), {len(kutular)} kutu; "
          f"{sum(1 for k in kare_kaydi if k['tur'] == 'bos_hedef_merkezli')} boş hedef merkezli + "
          f"{sum(1 for k in kare_kaydi if k['tur'] == 'sahne_rastgele')} sahne rastgele kare -> {os.path.join(cikti, 'orneklem.json')}")
    return 0


# Paftalar
def _yazi(boyut):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=boyut)
    except TypeError:                                  # eski Pillow sürümlerinde boyut parametresi yoktur
        return ImageFont.load_default()


def kirpinti(img, kutu):
    """Kutunun çevresinden pay bırakılmış pencereyi kırpar ve (kare görüntü, ölçek, pencere başlangıcı) döndürür.
    Görüntü dışında kalan bölge koyu gri doldurulur."""
    from PIL import Image
    x0, y0, x1, y1 = kutu
    pencere = max(KUTU_PAYI * max(x1 - x0, y1 - y0), KIRPINTI_MIN_PX)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    px0, py0 = round(cx - pencere / 2), round(cy - pencere / 2)
    pw = round(pencere)
    olcek = min(KIRPINTI_OLCEK, KIRPINTI_KUTU_PX / pw)
    zemin = Image.new("RGB", (pw, pw), (40, 40, 40))
    ax0, ay0 = max(px0, 0), max(py0, 0)
    ax1, ay1 = min(px0 + pw, img.width), min(py0 + pw, img.height)
    if ax1 > ax0 and ay1 > ay0:
        zemin.paste(img.crop((ax0, ay0, ax1, ay1)), (ax0 - px0, ay0 - py0))
    cikti = zemin.resize((round(pw * olcek), round(pw * olcek)), Image.NEAREST)
    return cikti, olcek, (px0, py0)


def kutu_paftasi(kume, kutular, yol):
    from PIL import Image, ImageDraw
    yz = _yazi(12)
    hucre_w, hucre_h, bant = KIRPINTI_KUTU_PX, KIRPINTI_KUTU_PX + 42, 0
    sutun = 5
    satir = math.ceil(len(kutular) / sutun)
    pafta = Image.new("RGB", (sutun * hucre_w, satir * hucre_h), (20, 20, 20))
    cizim = ImageDraw.Draw(pafta)
    onbellek = {}
    for i, k in enumerate(kutular):
        if k["kare"] not in onbellek:
            onbellek = {k["kare"]: Image.open(os.path.join(kume, k["bolum"], "images", k["kare"] + ".png")).convert("RGB")}
        img = onbellek[k["kare"]]
        kirp, olcek, (px0, py0) = kirpinti(img, k["kutu_px"])
        x0, y0, x1, y1 = k["kutu_px"]
        c = ImageDraw.Draw(kirp)
        c.rectangle([(x0 - px0) * olcek, (y0 - py0) * olcek, (x1 - px0) * olcek - 1, (y1 - py0) * olcek - 1], outline=SINIF_RENK[k["sinif"]], width=1)
        ox, oy = (i % sutun) * hucre_w, (i // sutun) * hucre_h
        pafta.paste(kirp, (ox + (hucre_w - kirp.width) // 2, oy + 42 + (hucre_w - kirp.height) // 2))
        cizim.text((ox + 3, oy + 2), k["kimlik"], fill=(255, 255, 255), font=yz)
        cizim.text((ox + 3, oy + 16), f"{k['sinif']}  {k['hedef_kimligi']}  x{olcek:.1f}", fill=SINIF_RENK[k["sinif"]], font=yz)
        cizim.text((ox + 3, oy + 29), f"kutu {int(x1 - x0)}x{int(y1 - y0)} px", fill=(180, 180, 180), font=yz)
    pafta.save(yol)


def kare_paftasi(kume, kareler, kayitlar, yol):
    from PIL import Image, ImageDraw
    yz = _yazi(13)
    ilk = Image.open(os.path.join(kume, kareler[0]["bolum"], "images", kareler[0]["kimlik"] + ".png")).convert("RGB")
    w, h = ilk.size
    bant = 22
    pafta = Image.new("RGB", (2 * w, math.ceil(len(kareler) / 2) * (h + bant)), (20, 20, 20))
    cizim = ImageDraw.Draw(pafta)
    for i, k in enumerate(kareler):
        img = Image.open(os.path.join(kume, k["bolum"], "images", k["kimlik"] + ".png")).convert("RGB")
        c = ImageDraw.Draw(img)
        for e in kayitlar[k["kimlik"]]["etiketler"]:
            x0, y0, x1, y1 = e["kutu_px"]
            c.rectangle([x0, y0, x1 - 1, y1 - 1], outline=SINIF_RENK[e["sinif"]], width=1)
        ox, oy = (i % 2) * w, (i // 2) * (h + bant)
        pafta.paste(img, (ox, oy + bant))
        tur = "bos hedef merkezli" if k["tur"] == "bos_hedef_merkezli" else "sahne rastgele"
        cizim.text((ox + 4, oy + 3), f"{k['kimlik']}  [{tur}]  plan: {','.join(k['plan_hedefleri']) or '-'}", fill=(255, 255, 255), font=yz)
    pafta.save(yol)


def komut_pafta(klasor, kume=None):
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("(-) Pillow yok: pafta üretilemez", file=sys.stderr)
        return 2
    with open(os.path.join(klasor, "orneklem.json"), encoding="utf-8") as f:
        o = json.load(f)
    kume = kume or os.path.normpath(os.path.join(klasor, o["kume"]))
    ust, kareler = kume_oku(kume)
    if ust["sha256_listesi_sha256"] != o["sha256_listesi_sha256"]:
        print("(-) küme örneklemdekinden farklı (sha256_listesi_sha256 uyuşmuyor); örneklem yeniden üretilmeli", file=sys.stderr)
        return 1
    kayitlar = {r["dosya_adi"]: r for r in kareler}
    pdir = os.path.join(klasor, "paftalar")
    os.makedirs(pdir, exist_ok=True)
    for eski in os.listdir(pdir):
        if eski.endswith(".png"):
            os.remove(os.path.join(pdir, eski))
    liste = []
    sirali = sorted(o["kutular"], key=lambda k: (k["bolum"], k["sinif"], k["sahne"], k["kare"], int(k["kimlik"].rpartition("#")[2])))
    for i in range(0, len(sirali), PAFTA_KUTU):
        grup = sirali[i:i + PAFTA_KUTU]
        ad = f"paftalar/kutu_{i // PAFTA_KUTU + 1:03d}.png"
        kutu_paftasi(kume, grup, os.path.join(klasor, ad))
        liste.append({"dosya": ad, "tur": "kutu", "kimlikler": [k["kimlik"] for k in grup]})
    for i in range(0, len(o["kareler"]), PAFTA_KARE):
        grup = o["kareler"][i:i + PAFTA_KARE]
        ad = f"paftalar/kare_{i // PAFTA_KARE + 1:03d}.png"
        kare_paftasi(kume, grup, kayitlar, os.path.join(klasor, ad))
        liste.append({"dosya": ad, "tur": "kare", "kimlikler": [k["kimlik"] for k in grup]})
    json_yaz(os.path.join(klasor, "paftalar.json"), {"surum": 1, "tur": "etiket_paftalar", "paftalar": liste})
    nk = sum(1 for p in liste if p["tur"] == "kutu")
    print(f"(+) {len(liste)} pafta ({nk} kutu, {len(liste) - nk} kare) -> {os.path.abspath(pdir)}")
    return 0


# Kontrol kaydı
KARAR_SUTUN = ["kimlik", "tur", "ilk_gecis", "onay", "hata_turu", "not"]


def karar_oku(yol):
    """karar.csv dosyasını {kimlik: satır} sözlüğüne okur. Biçim hatalarında ValueError verir, bütün hatalar birlikte
    bildirilir."""
    with open(yol, encoding="utf-8", newline="") as f:
        okuyucu = csv.DictReader(f)
        if okuyucu.fieldnames != KARAR_SUTUN:
            raise ValueError(f"karar dosyası sütunları {KARAR_SUTUN} olmalı (bulunan: {okuyucu.fieldnames})")
        satirlar = list(okuyucu)
    hata, sonuc = [], {}
    for no, s in enumerate(satirlar, 2):
        k = (s["kimlik"] or "").strip()
        if not k:
            hata.append(f"satır {no}: kimlik boş")
            continue
        if k in sonuc:
            hata.append(f"satır {no}: kimlik yinelenmiş: {k}")
            continue
        s = {x: (s[x] or "").strip() for x in KARAR_SUTUN}
        if s["tur"] not in ("kutu", "kare"):
            hata.append(f"satır {no} ({k}): tur 'kutu' ya da 'kare' olmalı (bulunan: {s['tur']!r})")
        if s["ilk_gecis"] not in ILK_GECIS:
            hata.append(f"satır {no} ({k}): ilk_gecis {list(ILK_GECIS)} değerlerinden biri olmalı (bulunan: {s['ilk_gecis']!r})")
        if s["onay"] == "":
            s["onay"] = "bos"
        if s["onay"] not in ONAY:
            hata.append(f"satır {no} ({k}): onay {list(ONAY)} değerlerinden biri olmalı (bulunan: {s['onay']!r})")
        if s["ilk_gecis"] in ("hatali", "belirsiz") and s["onay"] == "bos":
            hata.append(f"satır {no} ({k}): ilk geçişte işaretlenen (hatali/belirsiz) için onay kararı zorunlu")
        if s["hata_turu"] and s["hata_turu"] not in HATA_TURLERI:
            hata.append(f"satır {no} ({k}): bilinmeyen hata_turu {s['hata_turu']!r}; sözlük: {list(HATA_TURLERI)}")
        if nihai(s) == "hatali" and not s["hata_turu"]:
            hata.append(f"satır {no} ({k}): hatalı karar için hata_turu zorunlu")
        sonuc[k] = s
    if hata:
        raise ValueError("\n".join(hata))
    return sonuc


def nihai(s):
    """Nihai karar: onay verilmişse onay, yoksa ilk geçiştir. Belirsiz yalnız onayla çözülür, onaysız belirsiz zaten
    hatadır."""
    return s["onay"] if s["onay"] != "bos" else s["ilk_gecis"]


def oran_hesapla(hatali, n):
    return round(hatali / n, 6) if n else 0.0


def kayit_uret(o, orneklem_sha, kararlar):
    """orneklem.json içeriğinden ve kararlardan kontrol kaydı sözlüğünü üretir. Eksik ya da yabancı karar ValueError
    verir."""
    beklenen = {k["kimlik"]: ("kutu", k) for k in o["kutular"]}
    beklenen.update({k["kimlik"]: ("kare", k) for k in o["kareler"]})
    eksik = sorted(set(beklenen) - set(kararlar))
    fazla = sorted(set(kararlar) - set(beklenen))
    hata = []
    if eksik:
        hata.append(f"{len(eksik)} kimliğin kararı yok (ilk: {eksik[:5]})")
    if fazla:
        hata.append(f"{len(fazla)} karar örneklemde olmayan kimlik taşıyor (ilk: {fazla[:5]})")
    for k, s in kararlar.items():
        if k in beklenen and s["tur"] != beklenen[k][0]:
            hata.append(f"{k}: tur örneklemdeki ({beklenen[k][0]}) ile uyuşmuyor")
    if hata:
        raise ValueError("\n".join(hata))
    asama = {"ilk_gecis": {x: 0 for x in ILK_GECIS}, "onay": {x: 0 for x in ONAY}}
    tab = {(t["sahne"], t["sinif"]): {"sahne": t["sahne"], "sinif": t["sinif"], "n": t["n"], "secilen": t["secilen"], "hatali": 0} for t in o["tabakalar"]}
    sinif = {}
    turler, hatalar = {}, []
    kutu_say = {"secilen": 0, "hatali": 0}
    kare_say = {"secilen": 0, "hatali": 0}
    for kimlik, (tur, k) in beklenen.items():
        s = kararlar[kimlik]
        asama["ilk_gecis"][s["ilk_gecis"]] += 1
        asama["onay"][s["onay"]] += 1
        hat = nihai(s) == "hatali"
        if tur == "kutu":
            kutu_say["secilen"] += 1
            kutu_say["hatali"] += hat
            sx = sinif.setdefault(k["sinif"], {"secilen": 0, "hatali": 0})
            sx["secilen"] += 1
            sx["hatali"] += hat
            tab[(k["sahne"], k["sinif"])]["hatali"] += hat
        else:
            kare_say["secilen"] += 1
            kare_say["hatali"] += hat
        if hat:
            t = turler.setdefault(s["hata_turu"], {"adet": 0, "sahneler": set()})
            t["adet"] += 1
            t["sahneler"].add(k["sahne"])
            hatalar.append({"kimlik": kimlik, "tur": tur, "sahne": k["sahne"], "hata_turu": s["hata_turu"], "not": s["not"]})
    tabakalar = [dict(t, hata_orani=oran_hesapla(t["hatali"], t["secilen"])) for _, t in sorted(tab.items())]
    hata_turleri = {ad: {"adet": v["adet"], "sahne_sayisi": len(v["sahneler"]), "sahneler": sorted(v["sahneler"])} for ad, v in sorted(turler.items())}
    adaylar = [ad for ad, v in hata_turleri.items() if v["sahne_sayisi"] >= SISTEMATIK_MIN_SAHNE]
    return {
        "surum": 1, "tur": "etiket_kontrol", "sha256_listesi_sha256": o["sha256_listesi_sha256"], "oran": o["oran"], "tohum_onek": o["tohum_onek"],
        "orneklem_sha256": orneklem_sha, "kontrol_edenler": ["ilk_gecis", "onay"],
        "kutu": dict(kutu_say, hata_orani=oran_hesapla(kutu_say["hatali"], kutu_say["secilen"])),
        "kare": kare_say, "asamalar": asama, "tabakalar": tabakalar,
        "siniflar": {ad: dict(v, hata_orani=oran_hesapla(v["hatali"], v["secilen"])) for ad, v in sorted(sinif.items())},
        "hata_turleri": hata_turleri, "onaylanan_hatalar": sorted(hatalar, key=lambda x: x["kimlik"]),
        "sistematik_olcut": {"min_sahne": SISTEMATIK_MIN_SAHNE}, "sistematik_adaylar": adaylar, "sistematik_aday": bool(adaylar)}


def komut_kayit(klasor, karar_yolu):
    yol = os.path.join(klasor, "orneklem.json")
    with open(yol, encoding="utf-8") as f:
        o = json.load(f)
    try:
        d = kayit_uret(o, sha_dosya(yol), karar_oku(karar_yolu))
    except ValueError as e:
        for ln in str(e).split("\n"):
            print(f"(-) {ln}", file=sys.stderr)
        return 1
    json_yaz(os.path.join(klasor, "kontrol_kaydi.json"), d)
    print(f"(+) kontrol kaydı: {d['kutu']['secilen']} kutu ({d['kutu']['hatali']} hatalı), {d['kare']['secilen']} kare ({d['kare']['hatali']} hatalı); "
          f"sistematik aday: {d['sistematik_adaylar'] or 'yok'} -> {os.path.join(klasor, 'kontrol_kaydi.json')}")
    return 0


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    komut, hedef, ek = argv[0], argv[1], argv[2:]

    def secenek(ad):
        return ek[ek.index(ad) + 1] if ad in ek and ek.index(ad) + 1 < len(ek) else None
    try:
        if komut == "orneklem" and secenek("--cikti"):
            return komut_orneklem(hedef, secenek("--cikti"))
        if komut == "pafta":
            return komut_pafta(hedef, secenek("--kume"))
        if komut == "kayit" and secenek("--kararlar"):
            return komut_kayit(hedef, secenek("--kararlar"))
    except (OSError, ValueError, KeyError) as e:
        print(f"(-) {e}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
