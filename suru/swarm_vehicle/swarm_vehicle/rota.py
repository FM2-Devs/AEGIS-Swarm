"""Bölge ve rota üretimi ile yapılandırma okuma. Modül yalnız standart kitaplığı kullanır (rclpy ve MAVSDK içe
aktarılmaz).

Girdi `yapilandirma/deney.env` dosyasıdır (ALAN_*, ROTA_*, CAM_*, UAV_SYS_IDS). Çıktı bölge/rota sözlüğüdür:
Alan, bölge sayısı kadar eşit genişlikte şerit bölgeye (x ekseninde yan yana) ayrılır ve her bölgede y boyunca giden
yılan (serpantin) şerit izleri üretilir. Sabit sayı yoktur. Çıktı belirlenimcidir (aynı girdi, aynı bayt). """
import json
import math
import os
import re

def _kok_bul():
    """Depo kökünü döndürür: PROJE_ROOT ortam değişkeni (kurulum/ortam.sh verir, kurulu paket için gerekli), yoksa
    kaynak ağacındaki konum."""
    ortam = os.environ.get("PROJE_ROOT")
    if ortam and os.path.isfile(os.path.join(ortam, "yapilandirma", "deney.env")):
        return ortam
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


KOK = _kok_bul()

_SATIR = re.compile(r'^([A-Z][A-Z0-9_]*)=(?:"([^"]*)"|(\S*))')

GEREKLI = ("ALAN_MERKEZ_X_M ALAN_MERKEZ_Y_M ALAN_GENISLIK_M ALAN_YUKSEKLIK_M ALAN_BOLGE_SAYISI ROTA_IRTIFA_M ROTA_ORTUSME_MIN_M ROTA_HIZ_MS "
           "CAM_WIDTH CAM_HEIGHT CAM_HFOV_DEG CAM_HFOV_RAD UAV_SYS_IDS").split()

# Yuvarlama payı: iki ondalık hane (cm). Kapsama yönünde (dışa doğru) yuvarlanır. ortusme_min_m için ayrıca küçük bir
# güvenlik payı bırakılır.
_ONDALIK = 2
_ORTUSME_PAYI_M = 0.01


def varsayilan_deney_env():
    """DENEY_ENV ortam değişkeni varsa onu, yoksa depodaki yapilandirma/deney.env yolunu verir."""
    return os.environ.get("DENEY_ENV") or os.path.join(KOK, "yapilandirma", "deney.env")


def aktif_kosu_klasoru():
    """Yaşayan koşunun klasörünü (kosu/kosu.sh `aktif` işaretinden) verir. Yoksa None döner."""
    aktif = os.path.join(KOK, ".generated", "kosular", "aktif")
    if not os.path.isfile(aktif):
        return None
    with open(aktif, encoding="utf-8") as f:
        kimlik = f.read().strip()
    klasor = os.path.join(KOK, ".generated", "kosular", kimlik)
    return klasor if kimlik and os.path.isdir(klasor) else None


