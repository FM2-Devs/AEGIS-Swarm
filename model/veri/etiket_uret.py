#!/usr/bin/env python3
"""Görünür görüntü kutusu etiketlerini üretir: Gazebo sınır kutusu kamerası ve hedef sınır kutusu izdüşümü.

Etiket yöntemleri:
  kamera   Gazebo `boundingbox_camera` algılayıcısı kullanılır, `box_type` 2d'dir (görünür kutu: hedefin görünen
           piksellerinin en dar kutusu). Hedef modelleri Label sistemiyle sınıf etiketi taşır
           (dunya/uretim/varlik_kur.py, ETIKET_LABEL_DEGERLERI). Arka plan etiketsizdir ve kutu almaz.
  izdusum  Hedef modelinin 3B sınır kutusunun 8 köşesi görüntüye izdüşürülür, köşelerin en dar kutusu görüntü
           çerçevesine kırpılır. Kutu boyutları varlık listesindeki geometriden (taban × yükseklik, ölçek dahil),
           konum ve yönelim sahneden, taban yüksekliği sahne üreticisindeki NESNE_Z_M değerinden alınır.
           İzdüşüm kalibrasyonla (yapilandirma/kamera_kalibrasyon.json) ve kamera pozuyla yapılır.
           Örtülme denetlenmez, çünkü sahne kuralı hedeflerin örtülmemesini sağlar.
  bolutleme (yalnız referans) Gazebo `segmentation` algılayıcısı (panoptic): hedef piksellerinin en dar kutusu.
           Diğer yöntemlerin ne kadar sıkı kutu verdiğini ölçmek için kullanılır.
Kullanılan yöntem ETIKET_YONTEM = kamera'dır. Kenar kuralı: görünen her hedef çerçeveye kırpılmış kutuyla etiketlenir,
en küçük kenarı ETIKET_KUTU_MIN_PX'ten küçük kutu atılır, kare atılmaz. İzdüşüm yalnız yedek olarak kodda durur.

Pilot kamera: RGB, sınır kutusu ve bölütleme algılayıcıları aynı gövdededir. Poz, çözünürlük, görüş açısı ve kırpma
düzlemleri aynıdır (CAM_WIDTH × CAM_HEIGHT, CAM_HFOV_RAD, CAM_CLIP_*). Gövde ROTA_IRTIFA_M yüksekliğindedir.
Algılayıcılar gövdeye göre kalibrasyondaki t_m konumundadır ve aşağı bakar (kalibrasyondaki R ile aynı).
Kamera dünya dosyasına eklenmez. Çalışma anında /world/<ad>/create ile çağrılır, pozlar arasında
/world/<ad>/set_pose/blocking ile taşınır. YOLO biçimi `sinif cx cy w h` şeklindedir (normalize, 6 ondalık).
Sınıf numarası MODEL_SINIFLAR sırasıdır. Pilot sonuçları yorumlanmaz, ölçülen sayılar yazılır.

Kullanım:
  model/veri/etiket_uret.py plan <sahne.json>
        Poz planını yazdırır (Gazebo gerekmez).
  model/veri/etiket_uret.py pilot <sahne.json> <klasör>
        Çalışan Gazebo oturumunda (sahnenin dünya dosyası yüklü) pilot kamerayı çağırır. Plandaki her pozda RGB karesi,
        sınır kutusu kamerası kutuları ve bölütleme kamerası haritası alınır. Seçilen yöntemin etiketleri etiket/ altına
        yazılır. Karşılaştırma için iki yöntemin ham (süzgeçsiz) kutuları kamera/ ve izdusum/ altına, bölütleme referans
        kutuları ve overlay PNG'si de yazılır.
  model/veri/etiket_uret.py rgb-yakala <sahne.json> <klasör> <rgb|tam>
        Planın ilk orta, kenar ve çift pozlarına sabit kameralar çağırır. Damgası RGB_PENCERE_SN aralığındaki RGB
        karelerini (PNG ve ham veri SHA-256) yazar. `tam` seçilirse kamerada ayrıca sınır kutusu ve bölütleme
        algılayıcıları bulunur.
  model/veri/etiket_uret.py rgb-karsilastir <klasör1> <klasör2>
        Aynı kamera ve aynı damgalı RGB karelerini bayt (SHA-256) ve piksel olarak karşılaştırır.
  model/veri/etiket_uret.py etiketsiz-agac <klasör>
        Kurulu sahne modelleri ağacının, hedef modelleri etiketsiz bir kopyasını (sembolik bağlarla) üretir.
  model/veri/etiket_uret.py ozet <çıktı kökü> <sahne klasörü...>
        İki yöntemin karşılaştırma tablosunu yazar (ozet.json, ozet.md).
Çıkış: 0 başarılı, 1 hata, 2 kullanım hatası.
"""
import hashlib
import json
import math
import os
import random
import sys
import threading
import time

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "dunya", "uretim"))
import sahne_uret as SU  # noqa: E402
import varlik_kur as VK  # noqa: E402

KALIBRASYON = os.path.join(KOK, "yapilandirma", "kamera_kalibrasyon.json")
YONTEMLER = ("kamera", "izdusum")


def etiket_ayari(env=None):
    """yapilandirma/deney.env etiket anahtarlarını okur: {yontem, yolo: {sınıf: no (MODEL_SINIFLAR sırası)},
    label: {sınıf: Label değeri}, label_sinif: {değer: sınıf}, min_px}. Hatalıysa ValueError verir."""
    env = env if env is not None else VK.env_oku()
    yontem = env.get("ETIKET_YONTEM", "")
    if yontem not in YONTEMLER:
        raise ValueError(f"ETIKET_YONTEM {yontem!r} geçersiz (izinli: {', '.join(YONTEMLER)})")
    try:
        min_px = float(env.get("ETIKET_KUTU_MIN_PX", ""))
    except ValueError:
        raise ValueError("ETIKET_KUTU_MIN_PX sayı olmalı") from None
    if not (math.isfinite(min_px) and min_px >= 0):
        raise ValueError("ETIKET_KUTU_MIN_PX ≥ 0 olmalı")
    siniflar = env.get("MODEL_SINIFLAR", "").split()
    if not siniflar or len(set(siniflar)) != len(siniflar):
        raise ValueError("MODEL_SINIFLAR boş ya da yinelenen sınıf içeriyor")
    label = VK.etiket_degerleri(env)
    return {"yontem": yontem, "yolo": {s: i for i, s in enumerate(siniflar)}, "label": label,
            "label_sinif": {v: k for k, v in label.items()}, "min_px": min_px}


ETIKET = etiket_ayari()
SINIF_YOLO = ETIKET["yolo"]                                 # YOLO sınıf numarası = MODEL_SINIFLAR sırası (insan 0, enkaz 1)
ETIKET_SINIF = ETIKET["label_sinif"]                        # Label değeri → sınıf
KAMERA_ADI = "etiket_kamera"
KONU_RGB, KONU_KUTU, KONU_BOLUT = "etiket/rgb", "etiket/kutu", "etiket/bolut"
ASAGI_R = [[0, -1, 0], [-1, 0, 0], [0, 0, -1]]             # aşağı bakan kamera, algılayıcı pozu pitch +90°
# Poz planı (sahne başına): orta (hedef görüntü merkezinde), kenar (hedef bir kenarda, kısmen dışarıda), çift (iki hedef
# aynı karede)
N_ORTA = {"insan": 8, "enkaz": 6}
N_KENAR = {"insan": 8, "enkaz": 8}
N_CIFT = 12
MIN_KARE = 40
YAWLAR = (90.0, 270.0)                                      # şeritler y boyunca: gövde ileri yönü ±y
KENARLAR = ("sag", "sol", "ust", "alt")
KAYMA = (-0.6, -0.2, 0.2, 0.6)                              # hedef merkezinin kenardan kayması (yarı boy katı, + dışarı)
RGB_PENCERE_SN = (25.0, 27.0)                               # rgb-yakala: karşılaştırılan damga aralığı (simülasyon saniyesi)
SEG_ATAMA_PAY_PX = 6.0


