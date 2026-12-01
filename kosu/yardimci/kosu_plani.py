#!/usr/bin/env python3
"""Koşu planı ve koşu otomasyonu kaydı: plan üretimi ve doğrulaması, kayıt satırı ekleme, özet.

Plan, 30 test sahnesini iki mimariyle (uçta ve merkezi mod) koşar, toplam 60 koşu. Aynı sahnedeki iki koşu eşleştirilmiş
bir çifttir. Her çiftte mimari çalışma sırası, kaydedilen bir rastgele tohumla belirlenir. Koşular eşzamanlı
çalıştırılmaz. Tamamlanamayan koşu "tamamlanamadı" olarak kaydedilir, seçilerek dışlanmaz.

Kullanım:
  kosu_plani.py uret --bolum test|dogrulama|egitim [--sahne KIMLIK] [--cift-sayisi K] [--cikti <dosya>] [--yapilandirma <deney.env>] [--sahne-listesi <json>]
        Planı yazar (--cikti yoksa standart çıktıya). Aynı girdi aynı baytı üretir, zaman damgası yoktur.
  kosu_plani.py dogrula <kosu_plani.json> [--sahne-dosyalari <sahneler kökü>] [--yapilandirma ...] [--sahne-listesi ...]
        Dosya biçimini denetler ve planı aynı kapsamla yeniden üretip bayt bayt karşılaştırır. --sahne-dosyalari
        verilirse planlanan her sahnenin `<kök>/<bölüm>/<kimlik>.json` dosyasının SHA-256 özeti plandakiyle
        karşılaştırılır (dosya içeriği yorumlanmaz).
  kosu_plani.py kosular <kosu_plani.json>                         satır başına "plan_sira cift sahne_kimligi mod deneme"
  kosu_plani.py an                                                 "duvar_iso monotonik_ns" (kayıt zamanı)
  kosu_plani.py kayit <kayit.jsonl> <olay> [anahtar=değer ...]     bir satır ekler (doğrulanır, atomik tek yazma ve fsync)
  kosu_plani.py kosu-sonu <kayit.jsonl> --plan <plan> --plan-sira N --kosu-kok <klasör> [--kosu-kimligi ID] --sonuc S [anahtar=değer ...]
        Koşu sonu satırını ekler. Başlangıç kosu_basi satırından, bitis_durumu kosu.json'dan, hazirlik_s, rtf ve
        tamamlandi kosu_olcum.json'dan okunur.
  kosu_plani.py durum <kayit.jsonl>                                "biten <plan_sira...>" ve varsa "acik <plan_sira>" satırları
  kosu_plani.py ozet <kosu_plani.json> <kayit.jsonl> [--md <dosya>]  Markdown özet yazar ve basar. Başarı kararı vermez, yalnız sayar.
Çıkış: 0 tamam. 1 geçersiz girdi ya da kayıt (açık hata, `(-)` satırı). 2 kullanım hatası.
Yalnız standart kitaplığı kullanır.
"""
import datetime
import hashlib
import json
import os
import sys
import time

BURASI = os.path.dirname(os.path.abspath(__file__))
KOK = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, BURASI)
import sozlesme_dogrula as sd  # noqa: E402

DENEY_ENV = os.path.join(KOK, "yapilandirma", "deney.env")
SAHNE_LISTESI = os.path.join(KOK, "yapilandirma", "sahne_listesi.json")
TUR_KAYIT = "kosu_otomasyon_kaydi"


class PlanHatasi(ValueError):
    """Girdi ya da kayıt geçersiz. Hata açıkça bildirilir, sessiz atlama yoktur."""


def sha256_dosya(yol):
    """Dosyanın SHA-256 özetini (onaltılık) döndürür."""
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def yapilandirma(yol):
    """deney.env dosyasını okuyup doğrulayıcının Yapilandirma nesnesine çevirir."""
    try:
        return sd.Yapilandirma(sd.yapilandirma_yukle(yol))
    except (OSError, ValueError) as e:
        raise PlanHatasi(f"yapılandırma okunamadı ({yol}): {e}") from e


def json_oku(yol):
    """JSON dosyasını okur. Okunamazsa PlanHatasi fırlatır."""
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise PlanHatasi(f"okunamadı ({yol}): {e}") from e


def metin(d):
    """Nesneyi dosyaya yazılacak JSON metnine çevirir."""
    return json.dumps(d, ensure_ascii=False, indent=1) + "\n"


