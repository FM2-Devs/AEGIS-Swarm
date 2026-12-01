#!/usr/bin/env python3
"""Eğitim ve doğrulama görüntülerini ve etiketlerini üretir (sahne başına VERI_KARE_SAHNE kare, Ultralytics YOLO klasör
düzeni).

Nasıl çalışır:
  1. Sahne için belirlenimci bir poz planı kurulur (aşağıda).
  2. Çalışan Gazebo oturumunda (sahnenin dünya dosyası yüklü) veri kamerası çağrılır. Plandaki her pozda RGB karesi ve
     sınır kutusu kamerası kutuları alınır.
  3. Her kutuya, hedeflerin izdüşüm kutularıyla eşlenerek hedef kimliği atanır. Çok küçük kutular atılır
     (kenar kuralı, ETIKET_KUTU_MIN_PX). Görüntü, etiket ve kare eşleme kaydı yazılır.
  Etiketsiz kare kümeye girmez. Sınır kutusu iletisi gelmezse ya da RGB ile damgası uyuşmazsa poz en çok
  VERI_YENIDEN_CEKIM_MAKS kez yeniden çekilir. Yine olmazsa açık hata verilir ve sahnenin yarım dosyaları silinir.
  Veri kamerası, model/veri/etiket_uret.py içindeki kamera_sdf ile kurulur: RGB ve sınır kutusu algılayıcısı aynı
  gövdededir, kalibrasyondaki R ve t_m kullanılır, irtifa ROTA_IRTIFA_M'dir. Etiketler ETIKET_YONTEM ile üretilir.
  Test bölümü kullanılamaz (açık hata verilir).

Kullanım:
  model/veri/veri_uret.py plan <sahne_kimliği>
        Sahnenin poz planını yazdırır (Gazebo gerekmez).
  model/veri/veri_uret.py kamera
        Veri kamerası RGB algılayıcısı ile İHA kamerasını (model/veri/kamera_uret.py) alan alan karşılaştırır.
        Fark varsa çıkış 1 olur.
  model/veri/veri_uret.py uret --bolum egitim|dogrulama --sahne <kimlik> --cikti <klasör>
        Çalışan Gazebo oturumunda tek sahneyi üretir. Görüntü, etiket ve kare eşleme kaydını yazar, kümenin üst
        verisini ve SHA-256 listesini yeniler. Her çağrı tek sahnedir (her sahne ayrı Gazebo oturumudur,
        çok sahneli arayüz model/veri/veri_uret.sh'dir).
  model/veri/veri_uret.py dogrula <klasör> [--ozet <dosya.json>]
        Küme doğrulaması: sayılar, adlar, etiket satırları, eşleme kaydı (sozlesme_dogrula.py), üst veri ve SHA-256
        listesi denetlenir. Sayılar yazdırılır (--ozet ile JSON olarak da yazılır).
  model/veri/veri_uret.py karsilastir <klasör_a> <klasör_b>
        Yeniden üretim ölçütü: poz planı (eşleme kaydının plan ve etiket alanları) ve etiket dosyaları bayt eşit
        olmalıdır. Görüntü farkı (görüntü motorunun belirlenimsizliği) ölçüt değildir. Kare başına farklı piksel
        sayısı, oranı ve en büyük kanal farkı bilgi olarak yazılır.

Çıktı düzeni (<klasör>):
  <bölüm>/images/<sahne>_<kare 3 hane>.png RGB görüntü (CAM_WIDTH × CAM_HEIGHT) <bölüm>/labels/<sahne>_<kare 3 hane>.txt
  YOLO etiketi (hedefsiz kare boş dosyadır, satırlar sınıf no, x0, y0 sırasıyla) <bölüm>/kayit/<sahne>.jsonl kare eşleme
  kaydı (tur "veri_kare"): her etiket satırının hedef kimliği,
                                             kenar kuralıyla atılanlar, yeniden çekim
  veri_kumesi.json                           üst veri (tur "veri_kumesi"): sahne listesi, kod ve yapılandırma özetleri,
                                             kalibrasyon kimliği
  sha256.txt                                 bütün görüntü ve etiket dosyalarının SHA-256 listesi (sha256sum biçimi,
                                             göreli yol, sıralı)

Poz planı (belirlenimci, tohum "veri-<bölüm>-<sahne tohumu>"):
  Hedef merkezli kareler (VERI_HEDEF_MERKEZLI_KARE) VERI_HEDEF_MERKEZLI_TUR alt türlerine ayrılır.
    Orta ve kenar pozlarında sınıflar sırayla seçilir (insan, enkaz, ...) ve sınıfın hedefleri sırayla dolaşılır.
    Hedef azsa yeniden kullanılır, kayma tohumla farklıdır.
    Çift: iki hedefin 3B kutusu birlikte görüntüye sığan çiftlerdir (tür başına sırayla).
    Yaw tohumla VERI_YAW_DERECE listesinden seçilir.
  Tarama kareleri (VERI_TARAMA_KARE) VERI_TARAMA_SUTUN sütun × (VERI_TARAMA_KARE / sütun) satırlık düzenli bir
  ızgaradır.
    İlk ve son merkez, alan kenarından görüntü izinin yarısı kadar içeridedir (iz ROTA_IRTIFA_M ve kameradan
    hesaplanır). Izgaraya tohumla ortak bir kaydırma uygulanır (en çok aralığın ±1/4'ü). Sütunlar kuzey–güney
    yönündedir, yaw sütun sırasına göre VERI_YAW_DERECE değerleri arasında dönüşümlü seçilir.
  Yaw kayıtta PX4/NED çerçevesindedir (yaw_ned_derece: kuzeyden saat yönünde).
  Gazebo pozu ve izdüşüm yerel ENU yaw'ı (90 − yaw_ned) kullanır.
Çıkış: 0 başarılı, 1 hata, 2 kullanım hatası.
"""
import hashlib
import json
import math
import os
import random
import re
import sys
import time
import xml.etree.ElementTree as ET

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
sys.path.insert(0, os.path.join(KOK, "dunya", "uretim"))
import etiket_uret as EU  # noqa: E402
import sozlesme_dogrula as SD  # noqa: E402
import varlik_kur as VK  # noqa: E402