def deney_env_oku(yol=None):
    """`KEY="değer"` satırlarını sözlüğe okur (bash'te `source` edilen dosyayla aynı basit biçim)."""
    yol = yol or varsayilan_deney_env()
    veri = {}
    with open(yol, encoding="utf-8") as f:
        for satir in f:
            m = _SATIR.match(satir.strip())
            if m:
                veri[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return veri


def kalibrasyon_kimligi_oku(yol=None):
    """`yapilandirma/kamera_kalibrasyon.json` içindeki `kalibrasyon_kimligi` değerini verir (merkezi mod görüntü iletisi
    bunu taşır). Dosya ya da alan yoksa RuntimeError fırlatır."""
    import json
    yol = yol or os.path.join(KOK, "yapilandirma", "kamera_kalibrasyon.json")
    try:
        with open(yol, encoding="utf-8") as f:
            kimlik = json.load(f).get("kalibrasyon_kimligi")
    except (OSError, ValueError) as e:
        raise RuntimeError(f"kamera kalibrasyon dosyası okunamadı ({yol}): {e}") from None
    if not isinstance(kimlik, str) or not kimlik:
        raise RuntimeError(f"kalibrasyon_kimligi yok ya da geçersiz ({yol})")
    return kimlik


def sayi(metin):
    """Yapılandırma sayısı: tam sayıysa int, değilse float (çıktı JSON'unda `300` ile `300.0` ayrımı korunur)."""
    f = float(metin)
    return int(f) if f == int(f) else f


def _asagi(v):
    return math.floor(round(v * 10 ** _ONDALIK, 6)) / 10 ** _ONDALIK + 0.0


def _yukari(v):
    return math.ceil(round(v * 10 ** _ONDALIK, 6)) / 10 ** _ONDALIK + 0.0


def _yakin(v):
    return round(v, _ONDALIK) + 0.0


def uret(ham):
    """Yapılandırma sözlüğünden (deney_env_oku çıktısı) bölge/rota sözlüğünü üretir."""
    eksik = [k for k in GEREKLI if k not in ham]
    if eksik:
        raise ValueError("yapılandırmada eksik anahtar: " + ", ".join(eksik))
    mx, my = sayi(ham["ALAN_MERKEZ_X_M"]), sayi(ham["ALAN_MERKEZ_Y_M"])
    gen, yuk = sayi(ham["ALAN_GENISLIK_M"]), sayi(ham["ALAN_YUKSEKLIK_M"])
    n_bolge = int(ham["ALAN_BOLGE_SAYISI"])
    irtifa, ortusme, hiz = sayi(ham["ROTA_IRTIFA_M"]), sayi(ham["ROTA_ORTUSME_MIN_M"]), sayi(ham["ROTA_HIZ_MS"])
    w_px, h_px = int(ham["CAM_WIDTH"]), int(ham["CAM_HEIGHT"])
    hfov_deg, hfov_rad = float(ham["CAM_HFOV_DEG"]), float(ham["CAM_HFOV_RAD"])
    arac_kimlikleri = [int(x) for x in ham["UAV_SYS_IDS"].split()]
    if n_bolge < 1 or n_bolge > len(arac_kimlikleri):
        raise ValueError(f"ALAN_BOLGE_SAYISI ({n_bolge}) 1..{len(arac_kimlikleri)} aralığında olmalı (UAV_SYS_IDS uzunluğu)")
    if n_bolge != len(arac_kimlikleri):
        raise ValueError(f"her araca bir bölge: ALAN_BOLGE_SAYISI ({n_bolge}) = UAV_SYS_IDS uzunluğu ({len(arac_kimlikleri)}) olmalı")

    w = 2 * irtifa * math.tan(hfov_rad / 2)          # iz genişliği (m)
    yarim_boy = (w / 2) * h_px / w_px                # iz boyunca yarı kamera ayak izi (m). Görüntünün yatay ekseni uçuş yönüne diktir
    x0, y0 = mx - gen / 2, my - yuk / 2
    bolge_gen = gen / n_bolge

    bolgeler, rotalar = [], []
    for k in range(n_bolge):
        bx0, bx1 = x0 + k * bolge_gen, x0 + (k + 1) * bolge_gen
        by0, by1 = y0, y0 + yuk
        bolgeler.append({"bolge_kimligi": f"B{k + 1}", "arac_kimligi": arac_kimlikleri[k],
                         "x_min": sayi(repr(bx0)), "x_max": sayi(repr(bx1)), "y_min": sayi(repr(by0)), "y_max": sayi(repr(by1))})
# şerit izi sayısı: ilk iz sol kenarı, son iz sağ kenarı kapsar. Komşu örtüşmesi >= ortusme (+ yuvarlama payı) olur
        if bx1 - bx0 <= w:
            merkezler = [_yakin((bx0 + bx1) / 2)]
        else:
            m = math.ceil((bx1 - bx0 - w) / (w - ortusme - _ORTUSME_PAYI_M) - 1e-9) + 1
            ilk, son = bx0 + w / 2, bx1 - w / 2
            adim = (son - ilk) / (m - 1)
            merkezler = [_asagi(ilk)] + [_yakin(ilk + i * adim) for i in range(1, m - 1)] + [_yukari(son)]
        if by1 - by0 <= 2 * yarim_boy:
            raise ValueError(f"bölge {k + 1} y boyu ({by1 - by0:g} m) iz ayak izi boyundan ({2 * yarim_boy:.2f} m) kısa")
        y_alt, y_ust = _asagi(by0 + yarim_boy), _yukari(by1 - yarim_boy)
        noktalar = []
        for i, cx in enumerate(merkezler):
            ucu = (y_alt, y_ust) if i % 2 == 0 else (y_ust, y_alt)   # yılan: bir iz kuzeye, sonraki güneye
            noktalar.append([cx, ucu[0]])
            noktalar.append([cx, ucu[1]])
        rotalar.append({"arac_kimligi": arac_kimlikleri[k], "noktalar": noktalar})

    return {
        "surum": 1, "tur": "bolge_rota",
        "alan": {"cerceve": "yerel_ENU", "merkez_m": [mx, my], "genislik_m": gen, "yukseklik_m": yuk},
        "irtifa_m": irtifa, "hiz_ms": hiz,
        "serit": {"hfov_derece": hfov_deg, "iz_genisligi_m": round(w, 3), "ortusme_min_m": ortusme},
        "bolgeler": bolgeler, "rotalar": rotalar,
    }


def json_metni(d):
    """Belirlenimci seri hâli: 2 boşluk girinti, UTF-8, sonda satır sonu."""
    return json.dumps(d, indent=2, ensure_ascii=False) + "\n"


def rota_oku(yol, arac_kimligi):
    """Bölge/rota dosyasından bir İHA'nın rotasını [(x, y), ...] (yerel ENU, m) ve bölge kimliğini okur."""
    with open(yol, encoding="utf-8") as f:
        d = json.load(f)
    rota = next((r for r in d["rotalar"] if r["arac_kimligi"] == arac_kimligi), None)
    bolge = next((b for b in d["bolgeler"] if b["arac_kimligi"] == arac_kimligi), None)
    if rota is None or bolge is None:
        raise KeyError(f"araç {arac_kimligi} için rota ya da bölge yok: {yol}")
    return [(float(x), float(y)) for x, y in rota["noktalar"]], bolge["bolge_kimligi"]


def ilk_dogru_yonu_derece(noktalar):
    """Rotanın ilk bacağının (1. noktadan 2. noktaya) yönünü kuzeyden saat yönünde derece olarak verir, aralık [0, 360)
    (PX4/MAVSDK yaw çerçevesi, NED). Rota 2 noktadan kısaysa ya da ilk iki nokta aynıysa None döner (yönelim hedefi
    yok). Yön rotadan hesaplanır, sabit açı yoktur."""
    if len(noktalar) < 2:
        return None
    dx, dy = noktalar[1][0] - noktalar[0][0], noktalar[1][1] - noktalar[0][1]
    if math.hypot(dx, dy) < 1e-6:
        return None
    return math.degrees(math.atan2(dx, dy)) % 360.0


def yaw_ned_derece(q_wxyz):
    """Gövde (FRD) → yerel NED kuaterniyonundan (w, x, y, z) yaw açısını kuzeyden saat yönünde derece olarak verir,
    aralık [0, 360)."""
    w, x, y, z = q_wxyz
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))) % 360.0