def bilgi(m):
    print(f"(i) {m}", flush=True)


# Yapılandırma
def ayar():
    e = VK.env_oku()
    with open(KALIBRASYON, encoding="utf-8") as f:
        kal = json.load(f)
    w, h = int(e["CAM_WIDTH"]), int(e["CAM_HEIGHT"])
    if (kal["cozunurluk"]["genislik_px"], kal["cozunurluk"]["yukseklik_px"]) != (w, h):
        raise ValueError("kalibrasyon çözünürlüğü CAM_WIDTH/CAM_HEIGHT ile aynı değil")
    if kal["arac_kamera"]["R"] != ASAGI_R:
        raise ValueError("kalibrasyondaki kamera–araç dönüşümü aşağı bakan kamera değil; pilot kamera pozu bu dönüşüm için yazıldı")
    ic = kal["ic_parametreler"]
    return {"env": e, "w": w, "h": h, "hfov": float(e["CAM_HFOV_RAD"]), "hz": float(e["CAM_RATE_HZ"]), "alt": float(e["ROTA_IRTIFA_M"]),
            "near": float(e["CAM_CLIP_NEAR_M"]), "far": float(e["CAM_CLIP_FAR_M"]), "dunya": e["SIM_WORLD"],
            "fx": ic["fx"], "fy": ic["fy"], "cx": ic["cx"], "cy": ic["cy"], "R": kal["arac_kamera"]["R"], "t": kal["arac_kamera"]["t_m"],
            "kalibrasyon_kimligi": kal["kalibrasyon_kimligi"]}


def hedef_geometrileri(sahne, liste):
    """{hedef kimliği: geometri} sözlüğü döndürür (varyant, sahne modeli, listedeki geometri sırasıyla bulunur)."""
    return {t["kimlik"]: liste["modeller"][liste["varyantlar"][t["gorunum_varyanti"]]]["geometri"] for t in sahne["hedefler"]}


# İzdüşüm (yalnız standart kitaplık)
def rz(yaw_rad):
    c, s = math.cos(yaw_rad), math.sin(yaw_rad)
    return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]


def _mv(M, v):
    return [M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2] for i in range(3)]