LISTE = os.path.join(KOK, "yapilandirma", "sahne_listesi.json")
SAHNE_KLASOR = os.path.join(KOK, ".generated", "sahneler")
BOLUMLER = ("egitim", "dogrulama")                          # test sahnelerinde kutu üretilmez
TOHUM_ONEK = "veri"
KAMERA_ADI = "veri_kamera"
KONU_ONEK = "veri"
KONU_RGB, KONU_KUTU = f"{KONU_ONEK}/rgb", f"{KONU_ONEK}/kutu"
ALT_TURLER = ("orta", "kenar", "cift")
KENARLAR = ("sag", "sol", "ust", "alt")
ORTA_KAYMA = 0.25                                           # orta: hedefin görüntü merkezinden kayması (yarı iz katı)
KENAR_KAYMA = 0.6                                           # kenar: hedef merkezinin kenardan kayması (yarı boy katı, + dışarı)
KENAR_DIGER = 0.3                                           # kenar: diğer eksende kayma (yarı iz katı)
TARAMA_KAYDIRMA = 0.25                                      # tarama ızgarasının ortak kaydırması (aralık katı)
GUNLUK = "gunluk"                                           # betiğin oturum günlükleri, kümeye ait değildir ve doğrulamada yok sayılır
KARE_BEKLE_SN = 30.0                                        # bir çekim denemesinde kare bekleme üst sınırı (gerçek sn)
KOD_DOSYALARI = ("model/veri/veri_uret.py", "model/veri/etiket_uret.py", "dunya/uretim/varlik_kur.py", "dunya/uretim/sahne_uret.py", "model/veri/kamera_uret.py",
                 "kosu/yardimci/sozlesme_dogrula.py")
YAPILANDIRMA_ANAHTARLARI = ("ROTA_IRTIFA_M", "CAM_WIDTH", "CAM_HEIGHT", "CAM_HFOV_DEG", "CAM_HFOV_RAD", "CAM_RATE_HZ", "CAM_CLIP_NEAR_M", "CAM_CLIP_FAR_M",
                            "KAL_KAMERA_KONUM_Z_M", "ALAN_MERKEZ_X_M", "ALAN_MERKEZ_Y_M", "ALAN_GENISLIK_M", "ALAN_YUKSEKLIK_M", "SIM_WORLD",
                            "MODEL_SINIFLAR", "ETIKET_YONTEM", "ETIKET_LABEL_DEGERLERI", "ETIKET_KUTU_MIN_PX")
AD_RE = re.compile(r"^(S-[A-Z]+-\d{4})_(\d{3})$")


def bilgi(m):
    print(f"(i) {m}", flush=True)