# --- Plan ---
def plan_uret(yap_yolu, liste_yolu, bolum, sahne=None, cift_sayisi=None):
    """Sahne listesi ve yapılandırmadan koşu planını üretir. Sahne sırası listedeki sıradır. Geçersiz girdide PlanHatasi
    fırlatır."""
    c = yapilandirma(yap_yolu)
    ham = c.h
    t = ham.get("KOSU_SIRA_TOHUMU", "")
    if not t.isdigit():
        raise PlanHatasi(f"KOSU_SIRA_TOHUMU tanımsız ya da negatif olmayan tam sayı değil: {t!r}")
    tohum = int(t)
    mim = ham.get("KOSU_MIMARILER", "").split()
    if len(mim) != 2 or len(set(mim)) != 2:
        raise PlanHatasi(f"KOSU_MIMARILER iki farklı mimari olmalı (bulunan: {ham.get('KOSU_MIMARILER')!r})")
    if ham.get("KOSU_ESZAMANLI") != "0":
        raise PlanHatasi(f"KOSU_ESZAMANLI 0 olmalı: koşular eşzamanlı çalıştırılmaz (bulunan: {ham.get('KOSU_ESZAMANLI')!r})")
    if bolum not in c.bolumler:
        raise PlanHatasi(f"bölüm {c.bolumler} değerlerinden biri olmalı (bulunan: {bolum!r})")
    if cift_sayisi is not None and (not isinstance(cift_sayisi, int) or cift_sayisi < 1):
        raise PlanHatasi(f"--cift-sayisi pozitif tam sayı olmalı (bulunan: {cift_sayisi!r})")
    liste = json_oku(liste_yolu)
    if not isinstance(liste, dict) or liste.get("tur") != "sahne_listesi" or not isinstance(liste.get("sahneler"), list):
        raise PlanHatasi(f"sahne listesi değil: {liste_yolu}")
    sahneler = [s for s in liste["sahneler"] if isinstance(s, dict) and s.get("bolum") == bolum]
    kimlikler = [s.get("kimlik") for s in sahneler]
    tekrar = sorted({k for k in kimlikler if kimlikler.count(k) > 1})
    if tekrar:
        raise PlanHatasi(f"sahne listesinde aynı sahne iki kez: {tekrar}")
    if not sahneler:
        raise PlanHatasi(f"'{bolum}' bölümünde sahne yok")
    for s in sahneler:
        if not (isinstance(s.get("kimlik"), str) and sd.KIMLIK_RE.match(s["kimlik"]) and isinstance(s.get("sahne_sha256"), str) and sd.SHA_RE.match(s["sahne_sha256"])):
            raise PlanHatasi(f"sahne listesi girdisi geçersiz (kimlik/sahne_sha256): {s.get('kimlik')!r}")
    if bolum == "test":
        n = ham.get("KOSU_TEST_SAHNE_SAYISI", "")
        if not n.isdigit() or len(sahneler) != int(n):
            raise PlanHatasi(f"test bölümünde {len(sahneler)} sahne var; KOSU_TEST_SAHNE_SAYISI = {n!r} olmalı")
    # Kapsam yalnız alt kümedir, sahne sırası değişmez (sonuca bakılmaz).
    if sahne is not None:
        sahneler = [s for s in sahneler if s["kimlik"] == sahne]
        if not sahneler:
            raise PlanHatasi(f"'{sahne}' sahnesi '{bolum}' bölümünde yok")
    if cift_sayisi is not None:
        if cift_sayisi > len(sahneler):
            raise PlanHatasi(f"--cift-sayisi {cift_sayisi} > plandaki çift sayısı {len(sahneler)}")
        sahneler = sahneler[:cift_sayisi]
    ciftler, kosular = [], []
    for i, s in enumerate(sahneler, 1):
        b = sd.kosu_sira_biti(tohum, s["kimlik"])
        sira = mim if b == 0 else mim[::-1]
        ciftler.append({"cift": i, "sahne_kimligi": s["kimlik"], "sahne_sha256": s["sahne_sha256"], "sira_biti": b, "mod_sirasi": list(sira)})
        for j, m in enumerate(sira, 1):
            kosular.append({"plan_sira": len(kosular) + 1, "cift": i, "sahne_kimligi": s["kimlik"], "mod": m, "cift_ici_sira": j, "deneme": 1})
    d = {"surum": 1, "tur": "kosu_plani", "bolum": bolum, "kapsam": {"sahne": sahne, "cift_sayisi": cift_sayisi}, "tohum": tohum,
         "sira_algoritmasi": dict(sd.SIRA_ALGORITMASI), "mimariler": list(mim), "eszamanli": False, "arac_sayisi": len(c.arac_kimlikleri),
         "sahne_listesi_sha256": sha256_dosya(liste_yolu), "yapilandirma_sha256": sha256_dosya(yap_yolu),
         "ciftler": ciftler, "kosular": kosular, "sira_dagilimi": {f"{m}_once": sum(1 for g in ciftler if g["mod_sirasi"][0] == m) for m in mim}}
    hatalar = sd.dogrula_kosu_plani(c, d)
    if hatalar:
        raise PlanHatasi("üretilen plan sözleşmeden geçmedi: " + "; ".join(hatalar))
    return d