def _mm(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def kamera_donusumu(a, bx, by, yaw_derece, bz=None):
    """Gövde pozundan (yerel ENU, FLU gövde, yaw +x'ten saat yönünün tersine) (R dünya←kamera (OpenCV), kamera merkezi)
    üretir."""
    bz = a["alt"] if bz is None else bz
    Rwb = rz(math.radians(yaw_derece))
    tc = _mv(Rwb, a["t"])
    return _mm(Rwb, a["R"]), [bx + tc[0], by + tc[1], bz + tc[2]]


def izdusur(a, kam, P):
    """Dünya noktasını (u, v, derinlik) olarak izdüşürür. Orijin sol üst piksel köşesidir, u sağa, v aşağı artar."""
    Rwc, C = kam
    d = [P[0] - C[0], P[1] - C[1], P[2] - C[2]]
    X = [Rwc[0][i] * d[0] + Rwc[1][i] * d[1] + Rwc[2][i] * d[2] for i in range(3)]   # Rwcᵀ · d
    if X[2] <= 1e-9:
        return None
    return a["fx"] * X[0] / X[2] + a["cx"], a["fy"] * X[1] / X[2] + a["cy"], X[2]


def hedef_koseleri(hedef, geo, z0=None):
    """Hedef modelinin 3B sınır kutusunun 8 köşesini (dünya çerçevesinde) verir. Model kökü taban dikdörtgeninin
    merkezidir, taban z0 yüksekliğindedir (öntanımlı sahne üreticisindeki NESNE_Z_M)."""
    z0 = SU.NESNE_Z_M if z0 is None else z0
    tx, ty = geo["taban_m"]
    h = geo["yukseklik_m"]
    c, s = math.cos(math.radians(hedef["yonelim_derece"])), math.sin(math.radians(hedef["yonelim_derece"]))
    out = []
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            x, y = sx * tx, sy * ty
            for z in (0.0, h):
                out.append((hedef["x"] + c * x - s * y, hedef["y"] + s * x + c * y, z0 + z))
    return out


def kirp(k, w, h):
    """Kutuyu [0, w] × [0, h] çerçevesine kırpar. Boş kalırsa None döner."""
    x0, y0, x1, y1 = max(k[0], 0.0), max(k[1], 0.0), min(k[2], float(w)), min(k[3], float(h))
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def alan(k):
    return max(0.0, k[2] - k[0]) * max(0.0, k[3] - k[1])


def iou(a_, b_):
    if a_ is None or b_ is None:
        return 0.0
    ix = max(0.0, min(a_[2], b_[2]) - max(a_[0], b_[0]))
    iy = max(0.0, min(a_[3], b_[3]) - max(a_[1], b_[1]))
    i = ix * iy
    u = alan(a_) + alan(b_) - i
    return i / u if u > 0 else 0.0


def izdusum_kutusu(a, kam, hedef, geo):
    """{ham: kırpılmamış kutu, kutu: kırpılmış, oran: kırpılmış/kırpılmamış alan} döndürür. Hedef çerçeve dışındaysa ya
    da kamera arkasındaysa None döner."""
    pts = [izdusur(a, kam, P) for P in hedef_koseleri(hedef, geo)]
    if any(p is None for p in pts):
        return None
    ham = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
    k = kirp(ham, a["w"], a["h"])
    if k is None:
        return None
    return {"ham": ham, "kutu": k, "oran": alan(k) / alan(ham)}


def izdusum_kutulari(a, kam, sahne, geolar):
    out = []
    for t in sahne["hedefler"]:
        r = izdusum_kutusu(a, kam, t, geolar[t["kimlik"]])
        if r is not None:
            out.append({"kimlik": t["kimlik"], "sinif": t["sinif"], **r})
    return out


# YOLO biçimi
def yolo_satiri(sinif, k, w, h):
    """`sinif cx cy w h` satırını üretir (görüntü boyutuna göre normalize, 6 ondalık). Kutu çerçeve içinde olmalıdır."""
    if sinif not in SINIF_YOLO:
        raise ValueError(f"bilinmeyen sınıf: {sinif!r}")
    if not (0 <= k[0] < k[2] <= w and 0 <= k[1] < k[3] <= h):
        raise ValueError(f"kutu çerçeve dışında ya da boş: {k}")
    return (f"{SINIF_YOLO[sinif]} {(k[0] + k[2]) / 2 / w:.6f} {(k[1] + k[3]) / 2 / h:.6f} "
            f"{(k[2] - k[0]) / w:.6f} {(k[3] - k[1]) / h:.6f}")


def yolo_oku(satir, w, h):
    """YOLO satırını (sınıf adı, [x0, y0, x1, y1] piksel) olarak okur. Biçim ya da aralık hatasında ValueError verir."""
    p = satir.split()
    if len(p) != 5:
        raise ValueError(f"5 alan beklenir: {satir!r}")
    no = int(p[0])
    ad = {v: k for k, v in SINIF_YOLO.items()}.get(no)
    if ad is None:
        raise ValueError(f"bilinmeyen sınıf numarası: {no}")
    cx, cy, bw, bh = (float(x) for x in p[1:])
    if not all(0.0 <= x <= 1.0 for x in (cx, cy, bw, bh)) or bw <= 0 or bh <= 0:
        raise ValueError(f"normalize değer aralık dışında: {satir!r}")
    return ad, [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h]


def yolo_yaz(yol, kutular, w, h):
    """kutular: [(sınıf, kutu)]. Dosya her zaman yazılır, hedefsiz kare için boş dosya olur."""
    with open(yol, "w", encoding="utf-8") as f:
        for sinif, k in kutular:
            f.write(yolo_satiri(sinif, k, w, h) + "\n")


def min_kenar_suz(kutular, min_px):
    """Kenar kuralı: kırpılmış kutunun en küçük kenarı min_px'ten küçükse kutu atılır, kare atılmaz. Döndürür: (kalan,
    atılan)."""
    kalan, atilan = [], []
    for k in kutular:
        b = k["kutu"]
        (kalan if min(b[2] - b[0], b[3] - b[1]) >= min_px else atilan).append(k)
    return kalan, atilan


def kare_etiketi(yontem, kamera_kutulari_, izdusum_kutulari_, min_px):
    """Seçilen yöntemin kare etiketini (kenar kuralı uygulanmış) verir: (etiket kutuları, atılanlar).
    Yöntem `kamera` ise ve sınır kutusu iletisi yoksa (kamera_kutulari_ None) (None, []) döner. Kare etiketsiz kalır ve
    etiket dosyası yazılmaz, çünkü boş dosya "hedef yok" anlamına gelir."""
    if yontem == "kamera":
        if kamera_kutulari_ is None:
            return None, []
        secilen = [x for x in kamera_kutulari_ if x["sinif"]]
    else:
        secilen = izdusum_kutulari_
    return min_kenar_suz(secilen, min_px)


def yolo_dosya_oku(yol, w, h):
    with open(yol, encoding="utf-8") as f:
        return [yolo_oku(s, w, h) for s in f if s.strip()]


# Poz planı
def poz_plani(a, sahne, geolar):
    """Belirlenimci poz listesi döndürür: [{no, tur, sinif, hedefler, x, y, yaw, [kenar, kayma]}].
    Gövde pozu (x, y, yaw) ve irtifa ROTA_IRTIFA_M'dir."""
    r = random.Random(f"etiket-pilot-{sahne['tohum']}")
    yw = a["alt"] * math.tan(a["hfov"] / 2)
    yh = yw * a["h"] / a["w"]
    H = {s: [t for t in sahne["hedefler"] if t["sinif"] == s] for s in SINIF_YOLO}
    boy = {t["kimlik"]: max(geolar[t["kimlik"]]["taban_m"]) for t in sahne["hedefler"]}
    plan = []

    def ekle(tur, sinif, hedefler, bx, by, yaw, **ek):
        plan.append({"no": len(plan), "tur": tur, "sinif": sinif, "hedefler": hedefler, "x": round(bx, 3), "y": round(by, 3), "yaw": yaw, **ek})

    for s in SINIF_YOLO:
        for i in range(N_ORTA[s] if H[s] else 0):
            t = H[s][i % len(H[s])]
            ekle("orta", s, [t["kimlik"]], t["x"], t["y"], YAWLAR[(i + i // len(H[s])) % 2])

    def kenar_ekle(s, i):
        t = H[s][i % len(H[s])]
        kenar, kayma = KENARLAR[i % 4], KAYMA[(i + i // 4) % 4]
        yaw = YAWLAR[(i // 2) % 2]
        yari = boy[t["kimlik"]] / 2
        diger = r.uniform(-0.3, 0.3)
        # Gövde çerçevesinde hedefin kameraya göre konumu: görüntü yukarı gövde +x, görüntü sağ gövde −y yönündedir
        if kenar == "sag":
            dx, dy = diger * yh, -(yw + kayma * yari)
        elif kenar == "sol":
            dx, dy = diger * yh, yw + kayma * yari
        elif kenar == "ust":
            dx, dy = yh + kayma * yari, diger * yw
        else:
            dx, dy = -(yh + kayma * yari), diger * yw
        c, sn = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        ekle("kenar", s, [t["kimlik"]], t["x"] - (c * dx - sn * dy), t["y"] - (sn * dx + c * dy), yaw, kenar=kenar, kayma=kayma)

    for s in SINIF_YOLO:
        for i in range(N_KENAR[s] if H[s] else 0):
            kenar_ekle(s, i)

    ciftler = {}
    T = sahne["hedefler"]
    for i in range(len(T)):
        for j in range(i + 1, len(T)):
            p, q = T[i], T[j]
            mx, my = (p["x"] + q["x"]) / 2, (p["y"] + q["y"]) / 2
            if math.hypot(p["x"] - q["x"], p["y"] - q["y"]) > 2 * yw:
                continue
            for yaw in YAWLAR + (0.0, 180.0):
                kam = kamera_donusumu(a, mx, my, yaw)
                sigar = True
                for t in (p, q):                                        # iki hedefin 3B kutusu da tamamen görüntüde olmalı
                    r_ = izdusum_kutusu(a, kam, t, geolar[t["kimlik"]])
                    if r_ is None or r_["oran"] < 1.0 or min(r_["ham"][0], r_["ham"][1]) < 1.0 or r_["ham"][2] > a["w"] - 1 or r_["ham"][3] > a["h"] - 1:
                        sigar = False
                if sigar:
                    tur = "-".join(sorted((p["sinif"], q["sinif"])))
                    ciftler.setdefault(tur, []).append(([p["kimlik"], q["kimlik"]], mx, my, yaw))
                    break
    for v in ciftler.values():
        r.shuffle(v)
    turler = sorted(ciftler)
    k = 0
    while k < N_CIFT and any(ciftler[t] for t in turler):
        for t in turler:
            if ciftler[t] and k < N_CIFT:
                h_, mx, my, yaw = ciftler[t].pop(0)
                ekle("cift", t, h_, mx, my, yaw)
                k += 1
    i = N_KENAR["insan"]
    while len(plan) < MIN_KARE:                                     # çift azsa ek kenar pozları eklenir (sınıflar sırayla)
        s = "insan" if (i % 2 == 0 or not H["enkaz"]) else "enkaz"
        if not H[s]:
            break
        kenar_ekle(s, i)
        i += 1
    return plan


# Pilot kamera modeli
def kamera_sdf(a, ad, x, y, yaw, tur="tam", konu_onek="etiket"):
    """RGB algılayıcılı statik kamera modeli üretir. `kutu` türü sınır kutusu algılayıcısını, `tam` türü sınır kutusu ve
    bölütleme algılayıcılarını da ekler. Gövde pozu (x, y, ROTA_IRTIFA_M, yaw)'dır."""
    tx, ty, tz = a["t"]
    poz = f"{tx:g} {ty:g} {tz:g} 0 {math.pi / 2!r} 0"
    ortak = (f"<horizontal_fov>{a['hfov']!r}</horizontal_fov><image><width>{a['w']}</width><height>{a['h']}</height>{{fmt}}</image>"
             f"<clip><near>{a['near']:g}</near><far>{a['far']:g}</far></clip>")

    def alg(adi, tip, konu, ek, fmt):
        return (f'<sensor name="{adi}" type="{tip}"><pose>{poz}</pose><always_on>1</always_on><update_rate>{a["hz"]:g}</update_rate>'
                f'<visualize>false</visualize><topic>{konu}</topic><camera>{ek}{ortak.format(fmt=fmt)}</camera></sensor>')
    s = [alg("rgb", "camera", f"{konu_onek}/rgb", "", "<format>R8G8B8</format>")]
    if tur in ("tam", "kutu"):
        s.append(alg("kutu", "boundingbox_camera", f"{konu_onek}/kutu", "<box_type>2d</box_type>", ""))
    if tur == "tam":
        s.append(alg("bolut", "segmentation", f"{konu_onek}/bolut", "<segmentation_type>panoptic</segmentation_type>", ""))
    return (f'<?xml version="1.0"?>\n<sdf version="1.9"><model name="{ad}"><static>true</static>'
            f'<pose>{x:.4f} {y:.4f} {a["alt"]:g} 0 0 {math.radians(yaw)!r}</pose><link name="link">{"".join(s)}</link></model></sdf>\n')


# Gazebo bağlantısı
class Baglanti:
    """gz-transport bağlantısı: saat, RGB, sınır kutusu ve bölütleme konuları ile create ve set_pose hizmetleri.
    Kareler damgaya (ns) göre tutulur."""

    def __init__(self, a, konular):
        from gz.transport13 import Node
        from gz.msgs10.clock_pb2 import Clock
        from gz.msgs10.image_pb2 import Image
        from gz.msgs10.annotated_axis_aligned_2d_box_v_pb2 import AnnotatedAxisAligned2DBox_V
        self.a = a
        self.node = Node()
        self.kilit = threading.Lock()
        self.saat_ns = None
        self.veri = {k: {} for k in konular}
        if not self.node.subscribe(Clock, f"/world/{a['dunya']}/clock", self._saat):
            raise RuntimeError("saat konusuna abone olunamadı")
        for k, tip in konular.items():
            msg = AnnotatedAxisAligned2DBox_V if tip == "kutu" else Image
            if not self.node.subscribe(msg, "/" + k, self._cb(k)):
                raise RuntimeError(f"abonelik kurulamadı: /{k}")

    def _saat(self, m):
        with self.kilit:
            self.saat_ns = m.sim.sec * 1_000_000_000 + m.sim.nsec

    def _cb(self, k):
        def cb(m):
            ns = m.header.stamp.sec * 1_000_000_000 + m.header.stamp.nsec
            with self.kilit:
                self.veri[k][ns] = m
        return cb

    def saat(self):
        with self.kilit:
            return self.saat_ns

    def _istek(self, hizmet, reqtype, req, sure_ms):
        """Hizmet isteğini `gz service` alt süreciyle gönderir. Python bağlamasında abonelik geri çağrıları varken
        Node.request yanıtı alamaz (zaman aşımı olur), abonesiz süreçte çalışır.
        Hizmet henüz keşfedilmemişse 20 kez, 0,5 sn arayla yeniden denenir."""
        import subprocess
        for _ in range(20):
            r = subprocess.run(["gz", "service", "-s", hizmet, "--reqtype", reqtype, "--reptype", "gz.msgs.Boolean", "--timeout", str(sure_ms),
                                "--req", req], capture_output=True, text=True, timeout=sure_ms / 1000 + 10)
            if "data: true" in r.stdout:
                return True
            time.sleep(0.5)
        return False

    def cagir(self, sdf_yolu):
        if not self._istek(f"/world/{self.a['dunya']}/create", "gz.msgs.EntityFactory", f'sdf_filename: "{sdf_yolu}"', 10000):
            raise RuntimeError("kamera modeli çağrılamadı (/create)")

    def poz(self, ad, x, y, yaw):
        """Kamera modelini taşır. /set_pose/blocking, poz ECM'ye uygulanınca döner."""
        req = (f'name: "{ad}" position {{x: {x!r} y: {y!r} z: {self.a["alt"]!r}}} '
               f'orientation {{w: {math.cos(math.radians(yaw) / 2)!r} z: {math.sin(math.radians(yaw) / 2)!r}}}')
        if not self._istek(f"/world/{self.a['dunya']}/set_pose/blocking", "gz.msgs.Pose", req, 5000):
            raise RuntimeError("poz ayarlanamadı (/set_pose/blocking)")

    def ortak_damga(self, esik_ns, konular):
        """Bütün konularda bulunan, esik_ns'den büyük en küçük damgayı döndürür (yoksa None)."""
        with self.kilit:
            ortak = None
            for k in konular:
                s = {n for n in self.veri[k] if n > esik_ns}
                ortak = s if ortak is None else ortak & s
            return min(ortak) if ortak else None

    def al(self, k, ns):
        with self.kilit:
            return self.veri[k].get(ns)

    def temizle(self, esik_ns):
        with self.kilit:
            for d in self.veri.values():
                for n in [n for n in d if n <= esik_ns]:
                    del d[n]


def goruntu(m):
    import numpy as np
    return np.frombuffer(m.data, dtype=np.uint8).reshape(m.height, m.width, -1)


def kamera_kutulari(m):
    """Sınır kutusu kamerası iletisini [{sinif, etiket, kutu}] listesine çevirir. Kutu köşeleri piksel indisi (dahil)
    olarak gelir, piksel kenarı [min, max + 1] olarak yazılır."""
    out = []
    for b in m.annotated_box:
        sinif = ETIKET_SINIF.get(b.label)
        out.append({"sinif": sinif, "etiket": int(b.label),
                    "kutu": [b.box.min_corner.x, b.box.min_corner.y, b.box.max_corner.x + 1.0, b.box.max_corner.y + 1.0]})
    return out


def bolut_kutulari(harita, izd):
    """Panoptic etiket haritasından (kanal 2 = etiket, kanal 0 + 256·kanal 1 = örnek) hedef başına piksel kutusu
    çıkarır. Her örnek, aynı sınıftaki izdüşüm kutularından ağırlık merkezini (pay SEG_ATAMA_PAY_PX ile) içeren ve
    merkezi en yakın olana atanır. Atama yalnız eşleme içindir, kutunun kendisi pikselden hesaplanır. Döndürür:
    (kutular, atanamayan örnek sayısı)."""
    import numpy as np
    et = harita[:, :, 2].astype(int)
    orn = harita[:, :, 0].astype(int) + 256 * harita[:, :, 1].astype(int)
    kutular, atanamayan = {}, 0
    for e in np.unique(et):
        if e == 0:
            continue
        sinif = ETIKET_SINIF.get(int(e))
        for o in np.unique(orn[et == e]):
            ys, xs = np.nonzero((et == e) & (orn == o))
            u, v = xs.mean() + 0.5, ys.mean() + 0.5
            aday = []
            for p in izd:
                hk = p["ham"]
                if p["sinif"] == sinif and hk[0] - SEG_ATAMA_PAY_PX <= u <= hk[2] + SEG_ATAMA_PAY_PX and hk[1] - SEG_ATAMA_PAY_PX <= v <= hk[3] + SEG_ATAMA_PAY_PX:
                    aday.append(((u - (hk[0] + hk[2]) / 2) ** 2 + (v - (hk[1] + hk[3]) / 2) ** 2, p["kimlik"]))
            if not aday:
                atanamayan += 1
                continue
            kim = min(aday)[1]
            k = [float(xs.min()), float(ys.min()), float(xs.max()) + 1.0, float(ys.max()) + 1.0]
            if kim in kutular:
                o_ = kutular[kim]
                k = [min(k[0], o_["kutu"][0]), min(k[1], o_["kutu"][1]), max(k[2], o_["kutu"][2]), max(k[3], o_["kutu"][3])]
                kutular[kim] = {"kimlik": kim, "sinif": sinif, "kutu": k, "piksel": o_["piksel"] + int(len(xs))}
            else:
                kutular[kim] = {"kimlik": kim, "sinif": sinif, "kutu": k, "piksel": int(len(xs))}
    return sorted(kutular.values(), key=lambda d: d["kimlik"]), atanamayan


# Overlay
RENK = {"izdusum": (255, 210, 0), "kamera": (0, 230, 255), "bolutleme": (255, 0, 200)}
YAZI_TIPI = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def overlay(rgb, izd, kam, bol, yol, olcek=2):
    """RGB karesini (olcek kat büyütülmüş, en yakın komşu) kutularla birlikte çizer. İzdüşüm sarı, sınır kutusu kamerası
    camgöbeği, bölütleme ince mor çizilir."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.fromarray(rgb).resize((rgb.shape[1] * olcek, rgb.shape[0] * olcek), Image.NEAREST)
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(YAZI_TIPI, 14)
    except OSError:
        f = ImageFont.load_default()

    def kutu(k, renk, kal):
        d.rectangle([k[0] * olcek, k[1] * olcek, k[2] * olcek - 1, k[3] * olcek - 1], outline=renk, width=kal)
    for b in bol:
        kutu(b["kutu"], RENK["bolutleme"], 1)
    for b in kam:
        kutu(b["kutu"], RENK["kamera"], 2)
    for b in izd:
        kutu(b["kutu"], RENK["izdusum"], 2)
        d.text((b["kutu"][0] * olcek + 2, max(b["kutu"][1] * olcek - 16, 0)), f"{b['kimlik']} {b['oran']:.2f}", fill=RENK["izdusum"], font=f)
    y = 4
    for ad, renk in (("izdüşüm", RENK["izdusum"]), ("sınır kutusu kamerası", RENK["kamera"]), ("bölütleme (referans)", RENK["bolutleme"])):
        d.rectangle([4, y, img.width // 3, y + 17], fill=(0, 0, 0))
        d.text((8, y + 1), ad, fill=renk, font=f)
        y += 18
    img.save(yol)


# Komutlar
def sahne_oku(yol):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def komut_plan(sahne_yolu):
    a = ayar()
    sahne = sahne_oku(sahne_yolu)
    liste = VK.liste_oku(a["env"])
    plan = poz_plani(a, sahne, hedef_geometrileri(sahne, liste))
    for p in plan:
        print(json.dumps(p, ensure_ascii=False))
    say = {}
    for p in plan:
        say[f"{p['tur']}/{p['sinif']}"] = say.get(f"{p['tur']}/{p['sinif']}", 0) + 1
    bilgi(f"{sahne['sahne_kimligi']}: {len(plan)} poz; " + ", ".join(f"{k} {v}" for k, v in sorted(say.items())))
    return 0


def komut_pilot(sahne_yolu, klasor):
    from PIL import Image
    a = ayar()
    sahne = sahne_oku(sahne_yolu)
    liste = VK.liste_oku(a["env"])
    geolar = hedef_geometrileri(sahne, liste)
    plan = poz_plani(a, sahne, geolar)
    for alt in ("rgb", "etiket", "izdusum", "kamera", "bolut", "overlay"):
        os.makedirs(os.path.join(klasor, alt), exist_ok=True)
    konular = {KONU_RGB: "rgb", KONU_KUTU: "kutu", KONU_BOLUT + "/labels_map": "bolut"}
    b = Baglanti(a, konular)
    t0 = time.monotonic()
    while b.saat() is None and time.monotonic() - t0 < 60:
        time.sleep(0.1)
    if b.saat() is None:
        print("SONUC kaldi etiket_pilot | simülasyon saati alınamadı", flush=True)
        return 1
    p0 = plan[0]
    sdf_yolu = os.path.join(klasor, "kamera.sdf")
    with open(sdf_yolu, "w", encoding="utf-8") as f:
        f.write(kamera_sdf(a, KAMERA_ADI, p0["x"], p0["y"], p0["yaw"]))
    b.cagir(sdf_yolu)
    t_cagir = time.monotonic()
    while b.ortak_damga(-1, list(konular)) is None and time.monotonic() - t_cagir < 180:
        time.sleep(0.1)
    if b.ortak_damga(-1, list(konular)) is None:
        print("SONUC kaldi etiket_pilot | pilot kamerasından 180 sn içinde kare alınamadı", flush=True)
        return 1
    ilk_kare_sn = time.monotonic() - t_cagir
    bilgi(f"{sahne['sahne_kimligi']}: pilot kamera çağrıldı; ilk ortak kare {ilk_kare_sn:.1f} sn (dokuların görüntü motoruna yüklenmesi dahil)")
    periyot_ns = int(round(1e9 / a["hz"]))
    kayit = open(os.path.join(klasor, "kareler.jsonl"), "w", encoding="utf-8")
    hata = etiketsiz = 0
    t_bas = time.monotonic()
    for p in plan:
        tk = time.monotonic()
        b.poz(KAMERA_ADI, p["x"], p["y"], p["yaw"])
        saat = b.saat()
        esik = saat + periyot_ns // 2                       # poz uygulandıktan sonraki saat artı yarım periyot pay, böylece eski pozdan kare alınmaz
        ns, eksik_kutu = None, False
        while time.monotonic() - tk < 30:
            ns = b.ortak_damga(esik, list(konular))
            if ns is not None:
                break
            ns2 = b.ortak_damga(esik + 2 * periyot_ns, [KONU_RGB, KONU_BOLUT + "/labels_map"])   # sınır kutusu iletisi hiç gelmezse
            if ns2 is not None:
                ns, eksik_kutu = ns2, True
                break
            time.sleep(0.01)
        if ns is None:
            print(f"SONUC kaldi etiket_pilot | {sahne['sahne_kimligi']} poz {p['no']}: 30 sn içinde kare alınamadı", flush=True)
            hata += 1
            continue
        sure_kare = time.monotonic() - tk
        ti = time.monotonic()
        m_rgb, m_kutu, m_bol = b.al(KONU_RGB, ns), b.al(KONU_KUTU, ns), b.al(KONU_BOLUT + "/labels_map", ns)
        rgb = goruntu(m_rgb).copy()
        kam = izdusum_kutulari(a, kamera_donusumu(a, p["x"], p["y"], p["yaw"]), sahne, geolar)
        kk = [] if m_kutu is None else kamera_kutulari(m_kutu)
        harita = goruntu(m_bol)
        bol, atanamayan = bolut_kutulari(harita, kam)
        ad = f"kare_{p['no']:03d}"
        Image.fromarray(rgb).save(os.path.join(klasor, "rgb", ad + ".png"))
        Image.fromarray(harita.copy()).save(os.path.join(klasor, "bolut", ad + ".png"))
        yolo_yaz(os.path.join(klasor, "izdusum", ad + ".txt"), [(x["sinif"], x["kutu"]) for x in kam], a["w"], a["h"])
        yolo_yaz(os.path.join(klasor, "kamera", ad + ".txt"), [(x["sinif"], x["kutu"]) for x in kk if x["sinif"]], a["w"], a["h"])
        etiket, atilan = kare_etiketi(ETIKET["yontem"], None if m_kutu is None else kk, kam, ETIKET["min_px"])
        if etiket is None:                                  # sınır kutusu iletisi yok: kare etiketsiz kalır, boş etiket dosyası yazılmaz
            etiketsiz += 1
            print(f"SONUC kaldi etiket_pilot | {sahne['sahne_kimligi']} poz {p['no']}: sınır kutusu iletisi gelmedi; etiket dosyası yazılmadı", flush=True)
        else:
            yolo_yaz(os.path.join(klasor, "etiket", ad + ".txt"), [(x["sinif"], x["kutu"]) for x in etiket], a["w"], a["h"])
        overlay(rgb, kam, kk, bol, os.path.join(klasor, "overlay", ad + ".png"))
        sure_isleme = time.monotonic() - ti
        kayit.write(json.dumps({"no": p["no"], "poz": p, "damga_ns": {"rgb": ns, "kutu": None if m_kutu is None else ns, "bolut": ns},
                                "kutu_iletisi_yok": eksik_kutu, "rgb_sha256": hashlib.sha256(m_rgb.data).hexdigest(),
                                "izdusum": kam, "kamera": kk, "bolutleme": bol, "bolut_atanamayan": atanamayan,
                                "etiket": {"yontem": ETIKET["yontem"], "min_px": ETIKET["min_px"], "yazildi": etiket is not None,
                                           "kutu": 0 if etiket is None else len(etiket), "atilan": [x["kutu"] for x in atilan]},
                                "sure_kare_sn": round(sure_kare, 3), "sure_isleme_sn": round(sure_isleme, 3)}, ensure_ascii=False) + "\n")
        kayit.flush()
        b.temizle(ns)
    kayit.close()
    toplam = time.monotonic() - t_bas
    with open(os.path.join(klasor, "pilot.json"), "w", encoding="utf-8") as f:
        json.dump({"sahne_kimligi": sahne["sahne_kimligi"], "tohum": sahne["tohum"], "kare": len(plan) - hata, "hata": hata, "etiketsiz_kare": etiketsiz,
                   "ilk_kare_sn": round(ilk_kare_sn, 2), "toplam_sn": round(toplam, 2), "hz": a["hz"],
                   "kalibrasyon_kimligi": a["kalibrasyon_kimligi"]},
                  f, ensure_ascii=False, indent=1)
    if hata or etiketsiz:
        print(f"SONUC kaldi etiket_pilot | {sahne['sahne_kimligi']}: {hata}/{len(plan)} pozda kare yok, {etiketsiz} karede sınır kutusu iletisi "
              "yok (etiketsiz)", flush=True)
        return 1
    print(f"SONUC gecti etiket_pilot | {sahne['sahne_kimligi']}: {len(plan)} kare, {toplam:.1f} sn (kare başına {toplam / len(plan):.2f} sn); "
          f"ilk kare {ilk_kare_sn:.1f} sn", flush=True)
    return 0


def rgb_pozlari(plan):
    """rgb-yakala pozlarını seçer: ilk orta insan, ilk orta enkaz, ilk kenar, ilk çift (varsa)."""
    sec, gor = [], set()
    for p in plan:
        anahtar = (p["tur"], p["sinif"] if p["tur"] == "orta" else "")
        if anahtar not in gor:
            gor.add(anahtar)
            sec.append(p)
    return sec[:4]


def komut_rgb_yakala(sahne_yolu, klasor, tur):
    from PIL import Image
    a = ayar()
    sahne = sahne_oku(sahne_yolu)
    liste = VK.liste_oku(a["env"])
    pozlar = rgb_pozlari(poz_plani(a, sahne, hedef_geometrileri(sahne, liste)))
    os.makedirs(klasor, exist_ok=True)
    konular = {f"etiket_k{i}/rgb": "rgb" for i in range(len(pozlar))}
    b = Baglanti(a, konular)
    t0 = time.monotonic()
    while b.saat() is None and time.monotonic() - t0 < 60:
        time.sleep(0.1)
    for i, p in enumerate(pozlar):
        yol = os.path.join(klasor, f"kamera_k{i}.sdf")
        with open(yol, "w", encoding="utf-8") as f:
            f.write(kamera_sdf(a, f"etiket_k{i}", p["x"], p["y"], p["yaw"], tur=tur, konu_onek=f"etiket_k{i}"))
        b.cagir(yol)
    bas, son = (int(x * 1e9) for x in RGB_PENCERE_SN)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 240:
        s = b.saat()
        if s is not None and s > son + 2 * int(1e9 / a["hz"]):
            break
        time.sleep(0.2)
    ozet = {"tur": tur, "pozlar": pozlar, "kareler": {}}
    for k in konular:
        ilk = min(b.veri[k]) if b.veri[k] else None
        if ilk is not None and ilk > bas:
            print(f"SONUC kaldi rgb_yakala | {k}: ilk kare {ilk / 1e9:.2f} sn, pencere başlangıcı {bas / 1e9:.1f} sn'den sonra", flush=True)
            return 1
        for ns, m in sorted(b.veri[k].items()):
            if bas <= ns <= son:
                ad = f"{k.split('/')[0]}_{ns}"
                Image.fromarray(goruntu(m).copy()).save(os.path.join(klasor, ad + ".png"))
                ozet["kareler"][ad] = hashlib.sha256(m.data).hexdigest()
    with open(os.path.join(klasor, "rgb_kareler.json"), "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=1)
    print(f"SONUC gecti rgb_yakala | {tur}: {len(pozlar)} kamera, {len(ozet['kareler'])} kare (damga {RGB_PENCERE_SN[0]:g}–{RGB_PENCERE_SN[1]:g} sn)", flush=True)
    return 0


def komut_rgb_karsilastir(k1, k2):
    import numpy as np
    from PIL import Image
    with open(os.path.join(k1, "rgb_kareler.json"), encoding="utf-8") as f:
        a1 = json.load(f)
    with open(os.path.join(k2, "rgb_kareler.json"), encoding="utf-8") as f:
        a2 = json.load(f)
    ortak = sorted(set(a1["kareler"]) & set(a2["kareler"]))
    kameralar = {x.rsplit("_", 1)[0] for x in set(a1["kareler"]) | set(a2["kareler"])}
    ayni, fark_piksel, fark_max = 0, 0, 0
    for ad in ortak:
        if a1["kareler"][ad] == a2["kareler"][ad]:
            ayni += 1
            continue
        x = np.asarray(Image.open(os.path.join(k1, ad + ".png"))).astype(int)
        y = np.asarray(Image.open(os.path.join(k2, ad + ".png"))).astype(int)
        fark_piksel += int((x != y).any(axis=2).sum())
        fark_max = max(fark_max, int(np.abs(x - y).max()))
    kam_ortak = {x.rsplit("_", 1)[0] for x in ortak}
    ad1, ad2 = os.path.basename(k1.rstrip("/")), os.path.basename(k2.rstrip("/"))
    if ortak and ayni == len(ortak) and kam_ortak == kameralar:
        print(f"SONUC gecti rgb_esit | {ad1} ({a1['tur']}) – {ad2} ({a2['tur']}): {len(kameralar)} kamera, {len(ortak)} ortak damgalı karenin "
              f"{ayni}'i bayt bayt aynı (SHA-256)", flush=True)
        return 0
    print(f"SONUC kaldi rgb_esit | {ad1} ({a1['tur']}) – {ad2} ({a2['tur']}): {len(ortak)} ortak kare ({len(kam_ortak)}/{len(kameralar)} kamera), "
          f"{ayni} aynı; farklı piksel {fark_piksel}, en büyük kanal farkı {fark_max}", flush=True)
    return 1


def hedef_modelleri(liste, env=None):
    """Etiket taşıyan sahne modellerini {kurulum klasörü (sahne_<ad>): (model adı, tanım)} olarak verir.
    Roller ETIKET_LABEL_DEGERLERI'ndeki sınıflardır."""
    roller = VK.etiket_degerleri(env)
    return {VK.sahne_model_adi(ad): (ad, t) for ad, t in liste["modeller"].items() if t["rol"] in roller}


def komut_etiketsiz_agac(klasor):
    """Kurulu ağaçtaki her öğe için sembolik bağ kurar. Hedef rolündeki sahne modelleri gerçek klasör olur (içeriği
    bağdır) ve etiketsiz bir model.sdf alır."""
    env = VK.env_oku()
    _, _, _, modeller_dir = VK.yollar(env)
    liste = VK.liste_oku(env)
    hedef = hedef_modelleri(liste, env)
    os.makedirs(klasor, exist_ok=True)
    n = 0
    for ad in sorted(os.listdir(modeller_dir)):
        kaynak, yol = os.path.join(modeller_dir, ad), os.path.join(klasor, ad)
        if os.path.lexists(yol):
            continue
        if ad not in hedef:
            os.symlink(kaynak, yol)
            continue
        os.makedirs(yol)
        for c in sorted(os.listdir(kaynak)):
            if c != "model.sdf":
                os.symlink(os.path.join(kaynak, c), os.path.join(yol, c))
        model_ad, t = hedef[ad]
        with open(os.path.join(yol, "model.sdf"), "w", encoding="utf-8") as f:
            f.write(VK.model_sdf(modeller_dir, liste, model_ad, t, etiket=False))
        n += 1
    print(f"(+) Etiketsiz ağaç: {klasor} ({n} hedef modeli etiketsiz)", flush=True)
    return 0


# Karşılaştırma
def dagilim(v):
    if not v:
        return {"n": 0}
    s = sorted(v)

    def q(p):
        i = (len(s) - 1) * p
        lo, hi = math.floor(i), math.ceil(i)
        return s[lo] + (s[hi] - s[lo]) * (i - lo)
    return {"n": len(s), "min": round(s[0], 4), "p10": round(q(0.1), 4), "medyan": round(q(0.5), 4), "ort": round(sum(s) / len(s), 4),
            "p90": round(q(0.9), 4), "max": round(s[-1], 4)}


def esle(izd, kk):
    """Aynı sınıfta en büyük IoU'dan başlayarak açgözlü eşleme yapar. Döndürür: [(izdüşüm, kamera kutusu, iou)],
    eşleşmeyen izdüşümler, eşleşmeyen kamera kutuları."""
    adaylar = sorted(((iou(p["kutu"], k["kutu"]), i, j) for i, p in enumerate(izd) for j, k in enumerate(kk) if p["sinif"] == k["sinif"]), reverse=True)
    ki, kj, out = set(), set(), []
    for v, i, j in adaylar:
        if v > 0 and i not in ki and j not in kj:
            ki.add(i)
            kj.add(j)
            out.append((izd[i], kk[j], v))
    return out, [p for i, p in enumerate(izd) if i not in ki], [k for j, k in enumerate(kk) if j not in kj]


ORAN_ARALIK = ((0.0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 1.0), (1.0, 1.0))


def aralik_adi(o):
    for lo, hi in ORAN_ARALIK:
        if lo == hi == 1.0 and o >= 1.0 - 1e-9:
            return "1 (tam)"
        if lo < o <= hi and o < 1.0 - 1e-9:
            return f"({lo:g}, {hi:g}]"
    return "?"


def komut_ozet(kok, klasorler):
    kareler = []
    sahne_bilgi = []
    for k in klasorler:
        with open(os.path.join(k, "pilot.json"), encoding="utf-8") as f:
            sahne_bilgi.append(json.load(f))
        with open(os.path.join(k, "kareler.jsonl"), encoding="utf-8") as f:
            for s in f:
                d = json.loads(s)
                d["sahne"] = sahne_bilgi[-1]["sahne_kimligi"]
                kareler.append(d)
    sinif_iou = {s: {"tam": [], "kenar": []} for s in SINIF_YOLO}
    sik = {s: {"kamera_bolut": [], "izdusum_bolut": [], "izdusum_bolut_alan_orani": [], "kamera_bolut_alan_orani": [],
               "izdusum_genislik_fark_px": [], "izdusum_yukseklik_fark_px": []} for s in SINIF_YOLO}
    kenar = {}
    eslesmeyen_izd, eslesmeyen_kam, damga_ayni, kutu_yok, atanamayan, bolut_yok = [], [], 0, 0, 0, []
    for d in kareler:
        damga_ayni += int(d["damga_ns"]["rgb"] == d["damga_ns"]["kutu"] == d["damga_ns"]["bolut"])
        kutu_yok += int(d["kutu_iletisi_yok"])
        atanamayan += d["bolut_atanamayan"]
        esl, ei, ek = esle(d["izdusum"], [k for k in d["kamera"] if k["sinif"]])
        bol = {b["kimlik"]: b for b in d["bolutleme"]}
        for p, k, v in esl:
            tam = p["oran"] >= 1.0 - 1e-9
            sinif_iou[p["sinif"]]["tam" if tam else "kenar"].append(v)
            b = bol.get(p["kimlik"])
            if b is not None:
                sik[p["sinif"]]["kamera_bolut"].append(iou(k["kutu"], b["kutu"]))
                sik[p["sinif"]]["kamera_bolut_alan_orani"].append(alan(k["kutu"]) / alan(b["kutu"]))
            k_ = kenar.setdefault((p["sinif"], aralik_adi(p["oran"])), {"izdusum": 0, "kamera": 0, "bolut": 0, "iou_izd_kam": [], "iou_izd_bol": [],
                                                                         "en_kucuk_kenar_px_izd": [], "en_kucuk_kenar_px_kam": []})
            k_["kamera"] += 1
            k_["iou_izd_kam"].append(v)
            k_["en_kucuk_kenar_px_kam"].append(min(k["kutu"][2] - k["kutu"][0], k["kutu"][3] - k["kutu"][1]))
        for p in d["izdusum"]:
            k_ = kenar.setdefault((p["sinif"], aralik_adi(p["oran"])), {"izdusum": 0, "kamera": 0, "bolut": 0, "iou_izd_kam": [], "iou_izd_bol": [],
                                                                         "en_kucuk_kenar_px_izd": [], "en_kucuk_kenar_px_kam": []})
            k_["izdusum"] += 1
            k_["en_kucuk_kenar_px_izd"].append(min(p["kutu"][2] - p["kutu"][0], p["kutu"][3] - p["kutu"][1]))
            b = bol.get(p["kimlik"])
            if b is not None:
                k_["bolut"] += 1
                k_["iou_izd_bol"].append(iou(p["kutu"], b["kutu"]))
                sik[p["sinif"]]["izdusum_bolut"].append(iou(p["kutu"], b["kutu"]))
                sik[p["sinif"]]["izdusum_bolut_alan_orani"].append(alan(p["kutu"]) / alan(b["kutu"]))
                if p["oran"] >= 1.0 - 1e-9:
                    sik[p["sinif"]]["izdusum_genislik_fark_px"].append((p["kutu"][2] - p["kutu"][0]) - (b["kutu"][2] - b["kutu"][0]))
                    sik[p["sinif"]]["izdusum_yukseklik_fark_px"].append((p["kutu"][3] - p["kutu"][1]) - (b["kutu"][3] - b["kutu"][1]))
            else:
                bolut_yok.append({"sahne": d["sahne"], "kare": d["no"], "kimlik": p["kimlik"], "oran": round(p["oran"], 4),
                                  "kutu": [round(x, 2) for x in p["kutu"]]})
        for p in ei:
            eslesmeyen_izd.append({"sahne": d["sahne"], "kare": d["no"], "kimlik": p["kimlik"], "sinif": p["sinif"], "oran": round(p["oran"], 4),
                                   "kutu": [round(x, 2) for x in p["kutu"]]})
        for k in ek:
            eslesmeyen_kam.append({"sahne": d["sahne"], "kare": d["no"], "sinif": k["sinif"], "kutu": k["kutu"]})
    # Kenar kuralı seçenekleri: görünür oran = kırpılmış / kırpılmamış izdüşüm alanı
    secenek = {}
    for esik in (0.0, 0.25, 0.5):
        etiket = sum(1 for d in kareler for p in d["izdusum"] if p["oran"] >= esik)
        dusen_hedef = sum(1 for d in kareler for p in d["izdusum"] if p["oran"] < esik)
        dusen_kare = sum(1 for d in kareler if any(p["oran"] < esik for p in d["izdusum"]))
        secenek[f"{esik:g}"] = {"etiketlenen_hedef": etiket, "esik_alti_hedef": dusen_hedef, "esik_alti_hedefli_kare": dusen_kare,
                                "kalan_kare_kare_atilirsa": len(kareler) - dusen_kare}
    sure_kare = [d["sure_kare_sn"] for d in kareler]
    sure_isleme = [d["sure_isleme_sn"] for d in kareler]
    ozet = {
        "kare": len(kareler), "sahneler": [{k: s[k] for k in ("sahne_kimligi", "kare", "hata", "ilk_kare_sn", "toplam_sn", "hz")} for s in sahne_bilgi],
        "hedef_ornegi": {s: sum(1 for d in kareler for p in d["izdusum"] if p["sinif"] == s) for s in SINIF_YOLO},
        "a_iou_izdusum_kamera": {s: {"tam_gorunur": dagilim(v["tam"]), "kenarda": dagilim(v["kenar"]), "hepsi": dagilim(v["tam"] + v["kenar"])}
                                 for s, v in sinif_iou.items()},
        "b_bolutleme_referansi": {s: {k: dagilim(x) for k, x in v.items()} for s, v in sik.items()},
        "c_kenar": {f"{s} {ar}": {"izdusum": v["izdusum"], "kamera_eslesen": v["kamera"], "bolut": v["bolut"], "iou_izd_kam": dagilim(v["iou_izd_kam"]),
                                  "iou_izd_bol": dagilim(v["iou_izd_bol"]), "en_kucuk_kenar_px_izd": dagilim(v["en_kucuk_kenar_px_izd"]),
                                  "en_kucuk_kenar_px_kam": dagilim(v["en_kucuk_kenar_px_kam"])} for (s, ar), v in sorted(kenar.items())},
        "eslesmeyen_izdusum": eslesmeyen_izd, "eslesmeyen_kamera": eslesmeyen_kam, "bolutlemede_olmayan_izdusum": bolut_yok,
        "bolut_atanamayan_ornek": atanamayan,
        "d_damga": {"uc_damga_ayni_kare": damga_ayni, "kutu_iletisi_gelmeyen_kare": kutu_yok},
        "e_sure": {"kare_sn": dagilim(sure_kare), "isleme_sn": dagilim(sure_isleme)},
        "kenar_kurali_secenekleri": secenek,
        "etiket": {"yontem": ETIKET["yontem"], "min_px": ETIKET["min_px"],
                   "kutu": sum(d["etiket"]["kutu"] for d in kareler if "etiket" in d),
                   "atilan": sum(len(d["etiket"]["atilan"]) for d in kareler if "etiket" in d),
                   "kayitli_kare": sum(1 for d in kareler if "etiket" in d),
                   "etiketsiz_kare": sum(1 for d in kareler if "etiket" in d and not d["etiket"].get("yazildi", True))},
    }
    ilk = [s["ilk_kare_sn"] for s in sahne_bilgi]
    kare_sn = ozet["e_sure"]["kare_sn"]["ort"] + ozet["e_sure"]["isleme_sn"]["ort"]
    ozet["e_sure"]["tam_veri_tahmini"] = {"goruntu": 8400, "sahne": 70, "kare_basina_sn": round(kare_sn, 3), "sahne_hazirlik_sn_ort": round(sum(ilk) / len(ilk), 2),
                                     "toplam_sa": round((8400 * kare_sn + 70 * sum(ilk) / len(ilk)) / 3600, 2)}
    with open(os.path.join(kok, "ozet.json"), "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=1)
    md = ozet_md(ozet)
    with open(os.path.join(kok, "ozet.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print(md, flush=True)
    sorun = len(eslesmeyen_izd) + len(eslesmeyen_kam)
    print(f"SONUC gecti etiket_ozet | {len(kareler)} kare; eşleşmeyen izdüşüm {len(eslesmeyen_izd)}, eşleşmeyen kamera kutusu {len(eslesmeyen_kam)}; "
          f"üç damga aynı {damga_ayni}/{len(kareler)}" + ("" if not sorun else " (eşleşmeyenler ozet.json'da)"), flush=True)
    return 0


def _d(x, k="medyan"):
    return "—" if x.get("n", 0) == 0 else f"{x[k]:.3f}"


def ozet_md(o):
    s = ["# Etiket üretim yöntemi pilotu: karşılaştırma", "", f"Kare: {o['kare']}; hedef örneği (izdüşüm, kırpılmış kutu boş değil): "
         + ", ".join(f"{k} {v}" for k, v in o["hedef_ornegi"].items()), ""]
    s += ["## (a) İzdüşüm – sınır kutusu kamerası IoU (eşleşen çiftler)", "", "| Sınıf | Grup | n | min | p10 | medyan | ort | p90 | max |", "|---|---|---|---|---|---|---|---|---|"]
    for c, v in o["a_iou_izdusum_kamera"].items():
        for g in ("tam_gorunur", "kenarda", "hepsi"):
            x = v[g]
            s.append(f"| {c} | {g} | {x['n']} | " + " | ".join(_d(x, k) for k in ("min", "p10", "medyan", "ort", "p90", "max")) + " |")
    s += ["", "## (b) Bölütleme kamerası referansı (hedef piksellerinin en dar kutusu)", "", "| Sınıf | Ölçü | n | min | medyan | ort | max |", "|---|---|---|---|---|---|---|"]
    for c, v in o["b_bolutleme_referansi"].items():
        for g, x in v.items():
            s.append(f"| {c} | {g} | {x['n']} | " + " | ".join(_d(x, k) for k in ("min", "medyan", "ort", "max")) + " |")
    s += ["", "## (c) Kenarda kesik hedefler (görünür oran = kırpılmış / kırpılmamış izdüşüm alanı)", "",
          "| Sınıf, oran | izdüşüm | kamera (eşleşen) | bölütleme | IoU izd–kam medyan | IoU izd–böl medyan | en küçük kenar px izd (min) | kam (min) |",
          "|---|---|---|---|---|---|---|---|"]
    for k, v in o["c_kenar"].items():
        s.append(f"| {k} | {v['izdusum']} | {v['kamera_eslesen']} | {v['bolut']} | {_d(v['iou_izd_kam'])} | {_d(v['iou_izd_bol'])} | "
                 f"{_d(v['en_kucuk_kenar_px_izd'], 'min')} | {_d(v['en_kucuk_kenar_px_kam'], 'min')} |")
    s += ["", f"Eşleşmeyen izdüşüm kutusu: {len(o['eslesmeyen_izdusum'])}; eşleşmeyen kamera kutusu: {len(o['eslesmeyen_kamera'])}; "
          f"bölütlemede olmayan izdüşüm: {len(o['bolutlemede_olmayan_izdusum'])}; atanamayan bölütleme örneği: {o['bolut_atanamayan_ornek']}", ""]
    s += ["## (d) Zaman eşlemesi", "", f"RGB, sınır kutusu ve bölütleme damgası aynı kare: {o['d_damga']['uc_damga_ayni_kare']}/{o['kare']}; "
          f"kutu iletisi gelmeyen kare: {o['d_damga']['kutu_iletisi_gelmeyen_kare']}", ""]
    e = o["e_sure"]
    s += ["## (e) Süre", "", f"Poz → üç kare: medyan {_d(e['kare_sn'])} sn, ort {_d(e['kare_sn'], 'ort')} sn, max {_d(e['kare_sn'], 'max')} sn; "
          f"kaydetme + overlay: medyan {_d(e['isleme_sn'])} sn. Sahne hazırlığı (kamera çağrısı → ilk kare): "
          + ", ".join(f"{x['sahne_kimligi']} {x['ilk_kare_sn']} sn" for x in o["sahneler"]) + ".",
          f"Tam veri kümesi tahmini: {e['tam_veri_tahmini']['goruntu']} görüntü × {e['tam_veri_tahmini']['kare_basina_sn']} sn + {e['tam_veri_tahmini']['sahne']} sahne × "
          f"{e['tam_veri_tahmini']['sahne_hazirlik_sn_ort']} sn ≈ {e['tam_veri_tahmini']['toplam_sa']} sa (dünya yükleme süresi hariç).", ""]
    et = o["etiket"]
    s += ["## Kilitli etiket çıktısı (etiket/)", "", f"Yöntem {et['yontem']}, kenar kuralı (görünür oran eşiği), en küçük kenar ≥ {et['min_px']:g} px: {et['kutu']} kutu yazıldı, "
          f"{et['atilan']} kutu atıldı ({et['kayitli_kare']}/{o['kare']} kare bu alanı taşıyor; sınır kutusu iletisi gelmediği için etiketsiz kalan kare "
          f"{et['etiketsiz_kare']}).", ""]
    s += ["## Kenar kuralı seçenekleri için sayılar", "", "| Eşik (görünür oran) | etiketlenen hedef | eşik altı hedef | eşik altı hedefli kare | kare atılırsa kalan |",
          "|---|---|---|---|---|"]
    for k, v in o["kenar_kurali_secenekleri"].items():
        s.append(f"| {k} | {v['etiketlenen_hedef']} | {v['esik_alti_hedef']} | {v['esik_alti_hedefli_kare']} | {v['kalan_kare_kare_atilirsa']} |")
    return "\n".join(s) + "\n"


def main(argv):
    try:
        if len(argv) == 2 and argv[0] == "plan":
            return komut_plan(argv[1])
        if len(argv) == 3 and argv[0] == "pilot":
            return komut_pilot(os.path.abspath(argv[1]), os.path.abspath(argv[2]))
        if len(argv) == 4 and argv[0] == "rgb-yakala" and argv[3] in ("rgb", "tam"):
            return komut_rgb_yakala(os.path.abspath(argv[1]), os.path.abspath(argv[2]), argv[3])
        if len(argv) == 3 and argv[0] == "rgb-karsilastir":
            return komut_rgb_karsilastir(os.path.abspath(argv[1]), os.path.abspath(argv[2]))
        if len(argv) == 2 and argv[0] == "etiketsiz-agac":
            return komut_etiketsiz_agac(os.path.abspath(argv[1]))
        if len(argv) >= 3 and argv[0] == "ozet":
            return komut_ozet(os.path.abspath(argv[1]), [os.path.abspath(x) for x in argv[2:]])
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        print(f"(-) {argv[0]}: {e}", flush=True)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