def sha256_dosya(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


# Yapılandırma
def _tam(env, k):
    try:
        v = int(env[k])
    except (KeyError, ValueError):
        raise ValueError(f"{k} tam sayı olmalı (deney.env)") from None
    return v


def veri_ayari(env=None):
    """VERI_* anahtarlarını okur: {kare, hedef_merkezli, tarama, alt_tur: {tür: sayı}, yaw_ned: [..], sutun, satir,
    yeniden_maks}. Tutarsızsa ValueError verir."""
    env = env if env is not None else VK.env_oku()
    kare, hm, ta = _tam(env, "VERI_KARE_SAHNE"), _tam(env, "VERI_HEDEF_MERKEZLI_KARE"), _tam(env, "VERI_TARAMA_KARE")
    if min(kare, hm, ta) < 0 or hm + ta != kare:
        raise ValueError(f"VERI_HEDEF_MERKEZLI_KARE + VERI_TARAMA_KARE = VERI_KARE_SAHNE olmalı ({hm} + {ta} ≠ {kare})")
    alt = {}
    for p in env.get("VERI_HEDEF_MERKEZLI_TUR", "").split():
        ad, _, n = p.partition(":")
        if ad not in ALT_TURLER or ad in alt or not n.isdigit():
            raise ValueError(f"VERI_HEDEF_MERKEZLI_TUR geçersiz öğe {p!r} (biçim tür:sayı, türler {', '.join(ALT_TURLER)})")
        alt[ad] = int(n)
    for ad in ALT_TURLER:
        alt.setdefault(ad, 0)
    if sum(alt.values()) != hm:
        raise ValueError(f"VERI_HEDEF_MERKEZLI_TUR toplamı VERI_HEDEF_MERKEZLI_KARE olmalı ({sum(alt.values())} ≠ {hm})")
    try:
        yaw = [float(x) for x in env.get("VERI_YAW_DERECE", "").split()]
    except ValueError:
        raise ValueError("VERI_YAW_DERECE sayı listesi olmalı") from None
    if not yaw or len(set(yaw)) != len(yaw) or not all(0 <= y < 360 for y in yaw):
        raise ValueError("VERI_YAW_DERECE boş olmayan, yinelenmeyen [0, 360) derece listesi olmalı")
    sutun = _tam(env, "VERI_TARAMA_SUTUN")
    if ta and (sutun < 1 or ta % sutun):
        raise ValueError(f"VERI_TARAMA_KARE ({ta}) VERI_TARAMA_SUTUN'a ({sutun}) tam bölünmeli")
    yeniden = _tam(env, "VERI_YENIDEN_CEKIM_MAKS")
    if yeniden < 0:
        raise ValueError("VERI_YENIDEN_CEKIM_MAKS ≥ 0 olmalı")
    return {"kare": kare, "hedef_merkezli": hm, "tarama": ta, "alt_tur": alt, "yaw_ned": yaw, "sutun": sutun,
            "satir": ta // sutun if sutun else 0, "yeniden_maks": yeniden}


def ned_enu(yaw_ned):
    """PX4/NED yaw'ını (kuzeyden saat yönünde) yerel ENU yaw'ına (+x'ten saat yönünün tersine) çevirir, derece [0,
    360)."""
    return (90.0 - yaw_ned) % 360.0


def alan_ayari(env):
    cx, cy = float(env["ALAN_MERKEZ_X_M"]), float(env["ALAN_MERKEZ_Y_M"])
    w, h = float(env["ALAN_GENISLIK_M"]), float(env["ALAN_YUKSEKLIK_M"])
    return cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2


def iz_yarilari(a):
    """Görüntü izinin yarıları (m): yw görüntü yatayı (gövde y), yh görüntü düşeyi (gövde x)."""
    yw = a["alt"] * math.tan(a["hfov"] / 2)
    return yw, yw * a["h"] / a["w"]


# Sahne listesi
def liste_oku(yol=LISTE):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def sahne_kaydi(liste, kimlik):
    for s in liste["sahneler"]:
        if s["kimlik"] == kimlik:
            return s
    raise ValueError(f"{kimlik}: sahne listesinde yok")


def sahne_yukle(kimlik, bolum=None, liste=None, klasor=SAHNE_KLASOR):
    """Sahne listesi kaydını ve sahne dosyasını yükler. Test bölümü reddedilir. Sahne ve dünya dosyasının SHA-256'sı
    listeyle aynı olmalıdır."""
    liste = liste if liste is not None else liste_oku()
    k = sahne_kaydi(liste, kimlik)
    if k["bolum"] not in BOLUMLER:
        raise ValueError(f"{kimlik}: '{k['bolum']}' bölümü veri üretiminde kullanılamaz (test sahnelerinde kutu üretilmez; yalnız {', '.join(BOLUMLER)})")
    if bolum is not None and k["bolum"] != bolum:
        raise ValueError(f"{kimlik}: sahne '{k['bolum']}' bölümünde, istenen bölüm '{bolum}'")
    yol = os.path.join(klasor, k["bolum"], kimlik + ".json")
    for uz, alan in ((".json", "sahne_sha256"), (".sdf", "dunya_sha256")):
        y = os.path.join(klasor, k["bolum"], kimlik + uz)
        if not os.path.isfile(y):
            raise ValueError(f"{kimlik}{uz} yok ({os.path.relpath(y, KOK)}; python3 dunya/uretim/sahne_listesi.py uret)")
        if sha256_dosya(y) != k[alan]:
            raise ValueError(f"{kimlik}{uz}: SHA-256 sahne listesindekiyle aynı değil")
    with open(yol, encoding="utf-8") as f:
        sahne = json.load(f)
    if sahne.get("tohum") != k["tohum"] or sahne.get("bolum") != k["bolum"]:
        raise ValueError(f"{kimlik}: sahne dosyasındaki tohum/bölüm listeyle aynı değil")
    return k, sahne


# Poz planı
def _govde_kaydir(hx, hy, dx, dy, yaw_enu):
    """Hedef, kameraya göre gövde çerçevesinde (dx ileri, dy sol) konumdaysa kamera gövdesinin dünya konumunu verir."""
    c, s = math.cos(math.radians(yaw_enu)), math.sin(math.radians(yaw_enu))
    return hx - (c * dx - s * dy), hy - (s * dx + c * dy)


def _tam_gorunur(a, kam, t, geo):
    r = EU.izdusum_kutusu(a, kam, t, geo)
    return not (r is None or r["oran"] < 1.0 or min(r["ham"][0], r["ham"][1]) < 1.0 or r["ham"][2] > a["w"] - 1 or r["ham"][3] > a["h"] - 1)


def poz_plani(a, v, sahne, geolar, bolum):
    """Belirlenimci poz listesi döndürür: [{no, poz_turu, alt_tur, sinif, hedefler, x, y, yaw_ned_derece,
    yaw_enu_derece, ...}]. İrtifa ROTA_IRTIFA_M'dir."""
    r = random.Random(f"{TOHUM_ONEK}-{bolum}-{sahne['tohum']}")
    yw, yh = iz_yarilari(a)
    siniflar = list(EU.SINIF_YOLO)
    H = {s: [t for t in sahne["hedefler"] if t["sinif"] == s] for s in siniflar}
    if not any(H.values()):
        raise ValueError(f"{sahne['sahne_kimligi']}: sahnede hedef yok")
    boy = {t["kimlik"]: max(geolar[t["kimlik"]]["taban_m"]) for t in sahne["hedefler"]}
    plan = []
    sayac = {}                                              # (alt tür, sınıf): kullanım sayısı, hedef dolaşımı için

    def ekle(poz_turu, alt_tur, sinif, hedefler, bx, by, yaw_ned, **ek):
        plan.append({"no": len(plan), "poz_turu": poz_turu, "alt_tur": alt_tur, "sinif": sinif, "hedefler": hedefler,
                     "x": round(bx, 3), "y": round(by, 3), "yaw_ned_derece": yaw_ned, "yaw_enu_derece": ned_enu(yaw_ned), **ek})

    def sinif_sec(i):
        s = siniflar[i % len(siniflar)]
        return s if H[s] else next(x for x in siniflar if H[x])

    def tek(alt_tur, i):
        s = sinif_sec(i)
        n = sayac.get((alt_tur, s), 0)
        sayac[(alt_tur, s)] = n + 1
        t = H[s][n % len(H[s])]
        yaw = r.choice(v["yaw_ned"])
        if alt_tur == "orta":
            dx, dy = r.uniform(-ORTA_KAYMA, ORTA_KAYMA) * yh, r.uniform(-ORTA_KAYMA, ORTA_KAYMA) * yw
            ek = {}
        else:
            kenar = KENARLAR[n % len(KENARLAR)]
            kayma, diger = r.uniform(-KENAR_KAYMA, KENAR_KAYMA), r.uniform(-KENAR_DIGER, KENAR_DIGER)
            yari = boy[t["kimlik"]] / 2
            # Gövde çerçevesinde hedefin kameraya göre konumu: görüntü yukarı gövde +x, görüntü sağ gövde −y yönündedir
            if kenar == "sag":
                dx, dy = diger * yh, -(yw + kayma * yari)
            elif kenar == "sol":
                dx, dy = diger * yh, yw + kayma * yari
            elif kenar == "ust":
                dx, dy = yh + kayma * yari, diger * yw
            else:
                dx, dy = -(yh + kayma * yari), diger * yw
            ek = {"kenar": kenar, "kayma": round(kayma, 4)}
        bx, by = _govde_kaydir(t["x"], t["y"], dx, dy, ned_enu(yaw))
        ekle("hedef_merkezli", alt_tur, s, [t["kimlik"]], bx, by, yaw, **ek)

    for i in range(v["alt_tur"]["orta"]):
        tek("orta", i)
    for i in range(v["alt_tur"]["kenar"]):
        tek("kenar", i)

    # Çift: iki hedefin 3B kutusu birlikte görüntüye sığan çiftler. Yaw tohumla seçilir, sığmazsa diğer izinli yaw'lar
    # denenir.
    ciftler = {}
    T = sahne["hedefler"]
    for i in range(len(T)):
        for j in range(i + 1, len(T)):
            p, q = T[i], T[j]
            if math.hypot(p["x"] - q["x"], p["y"] - q["y"]) > 2 * yw:
                continue
            mx, my = round((p["x"] + q["x"]) / 2, 3), round((p["y"] + q["y"]) / 2, 3)
            ilk = r.choice(v["yaw_ned"])
            for yaw in [ilk] + [y for y in v["yaw_ned"] if y != ilk]:
                kam = EU.kamera_donusumu(a, mx, my, ned_enu(yaw))
                if all(_tam_gorunur(a, kam, t, geolar[t["kimlik"]]) for t in (p, q)):
                    tur = "-".join(sorted((p["sinif"], q["sinif"])))
                    ciftler.setdefault(tur, []).append(([p["kimlik"], q["kimlik"]], mx, my, yaw))
                    break
    turler = sorted(ciftler)
    for t in turler:
        r.shuffle(ciftler[t])
    k = 0
    while k < v["alt_tur"]["cift"] and any(ciftler[t] for t in turler):
        for t in turler:
            if ciftler[t] and k < v["alt_tur"]["cift"]:
                h_, mx, my, yaw = ciftler[t].pop(0)
                ekle("hedef_merkezli", "cift", t, h_, mx, my, yaw)
                k += 1
    i = 0
    while k < v["alt_tur"]["cift"]:                          # sığan çift azsa kalan kareler sınıflar sırayla, orta ve kenar ikişer ikişer dönüşümlü doldurulur
        tek(("orta", "kenar")[(i // 2) % 2], i)
        i += 1
        k += 1

    # Tarama ızgarası
    x0, x1, y0, y1 = alan_ayari(a["env"])
    nc, nr = v["sutun"], v["satir"]

    def eksen(lo, hi, yari, n):
        if n == 1:
            return [(lo + hi) / 2], 0.0
        ara = (hi - lo - 2 * yari) / (n - 1)
        return [lo + yari + i * ara for i in range(n)], ara
    # Sütunlar kuzey–güney yönündedir: gövde ileri ±y, görüntü yatayı (yw) x ekseninde, görüntü düşeyi (yh) y ekseninde
    xs, ax = eksen(x0, x1, yw, nc)
    ys, ay = eksen(y0, y1, yh, nr)
    kx, ky = r.uniform(-TARAMA_KAYDIRMA, TARAMA_KAYDIRMA) * ax, r.uniform(-TARAMA_KAYDIRMA, TARAMA_KAYDIRMA) * ay
    for c in range(nc):
        yaw = v["yaw_ned"][c % len(v["yaw_ned"])]
        satirlar = range(nr) if c % 2 == 0 else range(nr - 1, -1, -1)
        for s_ in satirlar:
            ekle("tarama", "izgara", None, [], xs[c] + kx, ys[s_] + ky, yaw, sutun=c, satir=s_)
    if len(plan) != v["kare"]:
        raise ValueError(f"poz planı {len(plan)} kare, beklenen {v['kare']}")
    return plan


def plan_hazirla(kimlik, bolum=None, liste=None, klasor=SAHNE_KLASOR):
    a = EU.ayar()
    v = veri_ayari(a["env"])
    k, sahne = sahne_yukle(kimlik, bolum, liste, klasor)
    geolar = EU.hedef_geometrileri(sahne, VK.liste_oku(a["env"]))
    return a, v, k, sahne, geolar, poz_plani(a, v, sahne, geolar, k["bolum"])


# Kamera ayarlarının araç kamerasıyla karşılaştırması
def _poz(metin):
    return [float(x) for x in (metin or "0 0 0 0 0 0").split()]


def kamera_karsilastir(a=None):
    """[(alan, İHA kamerası, veri kamerası, aynı mı)] listesini üretir. İHA modeli (kamera_uret.model_sdf) ile veri
    kamerası (etiket_uret.kamera_sdf, RGB algılayıcı) karşılaştırılır. Algılayıcının gövdeye göre pozu İHA'da bağlantı
    pozudur (algılayıcı pozu yoktur), veri kamerasında algılayıcı pozudur (bağlantı gövde kökündedir)."""
    import kamera_uret as KU
    a = a if a is not None else EU.ayar()
    arac = ET.fromstring(KU.model_sdf(a["env"]).split("\n", 1)[1])
    veri = ET.fromstring(EU.kamera_sdf(a, KAMERA_ADI, 0.0, 0.0, 0.0, tur="kutu", konu_onek=KONU_ONEK).split("\n", 1)[1])
    s_a = arac.find(".//sensor[@type='camera']")
    s_v = veri.find(".//sensor[@type='camera']")
    satir = []

    def ekle(ad, x, y, ayni=None):
        satir.append((ad, x, y, (x == y) if ayni is None else ayni))
    ekle("algılayıcı türü", s_a.get("type"), s_v.get("type"))
    for k in ("always_on", "update_rate", "visualize"):
        ekle(k, (s_a.findtext(k) or "").strip(), (s_v.findtext(k) or "").strip())
    c_a, c_v = s_a.find("camera"), s_v.find("camera")
    yollar = sorted({e.tag if p is None else f"{p}/{e.tag}" for p, e in _alt_ogeler(c_a)} | {e.tag if p is None else f"{p}/{e.tag}" for p, e in _alt_ogeler(c_v)})
    for y in yollar:
        ea, ev = c_a.find(y), c_v.find(y)
        ta = None if ea is None else ("" if len(ea) else (ea.text or "").strip())
        tv = None if ev is None else ("" if len(ev) else (ev.text or "").strip())
        ekle(f"camera/{y}", ta, tv)
    for k in ("noise", "distortion", "lens"):
        if c_a.find(f".//{k}") is None and c_v.find(f".//{k}") is None:
            ekle(f"camera/{k}", "yok", "yok")
    link_poz = _poz(arac.find(f".//link[@name='{a['env']['KAMERA_LINK']}']").findtext("pose"))
    alg_poz_a = _poz(s_a.findtext("pose"))
    alg_poz_v = _poz(s_v.findtext("pose"))
    pa = [round(x + y, 9) for x, y in zip(link_poz, alg_poz_a)] if not any(alg_poz_a) else None
    pv = [round(x, 9) for x in alg_poz_v]
    ekle("algılayıcı pozu (gövdeye göre, x y z r p y)", " ".join(f"{x:g}" for x in (pa or [])), " ".join(f"{x:g}" for x in pv),
         pa is not None and all(abs(x - y) < 1e-9 for x, y in zip(pa, pv)))
    return satir


def _alt_ogeler(e, onek=None):
    for c in e:
        yield onek, c
        yield from _alt_ogeler(c, c.tag if onek is None else f"{onek}/{c.tag}")


def komut_kamera():
    satir = kamera_karsilastir()
    print("| Alan | Araç kamerası (kamera_uret.py) | Veri kamerası (etiket_uret.kamera_sdf) | Aynı |")
    print("|---|---|---|---|")
    for ad, x, y, ayni in satir:
        print(f"| {ad} | {x if x is not None else '—'} | {y if y is not None else '—'} | {'evet' if ayni else 'HAYIR'} |")
    fark = [s[0] for s in satir if not s[3]]
    if fark:
        print(f"SONUC kaldi veri_kamera | araç ve veri kamerası farklı: {', '.join(fark)}", flush=True)
        return 1
    print(f"SONUC gecti veri_kamera | {len(satir)} alanın hepsi aynı", flush=True)
    return 0


# Kare etiketi ve hedef kimliği eşlemesi
def _sira(x):
    return (EU.SINIF_YOLO[x["sinif"]], x["kutu"][0], x["kutu"][1], x["kutu"][2], x["kutu"][3])


def kare_etiketleri(kk, izd, min_px):
    """Sınır kutusu kamerası kutularından (sınıflı) (etiket satırları, atılanlar) üretir. Her kutuya, izdüşüm kutusuyla
    (aynı sınıf, en büyük IoU) hedef kimliği atanır. Satırlar belirlenimci sıradadır (sınıf no, x0, y0, x1, y1).
    Eşleşmeyen kutu ValueError verir, kimliksiz satır yazılmaz."""
    secilen = [x for x in kk if x["sinif"]]
    esl, _, eslesmeyen = EU.esle(izd, secilen)
    if eslesmeyen:
        raise ValueError(f"{len(eslesmeyen)} kutu hiçbir hedefin izdüşümüyle eşleşmedi: {[x['kutu'] for x in eslesmeyen]}")
    kimlikli = sorted(({"sinif": k["sinif"], "kutu": k["kutu"], "hedef_kimligi": p["kimlik"]} for p, k, _ in esl), key=_sira)
    if len({x["hedef_kimligi"] for x in kimlikli}) != len(kimlikli):
        raise ValueError("bir hedefe birden çok kutu eşlendi")
    kalan, atilan = EU.min_kenar_suz(kimlikli, min_px)
    return kalan, atilan


def kare_kaydi(bolum, sahne_kimligi, p, a, ns, kalan, atilan, yeniden, sure):
    return {"surum": 1, "tur": "veri_kare", "bolum": bolum, "sahne_kimligi": sahne_kimligi, "kare_no": p["no"],
            "dosya_adi": dosya_adi(sahne_kimligi, p["no"]), "poz_turu": p["poz_turu"], "alt_tur": p["alt_tur"],
            "x_m": p["x"], "y_m": p["y"], "yaw_ned_derece": p["yaw_ned_derece"], "irtifa_m": a["alt"], "sim_damga_ns": ns,
            "plan_hedefleri": p["hedefler"],
            "etiketler": [{"satir": i + 1, "hedef_kimligi": x["hedef_kimligi"], "sinif": x["sinif"], "sinif_no": EU.SINIF_YOLO[x["sinif"]],
                           "kutu_px": x["kutu"]} for i, x in enumerate(kalan)],
            "atilan": [{"hedef_kimligi": x["hedef_kimligi"], "sinif": x["sinif"], "kutu_px": x["kutu"]} for x in atilan],
            "yeniden_cekim": yeniden, "sure_sn": round(sure, 3)}


def dosya_adi(sahne_kimligi, no):
    return f"{sahne_kimligi}_{no:03d}"


# Küme üst verisi ve SHA-256 listesi
def kume_dosyalari(klasor):
    """Görüntü ve etiket dosyaları (göreli yol, sıralı)."""
    out = []
    for b in BOLUMLER:
        for alt, uz in (("images", ".png"), ("labels", ".txt")):
            d = os.path.join(klasor, b, alt)
            if os.path.isdir(d):
                out += [f"{b}/{alt}/{f}" for f in os.listdir(d) if f.endswith(uz)]
    return sorted(out)


def kume_sahneleri(klasor):
    out = {}
    for b in BOLUMLER:
        d = os.path.join(klasor, b, "kayit")
        if os.path.isdir(d):
            s = sorted(f[:-6] for f in os.listdir(d) if f.endswith(".jsonl"))
            if s:
                out[b] = s
    return out


def ust_veri_yaz(klasor, a, v):
    """sha256.txt ve veri_kumesi.json dosyalarını kümedeki bütün dosyalardan üretir. Zaman damgası yoktur, aynı küme
    aynı baytları verir."""
    satir = [f"{sha256_dosya(os.path.join(klasor, y))}  {y}\n" for y in kume_dosyalari(klasor)]
    with open(os.path.join(klasor, "sha256.txt.tmp"), "w", encoding="utf-8") as f:
        f.writelines(satir)
    os.replace(os.path.join(klasor, "sha256.txt.tmp"), os.path.join(klasor, "sha256.txt"))
    env = a["env"]
    yap = {k: env[k] for k in sorted(set(YAPILANDIRMA_ANAHTARLARI) | {k for k in env if k.startswith("VERI_")})}
    sahneler = kume_sahneleri(klasor)
    d = {"surum": 1, "tur": "veri_kumesi",
         "bolumler": {b: {"sahneler": s, "kare": len(s) * v["kare"]} for b, s in sahneler.items()},
         "siniflar": list(EU.SINIF_YOLO), "etiket_yontemi": EU.ETIKET["yontem"], "kalibrasyon_kimligi": a["kalibrasyon_kimligi"],
         "kalibrasyon_sha256": sha256_dosya(EU.KALIBRASYON), "sahne_listesi_sha256": sha256_dosya(LISTE),
         "varlik_listesi_sha256": sha256_dosya(VK.yollar(env)[0]), "surumler_sha256": sha256_dosya(os.path.join(KOK, "kurulum", "surumler", "versions.env")),
         "kod_sha256": {y: sha256_dosya(os.path.join(KOK, y)) for y in KOD_DOSYALARI},
         "yapilandirma": yap, "yapilandirma_sha256": hashlib.sha256("".join(f"{k}={x}\n" for k, x in yap.items()).encode()).hexdigest(),
         "sha256_listesi": "sha256.txt", "sha256_listesi_sha256": sha256_dosya(os.path.join(klasor, "sha256.txt"))}
    with open(os.path.join(klasor, "veri_kumesi.json.tmp"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(os.path.join(klasor, "veri_kumesi.json.tmp"), os.path.join(klasor, "veri_kumesi.json"))
    return d


def sahne_dosyalarini_sil(klasor, bolum, kimlik):
    n = 0
    for alt, uz in (("images", ".png"), ("labels", ".txt")):
        d = os.path.join(klasor, bolum, alt)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.startswith(kimlik + "_") and f.endswith(uz):
                    os.remove(os.path.join(d, f))
                    n += 1
    for y in (os.path.join(klasor, bolum, "kayit", kimlik + ".jsonl"), os.path.join(klasor, bolum, "kayit", kimlik + ".jsonl.tmp")):
        if os.path.exists(y):
            os.remove(y)
    return n


# Komutlar
def komut_plan(kimlik):
    a, v, k, sahne, geolar, plan = plan_hazirla(kimlik)
    for p in plan:
        print(json.dumps(p, ensure_ascii=False))
    say = {}
    for p in plan:
        anahtar = f"{p['poz_turu']}/{p['alt_tur']}" + (f"/{p['sinif']}" if p["sinif"] else "")
        say[anahtar] = say.get(anahtar, 0) + 1
    bilgi(f"{kimlik} ({k['bolum']}, tohum {k['tohum']}): {len(plan)} poz; " + ", ".join(f"{x} {n}" for x, n in sorted(say.items())))
    return 0


def _cek(b, p, periyot_ns):
    """Tek çekim denemesi: poz uygulanır, poz sonrası ilk ortak (RGB ve sınır kutusu) damga beklenir.
    Döndürür: (damga, None) ya da (None, neden)."""
    tk = time.monotonic()
    b.poz(KAMERA_ADI, p["x"], p["y"], p["yaw_enu_derece"])
    esik = b.saat() + periyot_ns // 2                       # poz uygulandıktan sonraki saat artı yarım periyot, böylece eski pozdan kare alınmaz
    while time.monotonic() - tk < KARE_BEKLE_SN:
        ns = b.ortak_damga(esik, [KONU_RGB, KONU_KUTU])
        if ns is not None:
            return ns, None
        if b.ortak_damga(esik + 2 * periyot_ns, [KONU_RGB]) is not None:
            return None, "sınır kutusu iletisi gelmedi ya da RGB damgasıyla uyuşmadı"
        time.sleep(0.01)
    return None, f"{KARE_BEKLE_SN:g} sn içinde kare alınamadı"


def komut_uret(bolum, kimlik, klasor):
    from PIL import Image
    if bolum not in BOLUMLER:
        raise ValueError(f"bölüm '{bolum}' kullanılamaz (yalnız {', '.join(BOLUMLER)}; test sahnelerinde kutu üretilmez)")
    a, v, k, sahne, geolar, plan = plan_hazirla(kimlik, bolum)
    fark = [s[0] for s in kamera_karsilastir(a) if not s[3]]
    if fark:
        raise ValueError(f"veri kamerası araç kamerasıyla aynı değil: {', '.join(fark)}")
    for alt in ("images", "labels", "kayit"):
        os.makedirs(os.path.join(klasor, bolum, alt), exist_ok=True)
    silinen = sahne_dosyalarini_sil(klasor, bolum, kimlik)
    if silinen:
        bilgi(f"{kimlik}: önceki {silinen} dosya silindi (yeniden üretim)")
    b = EU.Baglanti(a, {KONU_RGB: "rgb", KONU_KUTU: "kutu"})
    t0 = time.monotonic()
    while b.saat() is None and time.monotonic() - t0 < 60:
        time.sleep(0.1)
    if b.saat() is None:
        print(f"SONUC kaldi veri_uret | {kimlik}: simülasyon saati alınamadı", flush=True)
        return 1
    sdf_yolu = os.path.join(klasor, bolum, "kayit", f".{kimlik}_kamera.sdf")
    with open(sdf_yolu, "w", encoding="utf-8") as f:
        f.write(EU.kamera_sdf(a, KAMERA_ADI, plan[0]["x"], plan[0]["y"], plan[0]["yaw_enu_derece"], tur="kutu", konu_onek=KONU_ONEK))
    b.cagir(sdf_yolu)
    t_cagir = time.monotonic()
    while b.ortak_damga(-1, [KONU_RGB, KONU_KUTU]) is None and time.monotonic() - t_cagir < 180:
        time.sleep(0.1)
    os.remove(sdf_yolu)
    if b.ortak_damga(-1, [KONU_RGB, KONU_KUTU]) is None:
        print(f"SONUC kaldi veri_uret | {kimlik}: veri kamerasından 180 sn içinde kare alınamadı", flush=True)
        return 1
    ilk_kare_sn = time.monotonic() - t_cagir
    bilgi(f"{kimlik}: veri kamerası çağrıldı; ilk ortak kare {ilk_kare_sn:.1f} sn")
    periyot_ns = int(round(1e9 / a["hz"]))
    kayit_tmp = os.path.join(klasor, bolum, "kayit", kimlik + ".jsonl.tmp")
    t_bas = time.monotonic()
    yeniden_top = 0
    try:
        with open(kayit_tmp, "w", encoding="utf-8") as kayit:
            for p in plan:
                tk = time.monotonic()
                yeniden, ns, neden = 0, None, None
                while True:
                    ns, neden = _cek(b, p, periyot_ns)
                    if ns is not None:
                        break
                    if yeniden >= v["yeniden_maks"]:
                        raise RuntimeError(f"kare {p['no']}: {neden}; {yeniden} yeniden çekim sonrası da etiketli kare yok")
                    yeniden += 1
                    print(f"(!) {kimlik} kare {p['no']}: {neden}; yeniden çekim {yeniden}/{v['yeniden_maks']}", flush=True)
                yeniden_top += yeniden
                m_rgb, m_kutu = b.al(KONU_RGB, ns), b.al(KONU_KUTU, ns)
                izd = EU.izdusum_kutulari(a, EU.kamera_donusumu(a, p["x"], p["y"], p["yaw_enu_derece"]), sahne, geolar)
                try:
                    kalan, atilan = kare_etiketleri(EU.kamera_kutulari(m_kutu), izd, EU.ETIKET["min_px"])
                except ValueError as e:
                    raise RuntimeError(f"kare {p['no']}: {e}") from None
                ad = dosya_adi(kimlik, p["no"])
                Image.fromarray(EU.goruntu(m_rgb).copy()).save(os.path.join(klasor, bolum, "images", ad + ".png"))
                EU.yolo_yaz(os.path.join(klasor, bolum, "labels", ad + ".txt"), [(x["sinif"], x["kutu"]) for x in kalan], a["w"], a["h"])
                kayit.write(json.dumps(kare_kaydi(bolum, kimlik, p, a, ns, kalan, atilan, yeniden, time.monotonic() - tk), ensure_ascii=False) + "\n")
                kayit.flush()
                b.temizle(ns)
    except RuntimeError as e:
        n = sahne_dosyalarini_sil(klasor, bolum, kimlik)
        print(f"SONUC kaldi veri_uret | {kimlik}: {e}; sahnenin yarım {n} dosyası silindi", flush=True)
        return 1
    os.replace(kayit_tmp, os.path.join(klasor, bolum, "kayit", kimlik + ".jsonl"))
    ust_veri_yaz(klasor, a, v)
    toplam = time.monotonic() - t_bas
    print(f"SONUC gecti veri_uret | {kimlik}: {len(plan)} kare, {toplam:.1f} sn (kare başına {toplam / len(plan):.2f} sn), yeniden çekim {yeniden_top}; "
          f"ilk kare {ilk_kare_sn:.1f} sn", flush=True)
    return 0


def png_boyutu(yol):
    with open(yol, "rb") as f:
        b = f.read(24)
    if b[:8] != b"\x89PNG\r\n\x1a\n" or b[12:16] != b"IHDR":
        return None
    return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")


def _dagilim(v):
    if not v:
        return {"n": 0}
    s = sorted(v)
    return {"n": len(s), "min": s[0], "medyan": s[len(s) // 2], "ort": round(sum(s) / len(s), 4), "max": s[-1]}


def komut_dogrula(klasor, ozet_yolu=None):
    a = EU.ayar()
    v = veri_ayari(a["env"])
    c = SD.Yapilandirma(SD.yapilandirma_yukle(os.path.join(KOK, "yapilandirma", "deney.env")))
    hata = []
    for b in os.listdir(klasor):
        if os.path.isdir(os.path.join(klasor, b)) and b not in BOLUMLER + (GUNLUK,):
            hata.append(f"{b}/: bilinmeyen bölüm klasörü (yalnız {', '.join(BOLUMLER)}; test bölümü kullanılamaz)")
    ust = os.path.join(klasor, "veri_kumesi.json")
    try:
        with open(ust, encoding="utf-8") as f:
            uv = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"SONUC kaldi veri_dogrula | veri_kumesi.json okunamadı: {e}", flush=True)
        return 1
    hata += [f"veri_kumesi.json: {x}" for x in SD.dogrula_veri_kumesi(c, uv)]
    sahneler = kume_sahneleri(klasor)
    if not sahneler:
        hata.append("kümede sahne yok")
    ist = {"sahne": {}, "kare": 0, "kutu": {s: 0 for s in EU.SINIF_YOLO}, "atilan": 0, "yeniden_cekim": 0, "yeniden_cekilen_kare": 0,
           "kare_basina_kutu": {s: {} for s in EU.SINIF_YOLO}, "hedefsiz": {}, "sure_sn": []}
    beklenen_dosya = set()
    for b, liste in sahneler.items():
        if {k: x["sahneler"] for k, x in uv.get("bolumler", {}).items()}.get(b) != liste:
            hata.append(f"veri_kumesi.json: bolumler.{b}.sahneler kümedeki kayıtlarla aynı değil")
        for s in liste:
            yol = os.path.join(klasor, b, "kayit", s + ".jsonl")
            with open(yol, encoding="utf-8") as f:
                satirlar = f.read().split("\n")
            if satirlar and satirlar[-1] == "":
                satirlar.pop()
            h = SD.dogrula_veri_kare_dosyasi(c, satirlar)
            hata += [f"{b}/kayit/{s}.jsonl: {x}" for x in h]
            if h:
                continue
            kayitlar = [json.loads(x) for x in satirlar]
            if len(kayitlar) != v["kare"] or [d["kare_no"] for d in kayitlar] != list(range(v["kare"])):
                hata.append(f"{b}/kayit/{s}.jsonl: {v['kare']} kare (0…{v['kare'] - 1}) olmalı (bulunan {len(kayitlar)})")
            if any(d["sahne_kimligi"] != s or d["bolum"] != b for d in kayitlar):
                hata.append(f"{b}/kayit/{s}.jsonl: kayıtların sahne/bölümü dosya adı ve klasörle aynı olmalı")
            tur_say = {}
            for d in kayitlar:
                tur_say[d["poz_turu"]] = tur_say.get(d["poz_turu"], 0) + 1
                alt = f"{d['poz_turu']}/{d['alt_tur']}"
                tur_say[alt] = tur_say.get(alt, 0) + 1
            if tur_say.get("hedef_merkezli", 0) != v["hedef_merkezli"] or tur_say.get("tarama", 0) != v["tarama"]:
                hata.append(f"{b}/kayit/{s}.jsonl: poz türü sayıları hedef_merkezli {v['hedef_merkezli']}, tarama {v['tarama']} olmalı ({tur_say})")
            ist["sahne"][s] = {"bolum": b, "poz_turu": dict(sorted(tur_say.items()))}
            for d in kayitlar:
                ad = d["dosya_adi"]
                beklenen_dosya |= {f"{b}/images/{ad}.png", f"{b}/labels/{ad}.txt"}
                png = os.path.join(klasor, b, "images", ad + ".png")
                txt = os.path.join(klasor, b, "labels", ad + ".txt")
                if not os.path.isfile(png) or not os.path.isfile(txt):
                    hata.append(f"{ad}: görüntü ya da etiket dosyası yok")
                    continue
                if png_boyutu(png) != (a["w"], a["h"]):
                    hata.append(f"{ad}.png: {a['w']}×{a['h']} PNG olmalı (bulunan {png_boyutu(png)})")
                try:
                    etk = EU.yolo_dosya_oku(txt, a["w"], a["h"])
                except ValueError as e:
                    hata.append(f"{ad}.txt: {e}")
                    continue
                if len(etk) != len(d["etiketler"]):
                    hata.append(f"{ad}.txt: {len(etk)} satır, kayıtta {len(d['etiketler'])} etiket")
                else:
                    for (sinif, k), e in zip(etk, d["etiketler"]):
                        if sinif != e["sinif"] or any(abs(x - y) > 0.01 for x, y in zip(k, e["kutu_px"])):   # 6 ondalık yuvarlama 0,01 px'ten çok küçüktür
                            hata.append(f"{ad}.txt: satır {e['satir']} kayıttaki kutuyla/sınıfla aynı değil")
                ist["kare"] += 1
                for sn in EU.SINIF_YOLO:
                    n = sum(1 for e in d["etiketler"] if e["sinif"] == sn)
                    ist["kutu"][sn] += n
                    ist["kare_basina_kutu"][sn][n] = ist["kare_basina_kutu"][sn].get(n, 0) + 1
                hz = ist["hedefsiz"].setdefault(d["poz_turu"], {"kare": 0, "hedefsiz": 0})
                hz["kare"] += 1
                hz["hedefsiz"] += int(not d["etiketler"])
                ist["atilan"] += len(d["atilan"])
                ist["yeniden_cekim"] += d["yeniden_cekim"]
                ist["yeniden_cekilen_kare"] += int(d["yeniden_cekim"] > 0)
                ist["sure_sn"].append(d["sure_sn"])
    dosyalar = set(kume_dosyalari(klasor))
    if dosyalar != beklenen_dosya:
        hata.append(f"kayıtta olmayan dosya {len(dosyalar - beklenen_dosya)}, kayıtta olup bulunmayan {len(beklenen_dosya - dosyalar)}")
    try:
        with open(os.path.join(klasor, "sha256.txt"), encoding="utf-8") as f:
            sha = [ln.rstrip("\n").split("  ", 1) for ln in f if ln.strip()]
    except OSError as e:
        sha = []
        hata.append(f"sha256.txt okunamadı: {e}")
    if [y for _, y in sha] != sorted(dosyalar):
        hata.append("sha256.txt: dosya listesi kümedeki görüntü + etiket dosyalarıyla (sıralı) aynı değil")
    yanlis = [y for h_, y in sha if os.path.isfile(os.path.join(klasor, y)) and sha256_dosya(os.path.join(klasor, y)) != h_]
    if yanlis:
        hata.append(f"sha256.txt: {len(yanlis)} dosyanın SHA-256'sı uyuşmuyor (ilk: {yanlis[0]})")
    if os.path.isfile(os.path.join(klasor, "sha256.txt")) and uv.get("sha256_listesi_sha256") != sha256_dosya(os.path.join(klasor, "sha256.txt")):
        hata.append("veri_kumesi.json: sha256_listesi_sha256 sha256.txt ile uyuşmuyor")
    for x in hata[:50]:
        print(f"(-) {x}", flush=True)
    sure = ist.pop("sure_sn")
    ist["sure_sn"] = _dagilim(sure)
    ist["hedefsiz_oran"] = {k: round(x["hedefsiz"] / x["kare"], 4) for k, x in ist["hedefsiz"].items() if x["kare"]}
    ist["kare_basina_kutu"] = {s: dict(sorted(x.items())) for s, x in ist["kare_basina_kutu"].items()}
    print(json.dumps(ist, ensure_ascii=False), flush=True)
    if ozet_yolu:
        with open(ozet_yolu, "w", encoding="utf-8") as f:
            json.dump(ist, f, ensure_ascii=False, indent=1)
    if hata:
        print(f"SONUC kaldi veri_dogrula | {len(hata)} hata", flush=True)
        return 1
    print(f"SONUC gecti veri_dogrula | {len(sahneler)} bölüm, {sum(len(x) for x in sahneler.values())} sahne, {ist['kare']} kare; kutu "
          + ", ".join(f"{s} {n}" for s, n in ist["kutu"].items()) + f"; etiket eleme kuralıyla atılan {ist['atilan']}; yeniden çekim {ist['yeniden_cekim']}", flush=True)
    return 0


PLAN_ALANLARI = ("bolum", "sahne_kimligi", "kare_no", "dosya_adi", "poz_turu", "alt_tur", "x_m", "y_m", "yaw_ned_derece", "irtifa_m", "plan_hedefleri",
                 "etiketler", "atilan")                          # yeniden üretimde aynı olmalı (damga, yeniden çekim ve süre hariç)


def kayitlari_oku(k):
    out = {}
    for b, liste in kume_sahneleri(k).items():
        for s in liste:
            with open(os.path.join(k, b, "kayit", s + ".jsonl"), encoding="utf-8") as f:
                for ln in f:
                    if ln.strip():
                        d = json.loads(ln)
                        out[f"{b}/{d['dosya_adi']}"] = d
    return out


def piksel_farki(y1, y2):
    """İki PNG'yi karşılaştırır ve (farklı piksel sayısı, toplam piksel, en büyük kanal farkı) döndürür."""
    import numpy as np
    from PIL import Image
    x1 = np.asarray(Image.open(y1)).astype(int)
    x2 = np.asarray(Image.open(y2)).astype(int)
    if x1.shape != x2.shape:
        return x1.shape[0] * x1.shape[1], x1.shape[0] * x1.shape[1], 255
    d = np.abs(x1 - x2)
    return int((d > 0).any(axis=2).sum()), x1.shape[0] * x1.shape[1], int(d.max())


def komut_karsilastir(k1, k2):
    """Yeniden üretim ölçütü: poz planı (eşleme kaydının plan ve etiket alanları) ve etiket dosyaları bayt eşit
    olmalıdır. Görüntü farkı (görüntü motorunun belirlenimsizliği) geçme ya da kalma koşulu değildir, her durumda bilgi
    olarak yazılır."""
    def oku(k):
        with open(os.path.join(k, "sha256.txt"), encoding="utf-8") as f:
            return dict(reversed(ln.rstrip("\n").split("  ", 1)) for ln in f if ln.strip())
    s1, s2 = oku(k1), oku(k2)
    ortak = sorted(set(s1) & set(s2))
    eksik = sorted(set(s1) ^ set(s2))
    etiket = [y for y in ortak if y.endswith(".txt")]
    etiket_fark = [y for y in etiket if s1[y] != s2[y]]
    png = [y for y in ortak if y.endswith(".png")]
    r1, r2 = kayitlari_oku(k1), kayitlari_oku(k2)
    plan_eksik = sorted(set(r1) ^ set(r2))
    plan_fark = [x for x in sorted(set(r1) & set(r2)) if any(r1[x][a] != r2[x][a] for a in PLAN_ALANLARI)]
    farkli, toplam_px, en_buyuk = [], 0, 0
    for y in png:
        if s1[y] == s2[y]:
            continue
        n, t, m = piksel_farki(os.path.join(k1, y), os.path.join(k2, y))
        farkli.append((n / t, n, m, y))
        toplam_px += n
        en_buyuk = max(en_buyuk, m)
    for oran, n, m, y in farkli:
        print(f"(i) {y}: farklı piksel {n} (oran {oran:.6f}), en büyük kanal farkı {m}", flush=True)
    en_kotu = max(farkli) if farkli else None
    print(f"(i) görüntü farkı (bilgi; ölçüt değil): {len(png) - len(farkli)}/{len(png)} PNG bayt eşit, {len(farkli)} farklı; farklı piksel toplamı {toplam_px}; "
          f"kare başına en büyük farklı piksel oranı {en_kotu[0] if en_kotu else 0:.6f}"
          + (f" ({en_kotu[3]}, {en_kotu[1]} piksel)" if en_kotu else "") + f"; en büyük kanal farkı {en_buyuk}", flush=True)
    sorun = []
    if not ortak:
        sorun.append("ortak dosya yok")
    if eksik:
        sorun.append(f"yalnız birinde bulunan dosya {len(eksik)}")
    if etiket_fark:
        sorun.append(f"etiket dosyası farklı {len(etiket_fark)}/{len(etiket)} (ilk: {etiket_fark[0]})")
    if plan_eksik or plan_fark or not r1:
        sorun.append(f"poz planı/eşleme kaydı farklı {len(plan_fark)}, yalnız birinde {len(plan_eksik)}")
    if sorun:
        print("SONUC kaldi veri_karsilastir | " + "; ".join(sorun), flush=True)
        return 1
    print(f"SONUC gecti veri_karsilastir | {len(etiket)} etiket dosyası bayt eşit, {len(r1)} karenin poz planı ve etiket kaydı aynı; görüntü "
          f"{len(png) - len(farkli)}/{len(png)} bayt eşit ({len(farkli)} farklı, bilgi)", flush=True)
    return 0


def main(argv):
    try:
        if len(argv) == 2 and argv[0] == "plan":
            return komut_plan(argv[1])
        if len(argv) == 1 and argv[0] == "kamera":
            return komut_kamera()
        if argv and argv[0] == "uret":
            ops = {}
            i = 1
            while i < len(argv):
                if argv[i] in ("--bolum", "--sahne", "--cikti") and i + 1 < len(argv) and argv[i] not in ops:
                    ops[argv[i]] = argv[i + 1]
                    i += 2
                else:
                    ops = None
                    break
            if ops is not None and len(ops) == 3:
                return komut_uret(ops["--bolum"], ops["--sahne"], os.path.abspath(ops["--cikti"]))
        if len(argv) in (2, 4) and argv[0] == "dogrula" and (len(argv) == 2 or argv[2] == "--ozet"):
            return komut_dogrula(os.path.abspath(argv[1]), argv[3] if len(argv) == 4 else None)
        if len(argv) == 3 and argv[0] == "karsilastir":
            return komut_karsilastir(os.path.abspath(argv[1]), os.path.abspath(argv[2]))
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        print(f"(-) {argv[0]}: {e}", flush=True)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