def aci_farki_derece(a, b):
    """a − b açısını [-180, 180) aralığına sararak verir (derece)."""
    return (a - b + 180.0) % 360.0 - 180.0


_QOS_DEGERLER = {"GUVENILIRLIK": ("reliable", "best_effort"), "GECMIS": ("keep_last", "keep_all"), "DAYANIKLILIK": ("volatile", "transient_local")}


def kare_sonuc_qos_ayar(ham):
    """`QOS_KARE_SONUC_*` anahtarlarından kare sonucu konusunun QoS ayarını verir (rclpy gerekmez): {guvenilirlik,
    gecmis, derinlik, dayaniklilik}. Geçersiz değerde ValueError fırlatır. Kare sonucu konusu reliable ister,
    best_effort kabul edilmez. İHA (yayımcı) ve yer istasyonu (abone) aynı sözlükten QoSProfile kurar."""
    d = {}
    for ad, izinli in _QOS_DEGERLER.items():
        v = ham.get("QOS_KARE_SONUC_" + ad, "")
        if v not in izinli:
            raise ValueError(f"QOS_KARE_SONUC_{ad}={v!r}: {' | '.join(izinli)} olmalı")
        d[ad.lower()] = v
    if d["guvenilirlik"] != "reliable":
        raise ValueError("QOS_KARE_SONUC_GUVENILIRLIK reliable olmalı")
    try:
        derinlik = int(ham["QOS_KARE_SONUC_DERINLIK"])
    except (KeyError, ValueError):
        raise ValueError("QOS_KARE_SONUC_DERINLIK tam sayı olmalı") from None
    if derinlik < 1:
        raise ValueError("QOS_KARE_SONUC_DERINLIK >= 1 olmalı")
    d["derinlik"] = derinlik
    d["gecmis"] = d.pop("gecmis")
    return d