def plan_dogrula(yol, yap_yolu, liste_yolu, sahne_kok=None):
    """Planın biçimini denetler, yeniden üretilenle bayt eşitliğine ve (verilmişse) sahne dosyası özetlerine bakar."""
    c = yapilandirma(yap_yolu)
    with open(yol, "rb") as f:
        bayt = f.read()
    try:
        d = json.loads(bayt.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PlanHatasi(f"plan JSON geçersiz ({yol}): {e}") from e
    hatalar = sd.dogrula_kosu_plani(c, d)
    if hatalar:
        raise PlanHatasi("plan sözleşmeden geçmedi: " + "; ".join(hatalar))
    yeni = metin(plan_uret(yap_yolu, liste_yolu, d["bolum"], d["kapsam"]["sahne"], d["kapsam"]["cift_sayisi"])).encode("utf-8")
    if yeni != bayt:
        raise PlanHatasi("plan, güncel yapılandırma ve sahne listesiyle yeniden üretilen planla bayt eşit değil (yapılandırma ya da sahne listesi değişmiş olabilir; "
                         "aynı deney içinde plan karıştırılmaz)")
    if sahne_kok is not None:
        for g in d["ciftler"]:
            # Sahne dosyası önce dunya/dunyalar/<bölüm>/<kimlik>/sahne.json altında, yoksa yedek konumda
            # (<sahne_kok>/<bölüm>/<kimlik>.json) aranır.
            import kosu_sahne  # noqa: PLC0415
            bulunan = kosu_sahne.sahne_dosyalari(g["sahne_kimligi"], sahne_kok, d["bolum"])
            p = bulunan[0][1] if bulunan else os.path.join(sahne_kok, d["bolum"], g["sahne_kimligi"] + ".json")
            if not os.path.isfile(p):
                raise PlanHatasi(f"sahne dosyası yok: {os.path.relpath(p, KOK)}")
            if sha256_dosya(p) != g["sahne_sha256"]:
                raise PlanHatasi(f"sahne dosyasının SHA-256'sı sahne listesindekiyle aynı değil: {os.path.relpath(p, KOK)}")
    return d


# --- Kayıt ---
def an():
    """Kayıt zamanını (duvar saati ve monotonik) döndürür."""
    return {"duvar_iso": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "monotonik_ns": time.clock_gettime_ns(time.CLOCK_MONOTONIC)}


def deger(v):
    """Komut satırı değerini türüne çevirir: null, true/false, tam sayı, JSON ya da metin."""
    if v == "null":
        return None
    if v in ("true", "false"):
        return v == "true"
    try:
        return int(v)
    except ValueError:
        pass
    if v.startswith(("[", "{", '"')):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            pass
    return v


def kayit_oku(yol):
    """Kayıt dosyasının satırlarını döndürür. Dosya yoksa boş liste verir."""
    if not os.path.isfile(yol):
        return []
    with open(yol, encoding="utf-8") as f:
        satirlar = f.read().split("\n")
    if satirlar and satirlar[-1] == "":
        satirlar.pop()
    return satirlar


def kayit_ekle(yol, c, d):
    """Satırı doğrular, sonra dosyanın doğrulanmış haline ekler. Tek write çağrısı (O_APPEND) ve fsync kullanılır, yarım
    satır kalmaz."""
    hatalar = sd.dogrula_kosu_otomasyon_kaydi(c, d)
    satirlar = kayit_oku(yol)
    ham = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    hatalar += sd.dogrula_kosu_otomasyon_kaydi_dosyasi(c, satirlar + [ham]) if not hatalar else []
    if hatalar:
        raise PlanHatasi(f"kayıt satırı geçersiz ({d.get('olay')!r}): " + "; ".join(hatalar))
    fd = os.open(yol, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        veri = (ham + "\n").encode("utf-8")
        if os.write(fd, veri) != len(veri):
            raise PlanHatasi("kayıt satırı tam yazılamadı")
        os.fsync(fd)
    finally:
        os.close(fd)


def satirlar_nesne(yol):
    """Kayıt satırlarını JSON nesnelerine çevirir."""
    out = []
    for ham in kayit_oku(yol):
        if ham.strip():
            try:
                out.append(json.loads(ham))
            except json.JSONDecodeError as e:
                raise PlanHatasi(f"kayıt satırı JSON değil ({yol}): {e}") from e
    return out


def durum(yol):
    """Kayıttan (biten plan sıraları, açık kalan kosu_basi satırı ya da None) döndürür."""
    biten, acik = [], None
    for d in satirlar_nesne(yol):
        if d.get("olay") == "kosu_basi":
            acik = d
        elif d.get("olay") == "kosu_sonu":
            biten.append(d["plan_sira"])
            acik = None
    return biten, acik


def kosu_sonu_uret(kayit, plan, plan_sira, kosu_kok, kosu_kimligi, sonuc, alanlar):
    """kosu_sonu satırını kurar: başlangıç kosu_basi satırından, ölçüm alanları koşu klasöründeki kosu.json ve
    kosu_olcum.json dosyalarından gelir."""
    p = json_oku(plan)
    k = next((x for x in p["kosular"] if x["plan_sira"] == plan_sira), None)
    if k is None:
        raise PlanHatasi(f"plan_sira {plan_sira} planda yok")
    basi = next((x for x in reversed(satirlar_nesne(kayit)) if x.get("olay") == "kosu_basi" and x.get("plan_sira") == plan_sira), None)
    if basi is None:
        raise PlanHatasi(f"plan_sira {plan_sira} için kosu_basi satırı yok")
    d = {"surum": 1, "tur": TUR_KAYIT, "olay": "kosu_sonu", "an": an(), "plan_sira": plan_sira, "cift": k["cift"], "sahne_kimligi": k["sahne_kimligi"], "mod": k["mod"],
         "deneme": k["deneme"], "kosu_kimligi": kosu_kimligi, "baslangic": basi["an"], "bitis": None, "sonuc": sonuc, "neden": None, "baslat_cikis": None,
         "bekle_cikis": None, "durdur_cikis": None, "bitis_durumu": None, "kosu_olcum_durumu": "uygulanmaz", "kosu_olcum_neden": None, "olcum_tamamlandi": None,
         "hazirlik_s": None, "rtf": None, "arac_sayisi": p["arac_sayisi"], "artik_yok": None, "xid_izi": None, "uyarilar": []}
    for a in alanlar:
        anahtar, _, v = a.partition("=")
        if anahtar not in d or anahtar in ("surum", "tur", "olay", "plan_sira", "cift", "sahne_kimligi", "mod", "deneme"):
            raise PlanHatasi(f"kosu_sonu alanı geçersiz: {anahtar!r}")
        d[anahtar] = deger(v)
    if isinstance(d["uyarilar"], str):
        d["uyarilar"] = [u for u in d["uyarilar"].split(" | ") if u]
    if d["bitis"] is None:
        d["bitis"] = d["an"]
    if kosu_kimligi is not None:
        kj = os.path.join(kosu_kok, kosu_kimligi, "kosu.json")
        if os.path.isfile(kj):
            d["bitis_durumu"] = json_oku(kj).get("bitis_durumu")
        ko = os.path.join(kosu_kok, kosu_kimligi, "kosu_olcum.json")
        if d["kosu_olcum_durumu"] == "yazildi":
            if not os.path.isfile(ko):
                raise PlanHatasi(f"kosu_olcum_durumu 'yazildi' ama {kosu_kimligi}/kosu_olcum.json yok")
            o = json_oku(ko)
            e = o.get("ek_ciktilar") or {}
            d["olcum_tamamlandi"] = o.get("tamamlandi")
            d["hazirlik_s"] = e.get("hazirlik_s")
            d["rtf"] = e.get("rtf")
    return d


# --- Özet ---
def sn(v, n=1):
    """Sayıyı ondalık virgülle yazar. Değer yoksa tire döndürür."""
    return "—" if v is None else f"{v:.{n}f}".replace(".", ",")


def ozet_uret(plan_yolu, kayit_yolu):
    """Plan ve kayıttan Markdown özet üretir. Yalnız sayar, başarı kararı vermez."""
    p = json_oku(plan_yolu)
    kayitlar = satirlar_nesne(kayit_yolu)
    sonlar = {}
    for d in kayitlar:
        if d.get("olay") == "kosu_sonu":
            sonlar[(d["plan_sira"], d["deneme"])] = d
    biten_cift = 0
    for g in p["ciftler"]:
        if all((k["plan_sira"], k["deneme"]) in sonlar for k in p["kosular"] if k["cift"] == g["cift"]):
            biten_cift += 1
    sayi = {s: sum(1 for d in sonlar.values() if d["sonuc"] == s) for s in sd.KOSU_SONUCLARI}
    olcum_yok = sum(1 for d in sonlar.values() if d["kosu_olcum_durumu"] == "kosu_olcum_yok")
    sure = sum((d["bitis"]["monotonik_ns"] - d["baslangic"]["monotonik_ns"]) / 1e9 for d in sonlar.values() if d["bitis"]["monotonik_ns"] >= d["baslangic"]["monotonik_ns"])
    rtf = [d["rtf"] for d in sonlar.values() if d["rtf"] is not None]
    haz = [d["hazirlik_s"] for d in sonlar.values() if d["hazirlik_s"] is not None]
    oturum_sonu = [d for d in kayitlar if d.get("olay") == "oturum_sonu"]
    sat = [f"# Koşu otomasyonu özeti ({p['bolum']})", "",
           "Bu özet yalnız sayar; hiçbir satır başarı kararı değildir. Hiçbir koşu seçilerek dışlanmaz; yeniden koşu kararı bu özette verilmez.", "",
           f"- Plan: bölüm `{p['bolum']}`, kapsam sahne `{p['kapsam']['sahne'] or 'tümü'}`, çift sayısı sınırı `{p['kapsam']['cift_sayisi'] or 'yok'}`; tohum `{p['tohum']}` "
           f"(`{p['sira_algoritmasi']['ad']}` v{p['sira_algoritmasi']['surum']}); araç sayısı {p['arac_sayisi']}; eşzamanlı yok",
           f"- Plan çifti: {len(p['ciftler'])}; planlanan koşu: {len(p['kosular'])}; biten çift: {biten_cift}; biten koşu: {len(sonlar)}",
           f"- Sonuçlar: tamamlandı {sayi['tamamlandi']}, tamamlanamadı {sayi['tamamlanamadi']} (bekle ≠ 0, COMPLETE yok), başlatılamadı {sayi['baslatilamadi']} "
           f"(teknik/ortam), kesildi {sayi['kesildi']} (teknik/ortam)",
           f"- Koşu ölçüm özeti yazılamayan koşu (`kosu_olcum_yok`): {olcum_yok}",
           f"- Ölçülen toplam koşu süresi (otomasyon adımı: `kosu_basi` → `kosu.sh durdur` sonrası): {sn(sure)} s",
           f"- RTF: {len(rtf)} koşu" + (f", en küçük {sn(min(rtf), 3)}, en büyük {sn(max(rtf), 3)}" if rtf else ""),
           f"- Hazırlık süresi (`hazirlik_s`): {len(haz)} koşu" + (f", en küçük {sn(min(haz))} s, en büyük {sn(max(haz))} s" if haz else ""),
           f"- Sıra dağılımı (kaydedilen): " + ", ".join(f"{k} {v}" for k, v in p["sira_dagilimi"].items()), "",
           "| Sıra | Çift | Sahne | Mod | Deneme | Koşu kimliği | Sonuç | bekle | kosu_olcum | bitiş durumu | hazırlık (s) | RTF | Uyarılar |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in p["kosular"]:
        d = sonlar.get((k["plan_sira"], k["deneme"]))
        if d is None:
            sat.append(f"| {k['plan_sira']} | {k['cift']} | {k['sahne_kimligi']} | {k['mod']} | {k['deneme']} | — | bekliyor | — | — | — | — | — | |")
            continue
        olc = d["kosu_olcum_durumu"] + (f": {d['kosu_olcum_neden']}" if d["kosu_olcum_neden"] else "")
        sat.append(f"| {k['plan_sira']} | {k['cift']} | {k['sahne_kimligi']} | {k['mod']} | {k['deneme']} | {d['kosu_kimligi'] or '—'} | {d['sonuc']}"
                   f"{' (' + d['neden'] + ')' if d['neden'] else ''} | {'—' if d['bekle_cikis'] is None else d['bekle_cikis']} | {olc.replace('|', '/')} | "
                   f"{d['bitis_durumu'] or '—'} | {sn(d['hazirlik_s'])} | {sn(d['rtf'], 3)} | {'; '.join(d['uyarilar']).replace('|', '/')} |")
    if oturum_sonu:
        s = oturum_sonu[-1]
        sat += ["", f"Son oturum: {s['durum']}" + (f" ({s['neden']})" if s["neden"] else "") + f"; bu oturumda koşulan {s['kosulan']}"]
    return "\n".join(sat) + "\n"


# --- Komut satırı ---
def secenek(argv, ad, varsayilan=None):
    """argv içinden `ad değer` çiftini çıkarıp değeri döndürür. Yoksa varsayılanı verir."""
    if ad in argv:
        i = argv.index(ad)
        if i + 1 >= len(argv):
            raise SystemExit(2)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return varsayilan


def ana(argv):
    """Alt komutu çalıştırır. Dönüş: çıkış kodu."""
    argv = list(argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__, file=sys.stderr)
        return 2 if not argv else 0
    alt = argv.pop(0)
    try:
        yap = secenek(argv, "--yapilandirma", os.environ.get("DENEY_ENV", DENEY_ENV))
        liste = secenek(argv, "--sahne-listesi", SAHNE_LISTESI)
        if alt == "uret":
            bolum = secenek(argv, "--bolum")
            sahne = secenek(argv, "--sahne")
            k = secenek(argv, "--cift-sayisi")
            cikti = secenek(argv, "--cikti")
            if bolum is None or argv:
                print(__doc__, file=sys.stderr)
                return 2
            if k is not None and not k.isdigit():
                raise PlanHatasi(f"--cift-sayisi pozitif tam sayı olmalı (bulunan: {k!r})")
            m = metin(plan_uret(yap, liste, bolum, sahne, int(k) if k is not None else None))
            if cikti is None:
                sys.stdout.write(m)
            else:
                with open(cikti + ".gecici", "w", encoding="utf-8") as f:
                    f.write(m)
                os.replace(cikti + ".gecici", cikti)
            return 0
        if alt == "dogrula":
            kok = secenek(argv, "--sahne-dosyalari")
            if len(argv) != 1:
                return 2
            d = plan_dogrula(argv[0], yap, liste, kok)
            print(f"(+) plan geçerli ve yeniden üretilenle bayt eşit: {len(d['ciftler'])} çift, {len(d['kosular'])} koşu; sıra dağılımı {d['sira_dagilimi']}"
                  + ("; sahne dosyalarının SHA-256'sı listedekiyle aynı" if kok else ""))
            return 0
        if alt == "kosular":
            if len(argv) != 1:
                return 2
            for k in json_oku(argv[0])["kosular"]:
                print(k["plan_sira"], k["cift"], k["sahne_kimligi"], k["mod"], k["deneme"])
            return 0
        if alt == "an":
            a = an()
            print(a["duvar_iso"], a["monotonik_ns"])
            return 0
        if alt == "kayit":
            if len(argv) < 2:
                return 2
            yol, olay = argv[0], argv[1]
            d = {"surum": 1, "tur": TUR_KAYIT, "olay": olay, "an": an()}
            for a in argv[2:]:
                anahtar, _, v = a.partition("=")
                d[anahtar] = deger(v)
            kayit_ekle(yol, yapilandirma(yap), d)
            return 0
        if alt == "kosu-sonu":
            plan = secenek(argv, "--plan")
            ps = secenek(argv, "--plan-sira")
            kok = secenek(argv, "--kosu-kok")
            kim = secenek(argv, "--kosu-kimligi")
            sonuc = secenek(argv, "--sonuc")
            if None in (plan, ps, kok, sonuc) or not argv or not ps.isdigit():
                return 2
            yol = argv.pop(0)
            d = kosu_sonu_uret(yol, plan, int(ps), kok, kim or None, sonuc, argv)
            kayit_ekle(yol, yapilandirma(yap), d)
            return 0
        if alt == "durum":
            if len(argv) != 1:
                return 2
            biten, acik = durum(argv[0])
            print("biten", *biten)
            if acik is not None:
                print("acik", acik["plan_sira"])
            return 0
        if alt == "ozet":
            md = secenek(argv, "--md")
            if len(argv) != 2:
                return 2
            m = ozet_uret(argv[0], argv[1])
            if md:
                with open(md + ".gecici", "w", encoding="utf-8") as f:
                    f.write(m)
                os.replace(md + ".gecici", md)
            sys.stdout.write(m)
            return 0
    except PlanHatasi as e:
        print(f"(-) {e}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
