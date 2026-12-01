#!/usr/bin/env python3
"""Dosya biçimi doğrulayıcı. Deney boyunca üretilen dosyaların alan tiplerini, değer aralıklarını ve iç tutarlılığını
denetler.

Denetlenen JSON dosyaları: sahne, bölge/rota, kamera kalibrasyonu, hedef listesi, sahne listesi, koşu üst verisi, veri
kümesi üst verisi, eğitim kaydı, pilot ölçüm kaydı ve epoch seçimi. Denetlenen JSON Lines dosyaları: kare olay kaydı,
araç durum kaydı, kare sonucu, işçi kaynak kaydı ve veri kare eşleme kaydı (diğer türler aşağıda sayılmıştır).

Kullanım:
  sozlesme_dogrula.py [--yapilandirma yapilandirma/deney.env] <dosya.json> [--sahne sahne.json]
  sozlesme_dogrula.py [--yapilandirma ...] --hedef-listesi-uret <sahne.json>
  sozlesme_dogrula.py [--yapilandirma ...] --kare-asamalari <koşu_klasörü>   (kare başına aşama damgası tamlığı ve sırası)
Dosya türü dosyadaki "tur" alanından anlaşılır (sahne | bolge_rota | kamera_kalibrasyon | hedef_listesi | sahne_listesi
| kosu_ustveri | cpu_esleme | nihai_rapor | kosu_olcum | sayac_kaydi | veri_kumesi | etiket_kontrol | egitim_kaydi |
egitim_pilot | epoch_secimi | kosu_plani | h_hesabi). Uzantısı .jsonl olan dosya JSON Lines'tır (satır başına bir JSON
nesnesi). Tür ilk dolu satırdan anlaşılır: kare_olay (öntanımlı), arac_durum_kaydi, kare_sonuc, isci_kaynak,
isci_baslangic, gorev_olay, telemetri, kare_poz, kuyruk_durumu, isleme_kuyrugu, kuyruk_tasmasi, veri_kare ya da
kosu_otomasyon_kaydi. --sahne yalnız hedef_listesi içindir: listenin verilen sahnedeki hedeflerle birebir aynı olduğu da
denetlenir. Çıkış: 0 geçerli, 1 geçersiz (Türkçe, alan yoluyla "nokta nokta" hata listesi), 2 kullanım ya da okuma
hatası. Yalnız standart kitaplığı kullanır. Eşikler ve aralıklar yapilandirma/deney.env'den okunur (tek kaynak). """
import hashlib
import json
import math
import os
import re
import sys

SURUM = 1
KIMLIK_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


# --- Yapılandırma (yapilandirma/deney.env: KEY="değer" satırları) ---
def yapilandirma_yukle(yol):
    veri = {}
    with open(yol, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            m = re.match(r'^([A-Z][A-Z0-9_]*)=(?:"([^"]*)"|(\S*))', ln)
            if m:
                veri[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return veri


class YapilandirmaTutarsiz(ValueError):
    """Yapılandırma okundu ama anahtarlar birbiriyle ya da makine ayarıyla çelişiyor (HFOV derece/radyan, geçici port
    aralığı)."""


class Yapilandirma:
    GEREKLI = (
        "ALAN_MERKEZ_X_M ALAN_MERKEZ_Y_M ALAN_GENISLIK_M ALAN_YUKSEKLIK_M ALAN_KENAR_PAYI_M ALAN_BOLGE_SAYISI ROTA_IRTIFA_M ROTA_ORTUSME_MIN_M ROTA_HIZ_MS "
        "SAHNE_BOLUMLER SAHNE_SINIFLAR SAHNE_TEST_INSAN SAHNE_TEST_ENKAZ SAHNE_MERKEZ_MESAFE_TEST_M SAHNE_MERKEZ_MESAFE_DIGER_M SAHNE_DIGER_HEDEF_MAKS "
        "SAHNE_INSAN_VARYANTLARI SAHNE_ENKAZ_VARYANTLARI SAHNE_TEST_OZEL_INSAN SAHNE_TEST_OZEL_ENKAZ SAHNE_ZEMIN_VARYANTLARI "
        "SAHNE_GUNES_YUKSEKLIK_MIN_DERECE SAHNE_GUNES_YUKSEKLIK_MAKS_DERECE KAL_KAMERA_KONUM_Z_M CAM_WIDTH CAM_HEIGHT CAM_HFOV_DEG CAM_HFOV_RAD UAV_SYS_IDS "
        "CAM_RATE_HZ KOSU_MIMARILER MODEL_SINIFLAR INF_CONF INF_MAX_DET BIRLESTIRME_ARALIK_M POZ_ARALIK_SINIR_MS"
    ).split()

    def __init__(self, ham):
        eksik = [k for k in self.GEREKLI if k not in ham]
        if eksik:
            raise ValueError("yapılandırmada eksik anahtar: " + ", ".join(eksik))
        self.h = ham
        f = float
        self.merkez = (f(ham["ALAN_MERKEZ_X_M"]), f(ham["ALAN_MERKEZ_Y_M"]))
        self.genislik, self.yukseklik = f(ham["ALAN_GENISLIK_M"]), f(ham["ALAN_YUKSEKLIK_M"])
        self.kenar_payi = f(ham["ALAN_KENAR_PAYI_M"])
        self.bolge_sayisi = int(ham["ALAN_BOLGE_SAYISI"])
        self.irtifa, self.ortusme_min, self.hiz = f(ham["ROTA_IRTIFA_M"]), f(ham["ROTA_ORTUSME_MIN_M"]), f(ham["ROTA_HIZ_MS"])
        self.bolumler = ham["SAHNE_BOLUMLER"].split()
        self.siniflar = ham["SAHNE_SINIFLAR"].split()
        self.test_sayi = {"insan": int(ham["SAHNE_TEST_INSAN"]), "enkaz": int(ham["SAHNE_TEST_ENKAZ"])}
        self.mesafe_test, self.mesafe_diger = f(ham["SAHNE_MERKEZ_MESAFE_TEST_M"]), f(ham["SAHNE_MERKEZ_MESAFE_DIGER_M"])
        self.diger_maks = int(ham["SAHNE_DIGER_HEDEF_MAKS"])
        self.varyant = {"insan": ham["SAHNE_INSAN_VARYANTLARI"].split(), "enkaz": ham["SAHNE_ENKAZ_VARYANTLARI"].split()}
        self.test_ozel = {"insan": ham["SAHNE_TEST_OZEL_INSAN"].split(), "enkaz": ham["SAHNE_TEST_OZEL_ENKAZ"].split()}
        self.zemin = ham["SAHNE_ZEMIN_VARYANTLARI"].split()
        self.gunes_min, self.gunes_maks = f(ham["SAHNE_GUNES_YUKSEKLIK_MIN_DERECE"]), f(ham["SAHNE_GUNES_YUKSEKLIK_MAKS_DERECE"])
        self.kal_z = f(ham["KAL_KAMERA_KONUM_Z_M"])
        self.w_px, self.h_px = int(ham["CAM_WIDTH"]), int(ham["CAM_HEIGHT"])
        self.hfov_deg, self.hfov_rad = f(ham["CAM_HFOV_DEG"]), f(ham["CAM_HFOV_RAD"])
        self._sabit_port_denetimi(ham)
        # İki anahtar aynı HFOV'u anlatmalı (rota ve kalibrasyon radyan, doğrulayıcı derece kullanır).
        if abs(math.radians(self.hfov_deg) - self.hfov_rad) > 1e-6:
            raise YapilandirmaTutarsiz(f"CAM_HFOV_DEG={ham['CAM_HFOV_DEG']} ({math.radians(self.hfov_deg):.7f} rad) ile CAM_HFOV_RAD={ham['CAM_HFOV_RAD']} tutarsız (|fark| > 1e-6)")
        self.arac_kimlikleri = [int(x) for x in ham["UAV_SYS_IDS"].split()]
        self.kamera_hz = f(ham["CAM_RATE_HZ"])
        self.mimariler = ham["KOSU_MIMARILER"].split()
        self.model_siniflari = ham["MODEL_SINIFLAR"].split()
        self.guven_esigi, self.max_det = f(ham["INF_CONF"]), int(ham["INF_MAX_DET"])
        self.birlestirme_aralik = f(ham["BIRLESTIRME_ARALIK_M"])
        self.poz_aralik_sinir_ms = f(ham["POZ_ARALIK_SINIR_MS"])

    @staticmethod
    def _sabit_port_denetimi(ham):
        """Sabit portlar (gRPC, PX4 MAVLink, merkezi mod ve sentetik yük dinleme portları) Linux geçici port aralığının
        dışında olmalıdır. Aralık makinenin ayarıdır ve çalışma anında okunur. Okunamazsa denetlenemez: sessiz geçilmez,
        stderr'e `(!)` uyarısı yazılır."""
        try:
            with open("/proc/sys/net/ipv4/ip_local_port_range", encoding="ascii") as f:
                alt, ust = (int(x) for x in f.read().split())
        except (OSError, ValueError) as e:
            print(f"(!) UYARI: geçici port aralığı okunamadı (/proc/sys/net/ipv4/ip_local_port_range: {e!r}); sabit portların aralık dışında olduğu DENETLENEMEDİ", file=sys.stderr)
            return
        n = len(ham["UAV_SYS_IDS"].split())
        portlar = [("MAVSDK_GRPC_PORTS", int(p)) for p in ham.get("MAVSDK_GRPC_PORTS", "").split()]
        portlar += [("PX4_MAVLINK_PORTS", int(p)) for p in ham.get("PX4_MAVLINK_PORTS", "").split()]
        for anahtar in ("MERKEZI_TCP_PORT_TABAN", "SENTETIK_YUK_PORT_TABAN"):
            if anahtar in ham:
                portlar += [(anahtar, int(ham[anahtar]) + i) for i in range(n)]
        icinde = [f"{ad}={p}" for ad, p in portlar if alt <= p <= ust]
        if icinde:
            raise YapilandirmaTutarsiz(f"sabit port(lar) Linux geçici port aralığının ({alt}–{ust}) içinde: {', '.join(icinde)}; başka sürecin giden bağlantısı portu alıp dinlemeyi engelleyebilir")

    @property
    def x_aralik(self):
        return self.merkez[0] - self.genislik / 2, self.merkez[0] + self.genislik / 2

    @property
    def y_aralik(self):
        return self.merkez[1] - self.yukseklik / 2, self.merkez[1] + self.yukseklik / 2

    @property
    def iz_genisligi(self):
        return 2 * self.irtifa * math.tan(self.hfov_rad / 2)


# --- Hata biriktirici ve tür denetim yardımcıları ---
class Hatalar:
    def __init__(self):
        self.liste = []

    def ekle(self, yol, ileti):
        self.liste.append(f"{yol}: {ileti}")


def sayi_mi(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def tam_sayi_mi(v):
    return isinstance(v, int) and not isinstance(v, bool)


def alan_denetle(h, yol, d, zorunlu, istege_bagli=()):
    """Sözlük mü, zorunlu alanlar var mı, bilinmeyen alan yok mu? Sözlük değilse False döner."""
    if not isinstance(d, dict):
        h.ekle(yol, "nesne (sözlük) olmalı")
        return False
    for k in zorunlu:
        if k not in d:
            h.ekle(f"{yol}.{k}" if yol else k, "zorunlu alan eksik")
    for k in d:
        if k not in zorunlu and k not in istege_bagli:
            h.ekle(f"{yol}.{k}" if yol else k, "bilinmeyen alan")
    return True


def alan_sinirlari_denetle(h, c, yol, a):
    """Dosyadaki alan tanımı yapılandırmadaki alanla birebir aynı olmalı (tüm sahnelerde aynı alan)."""
    if not alan_denetle(h, yol, a, ["cerceve", "merkez_m", "genislik_m", "yukseklik_m"]):
        return
    if a.get("cerceve") != "yerel_ENU":
        h.ekle(f"{yol}.cerceve", f"'yerel_ENU' olmalı (bulunan: {a.get('cerceve')!r})")
    m = a.get("merkez_m")
    if not (isinstance(m, list) and len(m) == 2 and all(sayi_mi(x) for x in m)):
        h.ekle(f"{yol}.merkez_m", "[x, y] iki sayı olmalı")
    elif abs(m[0] - c.merkez[0]) > 1e-9 or abs(m[1] - c.merkez[1]) > 1e-9:
        h.ekle(f"{yol}.merkez_m", f"yapılandırmadaki alan merkeziyle ({c.merkez[0]:g}, {c.merkez[1]:g}) aynı olmalı (bulunan: {m})")
    for k, beklenen in (("genislik_m", c.genislik), ("yukseklik_m", c.yukseklik)):
        v = a.get(k)
        if not sayi_mi(v):
            h.ekle(f"{yol}.{k}", "sayı olmalı")
        elif abs(v - beklenen) > 1e-9:
            h.ekle(f"{yol}.{k}", f"yapılandırmadaki alanla ({beklenen:g} m) aynı olmalı (bulunan: {v:g})")


def ust_alanlar(h, d, tur):
    if d.get("surum") != SURUM:
        h.ekle("surum", f"{SURUM} olmalı (bulunan: {d.get('surum')!r})")
    if d.get("tur") != tur:
        h.ekle("tur", f"'{tur}' olmalı (bulunan: {d.get('tur')!r})")


# --- Sahne --- Yerleşim geometrisi (yerel ENU, m): dikdörtgen taban ve çokgen uzaklığı. Sahne üreticisi
# (dunya/uretim/sahne_uret.py) aynı işlevleri kullanır.
def dikdortgen(x, y, yon_derece, gx, gy):
    """Merkez (x, y), yönelim (derece, +x'ten saat yönünün tersine), model çerçevesinde x boyu gx ve y boyu gy olan
    dikdörtgenin köşeleri."""
    a = math.radians(yon_derece)
    ca, sa = math.cos(a), math.sin(a)
    return [(x + ca * u - sa * v, y + sa * u + ca * v) for u, v in ((gx / 2, gy / 2), (-gx / 2, gy / 2), (-gx / 2, -gy / 2), (gx / 2, -gy / 2))]


def _nokta_parca(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _icinde(p, P):
    """Nokta dışbükey çokgenin (köşeler sıralı) içinde mi?"""
    isaret = 0
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        cr = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if cr != 0:
            if isaret == 0:
                isaret = 1 if cr > 0 else -1
            elif (cr > 0) != (isaret > 0):
                return False
    return True


def nokta_cokgen_uzaklik(p, P):
    if _icinde(p, P):
        return 0.0
    return min(_nokta_parca(p, P[i], P[(i + 1) % len(P)]) for i in range(len(P)))


def cokgen_uzaklik(A, B):
    """İki dışbükey çokgen arasındaki en kısa yatay uzaklık (kesişirse ya da biri ötekinin içindeyse 0)."""
    if any(_icinde(p, B) for p in A) or any(_icinde(p, A) for p in B):
        return 0.0
    def kesisir(a, b, c_, d_):
        def yon(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (yon(a, b, c_) > 0) != (yon(a, b, d_) > 0) and (yon(c_, d_, a) > 0) != (yon(c_, d_, b) > 0)
    en = float("inf")
    for i in range(len(A)):
        a, b = A[i], A[(i + 1) % len(A)]
        for j in range(len(B)):
            c_, d_ = B[j], B[(j + 1) % len(B)]
            if kesisir(a, b, c_, d_):
                return 0.0
            en = min(en, _nokta_parca(a, c_, d_), _nokta_parca(b, c_, d_), _nokta_parca(c_, a, b), _nokta_parca(d_, a, b))
    return en


# Yol kesimlerinin birbirine değdiği sayılan en büyük açıklık (m).
YOL_TEMAS_M = 0.05


def yollar_dokunur(a, b):
    """İki yol kesimi birbirine değiyor mu? Kesim: eksen x (sabit x = konum_m, y boyunca [bas_m, bit_m]) ya da y (sabit
    y, x boyunca). Dik kesimler için kesişim noktası iki kesimin aralığında olmalı (uçlar dahil). Aynı eksenli kesimler
    aynı konumda olmalı ve aralıkları değmeli."""
    e = YOL_TEMAS_M
    if a["eksen"] == b["eksen"]:
        return abs(a["konum_m"] - b["konum_m"]) < e and a["bas_m"] <= b["bit_m"] + e and b["bas_m"] <= a["bit_m"] + e
    x, y = (a, b) if a["eksen"] == "x" else (b, a)
    return x["bas_m"] - e <= y["konum_m"] <= x["bit_m"] + e and y["bas_m"] - e <= x["konum_m"] <= y["bit_m"] + e


def yol_bilesenleri(yollar):
    """Birbirine değen yol kesimlerinden oluşan bağlı bileşenler (kesim indeksleri listeleri)."""
    ata = list(range(len(yollar)))

    def bul(i):
        while ata[i] != i:
            ata[i] = ata[ata[i]]
            i = ata[i]
        return i
    for i in range(len(yollar)):
        for j in range(i + 1, len(yollar)):
            if yollar_dokunur(yollar[i], yollar[j]):
                ata[bul(i)] = bul(j)
    gruplar = {}
    for i in range(len(yollar)):
        gruplar.setdefault(bul(i), []).append(i)
    return list(gruplar.values())


def ortme_katsayisi(c):
    """k = tan(yarı köşegen görüş açısı): görüntü köşesindeki yer noktasından kameraya giden ışının düşeyle açısının
    tanjantı (yapılandırmadaki HFOV ve çözünürlükten)."""
    tx = math.tan(c.hfov_rad / 2)
    return math.hypot(tx, tx * c.h_px / c.w_px)


class SahneKurallari:
    """Yollu yıkık şehir sahnesi kuralları: yapilandirma/deney.env sahne anahtarları ve sahne varlık dosyası (varyant →
    model, model geometrisi)."""
    ANAHTARLAR = ("SAHNE_VARLIK_LISTESI SAHNE_ENKAZ_MESAFE_M SAHNE_ORTME_PAYI_M SAHNE_INSAN_MOLOZ_M SAHNE_KALKIS_YARICAP_M SAHNE_BINA_YUKSEKLIK_MAKS_M "
                  "SAHNE_ARAC SAHNE_MOLOZ_HALKA_M SAHNE_YOL_ANA_GENISLIK_M SAHNE_YOL_ARA_GENISLIK_M SAHNE_ZEMIN_KARO_M UAV_START_POSES").split()

    def __init__(self, c):
        ham = c.h
        eksik = [k for k in self.ANAHTARLAR if k not in ham]
        if eksik:
            raise ValueError("yapılandırmada sahne anahtarı eksik: " + ", ".join(eksik))
        f = float
        self.enkaz_mesafe, self.ortme_payi = f(ham["SAHNE_ENKAZ_MESAFE_M"]), f(ham["SAHNE_ORTME_PAYI_M"])
        self.insan_moloz, self.kalkis_r = f(ham["SAHNE_INSAN_MOLOZ_M"]), f(ham["SAHNE_KALKIS_YARICAP_M"])
        self.bina_h_maks = f(ham["SAHNE_BINA_YUKSEKLIK_MAKS_M"])
        self.arac_min, self.arac_maks = (int(x) for x in ham["SAHNE_ARAC"].split())
        self.halka_dis = f(ham["SAHNE_MOLOZ_HALKA_M"].split()[1])
        self.yol_genislikleri = {f(ham["SAHNE_YOL_ANA_GENISLIK_M"]), f(ham["SAHNE_YOL_ARA_GENISLIK_M"])}
        self.karo = f(ham["SAHNE_ZEMIN_KARO_M"])
        self.kalkis = [tuple(f(v) for v in p.split(",")[:2]) for p in ham["UAV_START_POSES"].split()]
        self.k = ortme_katsayisi(c)
        tx = math.tan(c.hfov_rad / 2)
        # Zemin taşma payı (yerdeki iz yarı köşegeni).
        self.gorus_payi = c.irtifa * math.hypot(tx, tx * c.h_px / c.w_px)
        yol = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ham["SAHNE_VARLIK_LISTESI"])
        with open(yol, encoding="utf-8") as fh:
            liste = json.load(fh)
        self.modeller = liste["modeller"]
        self.varyantlar = liste["varyantlar"]
        self.dokular = set(liste["dokular"]["moloz"]) | {liste["dokular"][k] for k in ("kiris", "leke")}

    def hedef_geometri(self, varyant):
        """(taban [x, y], yükseklik): varyantın eşlendiği sahne modelinden. Yoksa None."""
        m = self.modeller.get(self.varyantlar.get(varyant, ""), {})
        g = m.get("geometri")
        return (g["taban_m"], g["yukseklik_m"]) if g else None


ARKA_PLAN_ALANLARI = ["kapsam_m", "zemin_karo_m", "zemin_yonelim_derece", "zemin_lekeleri", "kaldirim_m", "yollar", "binalar", "araclar", "bariyerler", "moloz"]
MOLOZ_TURLERI = ("parca", "kiris", "leke")


def _yapi_listesi_denetle(h, sk, yol, liste, roller, olcek_var):
    """binalar / araclar / bariyerler: [(kimlik, çokgen, yükseklik)] döndürür."""
    out = []
    if not isinstance(liste, list):
        h.ekle(yol, "liste olmalı")
        return out
    gorulen = set()
    zor = ["kimlik", "model", "x", "y", "yonelim_derece", "taban_m", "yukseklik_m"] + (["olcek"] if olcek_var else [])
    for i, b in enumerate(liste):
        y = f"{yol}[{i}]"
        if not alan_denetle(h, y, b, zor):
            continue
        k = b.get("kimlik")
        if not (isinstance(k, str) and KIMLIK_RE.match(k)) or k in gorulen:
            h.ekle(f"{y}.kimlik", "tekil, 1-64 karakter, yalnız harf/rakam/_/- olmalı")
        gorulen.add(k)
        m = sk.modeller.get(b.get("model"))
        if m is None or m.get("rol") not in roller:
            h.ekle(f"{y}.model", f"sahne varlık listesinde {roller} rolünde bir model olmalı (bulunan: {b.get('model')!r})")
            continue
        if not all(sayi_mi(b.get(a)) for a in ("x", "y", "yonelim_derece", "yukseklik_m")):
            h.ekle(y, "x, y, yonelim_derece, yukseklik_m sayı olmalı")
            continue
        tb = b.get("taban_m")
        g = m["geometri"]
        if not (isinstance(tb, list) and len(tb) == 2 and all(sayi_mi(v) for v in tb)) or any(abs(a - c_) > 0.01 for a, c_ in zip(tb, g["taban_m"])) \
                or abs(b["yukseklik_m"] - g["yukseklik_m"]) > 0.01:
            h.ekle(y, f"taban_m/yukseklik_m varlık listesindeki geometriyle ({g['taban_m']}, {g['yukseklik_m']}) aynı olmalı")
            continue
        if olcek_var and b.get("olcek") != m["olcek"]:
            h.ekle(f"{y}.olcek", f"varlık listesindeki ölçekle ({m['olcek']}) aynı olmalı")
        out.append((k, dikdortgen(b["x"], b["y"], b["yonelim_derece"], tb[0], tb[1]), b["yukseklik_m"]))
    return out


def sahne_arka_plan_denetle(h, c, d, hedefler):
    """Arka plan (yollar, binalar, araçlar, bariyerler, moloz) biçimi ve yerleşim kuralları. `hedefler`: [(kimlik,
    sınıf, x, y, yönelim, varyant)] (biçimi geçerli olanlar)."""
    if "arka_plan" not in d:
        # Eksik alan üst düzeyde raporlandı.
        return
    try:
        sk = SahneKurallari(c)
    except (OSError, ValueError, KeyError) as e:
        h.ekle("arka_plan", f"sahne kuralları yüklenemedi: {e}")
        return
    a = d.get("arka_plan")
    if not alan_denetle(h, "arka_plan", a, ARKA_PLAN_ALANLARI):
        return
    for k in ("kapsam_m", "zemin_karo_m", "zemin_yonelim_derece", "kaldirim_m"):
        if not sayi_mi(a.get(k)):
            h.ekle(f"arka_plan.{k}", "sayı olmalı")
            return
    yari = max(c.genislik, c.yukseklik) / 2
    if a["kapsam_m"] < yari + sk.gorus_payi:
        h.ekle("arka_plan.kapsam_m", f"zemin alan kenarından en az kamera görüş payı ({sk.gorus_payi:.2f} m) kadar taşmalı: kapsam ≥ {yari + sk.gorus_payi:.2f} m (bulunan: {a['kapsam_m']:g})")
    if abs(a["zemin_karo_m"] - sk.karo) > 1e-9:
        h.ekle("arka_plan.zemin_karo_m", f"SAHNE_ZEMIN_KARO_M ({sk.karo:g}) olmalı")
    if a["zemin_yonelim_derece"] not in (0, 90, 180, 270):
        h.ekle("arka_plan.zemin_yonelim_derece", "0, 90, 180 ya da 270 olmalı")
    zl = a.get("zemin_lekeleri")
    if not isinstance(zl, list):
        h.ekle("arka_plan.zemin_lekeleri", "liste olmalı")
    else:
        for i, z in enumerate(zl):
            if alan_denetle(h, f"arka_plan.zemin_lekeleri[{i}]", z, ["x", "y", "yonelim_derece", "boyut_m"]):
                if not (all(sayi_mi(z.get(v)) for v in ("x", "y", "yonelim_derece")) and isinstance(z.get("boyut_m"), list) and len(z["boyut_m"]) == 2
                        and all(sayi_mi(v) and v > 0 for v in z["boyut_m"])):
                    h.ekle(f"arka_plan.zemin_lekeleri[{i}]", "x, y, yonelim_derece sayı; boyut_m 2 pozitif sayı olmalı")
    yollar = a.get("yollar")
    gecerli_yollar = []
    if not isinstance(yollar, list) or not yollar:
        h.ekle("arka_plan.yollar", "boş olmayan liste olmalı")
    else:
        for i, r in enumerate(yollar):
            if alan_denetle(h, f"arka_plan.yollar[{i}]", r, ["eksen", "konum_m", "genislik_m", "bas_m", "bit_m"]):
                if r.get("eksen") not in ("x", "y") or not all(sayi_mi(r.get(v)) for v in ("konum_m", "bas_m", "bit_m")) or r.get("genislik_m") not in sk.yol_genislikleri:
                    h.ekle(f"arka_plan.yollar[{i}]", f"eksen 'x'|'y', konum_m/bas_m/bit_m sayı, genislik_m {sorted(sk.yol_genislikleri)} değerlerinden biri olmalı")
                elif not -a["kapsam_m"] - 1e-6 <= r["bas_m"] < r["bit_m"] <= a["kapsam_m"] + 1e-6:
                    h.ekle(f"arka_plan.yollar[{i}]", f"−kapsam ≤ bas_m < bit_m ≤ kapsam olmalı (bulunan: {r['bas_m']:g}, {r['bit_m']:g})")
                else:
                    gecerli_yollar.append(r)
        if gecerli_yollar and len(gecerli_yollar) == len(yollar):
            b = yol_bilesenleri(gecerli_yollar)
            if len(b) > 1:
                h.ekle("arka_plan.yollar", f"yollar birbirine bağlı değil: {len(b)} kopuk yol ağı (en küçüğü kesim {sorted(min(b, key=len))})")
    binalar = _yapi_listesi_denetle(h, sk, "arka_plan.binalar", a.get("binalar"), ("bina", "buyuk_bina"), True)
    araclar = _yapi_listesi_denetle(h, sk, "arka_plan.araclar", a.get("araclar"), ("arac",), False)
    bariyerler = _yapi_listesi_denetle(h, sk, "arka_plan.bariyerler", a.get("bariyerler"), ("bariyer",), False)
    for b in a.get("binalar") if isinstance(a.get("binalar"), list) else []:
        if isinstance(b, dict) and sayi_mi(b.get("yukseklik_m")) and b["yukseklik_m"] > sk.bina_h_maks + 1e-9:
            h.ekle("arka_plan.binalar", f"'{b.get('kimlik')}' yüksekliği {b['yukseklik_m']:g} m, en çok {sk.bina_h_maks:g} m olmalı (SAHNE_BINA_YUKSEKLIK_MAKS_M)")
    if isinstance(a.get("araclar"), list) and not sk.arac_min <= len(a["araclar"]) <= sk.arac_maks:
        h.ekle("arka_plan.araclar", f"araç sayısı {sk.arac_min}–{sk.arac_maks} olmalı (bulunan: {len(a['araclar'])})")
    moloz = []
    if not isinstance(a.get("moloz"), list):
        h.ekle("arka_plan.moloz", "liste olmalı")
    else:
        for i, m in enumerate(a["moloz"]):
            y = f"arka_plan.moloz[{i}]"
            if not alan_denetle(h, y, m, ["kimlik", "tur", "x", "y", "z", "boyut_m", "rpy_derece", "doku"]):
                continue
            ok = (m.get("tur") in MOLOZ_TURLERI and all(sayi_mi(m.get(v)) for v in ("x", "y", "z")) and m.get("doku") in sk.dokular
                  and isinstance(m.get("boyut_m"), list) and len(m["boyut_m"]) == 3 and all(sayi_mi(v) and v > 0 for v in m["boyut_m"])
                  and isinstance(m.get("rpy_derece"), list) and len(m["rpy_derece"]) == 3 and all(sayi_mi(v) for v in m["rpy_derece"]))
            if not ok:
                h.ekle(y, f"tur {MOLOZ_TURLERI}, x/y/z sayı, boyut_m 3 pozitif sayı, rpy_derece 3 sayı, doku {sorted(sk.dokular)} olmalı")
                continue
            moloz.append((m["kimlik"], m["tur"], m["x"], m["y"], dikdortgen(m["x"], m["y"], m["rpy_derece"][2], m["boyut_m"][0], m["boyut_m"][1])))
    # Hedef çokgenleri.
    hp = []
    for k, s, x, y, yo, gv in hedefler:
        g = sk.hedef_geometri(gv)
        if g is None:
            h.ekle("hedefler", f"'{k}': '{gv}' varyantı sahne varlık listesinde bir modele eşlenmemiş")
            continue
        hp.append((k, s, x, y, dikdortgen(x, y, yo, g[0][0], g[0][1]), g[1]))
    # Enkaz-enkaz.
    enk = [t for t in hp if t[1] == "enkaz"]
    for i in range(len(enk)):
        for j in range(i + 1, len(enk)):
            dist = math.hypot(enk[i][2] - enk[j][2], enk[i][3] - enk[j][3])
            if dist < sk.enkaz_mesafe:
                h.ekle("hedefler", f"enkaz '{enk[i][0]}' ile '{enk[j][0]}' merkezleri arası {dist:.2f} m (en az {sk.enkaz_mesafe:g} m olmalı; SAHNE_ENKAZ_MESAFE_M)")
    # Örtme payı: hedef ile her yapı (bina, araç, bariyer) ve başka hedef arasında en az k·h + pay olmalı.
    yapilar = [("bina", *b) for b in binalar] + [("arac", *b) for b in araclar] + [("bariyer", *b) for b in bariyerler]
    for k, s, x, y, P, _ in hp:
        for tur, kb, Q, yk in yapilar + [("hedef", t[0], t[4], t[5]) for t in hp if t[0] != k]:
            gerek = sk.k * yk + sk.ortme_payi
            if abs(x - sum(q[0] for q in Q) / 4) > gerek + 40 or abs(y - sum(q[1] for q in Q) / 4) > gerek + 40:
                continue
            dist = cokgen_uzaklik(P, Q)
            if dist < gerek - 1e-6:
                h.ekle("hedefler", f"örtme payı: hedef '{k}' ile {tur} '{kb}' (h = {yk:.2f} m) arası {dist:.2f} m, en az k·h + pay = {gerek:.2f} m olmalı (k = {sk.k:.3f})")
    # İnsan-moloz ve moloz halkası.
    for k, s, x, y, P, _ in hp:
        if s != "insan":
            continue
        for km, tur, mx, my, _ in moloz:
            if tur != "leke" and math.hypot(x - mx, y - my) < sk.insan_moloz:
                h.ekle("hedefler", f"insan '{k}' ile moloz '{km}' arası {math.hypot(x - mx, y - my):.2f} m (en az {sk.insan_moloz:g} m olmalı; SAHNE_INSAN_MOLOZ_M)")
        for t in enk:
            if math.hypot(x - t[2], y - t[3]) < sk.halka_dis:
                h.ekle("hedefler", f"insan '{k}', enkaz '{t[0]}' moloz halkasının içinde ({math.hypot(x - t[2], y - t[3]):.2f} m < {sk.halka_dis:g} m)")
    # Kalkış alanı.
    nesneler = [("bina", b[0], b[1]) for b in binalar] + [("araç", b[0], b[1]) for b in araclar] + [("bariyer", b[0], b[1]) for b in bariyerler] \
        + [("moloz", m[0], m[4]) for m in moloz] + [("hedef", t[0], t[4]) for t in hp]
    for px, py in sk.kalkis:
        for tur, kb, Q in nesneler:
            dist = nokta_cokgen_uzaklik((px, py), Q)
            if dist < sk.kalkis_r:
                h.ekle("arka_plan", f"kalkış alanı: ({px:g}, {py:g}) noktasına {tur} '{kb}' {dist:.2f} m (en az {sk.kalkis_r:g} m olmalı; SAHNE_KALKIS_YARICAP_M)")


def dogrula_sahne(c, d):
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "sahne_kimligi", "bolum", "tohum", "alan", "isik", "zemin", "hedefler", "arka_plan"]):
        return h.liste
    ust_alanlar(h, d, "sahne")
    kimlik = d.get("sahne_kimligi")
    if not (isinstance(kimlik, str) and KIMLIK_RE.match(kimlik)):
        h.ekle("sahne_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
    bolum = d.get("bolum")
    if bolum not in c.bolumler:
        h.ekle("bolum", f"{c.bolumler} değerlerinden biri olmalı (bulunan: {bolum!r})")
    if not tam_sayi_mi(d.get("tohum")) or d.get("tohum") < 0:
        h.ekle("tohum", "sıfır veya pozitif tam sayı olmalı")
    alan_sinirlari_denetle(h, c, "alan", d.get("alan"))
    isik = d.get("isik")
    if alan_denetle(h, "isik", isik, ["gunes_azimut_derece", "gunes_yukseklik_derece"]):
        az, yu = isik.get("gunes_azimut_derece"), isik.get("gunes_yukseklik_derece")
        if not sayi_mi(az) or not 0 <= az < 360:
            h.ekle("isik.gunes_azimut_derece", "[0, 360) aralığında sayı olmalı")
        if not sayi_mi(yu) or not c.gunes_min <= yu <= c.gunes_maks:
            h.ekle("isik.gunes_yukseklik_derece", f"[{c.gunes_min:g}, {c.gunes_maks:g}] aralığında sayı olmalı")
    zemin = d.get("zemin")
    if alan_denetle(h, "zemin", zemin, ["gorunum_varyanti"]) and zemin.get("gorunum_varyanti") not in c.zemin:
        h.ekle("zemin.gorunum_varyanti", f"{c.zemin} değerlerinden biri olmalı (bulunan: {zemin.get('gorunum_varyanti')!r})")
    hedefler = d.get("hedefler")
    if not isinstance(hedefler, list):
        h.ekle("hedefler", "liste olmalı")
        return h.liste
    gecerli = []
    yerlesim = []
    gorulen = set()
    xa, ya = c.x_aralik, c.y_aralik
    for i, t in enumerate(hedefler):
        yol = f"hedefler[{i}]"
        if not alan_denetle(h, yol, t, ["kimlik", "sinif", "x", "y", "yonelim_derece", "gorunum_varyanti"]):
            continue
        k = t.get("kimlik")
        if not (isinstance(k, str) and KIMLIK_RE.match(k)):
            h.ekle(f"{yol}.kimlik", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
        elif k in gorulen:
            h.ekle(f"{yol}.kimlik", f"'{k}' yinelenen kimlik")
        else:
            gorulen.add(k)
        s = t.get("sinif")
        if s not in c.siniflar:
            h.ekle(f"{yol}.sinif", f"{c.siniflar} değerlerinden biri olmalı (bulunan: {s!r})")
        ok = True
        for ek, aralik in (("x", xa), ("y", ya)):
            v = t.get(ek)
            if not sayi_mi(v):
                h.ekle(f"{yol}.{ek}", "sayı olmalı"); ok = False
            elif not aralik[0] + c.kenar_payi <= v <= aralik[1] - c.kenar_payi:
                h.ekle(f"{yol}.{ek}", f"{v:g} alan dışında/kenar payı içinde (izinli aralık [{aralik[0] + c.kenar_payi:g}, {aralik[1] - c.kenar_payi:g}] m)")
        yo = t.get("yonelim_derece")
        if not sayi_mi(yo) or not 0 <= yo < 360:
            h.ekle(f"{yol}.yonelim_derece", "[0, 360) aralığında sayı olmalı (yerel ENU: +x (doğu) ekseninden saat yönünün tersine)")
        gv = t.get("gorunum_varyanti")
        if s in c.varyant:
            if gv not in c.varyant[s]:
                h.ekle(f"{yol}.gorunum_varyanti", f"{s} için {c.varyant[s]} değerlerinden biri olmalı (bulunan: {gv!r})")
            elif bolum in c.bolumler and bolum != "test" and gv in c.test_ozel[s]:
                h.ekle(f"{yol}.gorunum_varyanti", f"'{gv}' yalnız test bölümünde kullanılabilir (bölüm: {bolum!r})")
        if ok and s in c.siniflar:
            gecerli.append((k, s, t["x"], t["y"]))
            if sayi_mi(yo) and gv in c.varyant.get(s, []):
                yerlesim.append((k, s, t["x"], t["y"], yo, gv))
    # Sayı kuralları.
    sayi = {s: sum(1 for g in gecerli if g[1] == s) for s in c.siniflar}
    if bolum not in c.bolumler:
        # Bölüm geçersiz: sayı ve uzaklık kuralları uygulanamaz.
        esik = None
    elif bolum == "test":
        for s in c.siniflar:
            if sayi[s] != c.test_sayi[s]:
                h.ekle("hedefler", f"test bölümünde {c.test_sayi[s]} {s} olmalı (bulunan: {sayi[s]})")
        esik = c.mesafe_test
    else:
        if len(hedefler) > c.diger_maks:
            h.ekle("hedefler", f"{bolum} bölümünde en çok {c.diger_maks} hedef olabilir (bulunan: {len(hedefler)})")
        for s in c.siniflar:
            if sayi[s] < 1:
                h.ekle("hedefler", f"{bolum} bölümünde en az 1 {s} olmalı")
        esik = c.mesafe_diger
    # Merkezler arası uzaklık.
    for i in range(len(gecerli) if esik is not None else 0):
        for j in range(i + 1, len(gecerli)):
            a, b = gecerli[i], gecerli[j]
            dist = math.hypot(a[2] - b[2], a[3] - b[3])
            if dist < esik:
                h.ekle("hedefler", f"'{a[0]}' ile '{b[0]}' merkezleri arası {dist:.2f} m (en az {esik:g} m olmalı)")
    sahne_arka_plan_denetle(h, c, d, yerlesim)
    return h.liste


def hedef_listesi_uret(d):
    return {"surum": SURUM, "tur": "hedef_listesi", "sahne_kimligi": d["sahne_kimligi"], "bolum": d["bolum"],
            "hedefler": [{"kimlik": t["kimlik"], "sinif": t["sinif"], "x": t["x"], "y": t["y"]} for t in d["hedefler"]]}


def dogrula_hedef_listesi(c, d, sahne=None):
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "sahne_kimligi", "bolum", "hedefler"]):
        return h.liste
    ust_alanlar(h, d, "hedef_listesi")
    if not (isinstance(d.get("sahne_kimligi"), str) and KIMLIK_RE.match(d["sahne_kimligi"])):
        h.ekle("sahne_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
    if d.get("bolum") not in c.bolumler:
        h.ekle("bolum", f"{c.bolumler} değerlerinden biri olmalı (bulunan: {d.get('bolum')!r})")
    hed = d.get("hedefler")
    if not isinstance(hed, list):
        h.ekle("hedefler", "liste olmalı")
        return h.liste
    gorulen = set()
    for i, t in enumerate(hed):
        yol = f"hedefler[{i}]"
        if not alan_denetle(h, yol, t, ["kimlik", "sinif", "x", "y"]):
            continue
        if not (isinstance(t.get("kimlik"), str) and KIMLIK_RE.match(t["kimlik"])):
            h.ekle(f"{yol}.kimlik", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
        elif t["kimlik"] in gorulen:
            h.ekle(f"{yol}.kimlik", f"'{t['kimlik']}' yinelenen kimlik")
        else:
            gorulen.add(t["kimlik"])
        if t.get("sinif") not in c.siniflar:
            h.ekle(f"{yol}.sinif", f"{c.siniflar} değerlerinden biri olmalı (bulunan: {t.get('sinif')!r})")
        for ek in ("x", "y"):
            if not sayi_mi(t.get(ek)):
                h.ekle(f"{yol}.{ek}", "sayı olmalı")
    if sahne is not None and not h.liste:
        beklenen = hedef_listesi_uret(sahne)
        if d != beklenen:
            h.ekle("hedefler", "sahne dosyasındaki hedeflerden türetilen listeyle birebir aynı değil (kimlik, sınıf, x, y, sahne_kimligi, bolum)")
    return h.liste


# --- Sahne listesi (eğitim, doğrulama ve test bölümleri) ---
SAHNE_LISTESI_GIRDI = ["kimlik", "bolum", "tohum", "sahne_sha256", "dunya_sha256", "hedef_listesi_sha256", "insan", "enkaz"]


def sahne_bolum_plani(c):
    """Bölüm → (sahne sayısı N, tohum tabanı). Bölümün i. sahnesi (i = 1…N): tohum taban + i, kimlik S-<BÖLÜM>-<i, 4
    hane>. Sayılar SAHNE_<BÖLÜM>_SAYISI anahtarlarındadır, test bölümü için tek kaynak KOSU_TEST_SAHNE_SAYISI'dır.
    Tabanlar SAHNE_TOHUM_TABAN_<BÖLÜM> anahtarlarındadır. Tohum aralıkları [taban + 1, taban + N] kesişmemeli ve bir
    aralık bir sonraki tabana ulaşmamalıdır, aksi halde ValueError fırlatılır."""
    ham = c.h
    plan = {}
    for b in c.bolumler:
        sk = "KOSU_TEST_SAHNE_SAYISI" if b == "test" else f"SAHNE_{b.upper()}_SAYISI"
        tk = f"SAHNE_TOHUM_TABAN_{b.upper()}"
        eksik = [k for k in (sk, tk) if k not in ham]
        if eksik:
            raise ValueError("yapılandırmada eksik anahtar: " + ", ".join(eksik))
        try:
            n, t = int(ham[sk]), int(ham[tk])
        except ValueError:
            raise ValueError(f"{sk}={ham[sk]!r} ve {tk}={ham[tk]!r} tam sayı olmalı") from None
        if n < 1 or t < 0:
            raise ValueError(f"{sk} ≥ 1 ve {tk} ≥ 0 olmalı (bulunan: {n}, {t})")
        plan[b] = (n, t)
    sirali = sorted(plan.items(), key=lambda kv: kv[1][1])
    for (b1, (n1, t1)), (b2, (_, t2)) in zip(sirali, sirali[1:]):
        if t1 + n1 >= t2:
            raise ValueError(f"tohum aralıkları ayrık değil: {b1} [{t1 + 1}, {t1 + n1}] bir sonraki taban {b2} ({t2}) değerine ulaşıyor")
    return plan


def sahne_listesi_kimligi(bolum, i):
    return f"S-{bolum.upper()}-{i:04d}"


def dogrula_sahne_listesi(c, d):
    """Liste düzeyinde biçim ve ayrıklık: alanlar, kaynak özetleri (biçim), bölüm başına sayı, sıra, kimlik ve tohum
    tekilliği ve aralığı, sahne ve dünya özeti tekilliği, hedef sayıları. Dosyaların varlığı ve SHA-256 eşitliği
    dunya/uretim/sahne_listesi.py'de denetlenir."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "alan", "uretici_sha256", "dogrulayici_sha256", "yapilandirma_sha256", "varlik_listesi_sha256", "sahneler"]):
        return h.liste
    ust_alanlar(h, d, "sahne_listesi")
    alan_sinirlari_denetle(h, c, "alan", d.get("alan"))
    for k in ("uretici_sha256", "dogrulayici_sha256", "yapilandirma_sha256", "varlik_listesi_sha256"):
        if not (isinstance(d.get(k), str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 haneli küçük harf onaltılık SHA-256 olmalı")
    try:
        plan = sahne_bolum_plani(c)
    except ValueError as e:
        h.ekle("yapilandirma", str(e))
        plan = None
    sahneler = d.get("sahneler")
    if not isinstance(sahneler, list):
        h.ekle("sahneler", "liste olmalı")
        return h.liste
    kimlikler, tohumlar, sha_gorulen = {}, {}, {}
    sayi = {b: 0 for b in c.bolumler}
    sira = []
    for i, s in enumerate(sahneler):
        yol = f"sahneler[{i}]"
        if not alan_denetle(h, yol, s, SAHNE_LISTESI_GIRDI):
            continue
        k, b, t = s.get("kimlik"), s.get("bolum"), s.get("tohum")
        if not (isinstance(k, str) and KIMLIK_RE.match(k)):
            h.ekle(f"{yol}.kimlik", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
            k = None
        elif k in kimlikler:
            h.ekle(f"{yol}.kimlik", f"'{k}' yinelenen kimlik (sahneler[{kimlikler[k]}] ile aynı)")
        else:
            kimlikler[k] = i
        if b not in c.bolumler:
            h.ekle(f"{yol}.bolum", f"{c.bolumler} değerlerinden biri olmalı (bulunan: {b!r})")
            b = None
        else:
            sayi[b] += 1
        if not tam_sayi_mi(t) or t < 0:
            h.ekle(f"{yol}.tohum", "sıfır veya pozitif tam sayı olmalı")
            t = None
        else:
            if t in tohumlar:
                j, kj, bj = tohumlar[t]
                h.ekle(f"{yol}.tohum", f"{t} yinelenen tohum (sahneler[{j}] '{kj}', bölüm {bj} ile aynı; tohumlar bölümler arasında ve bölüm içinde tekil olmalı)")
            else:
                tohumlar[t] = (i, k, b)
            if plan and b in plan:
                n, taban = plan[b]
                if not taban + 1 <= t <= taban + n:
                    h.ekle(f"{yol}.tohum", f"{t} {b} bölümünün tohum aralığının [{taban + 1}, {taban + n}] dışında")
                elif k is not None and k != sahne_listesi_kimligi(b, t - taban):
                    h.ekle(f"{yol}.kimlik", f"'{k}' tohumla uyumlu değil (tohum {t} → beklenen '{sahne_listesi_kimligi(b, t - taban)}')")
        for sk in ("sahne_sha256", "dunya_sha256", "hedef_listesi_sha256"):
            v = s.get(sk)
            if not (isinstance(v, str) and SHA_RE.match(v)):
                h.ekle(f"{yol}.{sk}", "64 haneli küçük harf onaltılık SHA-256 olmalı")
            elif sk != "hedef_listesi_sha256":
                if (sk, v) in sha_gorulen:
                    h.ekle(f"{yol}.{sk}", f"sahneler[{sha_gorulen[(sk, v)]}] ile aynı (her sahne farklı olmalı)")
                else:
                    sha_gorulen[(sk, v)] = i
        ins, enk = s.get("insan"), s.get("enkaz")
        if not (tam_sayi_mi(ins) and tam_sayi_mi(enk)):
            h.ekle(yol, "insan ve enkaz tam sayı olmalı")
        elif b == "test":
            for ad, v in (("insan", ins), ("enkaz", enk)):
                if v != c.test_sayi[ad]:
                    h.ekle(f"{yol}.{ad}", f"test bölümünde {c.test_sayi[ad]} olmalı (bulunan: {v})")
        elif b is not None:
            if ins < 1 or enk < 1:
                h.ekle(yol, f"{b} bölümünde her sınıftan en az 1 hedef olmalı (insan {ins}, enkaz {enk})")
            if ins + enk > c.diger_maks:
                h.ekle(yol, f"{b} bölümünde en çok {c.diger_maks} hedef olabilir (bulunan: {ins + enk})")
        if b is not None and k is not None:
            sira.append((c.bolumler.index(b), k))
    if sira != sorted(sira):
        h.ekle("sahneler", f"sıra: önce bölüm ({' '.join(c.bolumler)}), sonra kimlik olmalı")
    if plan:
        for b, (n, _) in plan.items():
            if sayi[b] != n:
                h.ekle("sahneler", f"{b} bölümünde {n} sahne olmalı (bulunan: {sayi[b]})")
    return h.liste


# --- Bölge ve rota ---
def dogrula_bolge_rota(c, d):
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "alan", "irtifa_m", "hiz_ms", "serit", "bolgeler", "rotalar"]):
        return h.liste
    ust_alanlar(h, d, "bolge_rota")
    alan_sinirlari_denetle(h, c, "alan", d.get("alan"))
    ir = d.get("irtifa_m")
    if not sayi_mi(ir) or abs(ir - c.irtifa) > 1e-9:
        h.ekle("irtifa_m", f"sabit irtifa {c.irtifa:g} m olmalı (bulunan: {ir!r})")
    hz = d.get("hiz_ms")
    if not sayi_mi(hz) or hz <= 0 or abs(hz - c.hiz) > 1e-9:
        h.ekle("hiz_ms", f"yapılandırmadaki ROTA_HIZ_MS ({c.hiz:g} m/s) ile aynı pozitif sayı olmalı (bulunan: {hz!r})")
    w = c.iz_genisligi
    s = d.get("serit")
    if alan_denetle(h, "serit", s, ["hfov_derece", "iz_genisligi_m", "ortusme_min_m"]):
        if not sayi_mi(s.get("hfov_derece")) or abs(s["hfov_derece"] - c.hfov_deg) > 1e-6:
            h.ekle("serit.hfov_derece", f"kilitli HFOV {c.hfov_deg:g}° olmalı (bulunan: {s.get('hfov_derece')!r})")
        if not sayi_mi(s.get("iz_genisligi_m")) or abs(s["iz_genisligi_m"] - w) > 0.01:
            h.ekle("serit.iz_genisligi_m", f"w = 2·{c.irtifa:g}·tan(HFOV/2) = {w:.3f} m olmalı (bulunan: {s.get('iz_genisligi_m')!r})")
        if not sayi_mi(s.get("ortusme_min_m")) or s["ortusme_min_m"] < c.ortusme_min:
            h.ekle("serit.ortusme_min_m", f"en az {c.ortusme_min:g} m olmalı (bulunan: {s.get('ortusme_min_m')!r})")
    xa, ya = c.x_aralik, c.y_aralik
    bolgeler = d.get("bolgeler")
    gecerli = {}
    if not isinstance(bolgeler, list):
        h.ekle("bolgeler", "liste olmalı")
        bolgeler = []
    elif len(bolgeler) != c.bolge_sayisi:
        h.ekle("bolgeler", f"{c.bolge_sayisi} bölge olmalı (bulunan: {len(bolgeler)})")
    gorulen_arac, gorulen_bolge, dikdortgenler = set(), set(), []
    for i, b in enumerate(bolgeler):
        yol = f"bolgeler[{i}]"
        if not alan_denetle(h, yol, b, ["bolge_kimligi", "arac_kimligi", "x_min", "x_max", "y_min", "y_max"]):
            continue
        bk = b.get("bolge_kimligi")
        if not (isinstance(bk, str) and KIMLIK_RE.match(bk)):
            h.ekle(f"{yol}.bolge_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
        elif bk in gorulen_bolge:
            h.ekle(f"{yol}.bolge_kimligi", f"'{bk}' yinelenen bölge kimliği")
        else:
            gorulen_bolge.add(bk)
        ak = b.get("arac_kimligi")
        if ak not in c.arac_kimlikleri:
            h.ekle(f"{yol}.arac_kimligi", f"{c.arac_kimlikleri} değerlerinden biri olmalı (bulunan: {ak!r})")
        elif ak in gorulen_arac:
            h.ekle(f"{yol}.arac_kimligi", f"araç {ak} birden çok bölgeye atanmış")
        else:
            gorulen_arac.add(ak)
        v = [b.get(k) for k in ("x_min", "x_max", "y_min", "y_max")]
        if not all(sayi_mi(x) for x in v):
            h.ekle(yol, "x_min, x_max, y_min, y_max sayı olmalı")
            continue
        x0, x1, y0, y1 = v
        if not (x0 < x1 and y0 < y1):
            h.ekle(yol, "x_min < x_max ve y_min < y_max olmalı")
            continue
        if x0 < xa[0] - 1e-9 or x1 > xa[1] + 1e-9 or y0 < ya[0] - 1e-9 or y1 > ya[1] + 1e-9:
            h.ekle(yol, f"bölge alan dışına taşıyor (alan x [{xa[0]:g}, {xa[1]:g}], y [{ya[0]:g}, {ya[1]:g}])")
            continue
        dikdortgenler.append((bk, x0, x1, y0, y1))
        if ak in c.arac_kimlikleri:
            gecerli[ak] = (bk, x0, x1, y0, y1)
    for i in range(len(dikdortgenler)):
        for j in range(i + 1, len(dikdortgenler)):
            a, b = dikdortgenler[i], dikdortgenler[j]
            ox = min(a[2], b[2]) - max(a[1], b[1])
            oy = min(a[4], b[4]) - max(a[3], b[3])
            if ox > 1e-9 and oy > 1e-9:
                h.ekle("bolgeler", f"'{a[0]}' ile '{b[0]}' bölgeleri çakışıyor (örtüşme {ox:g} m × {oy:g} m)")
    toplam = sum((r[2] - r[1]) * (r[4] - r[3]) for r in dikdortgenler)
    alan_toplam = c.genislik * c.yukseklik
    if len(dikdortgenler) == len(bolgeler) and abs(toplam - alan_toplam) > 1e-6:
        h.ekle("bolgeler", f"bölgeler alanın tamamını kapsamıyor (toplam {toplam:g} m², alan {alan_toplam:g} m²; çakışma varsa yukarıdaki hataya bakın)")
    # Rotalar.
    rotalar = d.get("rotalar")
    if not isinstance(rotalar, list):
        h.ekle("rotalar", "liste olmalı")
        return h.liste
    rota_arac = set()
    # İz boyunca yarı kamera ayak izi (m).
    yarim_boy = (w / 2) * c.h_px / c.w_px
    for i, r in enumerate(rotalar):
        yol = f"rotalar[{i}]"
        if not alan_denetle(h, yol, r, ["arac_kimligi", "noktalar"]):
            continue
        ak = r.get("arac_kimligi")
        if ak in rota_arac:
            h.ekle(f"{yol}.arac_kimligi", f"araç {ak} için birden çok rota")
        rota_arac.add(ak)
        if ak not in gecerli:
            h.ekle(f"{yol}.arac_kimligi", f"araç {ak} için tanımlı geçerli bölge yok")
            continue
        _, x0, x1, y0, y1 = gecerli[ak]
        nk = r.get("noktalar")
        if not (isinstance(nk, list) and len(nk) >= 2 and all(isinstance(p, list) and len(p) == 2 and all(sayi_mi(q) for q in p) for p in nk)):
            h.ekle(f"{yol}.noktalar", "en az 2 noktalı [x, y] listesi olmalı")
            continue
        dis = [k for k, p in enumerate(nk) if not (x0 - 1e-9 <= p[0] <= x1 + 1e-9 and y0 - 1e-9 <= p[1] <= y1 + 1e-9)]
        for k in dis[:5]:
            h.ekle(f"{yol}.noktalar[{k}]", f"{nk[k]} araç {ak} bölgesinin dışında (x [{x0:g}, {x1:g}], y [{y0:g}, {y1:g}])")
        # Tarama doğruları: x sabit, y boyunca giden ardışık nokta çiftleri.
        izler = [(a[0], min(a[1], b[1]), max(a[1], b[1])) for a, b in zip(nk, nk[1:]) if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) > 1e-9]
        if not izler:
            h.ekle(f"{yol}.noktalar", "y yönünde (x sabit) hiç tarama doğrusu yok")
            continue
        izler.sort()
        merkezler = sorted({round(t[0], 6) for t in izler})
        if merkezler[0] - w / 2 > x0 + 1e-6:
            h.ekle(f"{yol}.noktalar", f"ilk izin sol kenarı {merkezler[0] - w / 2:.2f} m, bölge x_min {x0:g} m'yi kapsamıyor")
        if merkezler[-1] + w / 2 < x1 - 1e-6:
            h.ekle(f"{yol}.noktalar", f"son izin sağ kenarı {merkezler[-1] + w / 2:.2f} m, bölge x_max {x1:g} m'yi kapsamıyor")
        for a, b in zip(merkezler, merkezler[1:]):
            ort = w - (b - a)
            if ort < c.ortusme_min - 1e-6:
                h.ekle(f"{yol}.noktalar", f"x={a:g} ve x={b:g} komşu izlerinin örtüşmesi {ort:.2f} m (en az {c.ortusme_min:g} m olmalı)")
        ymin_iz = min(t[1] for t in izler)
        ymax_iz = max(t[2] for t in izler)
        if ymin_iz - yarim_boy > y0 + 1e-6:
            h.ekle(f"{yol}.noktalar", f"iz başlangıcı y={ymin_iz:g} m, ayak izi yarı boyu {yarim_boy:.2f} m ile bölge y_min {y0:g} m'yi kapsamıyor")
        if ymax_iz + yarim_boy < y1 - 1e-6:
            h.ekle(f"{yol}.noktalar", f"iz sonu y={ymax_iz:g} m, ayak izi yarı boyu {yarim_boy:.2f} m ile bölge y_max {y1:g} m'yi kapsamıyor")
    for ak in gecerli:
        if ak not in rota_arac:
            h.ekle("rotalar", f"araç {ak} için rota yok")
    return h.liste


# --- Kamera kalibrasyonu ---
# swarm_msgs/VehicleState.STATE_* adları.
ARAC_DURUMLARI = ("HAZIR", "BARIYER_BEKLE", "TARAMA", "WAIT", "TAMAMLANDI")
# Kamera (OpenCV: x sağ, y aşağı, z ileri) → gövde (FLU: x ileri, y sol, z yukarı) dönüşümü. Kamera aşağı bakar.
BEKLENEN_R = [[0, -1, 0], [-1, 0, 0], [0, 0, -1]]


def dogrula_kalibrasyon(c, d):
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "kalibrasyon_kimligi", "kamera_kimligi", "cozunurluk", "hfov_derece", "ic_parametreler", "bozulma", "arac_kamera"]):
        return h.liste
    ust_alanlar(h, d, "kamera_kalibrasyon")
    for k in ("kalibrasyon_kimligi", "kamera_kimligi"):
        if not (isinstance(d.get(k), str) and KIMLIK_RE.match(d[k])):
            h.ekle(k, "1-64 karakter, yalnız harf/rakam/_/- olmalı")
    co = d.get("cozunurluk")
    if alan_denetle(h, "cozunurluk", co, ["genislik_px", "yukseklik_px"]):
        if co.get("genislik_px") != c.w_px:
            h.ekle("cozunurluk.genislik_px", f"{c.w_px} olmalı (bulunan: {co.get('genislik_px')!r})")
        if co.get("yukseklik_px") != c.h_px:
            h.ekle("cozunurluk.yukseklik_px", f"{c.h_px} olmalı (bulunan: {co.get('yukseklik_px')!r})")
    hd = d.get("hfov_derece")
    if not sayi_mi(hd) or abs(hd - c.hfov_deg) > 1e-6:
        h.ekle("hfov_derece", f"kilitli HFOV {c.hfov_deg:g}° olmalı (bulunan: {hd!r})")
    ic = d.get("ic_parametreler")
    if alan_denetle(h, "ic_parametreler", ic, ["fx", "fy", "cx", "cy"]):
        fx_b = (c.w_px / 2) / math.tan(c.hfov_rad / 2)
        for k, beklenen, tol, aciklama in (("fx", fx_b, 1e-4 * fx_b, "fx = (genişlik/2)/tan(HFOV/2)"), ("fy", fx_b, 1e-4 * fx_b, "fy = fx (kare piksel)"),
                                           ("cx", c.w_px / 2, 1e-6, "cx = genişlik/2"), ("cy", c.h_px / 2, 1e-6, "cy = yükseklik/2")):
            v = ic.get(k)
            if not sayi_mi(v) or abs(v - beklenen) > tol:
                h.ekle(f"ic_parametreler.{k}", f"HFOV ve çözünürlükten türetilen {beklenen:.4f} olmalı ({aciklama}); bulunan: {v!r}")
    if d.get("bozulma") != "yok":
        h.ekle("bozulma", "ideal iğne deliği modeli: 'yok' olmalı")
    ak = d.get("arac_kamera")
    if alan_denetle(h, "arac_kamera", ak, ["arac_cercevesi", "kamera_cercevesi", "R", "t_m"]):
        if ak.get("arac_cercevesi") != "FLU":
            h.ekle("arac_kamera.arac_cercevesi", "'FLU' (x ileri, y sol, z yukarı) olmalı")
        if ak.get("kamera_cercevesi") != "OpenCV":
            h.ekle("arac_kamera.kamera_cercevesi", "'OpenCV' (x sağ, y aşağı, z optik eksen ileri) olmalı")
        R = ak.get("R")
        gecerli_R = isinstance(R, list) and len(R) == 3 and all(isinstance(s, list) and len(s) == 3 and all(sayi_mi(x) for x in s) for s in R)
        if not gecerli_R:
            h.ekle("arac_kamera.R", "3 × 3 sayı matrisi olmalı")
        else:
            rtr = [[sum(R[k][i] * R[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
            if any(abs(rtr[i][j] - (1.0 if i == j else 0.0)) > 1e-6 for i in range(3) for j in range(3)):
                h.ekle("arac_kamera.R", "dik-normal (Rᵀ·R = I) olmalı")
            det = (R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1]) - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
                   + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0]))
            if abs(det - 1.0) > 1e-6:
                h.ekle("arac_kamera.R", f"determinant +1 olmalı (bulunan: {det:.3f})")
            if any(abs(R[i][j] - BEKLENEN_R[i][j]) > 1e-6 for i in range(3) for j in range(3)):
                h.ekle("arac_kamera.R", f"gövdeye sabit, aşağı bakan kamera için {BEKLENEN_R} olmalı (optik eksen gövde −z; görüntünün yatay ekseni uçuş yönüne dik)")
        t = ak.get("t_m")
        if not (isinstance(t, list) and len(t) == 3 and all(sayi_mi(x) for x in t)):
            h.ekle("arac_kamera.t_m", "[x, y, z] üç sayı olmalı")
        elif abs(t[0]) > 1e-9 or abs(t[1]) > 1e-9 or abs(t[2] - c.kal_z) > 1e-9:
            h.ekle("arac_kamera.t_m", f"[0, 0, {c.kal_z:g}] olmalı (gövde çerçevesinde; bulunan: {t})")
    return h.liste


# --- Koşu kaydı: koşu üst verisi (kosu.json) ve kare olay kaydı (JSON Lines) ---
BITIS_DURUMLARI = ("tamamlandi", "zorla_kapatildi", "yarida_kaldi")
OLAY_TURLERI = ("uretim", "kuyruga_giris", "aktarim_tamam", "cikarim_basi", "cikarim_sonu", "kullanilabilir", "gonderim", "kayip_tespit", "gec_geldi", "yok_sayildi", "gonderim_kuyrugu")
# Kamera alıcısının yerel kayıtları (zaman aşaması değil): kayıp tespiti (yer istasyonundaki "kullanılabilir" kaydı
# değildir), geç gelen kare ve görev girdisi olmayan kare.
YEREL_OLAYLAR = ("kayip_tespit", "gec_geldi", "yok_sayildi")
YOK_SAYILMA_NEDENLERI = ("gorev_oncesi", "kapanis_sonrasi", "izgara_disi", "tekrar")
# Yalnız aktarım aşaması "uygulanmaz" olabilir (kuyruga_giris iki modda da gerçek zamandır).
UYGULANMAZ_OLABILEN = ("aktarim_tamam",)
KAYNAKLAR = ("gazebo_damga", "kamera_alicisi", "arac_sureci", "cikarim_iscisi", "yer_istasyonu")
# "Geç geldi" burada yoktur: ağa gönderilmez, yalnız alıcının yerel kaydıdır (olay: gec_geldi).
SONUC_DURUMLARI = ("sonuc", "tespit_yok", "kare_alinamadi", "islem_hatasi")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def mutlak_yol_tara(h, yol, v):
    """Kullanıcı adı, makine adı ve mutlak yol sızmasın diye hiçbir metin değeri '/' ile (mutlak yol) başlayamaz."""
    if isinstance(v, str):
        if v.startswith("/"):
            h.ekle(yol, f"mutlak yol yazılamaz (depo köküne göreli olmalı): {v!r}")
    elif isinstance(v, dict):
        for k, x in v.items():
            mutlak_yol_tara(h, f"{yol}.{k}" if yol else k, x)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            mutlak_yol_tara(h, f"{yol}[{i}]", x)


def zaman_nesnesi_denetle(h, yol, z):
    if not alan_denetle(h, yol, z, ["duvar_iso", "monotonik_ns"]):
        return
    if not (isinstance(z.get("duvar_iso"), str) and ISO_RE.match(z["duvar_iso"])):
        h.ekle(f"{yol}.duvar_iso", "saat dilimli ISO 8601 zamanı olmalı (örn. 2026-11-13T12:00:00+00:00)")
    if not (tam_sayi_mi(z.get("monotonik_ns")) and z["monotonik_ns"] > 0):
        h.ekle(f"{yol}.monotonik_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")


ESITLIK_ALANLARI = ["deney_ayarlari", "gz_sunucu_secenekleri", "fizik", "kamera", "sunucu_yapilandirma_sha256", "arac_modeli_sha256", "px4_ornek_sayisi", "px4_kalkis_pozlari",
                    "px4_etc_sha256", "px4_ikili_sha256"]
ESITLIK_FIZIK = ["tur", "max_step_size", "real_time_factor", "real_time_update_rate"]
ESITLIK_KAMERA = ["model", "algilayici", "update_rate", "horizontal_fov", "width", "height", "format", "clip_near", "clip_far", "poz"]


def esitlik_ayarlari_denetle(h, e, arac_sayisi):
    """`esitlik_ayarlari` alanının biçimini denetler: uçta ve merkezi modun aynı simülasyon kaynak ayarlarını
    kullandığını gösteren ayarlar."""
    y = "esitlik_ayarlari"
    if not alan_denetle(h, y, e, ESITLIK_ALANLARI):
        return
    da = e.get("deney_ayarlari")
    if not (isinstance(da, dict) and da and all(isinstance(k, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", k) and isinstance(v, str) for k, v in da.items())):
        h.ekle(f"{y}.deney_ayarlari", "boş olmayan ANAHTAR → metin değer sözlüğü olmalı (yapilandirma/deney.env değerleri)")
    gs = e.get("gz_sunucu_secenekleri")
    if not (isinstance(gs, list) and gs and all(isinstance(x, str) and x for x in gs)):
        h.ekle(f"{y}.gz_sunucu_secenekleri", "boş olmayan metin listesi olmalı")
    f = e.get("fizik")
    if f is not None and alan_denetle(h, f"{y}.fizik", f, ESITLIK_FIZIK):
        for k in ESITLIK_FIZIK[1:]:
            if f.get(k) is not None and not (sayi_mi(f[k]) and f[k] > 0):
                h.ekle(f"{y}.fizik.{k}", "pozitif sayı ya da null olmalı")
    km = e.get("kamera")
    if km is not None and alan_denetle(h, f"{y}.kamera", km, ESITLIK_KAMERA):
        for k in ("update_rate", "horizontal_fov", "clip_near", "clip_far"):
            if km.get(k) is not None and not (sayi_mi(km[k]) and km[k] > 0):
                h.ekle(f"{y}.kamera.{k}", "pozitif sayı ya da null olmalı")
        for k in ("width", "height"):
            if km.get(k) is not None and not (tam_sayi_mi(km[k]) and km[k] > 0):
                h.ekle(f"{y}.kamera.{k}", "pozitif tam sayı ya da null olmalı")
        if km.get("poz") is not None and not (isinstance(km["poz"], list) and len(km["poz"]) == 6 and all(sayi_mi(v) for v in km["poz"])):
            h.ekle(f"{y}.kamera.poz", "6 sayılık liste (x y z roll pitch yaw) ya da null olmalı")
    for k in ("sunucu_yapilandirma_sha256", "arac_modeli_sha256", "px4_etc_sha256", "px4_ikili_sha256"):
        if not (isinstance(e.get(k), str) and SHA_RE.match(e[k])):
            h.ekle(f"{y}.{k}", "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
    n = e.get("px4_ornek_sayisi")
    if not (tam_sayi_mi(n) and n == arac_sayisi):
        h.ekle(f"{y}.px4_ornek_sayisi", f"arac_sayisi ({arac_sayisi!r}) ile aynı tam sayı olmalı (bulunan: {n!r})")
    pz = e.get("px4_kalkis_pozlari")
    if not (isinstance(pz, list) and len(pz) == arac_sayisi and all(isinstance(p, list) and len(p) == 3 and all(sayi_mi(v) for v in p) for p in pz)):
        h.ekle(f"{y}.px4_kalkis_pozlari", "araç başına bir [x, y, z] (arac_sayisi uzunluğunda) olmalı")


def dogrula_kosu_ustveri(c, d):
    h = Hatalar()
    zorunlu = ["surum", "tur", "kosu_kimligi", "baslangic", "bitis", "depo", "yapilandirma_sha256", "ortam_kilidi_sha256", "rota_sha256", "kaynak_sha256", "arac_sayisi",
               "arac_kimlikleri", "mimari_modu", "sahne_kimligi", "dunya", "model", "gz_partition", "surecler", "bitis_durumu"]
    if not alan_denetle(h, "", d, zorunlu, ["zorla_kapatilan", "test_anahtarlari", "sahne_sha256", "dunya_sha256", "esitlik_ayarlari"]):
        return h.liste
    ust_alanlar(h, d, "kosu_ustveri")
    if "esitlik_ayarlari" in d:
        esitlik_ayarlari_denetle(h, d["esitlik_ayarlari"], d.get("arac_sayisi"))
    ta = d.get("test_anahtarlari", [])
    if not (isinstance(ta, list) and all(isinstance(x, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", x) for x in ta)):
        h.ekle("test_anahtarlari", "ortam değişkeni adlarının (BÜYÜK_HARF_RAKAM_ALTÇİZGİ) listesi olmalı (değerler yazılmaz)")
    mutlak_yol_tara(h, "", d)
    if not (isinstance(d.get("kosu_kimligi"), str) and KIMLIK_RE.match(d["kosu_kimligi"])):
        h.ekle("kosu_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
    zaman_nesnesi_denetle(h, "baslangic", d.get("baslangic"))
    if d.get("bitis") is not None:
        zaman_nesnesi_denetle(h, "bitis", d["bitis"])
        b, e = d.get("baslangic"), d["bitis"]
        if isinstance(b, dict) and isinstance(e, dict) and tam_sayi_mi(b.get("monotonik_ns")) and tam_sayi_mi(e.get("monotonik_ns")) \
                and e["monotonik_ns"] < b["monotonik_ns"]:
            h.ekle("bitis.monotonik_ns", "başlangıçtan önce olamaz")
    dep = d.get("depo")
    if alan_denetle(h, "depo", dep, ["commit", "calisma_agaci_temiz"]):
        if not (isinstance(dep.get("commit"), str) and COMMIT_RE.match(dep["commit"])):
            h.ekle("depo.commit", "40 karakterlik küçük harf onaltılık commit özeti olmalı")
        if not isinstance(dep.get("calisma_agaci_temiz"), bool):
            h.ekle("depo.calisma_agaci_temiz", "true/false olmalı")
    for k in ("yapilandirma_sha256", "ortam_kilidi_sha256", "rota_sha256", "kaynak_sha256"):
        if not (isinstance(d.get(k), str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
    n = d.get("arac_sayisi")
    kim = d.get("arac_kimlikleri")
    if not (tam_sayi_mi(n) and 1 <= n <= len(c.arac_kimlikleri)):
        h.ekle("arac_sayisi", f"1..{len(c.arac_kimlikleri)} arasında tam sayı olmalı (bulunan: {n!r})")
    if not (isinstance(kim, list) and all(tam_sayi_mi(x) for x in kim)):
        h.ekle("arac_kimlikleri", "tam sayı listesi olmalı")
    else:
        if tam_sayi_mi(n) and len(kim) != n:
            h.ekle("arac_kimlikleri", f"arac_sayisi ({n}) ile aynı uzunlukta olmalı (bulunan: {len(kim)})")
        if len(set(kim)) != len(kim):
            h.ekle("arac_kimlikleri", "yinelenen kimlik")
        for x in kim:
            if x not in c.arac_kimlikleri:
                h.ekle("arac_kimlikleri", f"{x} yapılandırmadaki UAV_SYS_IDS içinde yok ({c.arac_kimlikleri})")
    if d.get("mimari_modu") != "yok" and d.get("mimari_modu") not in c.mimariler:
        h.ekle("mimari_modu", f"'yok' ya da {c.mimariler} değerlerinden biri olmalı (bulunan: {d.get('mimari_modu')!r})")
    if d.get("sahne_kimligi") is not None and not (isinstance(d["sahne_kimligi"], str) and KIMLIK_RE.match(d["sahne_kimligi"])):
        h.ekle("sahne_kimligi", "null ya da 1-64 karakterlik kimlik olmalı")
    # Sahne dünyasıyla koşu (kosu.sh baslat --sahne): sahne ve dünya dosyalarının özetleri sahne kimliğiyle birlikte
    # dolu olmalı. Sahnesiz koşuda bulunmaz.
    for k in ("sahne_sha256", "dunya_sha256"):
        if d.get("sahne_kimligi") is None:
            if k in d:
                h.ekle(k, "sahne_kimligi null iken bulunamaz (sahnesiz koşu)")
        elif k not in d:
            h.ekle(k, "sahne_kimligi dolu iken zorunlu (sahne dünyasıyla koşu)")
        elif not (isinstance(d[k], str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
    for k in ("dunya", "model", "gz_partition"):
        if not (isinstance(d.get(k), str) and d[k]):
            h.ekle(k, "boş olmayan metin olmalı")
    sur = d.get("surecler")
    adlar = []
    if not isinstance(sur, list) or not sur:
        h.ekle("surecler", "boş olmayan liste olmalı")
    else:
        for i, s in enumerate(sur):
            yol = f"surecler[{i}]"
            if not alan_denetle(h, yol, s, ["ad", "pid", "grup"]):
                continue
            if not (isinstance(s.get("ad"), str) and KIMLIK_RE.match(s["ad"])):
                h.ekle(f"{yol}.ad", "1-64 karakterlik ad olmalı")
            else:
                adlar.append(s["ad"])
            for k in ("pid", "grup"):
                if not (tam_sayi_mi(s.get(k)) and s[k] > 0):
                    h.ekle(f"{yol}.{k}", "pozitif tam sayı olmalı")
        if len(set(adlar)) != len(adlar):
            h.ekle("surecler", "yinelenen süreç adı")
    bd = d.get("bitis_durumu")
    if bd is not None and bd not in BITIS_DURUMLARI:
        h.ekle("bitis_durumu", f"null ya da {list(BITIS_DURUMLARI)} değerlerinden biri olmalı (bulunan: {bd!r})")
    if (bd is None) != (d.get("bitis") is None):
        h.ekle("bitis_durumu", "bitis ile birlikte dolu ya da birlikte null olmalı (koşu sürerken ikisi de null)")
    zk = d.get("zorla_kapatilan")
    if bd == "zorla_kapatildi":
        if not (isinstance(zk, list) and zk and all(isinstance(x, str) for x in zk)):
            h.ekle("zorla_kapatilan", "bitis_durumu 'zorla_kapatildi' iken zorla kapatılan süreç adlarının boş olmayan listesi olmalı")
        elif any(x not in adlar for x in zk):
            h.ekle("zorla_kapatilan", "süreç listesinde olmayan ad var")
    elif zk is not None:
        h.ekle("zorla_kapatilan", "yalnız bitis_durumu 'zorla_kapatildi' iken bulunabilir")
    return h.liste


def dogrula_kare_olay(c, d):
    """Tek bir kare olay kaydı (JSON Lines'ın bir satırı)."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "kaynak", "arac_kimligi", "n", "sim_damga_ns", "olay", "mono_ns"], ["sonuc_durumu", "neden"]):
        return h.liste
    ust_alanlar(h, d, "kare_olay")
    if d.get("kaynak") not in KAYNAKLAR:
        h.ekle("kaynak", f"{list(KAYNAKLAR)} değerlerinden biri olmalı (bulunan: {d.get('kaynak')!r})")
    if d.get("arac_kimligi") not in c.arac_kimlikleri or not tam_sayi_mi(d.get("arac_kimligi")):
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    sim = d.get("sim_damga_ns")
    n = d.get("n")
    sim_ok = tam_sayi_mi(sim) and sim >= 0
    if not sim_ok:
        h.ekle("sim_damga_ns", "negatif olmayan tam sayı (ns) olmalı; ondalık saniye yazılmaz")
    hz = c.kamera_hz
    if n == "izgara_disi":
        if sim_ok and hz == int(hz) and (sim * int(hz)) % 1_000_000_000 == 0:
            h.ekle("n", "damga 0,5 s ızgarasına tam oturuyor; 'izgara_disi' yazılamaz, n = 2·t_sim türetilmeli")
    elif not (tam_sayi_mi(n) and n >= 0):
        h.ekle("n", "negatif olmayan tam sayı ya da 'izgara_disi' olmalı")
    elif sim_ok:
        if hz != int(hz) or (sim * int(hz)) % 1_000_000_000 != 0:
            h.ekle("n", "damga ızgaraya oturmuyor; numara türetilmez (yuvarlama yok), 'izgara_disi' yazılmalı")
        elif n != sim * int(hz) // 1_000_000_000:
            h.ekle("n", f"n = {int(hz)}·t_sim olmalı (damgadan türeyen: {sim * int(hz) // 1_000_000_000}, bulunan: {n})")
    olay = d.get("olay")
    if olay not in OLAY_TURLERI:
        h.ekle("olay", f"{list(OLAY_TURLERI)} değerlerinden biri olmalı (bulunan: {olay!r})")
    mono = d.get("mono_ns")
    if mono == "uygulanmaz":
        if olay not in UYGULANMAZ_OLABILEN:
            h.ekle("mono_ns", f"'uygulanmaz' yalnız aktarım aşamalarında ({list(UYGULANMAZ_OLABILEN)}) yazılabilir (olay: {olay!r})")
    elif not (tam_sayi_mi(mono) and mono > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) ya da 'uygulanmaz' olmalı; 0, boş ve ondalık değer yazılamaz")
    sd = d.get("sonuc_durumu")
    if olay == "kullanilabilir":
        if sd not in SONUC_DURUMLARI:
            h.ekle("sonuc_durumu", f"'kullanilabilir' olayında {list(SONUC_DURUMLARI)} değerlerinden biri zorunlu (bulunan: {sd!r})")
    elif olay == "kayip_tespit":
        if d.get("sonuc_durumu") != "kare_alinamadi":
            h.ekle("sonuc_durumu", f"'kayip_tespit' olayında 'kare_alinamadi' zorunlu (bulunan: {d.get('sonuc_durumu')!r})")
    elif "sonuc_durumu" in d:
        h.ekle("sonuc_durumu", "yalnız 'kullanilabilir' ve 'kayip_tespit' olaylarında bulunabilir")
    if olay == "yok_sayildi":
        if d.get("neden") not in YOK_SAYILMA_NEDENLERI:
            h.ekle("neden", f"'yok_sayildi' olayında {list(YOK_SAYILMA_NEDENLERI)} değerlerinden biri zorunlu (bulunan: {d.get('neden')!r})")
        elif (d["neden"] == "izgara_disi") != (d.get("n") == "izgara_disi"):
            h.ekle("neden", "'izgara_disi' nedeni ile n = 'izgara_disi' birlikte olmalı")
    elif "neden" in d:
        h.ekle("neden", "yalnız 'yok_sayildi' olayında bulunabilir")
    if olay in ("gonderim", "gonderim_kuyrugu") and d.get("kaynak") != "arac_sureci":
        h.ekle("kaynak", f"'{olay}' kaydını yalnız araç süreci yazar (kaynak: 'arac_sureci'; bulunan: {d.get('kaynak')!r})")
    # Sayısal zaman, gerçek aktarımın tamamlanma anıdır (merkezi mod, yalnız yer istasyonu).
    # "uygulanmaz", aktarım yok demektir (uçta mod, kamera alıcısı).
    if olay == "aktarim_tamam":
        if mono == "uygulanmaz" and d.get("kaynak") != "kamera_alicisi":
            h.ekle("kaynak", f"'aktarim_tamam' = 'uygulanmaz' kaydını yalnız kamera alıcısı yazar (uçta mod: görüntü aktarımı yok; kaynak: 'kamera_alicisi'; bulunan: {d.get('kaynak')!r})")
        elif mono != "uygulanmaz" and d.get("kaynak") != "yer_istasyonu":
            h.ekle("kaynak", f"'aktarim_tamam' sayısal zamanını (merkezi mod: iletinin tam alındığı an) yalnız yer istasyonu yazar (kaynak: 'yer_istasyonu'; bulunan: {d.get('kaynak')!r})")
    if olay in YEREL_OLAYLAR and d.get("kaynak") != "kamera_alicisi":
        h.ekle("kaynak", f"'{olay}' yerel kaydını yalnız kamera alıcısı yazar (kaynak: 'kamera_alicisi'; bulunan: {d.get('kaynak')!r})")
    return h.liste


def dogrula_kare_olay_dosyasi(c, satirlar):
    """Satır listesi (metin) için hata listesi döndürür. Her bileşen kendi dosyasına yazar, dosyadaki bütün kayıtların
    kaynağı aynı olmalıdır."""
    hatalar = []
    kaynak = None
    gorulen = {}
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_kare_olay(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if kaynak is None:
            kaynak = d["kaynak"]
        elif d["kaynak"] != kaynak:
            hatalar.append(f"satır {no}: kaynak: dosyadaki kayıtların kaynağı aynı olmalı ('{kaynak}' ile '{d['kaynak']}' karışık; her bileşen kendi dosyasına yazar)")
        # Yerel kayıt aynı kare için birden çok olabilir.
        anahtar = (d["arac_kimligi"], d["n"], d["sim_damga_ns"], d["olay"]) + ((d["mono_ns"],) if d["olay"] in YEREL_OLAYLAR else ())
        if anahtar in gorulen:
            hatalar.append(f"satır {no}: yinelenen kayıt (araç {anahtar[0]}, n {anahtar[1]}, olay {anahtar[3]}); ilk görüldüğü satır: {gorulen[anahtar]}")
        else:
            gorulen[anahtar] = no
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


def dogrula_arac_durum_kaydi(c, d):
    """Tek bir araç durum kaydı (JSON Lines'ın bir satırı): bir aracın başka bir aracın ortak durum konusundan aldığı
    durum iletisi."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "arac_kimligi", "kaynak_arac_kimligi", "durum", "sim_damga_ns", "alinma_mono_ns"]):
        return h.liste
    ust_alanlar(h, d, "arac_durum_kaydi")
    for alan in ("arac_kimligi", "kaynak_arac_kimligi"):
        if not tam_sayi_mi(d.get(alan)) or d.get(alan) not in c.arac_kimlikleri:
            h.ekle(alan, f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get(alan)!r})")
    if d.get("arac_kimligi") == d.get("kaynak_arac_kimligi") and tam_sayi_mi(d.get("arac_kimligi")):
        h.ekle("kaynak_arac_kimligi", "kayıt yalnız DİĞER araçların durumlarını içerir; kaynak araç kaydı yazan araçla aynı olamaz")
    if d.get("durum") not in ARAC_DURUMLARI:
        h.ekle("durum", f"{list(ARAC_DURUMLARI)} değerlerinden biri olmalı (bulunan: {d.get('durum')!r})")
    if not (tam_sayi_mi(d.get("sim_damga_ns")) and d["sim_damga_ns"] >= 0):
        h.ekle("sim_damga_ns", "negatif olmayan tam sayı (ns) olmalı; ondalık saniye yazılmaz")
    if not (tam_sayi_mi(d.get("alinma_mono_ns")) and d["alinma_mono_ns"] > 0):
        h.ekle("alinma_mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı; 0, boş ve ondalık değer yazılamaz")
    return h.liste


def dogrula_arac_durum_dosyasi(c, satirlar):
    """Bir araç sürecinin kayıt dosyası: tek yazar araç, alınma zamanı geriye gitmez, boş satır yok."""
    hatalar = []
    yazar = None
    son_mono = None
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_arac_durum_kaydi(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık; her araç kendi dosyasına yazar)")
        if son_mono is not None and d["alinma_mono_ns"] < son_mono:
            hatalar.append(f"satır {no}: alinma_mono_ns: geriye gidiyor ({d['alinma_mono_ns']} < {son_mono}); alınma sırası monotoniktir")
        son_mono = d["alinma_mono_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


KARE_SONUC_DURUMLARI = ("tespit", "tespit_yok", "islem_hatasi", "kare_alinamadi")


def dogrula_kare_sonuc(c, d):
    """Tek bir kare sonucu kaydı (JSON Lines'ın bir satırı): dört durum ayrıdır ve karışmaz."""
    h = Hatalar()
    zor = ["surum", "tur", "arac_kimligi", "n", "sim_damga_ns", "durum", "tespit_sayisi", "tespitler", "atilan_sinif_disi", "hata", "mono_ns"]
    if not alan_denetle(h, "", d, zor, ["poz"]):
        return h.liste
    ust_alanlar(h, d, "kare_sonuc")
    # Yalnız merkezi mod: iletiden alınan kare-poz (kare_poz kaydındaki alanlarla aynı kurallar).
    if "poz" in d:
        if not isinstance(d["poz"], dict):
            h.ekle("poz", "nesne olmalı (merkezi modda iletiden alınan kare–poz)")
        else:
            sahte = {"surum": 1, "tur": "kare_poz", "arac_kimligi": d.get("arac_kimligi"), "n": d.get("n"), "kare_ns": d.get("sim_damga_ns"), "bekleme_ms": 0, **d["poz"]}
            h.liste.extend(f"poz.{x}" for x in dogrula_kare_poz(c, sahte, hata_izinli=False))
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    hz = c.kamera_hz
    n, sim = d.get("n"), d.get("sim_damga_ns")
    if not (tam_sayi_mi(n) and n >= 0):
        h.ekle("n", "negatif olmayan tam sayı olmalı (kare sonucu yalnız ızgara numaralı görev karelerine aittir)")
    if not (tam_sayi_mi(sim) and sim >= 0):
        h.ekle("sim_damga_ns", "negatif olmayan tam sayı (ns) olmalı; ondalık saniye yazılmaz")
    elif tam_sayi_mi(n) and hz == int(hz) and sim * int(hz) != n * 1_000_000_000:
        h.ekle("n", f"n = {int(hz)}·t_sim olmalı (damgadan türeyen: {sim * int(hz) / 1_000_000_000:g}, bulunan: {n})")
    durum = d.get("durum")
    if durum not in KARE_SONUC_DURUMLARI:
        h.ekle("durum", f"{list(KARE_SONUC_DURUMLARI)} değerlerinden biri olmalı (bulunan: {durum!r})")
    if not (tam_sayi_mi(d.get("mono_ns")) and d["mono_ns"] > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    if not (tam_sayi_mi(d.get("atilan_sinif_disi")) and d["atilan_sinif_disi"] >= 0):
        h.ekle("atilan_sinif_disi", "negatif olmayan tam sayı olmalı")
    t = d.get("tespitler")
    if not isinstance(t, list):
        h.ekle("tespitler", "liste olmalı")
        t = []
    if d.get("tespit_sayisi") != len(t) or not tam_sayi_mi(d.get("tespit_sayisi")):
        h.ekle("tespit_sayisi", f"tespitler listesinin uzunluğuna ({len(t)}) eşit tam sayı olmalı (bulunan: {d.get('tespit_sayisi')!r})")
    if durum == "tespit" and not t:
        h.ekle("tespitler", "'tespit' durumunda en az bir tespit olmalı")
    if durum in ("tespit_yok", "islem_hatasi", "kare_alinamadi") and t:
        h.ekle("tespitler", f"'{durum}' durumunda tespit listesi boş olmalı (bu durumlar tespit taşımaz)")
    hata = d.get("hata")
    if durum == "islem_hatasi":
        if not (isinstance(hata, str) and hata.strip()):
            h.ekle("hata", "'islem_hatasi' durumunda boş olmayan hata metni zorunlu ('tespit yok' ile karıştırılmaz)")
    elif hata is not None:
        h.ekle("hata", "yalnız 'islem_hatasi' durumunda hata metni olabilir (diğer durumlarda null)")
    if durum == "kare_alinamadi" and d.get("atilan_sinif_disi") not in (0, None):
        h.ekle("atilan_sinif_disi", "'kare_alinamadi' durumunda 0 olmalı")
    for i, x in enumerate(t):
        yol = f"tespitler[{i}]"
        if not alan_denetle(h, yol, x, ["sinif", "sinif_no", "guven", "kutu", "konum", "konum_neden", "aday"]):
            continue
        if x.get("sinif") not in c.model_siniflari:
            h.ekle(f"{yol}.sinif", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari}; bulunan: {x.get('sinif')!r})")
        elif x.get("sinif_no") != c.model_siniflari.index(x["sinif"]):
            h.ekle(f"{yol}.sinif_no", f"'{x['sinif']}' için {c.model_siniflari.index(x['sinif'])} olmalı (MODEL_SINIFLAR sırası; bulunan: {x.get('sinif_no')!r})")
        g = x.get("guven")
        if not (sayi_mi(g) and c.guven_esigi <= g <= 1):
            h.ekle(f"{yol}.guven", f"[{c.guven_esigi:g}, 1] aralığında sayı olmalı (INF_CONF eşiği; bulunan: {g!r})")
        k = x.get("kutu")
        if not (isinstance(k, list) and len(k) == 4 and all(sayi_mi(v) for v in k)):
            h.ekle(f"{yol}.kutu", "[x_min, y_min, x_maks, y_maks] (piksel, 4 sayı) olmalı")
        elif not (0 <= k[0] < k[2] <= c.w_px and 0 <= k[1] < k[3] <= c.h_px):
            h.ekle(f"{yol}.kutu", f"görüntü içinde ve x_min < x_maks, y_min < y_maks olmalı ({c.w_px}×{c.h_px}; bulunan: {k})")
        kn, kneden = x.get("konum"), x.get("konum_neden")
        if kn is None:
            if kneden not in KONUMSUZ_NEDENLERI:
                h.ekle(f"{yol}.konum_neden", f"konum null iken {list(KONUMSUZ_NEDENLERI)} değerlerinden biri zorunlu (bulunan: {kneden!r})")
        else:
            if not (isinstance(kn, list) and len(kn) == 2 and all(sayi_mi(v) and math.isfinite(v) for v in kn)):
                h.ekle(f"{yol}.konum", "[doğu_m, kuzey_m] (iki sonlu sayı) ya da null olmalı")
            if kneden is not None:
                h.ekle(f"{yol}.konum_neden", "konum doluyken null olmalı")
            p = d.get("poz")
            if isinstance(p, dict) and p.get("gecerli") is False:
                h.ekle(f"{yol}.konum", "kare–poz geçersizken (poz.gecerli false) konum null olmalı")
        if x.get("aday") is not False:
            h.ekle(f"{yol}.aday", "false olmalı (birleştirme adayı birleştirme modülünün işidir)")
    return h.liste


def dogrula_kare_sonuc_dosyasi(c, satirlar):
    """Bir araç sürecinin kare sonucu dosyası: tek yazar araç, her görev numarası için tam bir sonuç (yinelenen numara
    yok), boş satır yok."""
    hatalar = []
    yazar = None
    gorulen = {}
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_kare_sonuc(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık; her araç kendi dosyasına yazar)")
        if d["n"] in gorulen:
            hatalar.append(f"satır {no}: n: {d['n']} numaralı kare için ikinci sonuç (ilk sonuç satır {gorulen[d['n']]}); her görev numarası için tam bir kare sonucu olmalı")
        else:
            gorulen[d["n"]] = no
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


def dogrula_isci_kaynak(c, d):
    """Tek bir işçi kaynak kaydı: periyodik GPU kullanımı/belleği (süreç başına), ana bellek ve CPU. NVML
    kullanılamıyorsa GPU alanları null olabilir."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "arac_kimligi", "isci_pid", "mono_ns", "gpu_kullanim_yuzde", "gpu_bellek_mib", "ana_bellek_rss_mib", "cpu_yuzde"]):
        return h.liste
    ust_alanlar(h, d, "isci_kaynak")
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    if not (tam_sayi_mi(d.get("isci_pid")) and d["isci_pid"] > 0):
        h.ekle("isci_pid", "pozitif tam sayı olmalı")
    if not (tam_sayi_mi(d.get("mono_ns")) and d["mono_ns"] > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    g = d.get("gpu_kullanim_yuzde")
    if g is not None and not (tam_sayi_mi(g) and 0 <= g <= 100):
        h.ekle("gpu_kullanim_yuzde", "[0, 100] aralığında tam sayı ya da null olmalı")
    for alan in ("gpu_bellek_mib", "ana_bellek_rss_mib", "cpu_yuzde"):
        v = d.get(alan)
        if v is not None and not (sayi_mi(v) and v >= 0):
            h.ekle(alan, "negatif olmayan sayı ya da null olmalı")
    if d.get("ana_bellek_rss_mib") is None:
        h.ekle("ana_bellek_rss_mib", "null olamaz (ana bellek /proc'tan okunur)")
    return h.liste


def dogrula_isci_kaynak_dosyasi(c, satirlar):
    """İşçi kaynak dosyası: tek yazar araç, zaman geriye gitmez (işçi yeniden başlatılsa da monotonik saat sürer), boş
    satır yok."""
    hatalar = []
    yazar = None
    son = None
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_isci_kaynak(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık)")
        if son is not None and d["mono_ns"] < son:
            hatalar.append(f"satır {no}: mono_ns: geriye gidiyor ({d['mono_ns']} < {son})")
        son = d["mono_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


ISCI_ARKA_UCLARI = ("gpu", "cpu", "sahte")
ISCI_AYAR_ALANLARI = ["guven", "nms", "max_det", "imgsz", "batch", "hassasiyet"]


def dogrula_isci_baslangic(c, d):
    """Tek bir işçi başlangıç kaydı: işçinin gerçekte yüklediği dosyaların özeti, cihaz ve kullandığı çıkarım ayarları.
    `sahte` arka uç (yalnız birim testi) dosya ve cihaz alanlarını null bırakır."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "arac_kimligi", "arac_sirasi", "isci_pid", "mono_ns", "arka_uc", "model", "model_sha256", "agirlik", "agirlik_sha256",
                                   "cihaz", "ayarlar", "uc_uca", "sinif_adlari", "surumler", "cpu"]):
        return h.liste
    ust_alanlar(h, d, "isci_baslangic")
    mutlak_yol_tara(h, "", d)
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    if not (tam_sayi_mi(d.get("arac_sirasi")) and 1 <= d["arac_sirasi"] <= len(c.arac_kimlikleri)):
        h.ekle("arac_sirasi", f"1..{len(c.arac_kimlikleri)} arasında tam sayı olmalı")
    for k in ("isci_pid", "mono_ns"):
        if not (tam_sayi_mi(d.get(k)) and d[k] > 0):
            h.ekle(k, "pozitif tam sayı olmalı")
    au = d.get("arka_uc")
    if au not in ISCI_ARKA_UCLARI:
        h.ekle("arka_uc", f"{list(ISCI_ARKA_UCLARI)} değerlerinden biri olmalı (bulunan: {au!r})")
    gercek = au in ("gpu", "cpu")
    for k in ("model", "agirlik"):
        v = d.get(k)
        if not ((isinstance(v, str) and v) or (v is None and not gercek)):
            h.ekle(k, "depo köküne göreli dosya yolu olmalı" + (" (sahte arka uçta null olabilir)" if not gercek else ""))
    for k in ("model_sha256", "agirlik_sha256"):
        v = d.get(k)
        if not ((isinstance(v, str) and SHA_RE.match(v)) or (v is None and not gercek)):
            h.ekle(k, "64 karakterlik küçük harf onaltılık SHA-256 olmalı" + (" (sahte arka uçta null olabilir)" if not gercek else ""))
    cz = d.get("cihaz")
    if alan_denetle(h, "cihaz", cz, ["ad", "uuid"]):
        if not (isinstance(cz.get("ad"), str) and cz["ad"]):
            h.ekle("cihaz.ad", "boş olmayan metin olmalı")
        u = cz.get("uuid")
        if au == "gpu" and not (isinstance(u, str) and re.fullmatch(r"GPU-[0-9a-f-]{36}", u)):
            h.ekle("cihaz.uuid", "GPU arka ucunda 'GPU-<uuid>' biçiminde olmalı (nvidia-smi ile aynı)")
        elif au != "gpu" and u is not None:
            h.ekle("cihaz.uuid", "GPU dışı arka uçta null olmalı")
    ay = d.get("ayarlar")
    if alan_denetle(h, "ayarlar", ay, ISCI_AYAR_ALANLARI, ["nicemleme"]):
        if not (sayi_mi(ay.get("guven")) and 0 < ay["guven"] < 1):
            h.ekle("ayarlar.guven", "(0, 1) aralığında sayı olmalı")
        if not isinstance(ay.get("nms"), bool):
            h.ekle("ayarlar.nms", "true/false olmalı")
        for k in ("max_det", "imgsz", "batch"):
            if not (tam_sayi_mi(ay.get(k)) and ay[k] > 0):
                h.ekle(f"ayarlar.{k}", "pozitif tam sayı olmalı")
        if not ((isinstance(ay.get("hassasiyet"), str) and ay["hassasiyet"]) or (ay.get("hassasiyet") is None and not gercek)):
            h.ekle("ayarlar.hassasiyet", "metin olmalı (örn. fp32)")
        if "nicemleme" in ay and ay["nicemleme"] is not None and not isinstance(ay["nicemleme"], bool):
            h.ekle("ayarlar.nicemleme", "true/false ya da null olmalı")
    if not isinstance(d.get("uc_uca"), dict):
        h.ekle("uc_uca", "nesne olmalı (uçtan uca başlık kanıtı)")
    if not (isinstance(d.get("sinif_adlari"), list) and d["sinif_adlari"] and all(isinstance(x, str) for x in d["sinif_adlari"])):
        h.ekle("sinif_adlari", "boş olmayan metin listesi olmalı")
    if not isinstance(d.get("surumler"), dict):
        h.ekle("surumler", "nesne olmalı (kitaplık sürümleri)")
    cpu = d.get("cpu")
    if not (isinstance(cpu, list) and cpu and all(tam_sayi_mi(x) and x >= 0 for x in cpu) and cpu == sorted(set(cpu))):
        h.ekle("cpu", "artan, yinelenmeyen, boş olmayan CPU numarası listesi olmalı")
    return h.liste


def dogrula_isci_baslangic_dosyasi(c, satirlar):
    """İşçi başlangıç dosyası: her işçi başlatmasında bir satır (yeniden başlatma yeni satır), tek yazar araç, aynı pid
    yinelenmez, zaman geriye gitmez."""
    hatalar = []
    yazar = son = None
    pidler = set()
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_isci_baslangic(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık)")
        if d["isci_pid"] in pidler:
            hatalar.append(f"satır {no}: isci_pid: aynı işçi için ikinci başlangıç kaydı ({d['isci_pid']})")
        pidler.add(d["isci_pid"])
        if son is not None and d["mono_ns"] < son:
            hatalar.append(f"satır {no}: mono_ns: geriye gidiyor ({d['mono_ns']} < {son})")
        son = d["mono_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


POZ_RED_NEDENLERI = ("geriye_giden", "yinelenen", "gecersiz_deger", "enjeksiyon")
POZ_GECERSIZ_NEDENLERI = ("aralik_asildi", "tampon_disi", "bekleme_asildi")
# Yalnız araç içi `kare_poz` kaydında: poz sorgusu istisna verdi. Ağ iletisinde ve kare sonucundaki `poz` alanında
# bulunmaz.
POZ_KAYIT_HATA = "hata"
KONUMSUZ_NEDENLERI = ("poz_yok", "kesisim_yok")


def _vektor_mu(v, n):
    return isinstance(v, list) and len(v) == n and all(sayi_mi(x) for x in v)


def dogrula_telemetri(c, d):
    """Tek bir telemetri kaydı: px4_adapter'ın aldığı her odometri örneği (kabul edilen ya da reddedilen)."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "arac_kimligi", "kaynak_ns", "alinma_mono_ns", "konum_ned_m", "q_wxyz", "kabul", "red_neden"]):
        return h.liste
    ust_alanlar(h, d, "telemetri")
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    if not (tam_sayi_mi(d.get("kaynak_ns")) and d["kaynak_ns"] >= 0):
        h.ekle("kaynak_ns", "negatif olmayan tam sayı (PX4 time_usec → ns) olmalı")
    if not (tam_sayi_mi(d.get("alinma_mono_ns")) and d["alinma_mono_ns"] > 0):
        h.ekle("alinma_mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    # Sonlu olmayan değerler null yazılır, birim norm denetlenmez.
    gecersiz_deger = d.get("kabul") is False and d.get("red_neden") == "gecersiz_deger"
    sayi_ya_da_null = lambda v, n: isinstance(v, list) and len(v) == n and all(x is None or sayi_mi(x) for x in v)  # noqa: E731
    if not (sayi_ya_da_null(d.get("konum_ned_m"), 3) if gecersiz_deger else _vektor_mu(d.get("konum_ned_m"), 3)):
        h.ekle("konum_ned_m", "[kuzey, doğu, aşağı] üç sayı (m) olmalı (yalnız 'gecersiz_deger' reddinde sonlu olmayan değer null olabilir)")
    q = d.get("q_wxyz")
    if not (sayi_ya_da_null(q, 4) if gecersiz_deger else _vektor_mu(q, 4)):
        h.ekle("q_wxyz", "[w, x, y, z] dört sayı olmalı (yalnız 'gecersiz_deger' reddinde sonlu olmayan değer null olabilir)")
    elif not gecersiz_deger and abs(math.sqrt(sum(v * v for v in q)) - 1.0) > 1e-3:
        h.ekle("q_wxyz", f"birim kuaterniyon olmalı (norm {math.sqrt(sum(v * v for v in q)):.6f})")
    kabul, red = d.get("kabul"), d.get("red_neden")
    if not isinstance(kabul, bool):
        h.ekle("kabul", "true/false olmalı")
    elif kabul and red is not None:
        h.ekle("red_neden", "kabul edilen örnekte null olmalı")
    elif not kabul and red not in POZ_RED_NEDENLERI:
        h.ekle("red_neden", f"reddedilen örnekte {list(POZ_RED_NEDENLERI)} değerlerinden biri olmalı (bulunan: {red!r})")
    return h.liste


def dogrula_telemetri_dosyasi(c, satirlar):
    """Telemetri dosyası: tek yazar araç, alınma zamanı geriye gitmez, kabul edilen örneklerin kaynak zamanı kesin
    artar, boş satır yok."""
    hatalar = []
    yazar = son_alinma = son_kaynak = None
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_telemetri(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık)")
        if son_alinma is not None and d["alinma_mono_ns"] < son_alinma:
            hatalar.append(f"satır {no}: alinma_mono_ns: geriye gidiyor ({d['alinma_mono_ns']} < {son_alinma})")
        son_alinma = d["alinma_mono_ns"]
        if d["kabul"]:
            if son_kaynak is not None and d["kaynak_ns"] <= son_kaynak:
                hatalar.append(f"satır {no}: kaynak_ns: kabul edilen örneklerde kesin artmalı ({d['kaynak_ns']} <= {son_kaynak})")
            son_kaynak = d["kaynak_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


def dogrula_kare_poz(c, d, hata_izinli=True):
    """Tek bir kare-poz kaydı: kare üretim anındaki enterpolasyonlu PX4 pozu ya da geçersizlik nedeni. Geçerli poz
    yokken konum ve yönelim null'dır (yedek poz yoktur)."""
    h = Hatalar()
    zor = ["surum", "tur", "arac_kimligi", "n", "kare_ns", "gecerli", "neden", "t1_ns", "t2_ns", "aralik_ms", "bekleme_ms", "konum_ned_m", "q_wxyz"]
    if not alan_denetle(h, "", d, zor):
        return h.liste
    ust_alanlar(h, d, "kare_poz")
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    n, kare = d.get("n"), d.get("kare_ns")
    hz = c.kamera_hz
    if not (tam_sayi_mi(n) and n >= 0):
        h.ekle("n", "negatif olmayan tam sayı olmalı")
    if not (tam_sayi_mi(kare) and kare >= 0):
        h.ekle("kare_ns", "negatif olmayan tam sayı (ns) olmalı")
    elif tam_sayi_mi(n) and hz == int(hz) and kare * int(hz) != n * 1_000_000_000:
        h.ekle("kare_ns", f"n · 10⁹ / CAM_RATE_HZ olmalı (n={n}, bulunan: {kare})")
    bek = d.get("bekleme_ms")
    if not (sayi_mi(bek) and bek >= 0):
        h.ekle("bekleme_ms", "negatif olmayan sayı (ms) olmalı (bekleme ölçüme dahildir; her kayıtta yazılır)")
    gecerli, neden = d.get("gecerli"), d.get("neden")
    t1, t2, ar = d.get("t1_ns"), d.get("t2_ns"), d.get("aralik_ms")
    konum, q = d.get("konum_ned_m"), d.get("q_wxyz")
    if not isinstance(gecerli, bool):
        h.ekle("gecerli", "true/false olmalı")
        return h.liste
    if gecerli:
        if neden is not None:
            h.ekle("neden", "geçerli poz kaydında null olmalı")
        if not (tam_sayi_mi(t1) and tam_sayi_mi(t2) and t1 <= t2):
            h.ekle("t1_ns", "geçerli pozda t1_ns <= t2_ns tam sayı çifti olmalı")
        elif tam_sayi_mi(kare) and not (t1 <= kare <= t2):
            h.ekle("t1_ns", f"t1 <= kare_ns <= t2 olmalı (t1={t1}, kare_ns={kare}, t2={t2})")
        if tam_sayi_mi(t1) and tam_sayi_mi(t2):
            if not (sayi_mi(ar) and abs(ar - (t2 - t1) / 1e6) < 1e-6):
                h.ekle("aralik_ms", f"(t2 - t1) / 10⁶ olmalı (bulunan: {ar!r})")
            elif ar > c.poz_aralik_sinir_ms:
                h.ekle("aralik_ms", f"geçerli pozda POZ_ARALIK_SINIR_MS ({c.poz_aralik_sinir_ms:g}) değerini aşamaz (bulunan: {ar:g})")
        if not _vektor_mu(konum, 3):
            h.ekle("konum_ned_m", "geçerli pozda üç sayı olmalı")
        if not _vektor_mu(q, 4):
            h.ekle("q_wxyz", "geçerli pozda dört sayı olmalı")
        elif abs(math.sqrt(sum(v * v for v in q)) - 1.0) > 1e-3:
            h.ekle("q_wxyz", "birim kuaterniyon olmalı")
        return h.liste
    izinli = POZ_GECERSIZ_NEDENLERI + ((POZ_KAYIT_HATA,) if hata_izinli else ())
    if neden not in izinli:
        h.ekle("neden", f"geçersiz pozda {list(izinli)} değerlerinden biri olmalı (bulunan: {neden!r})")
    if konum is not None:
        h.ekle("konum_ned_m", "geçerli poz yokken null olmalı (son örnek ya da durum mesajı yedek olarak kullanılmaz)")
    if q is not None:
        h.ekle("q_wxyz", "geçerli poz yokken null olmalı")
    if neden == "aralik_asildi":
        if not (tam_sayi_mi(t1) and tam_sayi_mi(t2) and t1 < t2 and sayi_mi(ar) and abs(ar - (t2 - t1) / 1e6) < 1e-6):
            h.ekle("t1_ns", "'aralik_asildi' için t1_ns < t2_ns ve aralik_ms = (t2 - t1) / 10⁶ olmalı")
        elif ar <= c.poz_aralik_sinir_ms:
            h.ekle("aralik_ms", f"'aralik_asildi' için POZ_ARALIK_SINIR_MS ({c.poz_aralik_sinir_ms:g}) değerini aşmalı (bulunan: {ar:g})")
    elif neden in izinli:
        if t1 is not None or t2 is not None or ar is not None:
            h.ekle("t1_ns", f"'{neden}' için t1_ns, t2_ns ve aralik_ms null olmalı")
    return h.liste


def dogrula_kare_poz_dosyasi(c, satirlar):
    """Kare–poz dosyası: tek yazar araç, her görev numarası için TAM BİR kayıt, boş satır yok."""
    hatalar = []
    yazar = None
    gorulen = {}
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_kare_poz(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık)")
        if d["n"] in gorulen:
            hatalar.append(f"satır {no}: n: {d['n']} numaralı kare için ikinci kayıt (ilki satır {gorulen[d['n']]}); her görev numarası için tam bir kayıt olmalı")
        else:
            gorulen[d["n"]] = no
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


def dogrula_kuyruk_durumu(c, d, tur="kuyruk_durumu"):
    """Tek bir kuyruk durum kaydı (merkezi mod). `kuyruk_durumu` aracın TCP görüntü kanalı gönderim kuyruğudur,
    `isleme_kuyrugu` yer istasyonunun araç başına işleme kuyruğudur (bayt alanı yok, `islenen_ileti` var)."""
    h = Hatalar()
    isleme = tur == "isleme_kuyrugu"
    cikan = "islenen_ileti" if isleme else "gonderilen_ileti"
    sayaclar = ("ileti", "giren_ileti", cikan) if isleme else ("ileti", "bayt", "giren_ileti", "gonderilen_ileti", "gonderilen_bayt")
    zor = ["surum", "tur", "arac_kimligi", "mono_ns", *sayaclar]
    if not alan_denetle(h, "", d, zor):
        return h.liste
    ust_alanlar(h, d, tur)
    if not tam_sayi_mi(d.get("arac_kimligi")) or d.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d.get('arac_kimligi')!r})")
    if not (tam_sayi_mi(d.get("mono_ns")) and d["mono_ns"] > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    for alan in sayaclar:
        if not (tam_sayi_mi(d.get(alan)) and d[alan] >= 0):
            h.ekle(alan, "negatif olmayan tam sayı olmalı")
    if all(tam_sayi_mi(d.get(a)) for a in ("ileti", "giren_ileti", cikan)) and d["ileti"] != d["giren_ileti"] - d[cikan]:
        h.ekle("ileti", f"kuyruktaki ileti sayısı giren − {'işlenen' if isleme else 'gönderilen'} olmalı")
    return h.liste


def dogrula_kuyruk_durumu_dosyasi(c, satirlar, tur="kuyruk_durumu"):
    """Kuyruk durumu dosyası: tek yazar araç, zaman ve toplam sayaçlar geriye gitmez, boş satır yok."""
    toplamlar = ("mono_ns", "giren_ileti", "islenen_ileti") if tur == "isleme_kuyrugu" else ("mono_ns", "giren_ileti", "gonderilen_ileti", "gonderilen_bayt")
    hatalar = []
    yazar = son = None
    dolu = 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_kuyruk_durumu(c, d, tur)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if yazar is None:
            yazar = d["arac_kimligi"]
        elif d["arac_kimligi"] != yazar:
            hatalar.append(f"satır {no}: arac_kimligi: dosyadaki kayıtların yazarı aynı olmalı ({yazar} ile {d['arac_kimligi']} karışık)")
        if son is not None:
            for alan in toplamlar:
                if d[alan] < son[alan]:
                    hatalar.append(f"satır {no}: {alan}: geriye gidiyor ({d[alan]} < {son[alan]})")
        son = d
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


GOREV_OLAYLARI = ("gorev_atandi", "hazir", "eslesme", "t0", "tarama_bitisi", "son_sonuc", "t1", "tamamlandi", "zaman_asimi", "birlestirme_tamam", "yok_sayildi", "hata")
GOREV_ARAC_ZORUNLU = ("gorev_atandi", "hazir", "tarama_bitisi", "tamamlandi")
GOREV_MISSION_ZORUNLU = ("gorev_atandi", "t0", "t1")


def dogrula_gorev_olay(c, d):
    """Yer istasyonu görev koordinatörünün görev olay kaydı (JSON Lines'ın bir satırı)."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "olay", "mono_ns", "sim_ns"],
                        ["arac_kimligi", "mission_id", "n_ilk", "n_son", "t_s_ns", "t_b_ns", "yayimci", "t1_eksi_son_bitis_ns",
                         "rapor_sayisi", "konumsuz_rapor_sayisi", "girdi_tespit_sayisi", "sure_ms", "neden", "ayrinti"]):
        return h.liste
    ust_alanlar(h, d, "gorev_olay")
    olay = d.get("olay")
    if olay not in GOREV_OLAYLARI:
        h.ekle("olay", f"{list(GOREV_OLAYLARI)} değerlerinden biri olmalı (bulunan: {olay!r})")
    if not (tam_sayi_mi(d.get("mono_ns")) and d["mono_ns"] > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    sim = d.get("sim_ns")
    if sim is not None and not (tam_sayi_mi(sim) and sim >= 0):
        h.ekle("sim_ns", "negatif olmayan tam sayı (ns) ya da null (simülasyon saati henüz bilinmiyor) olmalı")
    if "arac_kimligi" in d and not (tam_sayi_mi(d["arac_kimligi"]) and d["arac_kimligi"] in c.arac_kimlikleri):
        h.ekle("arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d['arac_kimligi']!r})")
    if olay in GOREV_ARAC_ZORUNLU and "arac_kimligi" not in d:
        h.ekle("arac_kimligi", f"'{olay}' olayında zorunlu")
    if olay in GOREV_MISSION_ZORUNLU and not (isinstance(d.get("mission_id"), str) and d["mission_id"]):
        h.ekle("mission_id", f"'{olay}' olayında boş olmayan metin olarak zorunlu")
    if olay == "tarama_bitisi":
        n1, n2 = d.get("n_ilk"), d.get("n_son")
        if not (tam_sayi_mi(n1) and tam_sayi_mi(n2) and 0 <= n1 <= n2):
            h.ekle("n_ilk", f"'tarama_bitisi' olayında 0 <= n_ilk <= n_son tam sayıları zorunlu (bulunan: {n1!r}, {n2!r})")
    elif "n_ilk" in d or "n_son" in d:
        h.ekle("n_ilk", "yalnız 'tarama_bitisi' olayında bulunabilir")
    for k in ("t_s_ns", "t_b_ns"):
        if k in d and d[k] is not None and not (tam_sayi_mi(d[k]) and d[k] >= 0):
            h.ekle(k, "negatif olmayan tam sayı (ns) ya da null olmalı")
    if olay == "eslesme" and not (tam_sayi_mi(d.get("yayimci")) and d["yayimci"] >= 0):
        h.ekle("yayimci", "'eslesme' olayında negatif olmayan tam sayı zorunlu")
    elif olay != "eslesme" and "yayimci" in d:
        h.ekle("yayimci", "yalnız 'eslesme' olayında bulunabilir")
    if "t1_eksi_son_bitis_ns" in d and (olay != "t1" or not tam_sayi_mi(d["t1_eksi_son_bitis_ns"])):
        h.ekle("t1_eksi_son_bitis_ns", "yalnız 't1' olayında ve tam sayı (ns) olarak bulunabilir")
    BIRLESTIRME_ALANLARI = ("rapor_sayisi", "konumsuz_rapor_sayisi", "girdi_tespit_sayisi", "sure_ms")
    if olay == "birlestirme_tamam":
        for k in BIRLESTIRME_ALANLARI:
            if k not in d:
                h.ekle(k, "'birlestirme_tamam' olayında zorunlu")
            elif k == "sure_ms":
                if not _neg_olmayan_sayi(d[k]):
                    h.ekle(k, "negatif olmayan sayı (ms) olmalı")
            elif not _neg_olmayan_tam(d[k]):
                h.ekle(k, "negatif olmayan tam sayı olmalı")
        if all(tam_sayi_mi(d.get(k)) for k in ("rapor_sayisi", "konumsuz_rapor_sayisi", "girdi_tespit_sayisi")):
            if d["konumsuz_rapor_sayisi"] > d["rapor_sayisi"]:
                h.ekle("konumsuz_rapor_sayisi", "rapor sayısından büyük olamaz")
            if d["rapor_sayisi"] > d["girdi_tespit_sayisi"]:
                h.ekle("rapor_sayisi", "girdi tespit sayısından büyük olamaz (her rapor en az bir tespitten oluşur)")
    else:
        for k in BIRLESTIRME_ALANLARI:
            if k in d:
                h.ekle(k, "yalnız 'birlestirme_tamam' olayında bulunabilir")
    for k in ("neden", "ayrinti"):
        if k in d and not (isinstance(d[k], str) and d[k]):
            h.ekle(k, "boş olmayan metin olmalı")
    if olay in ("yok_sayildi", "hata", "zaman_asimi") and not isinstance(d.get("neden"), str):
        h.ekle("neden", f"'{olay}' olayında zorunlu")
    return h.liste


def dogrula_gorev_olay_dosyasi(c, satirlar):
    """Bir koşunun görev kaydı: tek yazar (yer istasyonu), mono_ns geriye gitmez, en çok bir t0 ve bir t1 vardır, sıra
    t0 → son_sonuc → birlestirme_tamam → t1 olmalıdır."""
    hatalar = []
    son, dolu = None, 0
    gorulen = {}
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_gorev_olay(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if son is not None and d["mono_ns"] < son:
            hatalar.append(f"satır {no}: mono_ns: geriye gidiyor ({d['mono_ns']} < {son})")
        son = d["mono_ns"]
        o = d["olay"]
        if o in ("t0", "t1", "birlestirme_tamam") and o in gorulen:
            hatalar.append(f"satır {no}: '{o}' olayı ikinci kez yazılamaz (satır {gorulen[o]})")
        if o == "t1" and "t0" not in gorulen:
            hatalar.append(f"satır {no}: 't1' olayı 't0' olayından önce olamaz")
        if o == "t1" and "son_sonuc" not in gorulen:
            hatalar.append(f"satır {no}: 't1' olayından önce 'son_sonuc' olayı yazılmış olmalı (COMPLETE yalnız bütün sonuçlardan sonra)")
        if o == "birlestirme_tamam" and "son_sonuc" not in gorulen:
            hatalar.append(f"satır {no}: 'birlestirme_tamam' olayından önce 'son_sonuc' olayı yazılmış olmalı (birleştirme bütün sonuçlardan sonra)")
        if o == "hata" and d.get("neden") == "birlestirme_hatasi" and "birlestirme_tamam" in gorulen:
            hatalar.append(f"satır {no}: 'hata' (birlestirme_hatasi) ile 'birlestirme_tamam' aynı dosyada bulunamaz (satır {gorulen['birlestirme_tamam']})")
        if o == "birlestirme_tamam" and "birlestirme_hatasi" in gorulen:
            hatalar.append(f"satır {no}: 'birlestirme_tamam' ile 'hata' (birlestirme_hatasi) aynı dosyada bulunamaz (satır {gorulen['birlestirme_hatasi']})")
        if o == "hata" and d.get("neden") == "birlestirme_hatasi":
            gorulen.setdefault("birlestirme_hatasi", no)
        if o == "t1" and "birlestirme_tamam" not in gorulen:
            hatalar.append(f"satır {no}: 't1' olayından önce 'birlestirme_tamam' olayı yazılmış olmalı (COMPLETE yalnız nihai hedef birleştirmesi tamamlanınca; t1 birleştirmeyi kapsar)")
        gorulen.setdefault(o, no)
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


# --- Değerlendirme arayüzleri: nihai hedef raporu, koşu ölçüm özeti ve sınırlayıcı bayt kaydı ---
OLCUM_TAMAMLANAMA_NEDENLERI = ("zaman_asimi", "kuyruk_tasmasi", "surec_olumu", "diger")
# Ölçülen ağın sınırlayıcı sınıfı (tc sınıf kimliği).
SAYAC_SINIFI = "1:10"
OLCUM_TOL = 1e-6


def _poz_tam(v):
    return tam_sayi_mi(v) and v > 0


def _neg_olmayan_tam(v):
    return tam_sayi_mi(v) and v >= 0


def _neg_olmayan_sayi(v):
    return sayi_mi(v) and v >= 0


def konum_denetle(h, yol, k):
    """Yerel ENU yatay konum {x_m, y_m} (m) ya da null (konumsuz rapor). Dolu ise True döner."""
    if k is None:
        return False
    if not alan_denetle(h, yol, k, ["x_m", "y_m"]):
        return False
    ok = True
    for a in ("x_m", "y_m"):
        if not sayi_mi(k.get(a)):
            h.ekle(f"{yol}.{a}", "sayı (m) olmalı")
            ok = False
    return ok


def tespit_kaynagi_denetle(h, c, yol, t):
    """Tespit kaynağını {arac_kimligi, n, sim_damga_ns} denetler. Geçerliyse işleme sırası anahtarını `(sim_damga_ns,
    arac_kimligi, n)` döndürür (üretim zamanı, araç, kare numarası)."""
    if not alan_denetle(h, yol, t, ["arac_kimligi", "n", "sim_damga_ns"]):
        return None
    gecerli = True
    if not tam_sayi_mi(t.get("arac_kimligi")) or t.get("arac_kimligi") not in c.arac_kimlikleri:
        h.ekle(f"{yol}.arac_kimligi", f"UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {t.get('arac_kimligi')!r})")
        gecerli = False
    if not _neg_olmayan_tam(t.get("n")):
        h.ekle(f"{yol}.n", "negatif olmayan tam sayı (kare numarası) olmalı")
        gecerli = False
    if not _neg_olmayan_tam(t.get("sim_damga_ns")):
        h.ekle(f"{yol}.sim_damga_ns", "negatif olmayan tam sayı (ns; karenin ızgara simülasyon damgası, üretim zamanı sırası) olmalı")
        gecerli = False
    return (t["sim_damga_ns"], t["arac_kimligi"], t["n"]) if gecerli else None


def kosu_ust_alanlari_denetle(h, c, d, sahne_null_olur=False):
    for k in ("kosu_kimligi", "sahne_kimligi"):
        if k == "sahne_kimligi" and sahne_null_olur and k in d and d[k] is None:
            # kosu.json'da sahne tanımsızsa (null) olduğu gibi taşınır.
            continue
        if k in d and not (isinstance(d.get(k), str) and KIMLIK_RE.match(d[k])):
            h.ekle(k, "1-64 karakter, yalnız harf/rakam/_/- olmalı" + (" (ya da null: sahne tanımsız)" if sahne_null_olur and k == "sahne_kimligi" else ""))
    if "mod" in d and d.get("mod") not in c.mimariler:
        h.ekle("mod", f"KOSU_MIMARILER değerlerinden biri olmalı ({c.mimariler}; bulunan: {d.get('mod')!r})")


def dogrula_nihai_rapor(c, d):
    """Nihai hedef raporu: hedef birleştirme üretir, değerlendirme okur. Gerçek hedef kimliği içermez (birleştirmede
    kullanılmaz)."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "kosu_kimligi", "sahne_kimligi", "mod", "raporlar"]):
        return h.liste
    ust_alanlar(h, d, "nihai_rapor")
    kosu_ust_alanlari_denetle(h, c, d, sahne_null_olur=True)
    r = d.get("raporlar")
    if not isinstance(r, list):
        h.ekle("raporlar", "liste olmalı (hiç rapor üretilmeyen koşuda boş liste)")
        return h.liste
    gorulen = set()
    for i, x in enumerate(r):
        yol = f"raporlar[{i}]"
        if not alan_denetle(h, yol, x, ["rapor_kimligi", "sinif", "konum", "ilk_konum", "guven", "tespit_sayisi", "ilk_tespit", "en_yuksek_guven_tespiti"]):
            continue
        rk = x.get("rapor_kimligi")
        if not (isinstance(rk, str) and KIMLIK_RE.match(rk)):
            h.ekle(f"{yol}.rapor_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
        elif rk in gorulen:
            h.ekle(f"{yol}.rapor_kimligi", f"yinelenen rapor kimliği: {rk}")
        else:
            gorulen.add(rk)
        if x.get("sinif") not in c.model_siniflari:
            h.ekle(f"{yol}.sinif", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari}; bulunan: {x.get('sinif')!r})")
        k_dolu = konum_denetle(h, f"{yol}.konum", x.get("konum"))
        ik_dolu = konum_denetle(h, f"{yol}.ilk_konum", x.get("ilk_konum"))
        if (x.get("konum") is None) != (x.get("ilk_konum") is None):
            h.ekle(f"{yol}.ilk_konum", "konum ile birlikte dolu ya da birlikte null olmalı (konumsuz rapor)")
        elif k_dolu and ik_dolu:
            uz = math.hypot(x["konum"]["x_m"] - x["ilk_konum"]["x_m"], x["konum"]["y_m"] - x["ilk_konum"]["y_m"])
            if uz > c.birlestirme_aralik + 1e-9:
                h.ekle(f"{yol}.konum", f"adayın sabit ilk konumuna en çok {c.birlestirme_aralik:g} m uzaklıkta olmalı (BIRLESTIRME_ARALIK_M) (bulunan: {uz:.2f} m)")
        g = x.get("guven")
        if not (sayi_mi(g) and c.guven_esigi <= g <= 1):
            h.ekle(f"{yol}.guven", f"[{c.guven_esigi:g}, 1] aralığında sayı olmalı (en yüksek güvenli tespitin güveni; bulunan: {g!r})")
        ts = x.get("tespit_sayisi")
        if not (tam_sayi_mi(ts) and ts >= 1):
            h.ekle(f"{yol}.tespit_sayisi", "en az 1 olan tam sayı olmalı (adaydaki tespit sayısı)")
        elif x.get("konum") is None and ts != 1:
            h.ekle(f"{yol}.tespit_sayisi", "konumsuz raporda 1 olmalı (her konumsuz tespit ayrı rapordur, birleştirilmez)")
        ilk = tespit_kaynagi_denetle(h, c, f"{yol}.ilk_tespit", x.get("ilk_tespit"))
        yuk = tespit_kaynagi_denetle(h, c, f"{yol}.en_yuksek_guven_tespiti", x.get("en_yuksek_guven_tespiti"))
        if ilk is not None and yuk is not None:
            if ilk > yuk:
                h.ekle(f"{yol}.ilk_tespit", "en yüksek güvenli tespitten sonra olamaz (tespitler üretim zamanına göre işlenir)")
            if tam_sayi_mi(ts) and ts == 1 and x["ilk_tespit"] != x["en_yuksek_guven_tespiti"]:
                h.ekle(f"{yol}.en_yuksek_guven_tespiti", "tek tespitli adayda ilk tespitle aynı olmalı")
    return h.liste


def kaynak_yolu_denetle(h, yol, v):
    if not (isinstance(v, str) and v and not v.startswith("/") and ".." not in v.split("/")):
        h.ekle(yol, "koşu klasörüne göreli, boş olmayan yol (metin) olmalı; mutlak yol ve '..' yazılamaz")


def _neg_veya_null(h, yol, v, tam=False):
    if v is not None and not (_neg_olmayan_tam(v) if tam else _neg_olmayan_sayi(v)):
        h.ekle(yol, ("negatif olmayan tam sayı" if tam else "negatif olmayan sayı") + " ya da null olmalı")
        return False
    return v is not None


def ek_ciktilar_denetle(h, c, e, tamamlandi):
    """İsteğe bağlı `ek_ciktilar`: eşleştirme özeti, konum hatası, hazırlık süresi, RTF ve işçi başına GPU özeti.
    Tanımsız değer null yazılır (sıfır yazılmaz)."""
    if not alan_denetle(h, "ek_ciktilar", e, ["n", "tp", "fp", "precision", "konumsuz_rapor", "konum_hatasi", "hazirlik_s", "rtf", "gpu"]):
        return
    say = {k: e.get(k) for k in ("n", "tp", "fp", "konumsuz_rapor")}
    dolu = {k: _neg_veya_null(h, f"ek_ciktilar.{k}", v, tam=True) for k, v in say.items()}
    if len(set(dolu.values())) > 1:
        h.ekle("ek_ciktilar", "n, tp, fp, konumsuz_rapor birlikte dolu ya da birlikte null olmalı (eşleştirme yapılamadıysa null)")
    p = e.get("precision")
    if all(dolu.values()):
        if say["tp"] > say["n"]:
            h.ekle("ek_ciktilar.tp", "N'yi aşamaz")
        if say["konumsuz_rapor"] > say["fp"]:
            h.ekle("ek_ciktilar.konumsuz_rapor", "FP'yi aşamaz (konumsuz rapor FP sayılır)")
        if say["tp"] + say["fp"] == 0:
            if p is not None:
                h.ekle("ek_ciktilar.precision", "hiç rapor yokken (TP + FP = 0) null olmalı: precision tanımsız")
        elif not (sayi_mi(p) and abs(p - say["tp"] / (say["tp"] + say["fp"])) <= OLCUM_TOL):
            h.ekle("ek_ciktilar.precision", f"TP/(TP+FP) olmalı ({say['tp'] / (say['tp'] + say['fp']):.6f}; bulunan: {p!r})")
    elif p is not None:
        h.ekle("ek_ciktilar.precision", "eşleştirme yokken null olmalı")
    kh = e.get("konum_hatasi")
    if kh is not None and alan_denetle(h, "ek_ciktilar.konum_hatasi", kh, ["ornek_sayisi", "ortalama_m", "ortanca_m", "en_buyuk_m"]):
        n = kh.get("ornek_sayisi")
        if not _neg_olmayan_tam(n):
            h.ekle("ek_ciktilar.konum_hatasi.ornek_sayisi", "negatif olmayan tam sayı olmalı")
        elif dolu.get("tp") and n != say["tp"]:
            h.ekle("ek_ciktilar.konum_hatasi.ornek_sayisi", f"eşleşen TP sayısına ({say['tp']}) eşit olmalı")
        for k in ("ortalama_m", "ortanca_m", "en_buyuk_m"):
            v = kh.get(k)
            if n == 0:
                if v is not None:
                    h.ekle(f"ek_ciktilar.konum_hatasi.{k}", "örnek yokken null olmalı")
            elif not _neg_olmayan_sayi(v):
                h.ekle(f"ek_ciktilar.konum_hatasi.{k}", "negatif olmayan sayı (m) olmalı")
        if all(_neg_olmayan_sayi(kh.get(k)) for k in ("ortalama_m", "ortanca_m", "en_buyuk_m")) and max(kh["ortalama_m"], kh["ortanca_m"]) > kh["en_buyuk_m"] + OLCUM_TOL:
            h.ekle("ek_ciktilar.konum_hatasi", "ortalama ve ortanca en büyük değeri aşamaz")
    elif kh is None and dolu.get("tp"):
        h.ekle("ek_ciktilar.konum_hatasi", "eşleştirme yapıldıysa dolu olmalı")
    for k in ("hazirlik_s", "rtf"):
        v = e.get(k)
        if v is not None and not (sayi_mi(v) and v > 0):
            h.ekle(f"ek_ciktilar.{k}", "pozitif sayı ya da null olmalı")
    if tamamlandi is False and e.get("rtf") is not None:
        h.ekle("ek_ciktilar.rtf", "tamamlanamayan koşuda null olmalı (t0–t1 penceresi yok)")
    g = e.get("gpu")
    if not isinstance(g, list):
        h.ekle("ek_ciktilar.gpu", "liste olmalı (işçi başına özet)")
        return
    gorulen = set()
    for i, x in enumerate(g):
        yol = f"ek_ciktilar.gpu[{i}]"
        if not alan_denetle(h, yol, x, ["arac_kimligi", "ornek_sayisi", "kullanim_ort_yuzde", "kullanim_tepe_yuzde", "bellek_ort_mib", "bellek_tepe_mib"]):
            continue
        a = x.get("arac_kimligi")
        if a not in c.arac_kimlikleri or a in gorulen:
            h.ekle(f"{yol}.arac_kimligi", f"UAV_SYS_IDS değerlerinden biri ve tekil olmalı (bulunan: {a!r})")
        gorulen.add(a)
        if not _neg_olmayan_tam(x.get("ornek_sayisi")):
            h.ekle(f"{yol}.ornek_sayisi", "negatif olmayan tam sayı olmalı")
        for ort, tepe, ust in (("kullanim_ort_yuzde", "kullanim_tepe_yuzde", 100), ("bellek_ort_mib", "bellek_tepe_mib", None)):
            a_ok = _neg_veya_null(h, f"{yol}.{ort}", x.get(ort))
            b_ok = _neg_veya_null(h, f"{yol}.{tepe}", x.get(tepe))
            if a_ok and b_ok and x[ort] > x[tepe] + OLCUM_TOL:
                h.ekle(f"{yol}.{ort}", "tepe değeri aşamaz")
            if ust is not None and b_ok and x[tepe] > ust:
                h.ekle(f"{yol}.{tepe}", f"{ust}'ü aşamaz")


def dogrula_kosu_olcum(c, d):
    """Koşu ölçüm özeti (kosu_olcum.json). T, D, B, L ve oranlar kosu_olcum.py açıklamasındaki tanımlarla aynıdır."""
    h = Hatalar()
    zor = ["surum", "tur", "kosu_kimligi", "sahne_kimligi", "mod", "tamamlandi", "tamamlanamadi", "t0_mono_ns", "t1_mono_ns", "t_s", "d_mb", "complete_bayt", "b_mbit_s",
           "l", "kare_sayilari", "sonuc_orani", "kare_alinamadi_orani", "kaynak_kayitlar"]
    if not alan_denetle(h, "", d, zor, ["ek_ciktilar"]):
        return h.liste
    ust_alanlar(h, d, "kosu_olcum")
    if "ek_ciktilar" in d:
        ek_ciktilar_denetle(h, c, d["ek_ciktilar"], d.get("tamamlandi"))
    mutlak_yol_tara(h, "", d)
    kosu_ust_alanlari_denetle(h, c, d)
    tam = d.get("tamamlandi")
    if not isinstance(tam, bool):
        h.ekle("tamamlandi", "true/false olmalı")
        tam = None
    t0, t1 = d.get("t0_mono_ns"), d.get("t1_mono_ns")
    for k, v in (("t0_mono_ns", t0), ("t1_mono_ns", t1)):
        if v is not None and not _poz_tam(v):
            h.ekle(k, "pozitif tam sayı (CLOCK_MONOTONIC, ns) ya da null olmalı")
    if tam_sayi_mi(t0) and tam_sayi_mi(t1) and t1 < t0:
        h.ekle("t1_mono_ns", "t0'dan önce olamaz")
    ts, dmb, b = d.get("t_s"), d.get("d_mb"), d.get("b_mbit_s")
    if tam is True:
        if d.get("tamamlanamadi") is not None:
            h.ekle("tamamlanamadi", "tamamlanan koşuda null olmalı")
        for k in ("t0_mono_ns", "t1_mono_ns", "t_s", "d_mb", "b_mbit_s", "complete_bayt"):
            if d.get(k) is None:
                h.ekle(k, "tamamlanan koşuda dolu olmalı")
        if sayi_mi(ts) and ts <= 0:
            h.ekle("t_s", "pozitif olmalı")
        if not _neg_olmayan_sayi(dmb) and dmb is not None:
            h.ekle("d_mb", "negatif olmayan sayı (MB = 10^6 bayt) olmalı")
        if d.get("complete_bayt") is not None and not _neg_olmayan_tam(d.get("complete_bayt")):
            h.ekle("complete_bayt", "negatif olmayan tam sayı olmalı (COMPLETE baytları D'ye girmez, ayrı kaydedilir)")
        if sayi_mi(ts) and tam_sayi_mi(t0) and tam_sayi_mi(t1) and abs(ts - (t1 - t0) / 1e9) > 1e-3:
            h.ekle("t_s", f"T = t1 - t0 olmalı ({(t1 - t0) / 1e9:.6f} s; bulunan: {ts})")
        if sayi_mi(b) and sayi_mi(ts) and ts > 0 and _neg_olmayan_sayi(dmb) and abs(b - 8 * dmb / ts) > OLCUM_TOL * max(1.0, abs(b)):
            h.ekle("b_mbit_s", f"B = 8·D/T olmalı ({8 * dmb / ts:.6f} Mbit/s; bulunan: {b})")
        elif b is not None and not sayi_mi(b):
            h.ekle("b_mbit_s", "sayı (Mbit/s) olmalı")
    elif tam is False:
        for k in ("t1_mono_ns", "t_s", "d_mb", "b_mbit_s", "complete_bayt"):
            if d.get(k) is not None:
                h.ekle(k, "tamamlanamayan koşuda null olmalı (T, D, B tanımsız; kısmi bilgi 'tamamlanamadi' içinde)")
        tn = d.get("tamamlanamadi")
        if alan_denetle(h, "tamamlanamadi", tn, ["neden", "gozlenen_sure_s", "kismi_trafik_mb"]):
            if tn.get("neden") not in OLCUM_TAMAMLANAMA_NEDENLERI:
                h.ekle("tamamlanamadi.neden", f"{list(OLCUM_TAMAMLANAMA_NEDENLERI)} değerlerinden biri olmalı (bulunan: {tn.get('neden')!r})")
            if not (sayi_mi(tn.get("gozlenen_sure_s")) and tn["gozlenen_sure_s"] > 0):
                h.ekle("tamamlanamadi.gozlenen_sure_s", "pozitif sayı (s; sağdan sansürlü gözlem süresi) olmalı")
            if tn.get("kismi_trafik_mb") is not None and not _neg_olmayan_sayi(tn.get("kismi_trafik_mb")):
                h.ekle("tamamlanamadi.kismi_trafik_mb", "negatif olmayan sayı (MB) ya da null olmalı")
    l = d.get("l")
    if alan_denetle(h, "l", l, ["ornek_sayisi", "ortanca_s", "p95_s"]):
        n = l.get("ornek_sayisi")
        if not _neg_olmayan_tam(n):
            h.ekle("l.ornek_sayisi", "negatif olmayan tam sayı olmalı")
        for k in ("ortanca_s", "p95_s"):
            v = l.get(k)
            if _neg_olmayan_tam(n) and n == 0:
                if v is not None:
                    h.ekle(f"l.{k}", "örnek yokken null olmalı (gecikme sıfır yazılmaz)")
            elif not _neg_olmayan_sayi(v):
                h.ekle(f"l.{k}", "negatif olmayan sayı (s) olmalı")
        if _neg_olmayan_sayi(l.get("ortanca_s")) and _neg_olmayan_sayi(l.get("p95_s")) and l["ortanca_s"] > l["p95_s"]:
            h.ekle("l.p95_s", "ortancadan küçük olamaz")
    ks = d.get("kare_sayilari")
    toplam_ok = False
    if alan_denetle(h, "kare_sayilari", ks, ["beklenen", "pozitif", "negatif", "kare_alinamadi", "islem_hatasi", "gec_geldi"]):
        toplam_ok = True
        for k in ("beklenen", "pozitif", "negatif", "kare_alinamadi", "islem_hatasi", "gec_geldi"):
            if not _neg_olmayan_tam(ks.get(k)):
                h.ekle(f"kare_sayilari.{k}", "negatif olmayan tam sayı olmalı")
                toplam_ok = False
        if toplam_ok:
            top = ks["pozitif"] + ks["negatif"] + ks["kare_alinamadi"] + ks["islem_hatasi"]
            if top > ks["beklenen"]:
                h.ekle("kare_sayilari", f"pozitif + negatif + kare_alinamadi + islem_hatasi ({top}) beklenen kare sayısını ({ks['beklenen']}) aşamaz")
            elif tam is True and top != ks["beklenen"]:
                h.ekle("kare_sayilari", f"tamamlanan koşuda her beklenen kare için sonuç ya da 'kare alınamadı' kaydı vardır: toplam ({top}) = beklenen ({ks['beklenen']}) olmalı")
            if isinstance(l, dict) and _neg_olmayan_tam(l.get("ornek_sayisi")) and l["ornek_sayisi"] > ks["pozitif"] + ks["negatif"]:
                h.ekle("l.ornek_sayisi", "başarılı kare sonucu sayısını (pozitif + negatif) aşamaz")
            if ks["gec_geldi"] > ks["beklenen"]:
                h.ekle("kare_sayilari.gec_geldi", "beklenen kare sayısını aşamaz")
    for k, pay in (("sonuc_orani", lambda s: s["pozitif"] + s["negatif"]), ("kare_alinamadi_orani", lambda s: s["kare_alinamadi"])):
        v = d.get(k)
        if toplam_ok and ks["beklenen"] == 0:
            if v is not None:
                h.ekle(k, "beklenen kare yokken null olmalı")
        elif v is None or not (sayi_mi(v) and 0 <= v <= 1):
            h.ekle(k, "[0, 1] aralığında sayı olmalı (payda: beklenen görev karesi sayısı)")
        elif toplam_ok and abs(v - pay(ks) / ks["beklenen"]) > OLCUM_TOL:
            h.ekle(k, f"kare sayılarından türeyen değerle ({pay(ks) / ks['beklenen']:.6f}) aynı olmalı (bulunan: {v})")
    kk = d.get("kaynak_kayitlar")
    if alan_denetle(h, "kaynak_kayitlar", kk, ["gorev_olay", "kare_olay", "sayac_kaydi"]):
        kaynak_yolu_denetle(h, "kaynak_kayitlar.gorev_olay", kk.get("gorev_olay"))
        kaynak_yolu_denetle(h, "kaynak_kayitlar.sayac_kaydi", kk.get("sayac_kaydi"))
        ko = kk.get("kare_olay")
        if not (isinstance(ko, list) and ko):
            h.ekle("kaynak_kayitlar.kare_olay", "en az bir dosya yolu içeren liste olmalı")
        else:
            for i, v in enumerate(ko):
                kaynak_yolu_denetle(h, f"kaynak_kayitlar.kare_olay[{i}]", v)
    return h.liste


def sayac_okumasi_denetle(h, yol, o):
    if not alan_denetle(h, yol, o, ["mono_ns", "gonderilen_bayt", "gonderilen_paket", "dusen_paket", "bekleyen_talep"]):
        return None
    if not _poz_tam(o.get("mono_ns")):
        h.ekle(f"{yol}.mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    ok = True
    for k in ("gonderilen_bayt", "gonderilen_paket", "dusen_paket", "bekleyen_talep"):
        if not _neg_olmayan_tam(o.get(k)):
            h.ekle(f"{yol}.{k}", "negatif olmayan tam sayı olmalı")
            ok = False
    return o if ok and _poz_tam(o.get("mono_ns")) else None


def dogrula_sayac_kaydi(c, d):
    """Sınırlayıcı bayt kaydı: yer istasyonu koordinatörü yazar. Ölçüm özetindeki D bu kayıttan hesaplanır (D = t1 - t0
    arasındaki gönderilmiş bayt farkı). COMPLETE baytları D'ye girmez, ayrı kaydedilir. COMPLETE yayımlanmadan biten
    koşuda t1 yoktur: `son` okuması zorunludur, t1, complete_sonrasi, d_bayt ve complete_bayt null olur."""
    h = Hatalar()
    zor = ["surum", "tur", "kosu_kimligi", "mod", "sinirlayici", "t0", "t1", "complete_sonrasi", "d_bayt", "complete_bayt"]
    if not alan_denetle(h, "", d, zor, ["son", "yayim_farki_ns"]):
        return h.liste
    ust_alanlar(h, d, "sayac_kaydi")
    mutlak_yol_tara(h, "", d)
    kosu_ust_alanlari_denetle(h, c, d)
    sn = d.get("sinirlayici")
    if alan_denetle(h, "sinirlayici", sn, ["cihaz", "sinif"]):
        if not (isinstance(sn.get("cihaz"), str) and sn["cihaz"]):
            h.ekle("sinirlayici.cihaz", "boş olmayan metin (ağ aygıtı adı) olmalı")
        if sn.get("sinif") != SAYAC_SINIFI:
            h.ekle("sinirlayici.sinif", f"'{SAYAC_SINIFI}' olmalı (bulunan: {sn.get('sinif')!r})")
    yf = d.get("yayim_farki_ns")
    if "yayim_farki_ns" in d and alan_denetle(h, "yayim_farki_ns", yf, ["t0", "t1"]):
        for k in ("t0", "t1"):
            if yf.get(k) is not None and not _neg_olmayan_tam(yf.get(k)):
                h.ekle(f"yayim_farki_ns.{k}", "negatif olmayan tam sayı (ns; yayım anı − okuma anı: okuma yayımdan önce) ya da null olmalı")
        if yf.get("t1") is not None and d.get("t1") is None:
            h.ekle("yayim_farki_ns.t1", "t1 okuması yokken null olmalı")
    o0 = sayac_okumasi_denetle(h, "t0", d.get("t0"))
    if d.get("t1") is None:
        # COMPLETE yayımlanmadan bitiş: kısmi trafik `son` okumasından alınır.
        for k in ("complete_sonrasi", "d_bayt", "complete_bayt"):
            if d.get(k) is not None:
                h.ekle(k, "t1 okuması yokken (COMPLETE yayımlanmadı) null olmalı")
        if d.get("son") is None:
            h.ekle("son", "t1 okuması yokken zorunlu (COMPLETE yayımlanmadan bitişte kapanış okuması)")
            return h.liste
        os_ = sayac_okumasi_denetle(h, "son", d["son"])
        if o0 and os_:
            if os_["mono_ns"] < o0["mono_ns"]:
                h.ekle("son.mono_ns", "t0 okumasından önce olamaz")
            for k in ("gonderilen_bayt", "gonderilen_paket", "dusen_paket"):
                if os_[k] < o0[k]:
                    h.ekle(f"son.{k}", f"sayaç geriye gidemez (t0: {o0[k]}, son: {os_[k]})")
        return h.liste
    if d.get("son") is not None:
        h.ekle("son", "yalnız COMPLETE yayımlanmadan biten koşuda (t1 null) bulunur")
    o1 = sayac_okumasi_denetle(h, "t1", d.get("t1"))
    oc = None
    if d.get("complete_sonrasi") is not None:
        oc = sayac_okumasi_denetle(h, "complete_sonrasi", d["complete_sonrasi"])
    sira = [("t0", o0), ("t1", o1)] + ([("complete_sonrasi", oc)] if oc else [])
    for (a_ad, a), (b_ad, b) in zip(sira, sira[1:]):
        if a is None or b is None:
            continue
        if b["mono_ns"] < a["mono_ns"]:
            h.ekle(f"{b_ad}.mono_ns", f"{a_ad} okumasından önce olamaz")
        for k in ("gonderilen_bayt", "gonderilen_paket", "dusen_paket"):
            if b[k] < a[k]:
                h.ekle(f"{b_ad}.{k}", f"sayaç geriye gidemez ({a_ad}: {a[k]}, {b_ad}: {b[k]})")
    if o0 and o1 and tam_sayi_mi(d.get("d_bayt")) and d["d_bayt"] != o1["gonderilen_bayt"] - o0["gonderilen_bayt"]:
        h.ekle("d_bayt", f"t1 - t0 gönderilmiş bayt farkı olmalı ({o1['gonderilen_bayt'] - o0['gonderilen_bayt']}; bulunan: {d['d_bayt']})")
    elif not _neg_olmayan_tam(d.get("d_bayt")):
        h.ekle("d_bayt", "negatif olmayan tam sayı (bayt) olmalı")
    cb = d.get("complete_bayt")
    if d.get("complete_sonrasi") is None:
        if cb is not None:
            h.ekle("complete_bayt", "complete_sonrasi okunmadıysa null olmalı")
    elif o1 and oc and tam_sayi_mi(cb) and cb != oc["gonderilen_bayt"] - o1["gonderilen_bayt"]:
        h.ekle("complete_bayt", f"complete_sonrasi - t1 gönderilmiş bayt farkı olmalı ({oc['gonderilen_bayt'] - o1['gonderilen_bayt']}; bulunan: {cb})")
    elif not _neg_olmayan_tam(cb):
        h.ekle("complete_bayt", "negatif olmayan tam sayı (bayt) olmalı")
    return h.liste



# --- Eğitim ve doğrulama veri kümesi: kare eşleme kaydı (veri_kare, JSON Lines) ve küme üst verisi (veri_kumesi) ---
# Test sahnelerinde kutu üretilmez.
VERI_BOLUMLER = ("egitim", "dogrulama")
VERI_ALT_TUR = {"hedef_merkezli": ("orta", "kenar", "cift"), "tarama": ("izgara",)}
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _veri_anahtari(c, k, tur=float):
    try:
        return tur(c.h[k])
    except (KeyError, ValueError):
        raise YapilandirmaTutarsiz(f"{k} yapılandırmada yok ya da geçersiz") from None


def _kutu_px_denetle(h, c, yol, k):
    if not (isinstance(k, list) and len(k) == 4 and all(sayi_mi(x) for x in k)):
        h.ekle(yol, "[x0, y0, x1, y1] dört sayı (piksel kenarı) olmalı")
        return None
    if not (0 <= k[0] < k[2] <= c.w_px and 0 <= k[1] < k[3] <= c.h_px):
        h.ekle(yol, f"görüntü çerçevesine kırpılmış olmalı (0 ≤ x0 < x1 ≤ {c.w_px}, 0 ≤ y0 < y1 ≤ {c.h_px}; bulunan {k})")
        return None
    return min(k[2] - k[0], k[3] - k[1])


def dogrula_veri_kare(c, d):
    """Tek bir kare eşleme kaydı: görüntü ve etiket dosyası, poz (PX4/NED yaw), simülasyon damgası, her etiket satırının
    hedef kimliği ve kenar kuralıyla elenen kutular."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "bolum", "sahne_kimligi", "kare_no", "dosya_adi", "poz_turu", "alt_tur", "x_m", "y_m", "yaw_ned_derece",
                                   "irtifa_m", "sim_damga_ns", "plan_hedefleri", "etiketler", "atilan", "yeniden_cekim", "sure_sn"]):
        return h.liste
    ust_alanlar(h, d, "veri_kare")
    kare = _veri_anahtari(c, "VERI_KARE_SAHNE", int)
    yawlar = [float(x) for x in c.h.get("VERI_YAW_DERECE", "").split()]
    yeniden_maks = _veri_anahtari(c, "VERI_YENIDEN_CEKIM_MAKS", int)
    min_px = _veri_anahtari(c, "ETIKET_KUTU_MIN_PX")
    b = d.get("bolum")
    if b not in VERI_BOLUMLER:
        h.ekle("bolum", f"{list(VERI_BOLUMLER)} değerlerinden biri olmalı; test bölümünde kutu üretilmez (bulunan: {b!r})")
    sk = d.get("sahne_kimligi")
    if not (isinstance(sk, str) and b in VERI_BOLUMLER and re.fullmatch(rf"S-{b.upper()}-\d{{4}}", sk)):
        h.ekle("sahne_kimligi", f"'S-<BÖLÜM>-<4 hane>' biçiminde ve bölümle uyumlu olmalı (bulunan: {sk!r})")
    no = d.get("kare_no")
    if not (tam_sayi_mi(no) and 0 <= no < kare):
        h.ekle("kare_no", f"0 ≤ kare_no < VERI_KARE_SAHNE ({kare}) tam sayı olmalı")
    elif isinstance(sk, str) and d.get("dosya_adi") != f"{sk}_{no:03d}":
        h.ekle("dosya_adi", f"'<sahne_kimligi>_<kare_no, 3 hane>' olmalı ({sk}_{no:03d}; bulunan: {d.get('dosya_adi')!r})")
    pt = d.get("poz_turu")
    if pt not in VERI_ALT_TUR:
        h.ekle("poz_turu", f"{list(VERI_ALT_TUR)} değerlerinden biri olmalı")
    elif d.get("alt_tur") not in VERI_ALT_TUR[pt]:
        h.ekle("alt_tur", f"'{pt}' için {list(VERI_ALT_TUR[pt])} değerlerinden biri olmalı")
    for k in ("x_m", "y_m"):
        if not sayi_mi(d.get(k)):
            h.ekle(k, "sayı (yerel ENU, m) olmalı")
    if not (sayi_mi(d.get("yaw_ned_derece")) and any(abs(d["yaw_ned_derece"] - y) < 1e-9 for y in yawlar)):
        h.ekle("yaw_ned_derece", f"VERI_YAW_DERECE değerlerinden biri olmalı (PX4/NED, kuzeyden saat yönünde; {yawlar})")
    if not (sayi_mi(d.get("irtifa_m")) and abs(d["irtifa_m"] - c.irtifa) < 1e-9):
        h.ekle("irtifa_m", f"ROTA_IRTIFA_M ({c.irtifa:g}) olmalı: test koşularıyla aynı irtifa kullanılır")
    if not (tam_sayi_mi(d.get("sim_damga_ns")) and d["sim_damga_ns"] > 0):
        h.ekle("sim_damga_ns", "pozitif tam sayı (simülasyon zamanı, ns) olmalı")
    if not (isinstance(d.get("plan_hedefleri"), list) and all(isinstance(x, str) and KIMLIK_RE.match(x) for x in d["plan_hedefleri"])):
        h.ekle("plan_hedefleri", "hedef kimlikleri listesi olmalı")
    elif pt == "tarama" and d["plan_hedefleri"]:
        h.ekle("plan_hedefleri", "tarama karesinde boş olmalı")
    gorulen = set()
    et = d.get("etiketler")
    if not isinstance(et, list):
        h.ekle("etiketler", "liste olmalı (hedefsiz kare: boş liste)")
        et = []
    onceki = None
    for i, e in enumerate(et):
        y = f"etiketler[{i}]"
        if not alan_denetle(h, y, e, ["satir", "hedef_kimligi", "sinif", "sinif_no", "kutu_px"]):
            continue
        if e.get("satir") != i + 1:
            h.ekle(f"{y}.satir", f"etiket dosyasındaki satır numarası (1'den sırayla) olmalı ({i + 1})")
        if not (isinstance(e.get("hedef_kimligi"), str) and KIMLIK_RE.match(e["hedef_kimligi"])):
            h.ekle(f"{y}.hedef_kimligi", "hedef kimliği olmalı")
        elif e["hedef_kimligi"] in gorulen:
            h.ekle(f"{y}.hedef_kimligi", "aynı karede bir hedef bir kez etiketlenir")
        else:
            gorulen.add(e["hedef_kimligi"])
        if e.get("sinif") not in c.model_siniflari:
            h.ekle(f"{y}.sinif", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari})")
        elif e.get("sinif_no") != c.model_siniflari.index(e["sinif"]):
            h.ekle(f"{y}.sinif_no", f"sınıfın MODEL_SINIFLAR sırası olmalı ({c.model_siniflari.index(e['sinif'])})")
        m = _kutu_px_denetle(h, c, f"{y}.kutu_px", e.get("kutu_px"))
        if m is not None and m < min_px:
            h.ekle(f"{y}.kutu_px", f"en küçük kenar {m:g} px < ETIKET_KUTU_MIN_PX ({min_px:g}): etiket eleme kuralıyla atılmalıydı")
        if m is not None and e.get("sinif") in c.model_siniflari:
            anahtar = (c.model_siniflari.index(e["sinif"]), *e["kutu_px"])
            if onceki is not None and anahtar < onceki:
                h.ekle(y, "satırlar (sınıf no, x0, y0, x1, y1) sırasında olmalı")
            onceki = anahtar
    at = d.get("atilan")
    if not isinstance(at, list):
        h.ekle("atilan", "liste olmalı")
        at = []
    for i, e in enumerate(at):
        y = f"atilan[{i}]"
        if not alan_denetle(h, y, e, ["hedef_kimligi", "sinif", "kutu_px"]):
            continue
        if not (isinstance(e.get("hedef_kimligi"), str) and KIMLIK_RE.match(e["hedef_kimligi"])) or e["hedef_kimligi"] in gorulen:
            h.ekle(f"{y}.hedef_kimligi", "hedef kimliği olmalı ve etiket satırlarında bulunmamalı")
        if e.get("sinif") not in c.model_siniflari:
            h.ekle(f"{y}.sinif", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari})")
        m = _kutu_px_denetle(h, c, f"{y}.kutu_px", e.get("kutu_px"))
        if m is not None and m >= min_px:
            h.ekle(f"{y}.kutu_px", f"en küçük kenar {m:g} px ≥ ETIKET_KUTU_MIN_PX ({min_px:g}): etiket eleme kuralıyla atılmamalıydı")
    if not (tam_sayi_mi(d.get("yeniden_cekim")) and 0 <= d["yeniden_cekim"] <= yeniden_maks):
        h.ekle("yeniden_cekim", f"0 ≤ yeniden_cekim ≤ VERI_YENIDEN_CEKIM_MAKS ({yeniden_maks}) tam sayı olmalı")
    if not (sayi_mi(d.get("sure_sn")) and d["sure_sn"] >= 0):
        h.ekle("sure_sn", "negatif olmayan sayı (gerçek sn) olmalı")
    return h.liste


def dogrula_veri_kare_dosyasi(c, satirlar):
    """Bir sahnenin kare eşleme kaydı: tek sahne ve bölüm, kare numaraları tekil ve artan, simülasyon damgası artan, boş
    satır yok. Sahne başına kare sayısının ve poz türü dağılımının tamlığı bu dosyada değil, küme doğrulamasında
    denetlenir."""
    hatalar, sahne, son_no, son_ns, dolu = [], None, None, None, 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_veri_kare(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if sahne is None:
            sahne = (d["bolum"], d["sahne_kimligi"])
        elif (d["bolum"], d["sahne_kimligi"]) != sahne:
            hatalar.append(f"satır {no}: dosyadaki kayıtların sahnesi ve bölümü aynı olmalı ({sahne} ile {(d['bolum'], d['sahne_kimligi'])} karışık)")
        if son_no is not None and d["kare_no"] <= son_no:
            hatalar.append(f"satır {no}: kare_no tekil ve artan olmalı ({son_no} → {d['kare_no']})")
        if son_ns is not None and d["sim_damga_ns"] <= son_ns:
            hatalar.append(f"satır {no}: sim_damga_ns artan olmalı (kareler sırayla çekilir)")
        son_no, son_ns = d["kare_no"], d["sim_damga_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


def dogrula_veri_kumesi(c, d):
    """Veri kümesi üst verisi: bölümler ve sahneleri, sınıflar, etiket yöntemi, kalibrasyon kimliği, kaynak özetleri,
    SHA-256 listesi."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "bolumler", "siniflar", "etiket_yontemi", "kalibrasyon_kimligi", "kalibrasyon_sha256", "sahne_listesi_sha256",
                                   "varlik_listesi_sha256", "surumler_sha256", "kod_sha256", "yapilandirma", "yapilandirma_sha256", "sha256_listesi",
                                   "sha256_listesi_sha256"]):
        return h.liste
    ust_alanlar(h, d, "veri_kumesi")
    kare = _veri_anahtari(c, "VERI_KARE_SAHNE", int)
    bl = d.get("bolumler")
    if not (isinstance(bl, dict) and bl):
        h.ekle("bolumler", "boş olmayan nesne olmalı")
        bl = {}
    for b, x in bl.items():
        y = f"bolumler.{b}"
        if b not in VERI_BOLUMLER:
            h.ekle(y, f"{list(VERI_BOLUMLER)} değerlerinden biri olmalı; test bölümünde kutu üretilmez")
            continue
        if not alan_denetle(h, y, x, ["sahneler", "kare"]):
            continue
        s = x.get("sahneler")
        if not (isinstance(s, list) and s and all(isinstance(k, str) and re.fullmatch(rf"S-{b.upper()}-\d{{4}}", k) for k in s)):
            h.ekle(f"{y}.sahneler", f"boş olmayan 'S-{b.upper()}-<4 hane>' kimlik listesi olmalı")
        elif s != sorted(set(s)):
            h.ekle(f"{y}.sahneler", "tekil ve sıralı olmalı")
        elif x.get("kare") != len(s) * kare:
            h.ekle(f"{y}.kare", f"sahne sayısı × VERI_KARE_SAHNE ({len(s) * kare}) olmalı (bulunan: {x.get('kare')!r})")
    if d.get("siniflar") != c.model_siniflari:
        h.ekle("siniflar", f"MODEL_SINIFLAR sırası olmalı ({c.model_siniflari}; YOLO sınıf numarası = sıra)")
    if d.get("etiket_yontemi") != c.h.get("ETIKET_YONTEM"):
        h.ekle("etiket_yontemi", f"ETIKET_YONTEM ({c.h.get('ETIKET_YONTEM')!r}) olmalı")
    if not (isinstance(d.get("kalibrasyon_kimligi"), str) and d["kalibrasyon_kimligi"]):
        h.ekle("kalibrasyon_kimligi", "boş olmayan metin olmalı")
    for k in ("kalibrasyon_sha256", "sahne_listesi_sha256", "varlik_listesi_sha256", "surumler_sha256", "yapilandirma_sha256", "sha256_listesi_sha256"):
        if not (isinstance(d.get(k), str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 haneli küçük harf onaltılık SHA-256 olmalı")
    ks = d.get("kod_sha256")
    if not (isinstance(ks, dict) and ks and all(isinstance(v, str) and SHA_RE.match(v) for v in ks.values())):
        h.ekle("kod_sha256", "{depo köküne göreli yol: SHA-256} nesnesi olmalı")
    else:
        mutlak_yol_tara(h, "kod_sha256", list(ks))
    yap = d.get("yapilandirma")
    if not (isinstance(yap, dict) and all(isinstance(v, str) for v in yap.values())):
        h.ekle("yapilandirma", "{anahtar: değer (metin)} nesnesi olmalı")
    else:
        for k in ("ROTA_IRTIFA_M", "CAM_WIDTH", "CAM_HEIGHT", "CAM_HFOV_RAD", "ETIKET_KUTU_MIN_PX", "VERI_KARE_SAHNE"):
            if yap.get(k) != c.h.get(k):
                h.ekle(f"yapilandirma.{k}", f"yapılandırmadaki değerle aynı olmalı ({c.h.get(k)!r}; bulunan: {yap.get(k)!r})")
    if d.get("sha256_listesi") != "sha256.txt":
        h.ekle("sha256_listesi", "'sha256.txt' olmalı (küme klasörüne göreli)")
    return h.liste

# --- Etiket görsel kontrolü: kontrol kaydı (etiket_kontrol) ---
ETIKET_KONTROL_HATA_TURLERI = ("gevsek_kutu", "eksik_kapsama", "yanlis_sinif", "arka_plan_kutusu", "kacan_hedef", "diger")
# Bir hata türü bu kadar ya da daha çok farklı sahnede görülürse sistematik hata adayı sayılır.
ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE = 2


def dogrula_etiket_kontrol(c, d):
    """Etiket görsel kontrol kaydı: tabaka ve sınıf istatistikleri, hata türü dağılımı, onaylanan hatalar, sistematik
    aday. Sayılar birbiriyle tutarlı olmalıdır."""
    from fractions import Fraction
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "sha256_listesi_sha256", "oran", "tohum_onek", "orneklem_sha256", "kontrol_edenler", "kutu", "kare", "asamalar",
                                   "tabakalar", "siniflar", "hata_turleri", "onaylanan_hatalar", "sistematik_olcut", "sistematik_adaylar", "sistematik_aday"]):
        return h.liste
    ust_alanlar(h, d, "etiket_kontrol")
    for k in ("sha256_listesi_sha256", "orneklem_sha256"):
        if not (isinstance(d.get(k), str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 haneli küçük harf onaltılık SHA-256 olmalı")
    try:
        oran = Fraction(d["oran"])
        if not 0 < oran <= 1:
            raise ValueError
    except (ValueError, TypeError, ZeroDivisionError):
        h.ekle("oran", f"(0, 1] aralığında ondalık metin olmalı (bulunan: {d['oran']!r})")
        oran = None
    if not (isinstance(d.get("tohum_onek"), str) and d["tohum_onek"]):
        h.ekle("tohum_onek", "boş olmayan metin olmalı")
    if d.get("kontrol_edenler") != ["ilk_gecis", "onay"]:
        h.ekle("kontrol_edenler", "['ilk_gecis', 'onay'] (roller; kişi adı yazılmaz) olmalı")

    def say(yol, x, anahtarlar, ek=()):
        if not alan_denetle(h, yol, x, anahtarlar, ek):
            return False
        for k in anahtarlar:
            if not (tam_sayi_mi(x[k]) and x[k] >= 0):
                h.ekle(f"{yol}.{k}", "negatif olmayan tam sayı olmalı")
                return False
        return True

    def oran_denetle(yol, x):
        if sayi_mi(x.get("hata_orani")) and x["secilen"] and abs(x["hata_orani"] - round(x["hatali"] / x["secilen"], 6)) > 1e-9:
            h.ekle(f"{yol}.hata_orani", "hatali / secilen (6 ondalık) olmalı")
        elif not sayi_mi(x.get("hata_orani")):
            h.ekle(f"{yol}.hata_orani", "sayı olmalı")

    kutu_ok = say("kutu", d["kutu"], ["secilen", "hatali"], ["hata_orani"]) if isinstance(d.get("kutu"), dict) else False
    if kutu_ok:
        if d["kutu"]["hatali"] > d["kutu"]["secilen"]:
            h.ekle("kutu.hatali", "secilen değerinden büyük olamaz")
        oran_denetle("kutu", d["kutu"])
    kare_ok = say("kare", d["kare"], ["secilen", "hatali"]) if isinstance(d.get("kare"), dict) else (h.ekle("kare", "nesne olmalı") or False)
    if kare_ok and d["kare"]["hatali"] > d["kare"]["secilen"]:
        h.ekle("kare.hatali", "secilen değerinden büyük olamaz")
    toplam = (d["kutu"]["secilen"] + d["kare"]["secilen"]) if kutu_ok and kare_ok else None
    asama = d.get("asamalar")
    if alan_denetle(h, "asamalar", asama, ["ilk_gecis", "onay"]):
        for ad, anahtar in (("ilk_gecis", ("dogru", "hatali", "belirsiz")), ("onay", ("dogru", "hatali", "bos"))):
            if say(f"asamalar.{ad}", asama[ad], list(anahtar)) and toplam is not None and sum(asama[ad].values()) != toplam:
                h.ekle(f"asamalar.{ad}", f"değerlerin toplamı örneklemdeki kutu + kare sayısı ({toplam}) olmalı")
    tb = d.get("tabakalar")
    if not isinstance(tb, list):
        h.ekle("tabakalar", "liste olmalı")
        tb = []
    toplam_sec = toplam_hat = 0
    anahtarlar = []
    for i, t in enumerate(tb):
        y = f"tabakalar[{i}]"
        if not say(y, t, ["n", "secilen", "hatali"], ["sahne", "sinif", "hata_orani"]):
            continue
        if not (isinstance(t.get("sahne"), str) and re.fullmatch(r"S-(EGITIM|DOGRULAMA)-\d{4}", t["sahne"])):
            h.ekle(f"{y}.sahne", "'S-<BÖLÜM>-<4 hane>' olmalı")
        if t.get("sinif") not in c.model_siniflari:
            h.ekle(f"{y}.sinif", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari})")
        anahtarlar.append((t.get("sahne"), t.get("sinif")))
        if oran is not None and t["secilen"] != -(-oran * t["n"] // 1):
            h.ekle(f"{y}.secilen", f"ceil(oran × n) = {-(-oran * t['n'] // 1)} olmalı (bulunan: {t['secilen']})")
        if t["hatali"] > t["secilen"]:
            h.ekle(f"{y}.hatali", "secilen değerinden büyük olamaz")
        oran_denetle(y, t)
        toplam_sec += t["secilen"]
        toplam_hat += t["hatali"]
    if len(anahtarlar) != len(set(anahtarlar)):
        h.ekle("tabakalar", "(sahne, sinif) çiftleri tekil olmalı")
    if kutu_ok and (toplam_sec != d["kutu"]["secilen"] or toplam_hat != d["kutu"]["hatali"]):
        h.ekle("tabakalar", "secilen ve hatali toplamları kutu bölümüyle aynı olmalı")
    sn = d.get("siniflar")
    if isinstance(sn, dict):
        for ad, x in sn.items():
            if ad not in c.model_siniflari:
                h.ekle(f"siniflar.{ad}", f"MODEL_SINIFLAR değerlerinden biri olmalı ({c.model_siniflari})")
            elif say(f"siniflar.{ad}", x, ["secilen", "hatali"], ["hata_orani"]):
                oran_denetle(f"siniflar.{ad}", x)
        if kutu_ok and all(isinstance(x, dict) and tam_sayi_mi(x.get("secilen")) for x in sn.values()) and sum(x["secilen"] for x in sn.values()) != d["kutu"]["secilen"]:
            h.ekle("siniflar", "secilen toplamı kutu bölümüyle aynı olmalı")
    else:
        h.ekle("siniflar", "nesne olmalı")
    ht, oh = d.get("hata_turleri"), d.get("onaylanan_hatalar")
    adaylar = []
    if not isinstance(oh, list):
        h.ekle("onaylanan_hatalar", "liste olmalı")
        oh = []
    for i, x in enumerate(oh):
        y = f"onaylanan_hatalar[{i}]"
        if alan_denetle(h, y, x, ["kimlik", "tur", "sahne", "hata_turu", "not"]):
            if x.get("tur") not in ("kutu", "kare"):
                h.ekle(f"{y}.tur", "'kutu' ya da 'kare' olmalı")
            if x.get("hata_turu") not in ETIKET_KONTROL_HATA_TURLERI:
                h.ekle(f"{y}.hata_turu", f"{list(ETIKET_KONTROL_HATA_TURLERI)} değerlerinden biri olmalı")
            if not (isinstance(x.get("kimlik"), str) and x["kimlik"]):
                h.ekle(f"{y}.kimlik", "boş olmayan metin olmalı")
            if not isinstance(x.get("not"), str):
                h.ekle(f"{y}.not", "metin olmalı")
    if kutu_ok and kare_ok and len(oh) != d["kutu"]["hatali"] + d["kare"]["hatali"]:
        h.ekle("onaylanan_hatalar", "uzunluk kutu.hatali + kare.hatali olmalı")
    if isinstance(ht, dict):
        for ad, x in ht.items():
            y = f"hata_turleri.{ad}"
            if ad not in ETIKET_KONTROL_HATA_TURLERI:
                h.ekle(y, f"{list(ETIKET_KONTROL_HATA_TURLERI)} değerlerinden biri olmalı")
            elif say(y, x, ["adet", "sahne_sayisi"], ["sahneler"]):
                sh = x.get("sahneler")
                if not (isinstance(sh, list) and sh == sorted(set(sh)) and len(sh) == x["sahne_sayisi"]):
                    h.ekle(f"{y}.sahneler", "tekil, sıralı ve sahne_sayisi uzunluğunda liste olmalı")
                if x["adet"] != sum(1 for e in oh if isinstance(e, dict) and e.get("hata_turu") == ad):
                    h.ekle(f"{y}.adet", "onaylanan_hatalar içindeki sayıyla aynı olmalı")
                if x["sahne_sayisi"] >= ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE:
                    adaylar.append(ad)
        if sum(x.get("adet", 0) for x in ht.values() if isinstance(x, dict)) != len(oh):
            h.ekle("hata_turleri", "adet toplamı onaylanan_hatalar uzunluğuyla aynı olmalı")
    else:
        h.ekle("hata_turleri", "nesne olmalı")
    ol = d.get("sistematik_olcut")
    if alan_denetle(h, "sistematik_olcut", ol, ["min_sahne"]) and ol["min_sahne"] != ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE:
        h.ekle("sistematik_olcut.min_sahne", f"{ETIKET_KONTROL_SISTEMATIK_MIN_SAHNE} olmalı (kodda tanımlı ölçüt)")
    if d.get("sistematik_adaylar") != adaylar:
        h.ekle("sistematik_adaylar", f"ölçüte uyan hata türleri olmalı ({adaylar})")
    if d.get("sistematik_aday") is not bool(adaylar):
        h.ekle("sistematik_aday", "sistematik_adaylar boş değilse true olmalı")
    return h.liste


# --- Eğitim: eğitim kaydı (egitim_kaydi) ve pilot ölçüm kaydı (egitim_pilot) ---
EGITIM_KIPLER = ("pilot", "tam")
EGITIM_DURUMLAR = ("tamamlandi", "hata")
AGIRLIK_RE = re.compile(r"^weights/epoch(\d+)\.pt$")
# Eğitim çıktıları veri kümesi yeniden adlandırılmadan önce üretildi: egitim_kaydi.json eski yolları taşır, değiştirilemez ve
# özeti kilitlidir. Yalnız bu iki tarihsel yol yeni adlı karşılığına çevrilir; başka her yol olduğu gibi denetlenir.
EGITIM_VERI_TARIHSEL_YOLLAR = {
    ".generated/veri/a4b": ".generated/veri/egitim_veri",
    ".generated/egitim/veri/a4b.yaml": ".generated/egitim/veri/egitim_veri.yaml",
}


def egitim_veri_guncel_yol(yol):
    """Eğitim kaydındaki veri yolunun güncel adını verir. Yalnız EGITIM_VERI_TARIHSEL_YOLLAR içindeki iki değer çevrilir."""
    return EGITIM_VERI_TARIHSEL_YOLLAR.get(yol, yol) if isinstance(yol, str) else yol


def _sha_mi(v):
    return isinstance(v, str) and bool(SHA_RE.match(v))


def _neg_olmayan(v):
    return sayi_mi(v) and v >= 0


def dogrula_egitim_kaydi(c, d):
    """Eğitim kaydı: ayarlar deney.env ile aynı ve açık olmalıdır (nms=False, save_period, batch, imgsz, tohum, kip
    epoch sayısı). Epoch başına süre, bellek, ağırlık (weights/epoch<N>.pt, N = epoch - 1) ve doğrulama metrikleri
    denetlenir. nms doğrulaması tutarlı olmalı, mutlak yol bulunmamalıdır."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "ad", "kip", "durum", "hata", "baslangic_iso", "bitis_iso", "tohum", "resume", "ayarlar",
                                   "ultralytics_varsayilanlari", "etkin_ayarlar", "model_sha256", "veri_kumesi", "veri_yaml", "args_yaml", "surumler",
                                   "epochlar", "son_dogrulama", "son_agirliklar", "nms_dogrulama", "gizlilik", "izleyici", "hazirlik_s", "toplam_sure_s"]):
        return h.liste
    ust_alanlar(h, d, "egitim_kaydi")
    mutlak_yol_tara(h, "", {k: v for k, v in d.items() if k != "ultralytics_varsayilanlari"})
    if not (isinstance(d.get("ad"), str) and KIMLIK_RE.match(d["ad"])):
        h.ekle("ad", "[A-Za-z0-9_-]{1,64} olmalı")
    kip = d.get("kip")
    if kip not in EGITIM_KIPLER:
        h.ekle("kip", f"{list(EGITIM_KIPLER)} değerlerinden biri olmalı")
    durum = d.get("durum")
    if durum not in EGITIM_DURUMLAR:
        h.ekle("durum", f"{list(EGITIM_DURUMLAR)} değerlerinden biri olmalı")
    if (durum == "tamamlandi") != (d.get("hata") is None):
        h.ekle("hata", "durum 'tamamlandi' iken null, 'hata' iken metin olmalı")
    for k in ("baslangic_iso",) + (("bitis_iso",) if durum == "tamamlandi" else ()):
        if not (isinstance(d.get(k), str) and ISO_RE.match(d[k])):
            h.ekle(k, "saat dilimli ISO 8601 zamanı olmalı")
    if not isinstance(d.get("resume"), bool):
        h.ekle("resume", "bool olmalı (eğitim kesilip sürdürüldüyse true)")
    tohum = _veri_anahtari(c, "EGITIM_TOHUM", int)
    if d.get("tohum") != tohum:
        h.ekle("tohum", f"EGITIM_TOHUM ({tohum}) olmalı")
    ay = d.get("ayarlar")
    zorunlu_ayar = ["data", "epochs", "batch", "imgsz", "nms", "save", "save_period", "seed", "deterministic", "workers", "device", "project", "name",
                    "exist_ok", "model"]
    if alan_denetle(h, "ayarlar", ay, zorunlu_ayar):
        beklenen = {"batch": _veri_anahtari(c, "TRAIN_BATCH", int), "imgsz": _veri_anahtari(c, "TRAIN_IMGSZ", int),
                    "save_period": _veri_anahtari(c, "TRAIN_SAVE_PERIOD", int), "seed": tohum, "save": True, "exist_ok": False,
                    "model": c.h.get("TRAIN_MODEL"), "project": c.h.get("EGITIM_CIKTI_KOK"), "name": d.get("ad")}
        if kip in EGITIM_KIPLER:
            beklenen["epochs"] = _veri_anahtari(c, "EGITIM_PILOT_EPOCH" if kip == "pilot" else "EGITIM_EPOCH", int)
        for k, v in beklenen.items():
            if ay.get(k) != v or isinstance(ay.get(k), bool) != isinstance(v, bool):
                h.ekle(f"ayarlar.{k}", f"{v!r} olmalı (bulunan: {ay.get(k)!r})")
        if ay.get("nms") is not False or c.h.get("TRAIN_NMS") != "False":
            h.ekle("ayarlar.nms", "açıkça false olmalı (TRAIN_NMS False; nms=False her aşamada kullanılır)")
        if not (tam_sayi_mi(ay.get("workers")) and ay["workers"] >= 0):
            h.ekle("ayarlar.workers", "negatif olmayan tam sayı olmalı")
        if not isinstance(ay.get("deterministic"), bool):
            h.ekle("ayarlar.deterministic", "bool olmalı")
    if not isinstance(d.get("ultralytics_varsayilanlari"), dict):
        h.ekle("ultralytics_varsayilanlari", "nesne olmalı")
    if not isinstance(d.get("etkin_ayarlar"), dict):
        h.ekle("etkin_ayarlar", "nesne olmalı")
    if not _sha_mi(d.get("model_sha256")):
        h.ekle("model_sha256", "64 haneli küçük harf onaltılık SHA-256 olmalı")
    vk = d.get("veri_kumesi")
    if alan_denetle(h, "veri_kumesi", vk, ["yol", "sha256_listesi_sha256", "egitim", "dogrulama"]):
        if egitim_veri_guncel_yol(vk.get("yol")) != c.h.get("EGITIM_VERI_KUMESI"):
            h.ekle("veri_kumesi.yol", f"EGITIM_VERI_KUMESI ({c.h.get('EGITIM_VERI_KUMESI')!r}) olmalı")
        if not _sha_mi(vk.get("sha256_listesi_sha256")):
            h.ekle("veri_kumesi.sha256_listesi_sha256", "64 haneli küçük harf onaltılık SHA-256 olmalı")
        kare = _veri_anahtari(c, "VERI_KARE_SAHNE", int)
        for b, anahtar in (("egitim", "SAHNE_EGITIM_SAYISI"), ("dogrulama", "SAHNE_DOGRULAMA_SAYISI")):
            if vk.get(b) != _veri_anahtari(c, anahtar, int) * kare:
                h.ekle(f"veri_kumesi.{b}", f"{anahtar} × VERI_KARE_SAHNE olmalı")
    vy = d.get("veri_yaml")
    if alan_denetle(h, "veri_yaml", vy, ["yol", "sha256"]):
        if not _sha_mi(vy.get("sha256")):
            h.ekle("veri_yaml.sha256", "64 haneli küçük harf onaltılık SHA-256 olmalı")
        kume = (c.h.get("EGITIM_VERI_KUMESI") or "").rstrip("/") + "/"
        if not isinstance(vy.get("yol"), str) or vy["yol"].startswith(kume) or not vy["yol"].endswith(".yaml"):
            h.ekle("veri_yaml.yol", "kümenin dışında bir .yaml dosyası olmalı")
        elif isinstance(ay, dict) and ay.get("data") != vy["yol"]:
            h.ekle("ayarlar.data", "veri_yaml.yol ile aynı olmalı")
    ag = d.get("args_yaml")
    if durum == "tamamlandi" or ag is not None:
        if alan_denetle(h, "args_yaml", ag, ["yol", "sha256", "nms"]):
            if ag.get("yol") != "args.yaml" or not _sha_mi(ag.get("sha256")):
                h.ekle("args_yaml", "yol 'args.yaml' ve SHA-256 olmalı")
            if ag.get("nms") is not False:
                h.ekle("args_yaml.nms", "false olmalı (eğitimin kaydettiği ayar dosyası)")
    sr = d.get("surumler")
    if alan_denetle(h, "surumler", sr, ["python", "ultralytics", "torch", "cuda", "surucu", "ekran_karti"]):
        for k, v in sr.items():
            if not (isinstance(v, str) and v):
                h.ekle(f"surumler.{k}", "boş olmayan metin olmalı")
    ep = d.get("epochlar")
    if not isinstance(ep, list):
        h.ekle("epochlar", "liste olmalı")
        ep = []
    siniflar = c.model_siniflari
    tum_uctan_uca = bool(ep)
    for i, e in enumerate(ep):
        y = f"epochlar[{i}]"
        if not alan_denetle(h, y, e, ["epoch", "egitim_s", "dogrulama_s", "epoch_s", "iterasyon", "mozaik", "tepe_ayrilan_mib", "tepe_rezerve_mib",
                                      "nvidia_smi_tepe_mib", "agirlik", "agirlik_bayt", "agirlik_sha256", "metrikler", "dogrulayici"]):
            tum_uctan_uca = False
            continue
        if e.get("epoch") != i + 1:
            h.ekle(f"{y}.epoch", f"{i + 1} olmalı (1'den başlayan sıra)")
        m = AGIRLIK_RE.match(e.get("agirlik") or "")
        if not m or int(m.group(1)) != i:
            h.ekle(f"{y}.agirlik", f"'weights/epoch{i}.pt' olmalı (Ultralytics adı: epoch{{N}}.pt, N = epoch − 1)")
        for k in ("egitim_s", "dogrulama_s", "epoch_s", "tepe_ayrilan_mib", "tepe_rezerve_mib", "nvidia_smi_tepe_mib"):
            if not _neg_olmayan(e.get(k)):
                h.ekle(f"{y}.{k}", "negatif olmayan sayı olmalı")
        if durum == "tamamlandi" and _neg_olmayan(e.get("nvidia_smi_tepe_mib")) and e["nvidia_smi_tepe_mib"] <= 0:
            h.ekle(f"{y}.nvidia_smi_tepe_mib", "durum 'tamamlandi' iken pozitif olmalı (epoch içinde nvidia-smi süreç belleği ölçülmeli)")
        if all(_neg_olmayan(e.get(k)) for k in ("egitim_s", "dogrulama_s", "epoch_s")) and e["egitim_s"] + e["dogrulama_s"] > e["epoch_s"] + 1e-3:
            h.ekle(f"{y}.epoch_s", "egitim_s + dogrulama_s değerinden küçük olamaz")
        if not (tam_sayi_mi(e.get("iterasyon")) and e["iterasyon"] > 0):
            h.ekle(f"{y}.iterasyon", "pozitif tam sayı olmalı")
        if not isinstance(e.get("mozaik"), bool):
            h.ekle(f"{y}.mozaik", "bool olmalı")
        if durum == "tamamlandi" and not (tam_sayi_mi(e.get("agirlik_bayt")) and e["agirlik_bayt"] > 0 and _sha_mi(e.get("agirlik_sha256"))):
            h.ekle(f"{y}.agirlik_bayt", "pozitif tam sayı ve agirlik_sha256 SHA-256 olmalı (her epoch ağırlığı saklanır)")
        mt = e.get("metrikler")
        if alan_denetle(h, f"{y}.metrikler", mt, ["ap50", "ap50_ortalama", "map50", "map50_95"]):
            ap = mt.get("ap50")
            if not (isinstance(ap, dict) and sorted(ap) == sorted(siniflar) and all(v is None or (sayi_mi(v) and 0 <= v <= 1) for v in ap.values())):
                h.ekle(f"{y}.metrikler.ap50", f"{siniflar} sınıflarının [0, 1] AP50 değerleri (yoksa null) olmalı")
            elif all(v is not None for v in ap.values()):
                if not sayi_mi(mt.get("ap50_ortalama")) or abs(mt["ap50_ortalama"] - sum(ap.values()) / len(ap)) > 1e-5:
                    h.ekle(f"{y}.metrikler.ap50_ortalama", "iki sınıfın AP50 ortalaması olmalı")
            elif mt.get("ap50_ortalama") is not None:
                h.ekle(f"{y}.metrikler.ap50_ortalama", "bir sınıfın AP50 değeri yoksa null olmalı")
        dg = e.get("dogrulayici")
        if alan_denetle(h, f"{y}.dogrulayici", dg, ["args_nms", "uctan_uca", "cikti_sekli"]):
            if not (dg.get("args_nms") is False and dg.get("uctan_uca") is True):
                tum_uctan_uca = False
            if dg.get("uctan_uca") is True and not (isinstance(dg.get("cikti_sekli"), list) and len(dg["cikti_sekli"]) == 3 and dg["cikti_sekli"][2] == 6):
                h.ekle(f"{y}.dogrulayici.cikti_sekli", "uçtan uca başlıkta [B, max_det, 6] olmalı")
        else:
            tum_uctan_uca = False
    if durum == "tamamlandi" and isinstance(ay, dict) and len(ep) != ay.get("epochs"):
        h.ekle("epochlar", f"durum 'tamamlandi' iken ayarlar.epochs ({ay.get('epochs')}) kadar epoch olmalı (bulunan {len(ep)})")
    sa = d.get("son_agirliklar")
    if not isinstance(sa, dict) or any(k not in ("last.pt", "best.pt") for k in sa):
        h.ekle("son_agirliklar", "{'last.pt'|'best.pt': {bayt, sha256}} nesnesi olmalı")
    else:
        for k, v in sa.items():
            if alan_denetle(h, f"son_agirliklar.{k}", v, ["bayt", "sha256"]) and not (tam_sayi_mi(v.get("bayt")) and v["bayt"] > 0 and _sha_mi(v.get("sha256"))):
                h.ekle(f"son_agirliklar.{k}", "pozitif bayt ve SHA-256 olmalı")
    sd = d.get("son_dogrulama")
    if sd is not None and alan_denetle(h, "son_dogrulama", sd, ["agirlik", "sure_s", "dogrulayici"]):
        if not _neg_olmayan(sd.get("sure_s")):
            h.ekle("son_dogrulama.sure_s", "negatif olmayan sayı olmalı")
    nd = d.get("nms_dogrulama")
    if durum == "tamamlandi" or nd is not None:
        if alan_denetle(h, "nms_dogrulama", nd, ["args_yaml_nms", "egitim_ici_uctan_uca", "dogrulandi"]):
            if nd.get("egitim_ici_uctan_uca") is not tum_uctan_uca:
                h.ekle("nms_dogrulama.egitim_ici_uctan_uca", "her epoch'un doğrulayıcısı args_nms=false ve uçtan uca ise true olmalı")
            if nd.get("dogrulandi") is not (nd.get("args_yaml_nms") is False and nd.get("egitim_ici_uctan_uca") is True):
                h.ekle("nms_dogrulama.dogrulandi", "args_yaml_nms false ve egitim_ici_uctan_uca true ise true olmalı")
            if durum == "tamamlandi" and nd.get("dogrulandi") is not True:
                h.ekle("nms_dogrulama.dogrulandi", "durum 'tamamlandi' iken true olmalı (doğrulanamazsa eğitim durur)")
    gz = d.get("gizlilik")
    if alan_denetle(h, "gizlilik", gz, ["yolo_offline", "ONLINE", "olay_gonderimi_aktif", "ultralytics_sync_ayari", "uzak_baglantilar"]):
        if gz.get("yolo_offline") != "1" or gz.get("ONLINE") is not False or gz.get("olay_gonderimi_aktif") is not False:
            h.ekle("gizlilik", "yolo_offline '1', ONLINE false, olay_gonderimi_aktif false olmalı")
        if durum == "tamamlandi" and gz.get("uzak_baglantilar") != []:
            h.ekle("gizlilik.uzak_baglantilar", "durum 'tamamlandi' iken boş olmalı (dış bağlantı görülürse eğitim durur)")
    iz = d.get("izleyici")
    if durum == "tamamlandi" or iz is not None:
        if alan_denetle(h, "izleyici", iz, ["yoklama", "nvidia_smi_ornek", "ag_yoklama", "son_hata"]):
            if not all(tam_sayi_mi(iz.get(k)) and iz[k] >= 0 for k in ("yoklama", "nvidia_smi_ornek", "ag_yoklama")) or iz["nvidia_smi_ornek"] > iz["yoklama"]:
                h.ekle("izleyici", "yoklama ≥ nvidia_smi_ornek ≥ 0 ve ag_yoklama ≥ 0 tam sayı olmalı")
            elif durum == "tamamlandi" and (iz["nvidia_smi_ornek"] == 0 or iz["ag_yoklama"] == 0):
                h.ekle("izleyici", "durum 'tamamlandi' iken nvidia_smi_ornek ve ag_yoklama pozitif olmalı (süreç belleği ve ağ bağlantıları izlenmeli)")
            if iz.get("son_hata") is not None and not isinstance(iz.get("son_hata"), str):
                h.ekle("izleyici.son_hata", "null ya da metin olmalı")
    for k in ("hazirlik_s", "toplam_sure_s"):
        if durum == "tamamlandi" and not _neg_olmayan(d.get(k)):
            h.ekle(k, "negatif olmayan sayı olmalı")
    if durum == "tamamlandi" and _neg_olmayan(d.get("toplam_sure_s")) and all(isinstance(e, dict) and _neg_olmayan(e.get("epoch_s")) for e in ep):
        if sum(e["epoch_s"] for e in ep) > d["toplam_sure_s"] + 1e-3 * (len(ep) + 1):
            h.ekle("toplam_sure_s", "epoch sürelerinin toplamından küçük olamaz")
    return h.liste


def dogrula_egitim_pilot(c, d):
    """Pilot ölçüm kaydı: EGITIM_EPOCH epoch'luk süre tahmini iki rejimle yapılır (Ultralytics close_mosaic: son
    close_mosaic epoch mozaiksiz). Tahmin = (ilk epoch hariç mozaikli ortalama) × (hedef - close_mosaic) + (mozaiksiz
    ortalama) × close_mosaic + (ilk epoch - mozaikli ortalama) + hazırlık + nihai doğrulama. Disk = ortalama epoch
    ağırlığı × hedef + son ağırlıklar. Hesaplar kayıttaki epoch sürelerinden yeniden yapılır."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "ad", "egitim_kaydi", "egitim_kaydi_sha256", "pilot_epoch", "hedef_epoch", "close_mosaic", "epoch_s",
                                   "epoch_mozaik", "ilk_epoch_s", "mozaikli_epoch_ort_s", "mozaiksiz_epoch_ort_s", "ilk_epoch_farki_s", "tahmin_epoch_s",
                                   "hazirlik_s", "son_dogrulama_s", "tahmin_toplam_s", "tahmin_toplam_saat", "disk", "uyarilar"]):
        return h.liste
    ust_alanlar(h, d, "egitim_pilot")
    mutlak_yol_tara(h, "", d)
    if d.get("egitim_kaydi") != "egitim_kaydi.json" or not _sha_mi(d.get("egitim_kaydi_sha256")):
        h.ekle("egitim_kaydi", "'egitim_kaydi.json' (aynı klasörde) ve egitim_kaydi_sha256 SHA-256 olmalı")
    hedef = _veri_anahtari(c, "EGITIM_EPOCH", int)
    if d.get("hedef_epoch") != hedef:
        h.ekle("hedef_epoch", f"EGITIM_EPOCH ({hedef}) olmalı")
    pilot = _veri_anahtari(c, "EGITIM_PILOT_EPOCH", int)
    if d.get("pilot_epoch") != pilot:
        h.ekle("pilot_epoch", f"EGITIM_PILOT_EPOCH ({pilot}) olmalı")
    cm = d.get("close_mosaic")
    if not (tam_sayi_mi(cm) and 0 < cm < hedef):
        h.ekle("close_mosaic", "1 ile hedef_epoch arasında tam sayı olmalı (args.yaml'dan)")
        return h.liste
    es, mo = d.get("epoch_s"), d.get("epoch_mozaik")
    if not (isinstance(es, list) and len(es) >= 3 and all(_neg_olmayan(x) for x in es)):
        h.ekle("epoch_s", "en az 3 negatif olmayan sayıdan oluşan liste olmalı")
        return h.liste
    if d.get("pilot_epoch") != len(es):
        h.ekle("pilot_epoch", "epoch_s uzunluğu olmalı")
    beklenen = [True] * (len(es) - cm) + [False] * min(cm, len(es))
    if mo != beklenen:
        h.ekle("epoch_mozaik", f"close_mosaic ({cm}) ile uyumlu olmalı: ilk {max(0, len(es) - cm)} epoch mozaikli, son {min(cm, len(es))} epoch mozaiksiz")
        return h.liste
    mz = [x for x, m in zip(es[1:], mo[1:]) if m]
    mzs = [x for x, m in zip(es, mo) if not m]
    if not mz or not mzs:
        h.ekle("epoch_mozaik", "ilk epoch dışında en az bir mozaikli ve en az bir mozaiksiz epoch olmalı (pilot_epoch > close_mosaic + 1)")
        return h.liste
    mz_ort, mzs_ort = sum(mz) / len(mz), sum(mzs) / len(mzs)
    fark = es[0] - mz_ort
    tahmin = mz_ort * (hedef - cm) + mzs_ort * cm + fark
    tol = 0.01 + 1e-3 * hedef
    ek = [d.get(k) for k in ("hazirlik_s", "son_dogrulama_s")]
    if not all(_neg_olmayan(x) for x in ek):
        h.ekle("hazirlik_s", "hazirlik_s ve son_dogrulama_s negatif olmayan sayı olmalı")
        ek = [0, 0]
    for k, v in (("ilk_epoch_s", es[0]), ("mozaikli_epoch_ort_s", mz_ort), ("mozaiksiz_epoch_ort_s", mzs_ort), ("ilk_epoch_farki_s", fark),
                 ("tahmin_epoch_s", tahmin), ("tahmin_toplam_s", tahmin + sum(ek)), ("tahmin_toplam_saat", (tahmin + sum(ek)) / 3600)):
        # Saat 3 ondalık yazılır.
        if not sayi_mi(d.get(k)) or abs(d[k] - v) > (tol / 3600 + 0.0005 if k == "tahmin_toplam_saat" else tol):
            h.ekle(k, f"epoch_s'ten hesaplanan değerle aynı olmalı ({v:.3f})")
    dk = d.get("disk")
    if alan_denetle(h, "disk", dk, ["epoch_agirlik_bayt_ort", "epoch_agirliklari_bayt", "son_agirliklar_bayt", "toplam_bayt"]):
        if not all(tam_sayi_mi(v) and v >= 0 for v in dk.values()):
            h.ekle("disk", "değerler negatif olmayan tam sayı (bayt) olmalı")
        else:
            if dk["epoch_agirliklari_bayt"] != dk["epoch_agirlik_bayt_ort"] * hedef:
                h.ekle("disk.epoch_agirliklari_bayt", "epoch_agirlik_bayt_ort × hedef_epoch olmalı")
            if dk["toplam_bayt"] != dk["epoch_agirliklari_bayt"] + dk["son_agirliklar_bayt"]:
                h.ekle("disk.toplam_bayt", "epoch_agirliklari_bayt + son_agirliklar_bayt olmalı")
    if not (isinstance(d.get("uyarilar"), list) and all(isinstance(x, str) for x in d["uyarilar"])):
        h.ekle("uyarilar", "metin listesi olmalı")
    return h.liste


# --- Epoch seçimi --- Gazebo doğrulama sahnelerinde iki sınıfın ortalama AP50'sini en çoklayan epoch ağırlığı seçilir.
# Seçim, eğitim sırasında her epoch sonunda kaydedilen AP50 değerlerine göre yapılır. Eşitlikte erken epoch seçilir.
# best.pt'nin seçimle aynı olduğu varsayılmaz. Ağırlıklar yeniden değerlendirilmez. nms=False doğrulanamazsa seçim
# yapılmaz.
EPOCH_SECIMI_OLCUT = "ap50_ortalama"
EPOCH_SECIMI_ESITLIK = "erken_epoch"
# Bilgi amaçlı sıralama uzunluğu (en iyi ilk 5 epoch).
EPOCH_SECIMI_SIRALAMA = 5
# AP50 değerleri kayıtta 6 ondalık yazılır: ortalamanın yeniden hesabı son hanenin yarısı içinde olmalı.
AP50_ORT_TOLERANS = 5e-7


def epoch_secimi_hesapla(kayit, siniflar, hedef_epoch, kayit_sha256):
    """Eğitim kaydından epoch seçimini hesaplar (girdi yalnız kayıt). Önkoşul sağlanmazsa ValueError fırlatır, seçim
    yapılmaz. Ölçüt kayıttaki ap50_ortalama'dır. Değerler olduğu gibi karşılaştırılır (ek yuvarlama yok), en büyük değer
    seçilir, eşitlikte en küçük epoch. Dönüş: epoch_secimi sözlüğü (zaman damgası yok)."""
    if not isinstance(kayit, dict) or kayit.get("tur") != "egitim_kaydi":
        raise ValueError("tur 'egitim_kaydi' olmalı")
    if kayit.get("kip") != "tam":
        raise ValueError(f"kip 'tam' olmalı (bulunan {kayit.get('kip')!r}); pilot eğitimden seçim yapılmaz")
    if kayit.get("durum") != "tamamlandi":
        raise ValueError(f"durum 'tamamlandi' olmalı (bulunan {kayit.get('durum')!r})")
    if (kayit.get("nms_dogrulama") or {}).get("dogrulandi") is not True:
        raise ValueError("nms_dogrulama.dogrulandi true değil: seçim yapılmaz (yedek kural depo sahibine sorulmadan uygulanmaz)")
    ep = kayit.get("epochlar")
    if not isinstance(ep, list) or len(ep) != hedef_epoch:
        raise ValueError(f"epoch sayısı EGITIM_EPOCH ({hedef_epoch}) olmalı (bulunan {len(ep) if isinstance(ep, list) else None})")
    satir = []
    for i, e in enumerate(ep):
        if not isinstance(e, dict) or e.get("epoch") != i + 1:
            raise ValueError(f"epochlar[{i}].epoch {i + 1} olmalı")
        if e.get("agirlik") != f"weights/epoch{i}.pt" or not _sha_mi(e.get("agirlik_sha256")):
            raise ValueError(f"epochlar[{i}]: agirlik 'weights/epoch{i}.pt' ve agirlik_sha256 SHA-256 olmalı")
        mt = e.get("metrikler") or {}
        ap = mt.get("ap50")
        if not (isinstance(ap, dict) and sorted(ap) == sorted(siniflar) and all(sayi_mi(v) for v in ap.values())):
            raise ValueError(f"epochlar[{i}].metrikler.ap50: {list(siniflar)} için sayı olmalı (null olamaz; bulunan {ap!r})")
        ort = mt.get("ap50_ortalama")
        if not sayi_mi(ort) or abs(ort - sum(ap[s] for s in siniflar) / len(siniflar)) > AP50_ORT_TOLERANS + 1e-12:
            raise ValueError(f"epochlar[{i}].metrikler.ap50_ortalama iki sınıfın AP50 ortalaması değil ({ort!r})")
        satir.append(e)
    sira = sorted(satir, key=lambda e: (-e["metrikler"]["ap50_ortalama"], e["epoch"]))
    s = sira[0]
    en_iyi = s["metrikler"]["ap50_ortalama"]
    best = ((kayit.get("son_agirliklar") or {}).get("best.pt") or {}).get("sha256")
    if not _sha_mi(best):
        raise ValueError("son_agirliklar['best.pt'].sha256 yok")
    return {"surum": SURUM, "tur": "epoch_secimi", "ad": kayit.get("ad"), "egitim_kaydi": "egitim_kaydi.json", "egitim_kaydi_sha256": kayit_sha256,
            "olcut": EPOCH_SECIMI_OLCUT, "esitlik_kurali": EPOCH_SECIMI_ESITLIK, "epoch_sayisi": len(satir),
            "secilen": {"epoch": s["epoch"], "agirlik": s["agirlik"], "agirlik_sha256": s["agirlik_sha256"],
                        "ap50": {k: s["metrikler"]["ap50"][k] for k in siniflar}, "ap50_ortalama": en_iyi},
            "esitler": [e["epoch"] for e in sira[1:] if e["metrikler"]["ap50_ortalama"] == en_iyi],
            "best_pt": {"sha256": best, "secilenle_ayni": best == s["agirlik_sha256"]},
            "siralama": [{"epoch": e["epoch"], "ap50_ortalama": e["metrikler"]["ap50_ortalama"]} for e in sira[:EPOCH_SECIMI_SIRALAMA]]}


def dogrula_epoch_secimi(c, d, klasor=None):
    """Epoch seçimi kaydının biçimini ve iç tutarlılığını denetler: seçilen sıralamanın ilkidir, sıralama ap50_ortalama
    azalan ve eşitlikte epoch artan sıradadır, ortalama iki sınıfın ortalamasıdır, ağırlık adı epoch - 1'dir. `klasor`
    verilir ve içinde egitim_kaydi.json varsa: kaydın özeti egitim_kaydi_sha256 ile aynı olmalı, kayıt biçim
    denetiminden geçmeli ve seçim kayıttan yeniden hesaplanınca alan alan aynı çıkmalıdır."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "ad", "egitim_kaydi", "egitim_kaydi_sha256", "olcut", "esitlik_kurali", "epoch_sayisi", "secilen",
                                   "esitler", "best_pt", "siralama"]):
        return h.liste
    ust_alanlar(h, d, "epoch_secimi")
    mutlak_yol_tara(h, "", d)
    siniflar = c.h.get("MODEL_SINIFLAR", "").split()
    hedef = _veri_anahtari(c, "EGITIM_EPOCH", int)
    if not (isinstance(d.get("ad"), str) and KIMLIK_RE.match(d["ad"])):
        h.ekle("ad", "kimlik olmalı (harf, rakam, _ ve -)")
    if d.get("egitim_kaydi") != "egitim_kaydi.json" or not _sha_mi(d.get("egitim_kaydi_sha256")):
        h.ekle("egitim_kaydi", "'egitim_kaydi.json' (aynı klasörde) ve egitim_kaydi_sha256 SHA-256 olmalı")
    if d.get("olcut") != EPOCH_SECIMI_OLCUT:
        h.ekle("olcut", f"'{EPOCH_SECIMI_OLCUT}' olmalı: iki sınıfın ortalama AP50'si")
    if d.get("esitlik_kurali") != EPOCH_SECIMI_ESITLIK:
        h.ekle("esitlik_kurali", f"'{EPOCH_SECIMI_ESITLIK}' olmalı: eşitlikte daha erken epoch seçilir")
    if d.get("epoch_sayisi") != hedef:
        h.ekle("epoch_sayisi", f"EGITIM_EPOCH ({hedef}) olmalı")
    s = d.get("secilen")
    if alan_denetle(h, "secilen", s, ["epoch", "agirlik", "agirlik_sha256", "ap50", "ap50_ortalama"]):
        if not (tam_sayi_mi(s.get("epoch")) and 1 <= s["epoch"] <= hedef):
            h.ekle("secilen.epoch", f"1 ile {hedef} arasında tam sayı olmalı")
        elif s.get("agirlik") != f"weights/epoch{s['epoch'] - 1}.pt":
            h.ekle("secilen.agirlik", f"'weights/epoch{s['epoch'] - 1}.pt' olmalı (Ultralytics epoch sırası 0'dan başlar)")
        if not _sha_mi(s.get("agirlik_sha256")):
            h.ekle("secilen.agirlik_sha256", "SHA-256 olmalı")
        ap = s.get("ap50")
        if not (isinstance(ap, dict) and sorted(ap) == sorted(siniflar) and all(sayi_mi(v) and 0 <= v <= 1 for v in ap.values())):
            h.ekle("secilen.ap50", f"{siniflar} sınıflarının [0, 1] AP50 değerleri olmalı (null olamaz)")
        elif not sayi_mi(s.get("ap50_ortalama")) or abs(s["ap50_ortalama"] - sum(ap.values()) / len(ap)) > AP50_ORT_TOLERANS + 1e-12:
            h.ekle("secilen.ap50_ortalama", "iki sınıfın AP50 ortalaması olmalı")
    else:
        s = {}
    sr = d.get("siralama")
    if not (isinstance(sr, list) and len(sr) == min(EPOCH_SECIMI_SIRALAMA, hedef or 0)
            and all(isinstance(x, dict) and set(x) == {"epoch", "ap50_ortalama"} and tam_sayi_mi(x["epoch"]) and sayi_mi(x["ap50_ortalama"]) for x in sr)):
        h.ekle("siralama", f"{EPOCH_SECIMI_SIRALAMA} öğeli {{epoch, ap50_ortalama}} listesi olmalı")
        sr = None
    if sr:
        if sr != sorted(sr, key=lambda x: (-x["ap50_ortalama"], x["epoch"])) or len({x["epoch"] for x in sr}) != len(sr):
            h.ekle("siralama", "ap50_ortalama azalan, eşitlikte epoch artan sırada ve yinelenmesiz olmalı")
        elif s and (sr[0]["epoch"] != s.get("epoch") or sr[0]["ap50_ortalama"] != s.get("ap50_ortalama")):
            h.ekle("secilen", f"sıralamanın ilki olmalı (en büyük ap50_ortalama, eşitlikte erken epoch: epoch {sr[0]['epoch']})")
    es = d.get("esitler")
    if not (isinstance(es, list) and all(tam_sayi_mi(x) for x in es) and es == sorted(set(es))):
        h.ekle("esitler", "artan, yinelenmesiz epoch numarası listesi olmalı")
    elif s and tam_sayi_mi(s.get("epoch")):
        if any(x <= s["epoch"] for x in es):
            h.ekle("esitler", "seçilenle eşit değerdeki epoch'lar seçilenden sonra olmalı (eşitlikte erken epoch seçilir)")
        if sr and [x["epoch"] for x in sr[1:] if x["ap50_ortalama"] == s.get("ap50_ortalama")] != [x for x in es if x in {y["epoch"] for y in sr}]:
            h.ekle("esitler", "sıralamadaki eşit değerli epoch'larla uyuşmuyor")
    bp = d.get("best_pt")
    if alan_denetle(h, "best_pt", bp, ["sha256", "secilenle_ayni"]):
        if not _sha_mi(bp.get("sha256")) or not isinstance(bp.get("secilenle_ayni"), bool):
            h.ekle("best_pt", "sha256 SHA-256, secilenle_ayni bool olmalı")
        elif s and bp["secilenle_ayni"] != (bp["sha256"] == s.get("agirlik_sha256")):
            h.ekle("best_pt.secilenle_ayni", "best.pt özeti ile seçilen ağırlık özetinin eşitliği olmalı (best.pt seçimde kullanılmaz)")
    kayit_yolu = os.path.join(klasor, "egitim_kaydi.json") if klasor else None
    if h.liste or not (kayit_yolu and os.path.isfile(kayit_yolu)):
        return h.liste
    # Kayıt aynı klasörde: seçim kayıttan yeniden hesaplanır.
    with open(kayit_yolu, "rb") as f:
        ham = f.read()
    ks = hashlib.sha256(ham).hexdigest()
    if ks != d["egitim_kaydi_sha256"]:
        h.ekle("egitim_kaydi_sha256", f"aynı klasördeki egitim_kaydi.json özetiyle aynı olmalı (bulunan {ks[:12]}…)")
        return h.liste
    try:
        kayit = json.loads(ham.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        h.ekle("egitim_kaydi", f"okunamadı: {e}")
        return h.liste
    for x in dogrula_egitim_kaydi(c, kayit):
        h.ekle("egitim_kaydi", f"sözleşmeden geçmiyor: {x}")
    if h.liste:
        return h.liste
    try:
        yeni = epoch_secimi_hesapla(kayit, siniflar, hedef, ks)
    except ValueError as e:
        h.ekle("egitim_kaydi", f"seçim önkoşulu sağlanmıyor: {e}")
        return h.liste
    for k in yeni:
        if yeni[k] != d.get(k):
            h.ekle(k, "eğitim kaydından yeniden hesaplanan seçimle aynı olmalı")
    return h.liste


def _cpu_listesi_mi(v, bos_olur=False):
    return isinstance(v, list) and (bos_olur or bool(v)) and all(tam_sayi_mi(x) and x >= 0 for x in v) and v == sorted(set(v))


def dogrula_cpu_esleme(c, d):
    """Koşu CPU eşleme kaydının (kayit/cpu_esleme.json) biçimini ve iç tutarlılığını denetler. Anlam denetimi (aynı
    çekirdek, ayrıklık, gerçek = plan) cpu_esleme.py'deki `denetle` işlevindedir."""
    h = Hatalar()
    zorunlu = ["surum", "tur", "kosu_kimligi", "mimari_modu", "arac_sayisi", "arac_kimlikleri", "sabitleme", "mantiksal_cpu", "topoloji", "plan", "gruplar", "alinma", "tam", "eksik", "surecler"]
    if not alan_denetle(h, "", d, zorunlu):
        return h.liste
    ust_alanlar(h, d, "cpu_esleme")
    mutlak_yol_tara(h, "", d)
    if not (isinstance(d.get("kosu_kimligi"), str) and KIMLIK_RE.match(d["kosu_kimligi"])):
        h.ekle("kosu_kimligi", "1-64 karakter, yalnız harf/rakam/_/- olmalı")
    if d.get("mimari_modu") not in c.mimariler:
        h.ekle("mimari_modu", f"{c.mimariler} değerlerinden biri olmalı (bulunan: {d.get('mimari_modu')!r})")
    n, kim = d.get("arac_sayisi"), d.get("arac_kimlikleri")
    if not (tam_sayi_mi(n) and 1 <= n <= len(c.arac_kimlikleri)):
        h.ekle("arac_sayisi", f"1..{len(c.arac_kimlikleri)} arasında tam sayı olmalı")
    if not (isinstance(kim, list) and all(x in c.arac_kimlikleri for x in kim) and len(set(kim)) == len(kim) and (not tam_sayi_mi(n) or len(kim) == n)):
        h.ekle("arac_kimlikleri", f"arac_sayisi uzunluğunda, yinelenmeyen UAV_SYS_IDS ({c.arac_kimlikleri}) değerleri olmalı")
    if not isinstance(d.get("sabitleme"), bool):
        h.ekle("sabitleme", "true/false olmalı")
    if not (tam_sayi_mi(d.get("mantiksal_cpu")) and d["mantiksal_cpu"] >= 1):
        h.ekle("mantiksal_cpu", "pozitif tam sayı olmalı (ISCI_MANTIKSAL_CPU)")
    t = d.get("topoloji")
    if alan_denetle(h, "topoloji", t, ["cekirdek_kumeleri", "izinli"]):
        kk = t.get("cekirdek_kumeleri")
        if not (isinstance(kk, list) and kk and all(_cpu_listesi_mi(x) for x in kk)):
            h.ekle("topoloji.cekirdek_kumeleri", "boş olmayan, artan sıralı CPU listelerinin listesi olmalı")
        if not _cpu_listesi_mi(t.get("izinli")):
            h.ekle("topoloji.izinli", "boş olmayan, artan sıralı, yinelenmeyen CPU listesi olmalı")
    p = d.get("plan")
    if d.get("sabitleme") is True and p is None:
        h.ekle("plan", "sabitleme açıkken zorunlu")
    elif d.get("sabitleme") is False and p is not None:
        h.ekle("plan", "sabitleme kapalıyken null olmalı ('sabitleme kapalı')")
    if p is not None and alan_denetle(h, "plan", p, ["isciler", "diger"]):
        isc = p.get("isciler")
        if not isinstance(isc, list) or (tam_sayi_mi(n) and len(isc) != n):
            h.ekle("plan.isciler", "arac_sayisi uzunluğunda liste olmalı")
        else:
            for i, x in enumerate(isc):
                yol = f"plan.isciler[{i}]"
                if not alan_denetle(h, yol, x, ["arac_sirasi", "arac_kimligi", "cpu"]):
                    continue
                if x.get("arac_sirasi") != i + 1:
                    h.ekle(f"{yol}.arac_sirasi", f"{i + 1} olmalı (araç sırasına göre)")
                elif isinstance(kim, list) and i < len(kim) and x.get("arac_kimligi") != kim[i]:
                    h.ekle(f"{yol}.arac_kimligi", f"arac_kimlikleri[{i}] ({kim[i]}) olmalı")
                if not (_cpu_listesi_mi(x.get("cpu")) and (not tam_sayi_mi(d.get("mantiksal_cpu")) or len(x["cpu"]) == d["mantiksal_cpu"])):
                    h.ekle(f"{yol}.cpu", "mantiksal_cpu uzunluğunda artan sıralı CPU listesi olmalı")
        if not _cpu_listesi_mi(p.get("diger")):
            h.ekle("plan.diger", "boş olmayan, artan sıralı, yinelenmeyen CPU listesi olmalı")
    g = d.get("gruplar")
    if not (isinstance(g, list) and g and all(isinstance(x, str) and KIMLIK_RE.match(x) for x in g)):
        h.ekle("gruplar", "kosu.json süreç grubu adlarının boş olmayan listesi olmalı")
    zaman_nesnesi_denetle(h, "alinma", d.get("alinma"))
    if not isinstance(d.get("tam"), bool):
        h.ekle("tam", "true/false olmalı")
    e = d.get("eksik")
    if not (isinstance(e, list) and all(isinstance(x, str) for x in e)):
        h.ekle("eksik", "metin listesi olmalı")
    elif (d.get("tam") is True) != (not e):
        h.ekle("eksik", "tam true iken boş, false iken dolu olmalı")
    sur = d.get("surecler")
    if not (isinstance(sur, list) and sur):
        h.ekle("surecler", "koşu ortasında okunan gerçek değerlerin boş olmayan listesi olmalı (yalnız plan yetmez)")
    else:
        for i, x in enumerate(sur):
            yol = f"surecler[{i}]"
            if not alan_denetle(h, yol, x, ["grup", "ad", "pid", "tur", "arac_sirasi", "arac_kimligi", "cpu", "is_parcacigi_sayisi", "is_parcacigi_cpu"]):
                continue
            if isinstance(g, list) and x.get("grup") not in g:
                h.ekle(f"{yol}.grup", "gruplar listesinde olmalı")
            if not (isinstance(x.get("ad"), str) and x["ad"]):
                h.ekle(f"{yol}.ad", "boş olmayan süreç adı olmalı")
            if not (tam_sayi_mi(x.get("pid")) and x["pid"] > 0):
                h.ekle(f"{yol}.pid", "pozitif tam sayı olmalı")
            if x.get("tur") not in ("isci", "diger"):
                h.ekle(f"{yol}.tur", "'isci' ya da 'diger' olmalı")
            elif x["tur"] == "isci":
                if not (tam_sayi_mi(x.get("arac_sirasi")) and x["arac_sirasi"] >= 1) or not (isinstance(kim, list) and x.get("arac_kimligi") in kim):
                    h.ekle(yol, "işçide arac_sirasi (≥ 1) ve arac_kimlikleri içinden arac_kimligi zorunlu")
            elif x.get("arac_sirasi") is not None or x.get("arac_kimligi") is not None:
                h.ekle(yol, "diğer süreçte arac_sirasi ve arac_kimligi null olmalı")
            if not _cpu_listesi_mi(x.get("cpu")):
                h.ekle(f"{yol}.cpu", "boş olmayan, artan sıralı CPU listesi olmalı (sched_getaffinity)")
            ts, tc = x.get("is_parcacigi_sayisi"), x.get("is_parcacigi_cpu")
            if not (tam_sayi_mi(ts) and ts >= 1 and isinstance(tc, list) and 1 <= len(tc) <= ts and all(_cpu_listesi_mi(y) for y in tc)):
                h.ekle(f"{yol}.is_parcacigi_cpu", "iş parçacığı sayısı ≥ 1 ve en çok o kadar ayrı CPU listesi olmalı")
        pids = [x.get("pid") for x in sur if isinstance(x, dict)]
        if len(set(pids)) != len(pids):
            h.ekle("surecler", "yinelenen pid")
    return h.liste


# --- Koşu planı (`tur: kosu_plani`) ve koşu otomasyonu kaydı (`tur: kosu_otomasyon_kaydi`, JSON Lines) ---
# Çift içi mimari sırası: tohum ve sahne kimliğinden türetilen bağımsız bit (kosu_plani.py).
SIRA_ALGORITMASI = {"ad": "sha256_sahne_biti", "surum": 1}
# tamamlanamadi: bekle sıfırdan farklı çıktı (COMPLETE yok). baslatilamadi ve kesildi teknik ya da ortam nedenidir, ayrı
# sayılır.
KOSU_SONUCLARI = ("tamamlandi", "tamamlanamadi", "baslatilamadi", "kesildi")
KOSU_OLCUM_DURUMLARI = ("yazildi", "kosu_olcum_yok", "uygulanmaz")
OTOMASYON_OLAYLARI = ("oturum_basi", "kosu_basi", "kosu_sonu", "oturum_sonu")
OTURUM_DURUMLARI = ("tamamlandi", "durduruldu", "hata")


def kosu_sira_biti(tohum, sahne_kimligi):
    """Çift içi mimari sırası biti: SHA-256("kosu_sirasi_v1|<tohum>|<sahne kimliği>") ilk baytının en düşük biti. 0 ise
    KOSU_MIMARILER sırası, 1 ise ters sıra. Rastgele sayı üreteci kullanılmaz (sürümden bağımsız). Her sahnenin biti
    diğer sahnelerden ve plan kapsamından bağımsızdır, sonuca ya da süreye bakılmaz."""
    return hashlib.sha256(f"kosu_sirasi_v1|{tohum}|{sahne_kimligi}".encode("utf-8")).digest()[0] & 1


def dogrula_kosu_plani(c, d):
    h = Hatalar()
    zorunlu = ["surum", "tur", "bolum", "kapsam", "tohum", "sira_algoritmasi", "mimariler", "eszamanli", "arac_sayisi", "sahne_listesi_sha256", "yapilandirma_sha256",
               "ciftler", "kosular", "sira_dagilimi"]
    if not alan_denetle(h, "", d, zorunlu):
        return h.liste
    ust_alanlar(h, d, "kosu_plani")
    if d.get("bolum") not in c.bolumler:
        h.ekle("bolum", f"{c.bolumler} değerlerinden biri olmalı (bulunan: {d.get('bolum')!r})")
    kp = d.get("kapsam")
    if alan_denetle(h, "kapsam", kp, ["sahne", "cift_sayisi"]):
        if not (kp["sahne"] is None or (isinstance(kp["sahne"], str) and KIMLIK_RE.match(kp["sahne"]))):
            h.ekle("kapsam.sahne", "sahne kimliği ya da null olmalı")
        if not (kp["cift_sayisi"] is None or (tam_sayi_mi(kp["cift_sayisi"]) and kp["cift_sayisi"] >= 1)):
            h.ekle("kapsam.cift_sayisi", "pozitif tam sayı ya da null olmalı")
    else:
        kp = {"sahne": None, "cift_sayisi": None}
    tohum = d.get("tohum")
    if not (tam_sayi_mi(tohum) and tohum >= 0):
        h.ekle("tohum", "negatif olmayan tam sayı olmalı (KOSU_SIRA_TOHUMU)")
        tohum = None
    elif str(tohum) != c.h.get("KOSU_SIRA_TOHUMU"):
        h.ekle("tohum", f"yapılandırmadaki KOSU_SIRA_TOHUMU ile aynı olmalı ({c.h.get('KOSU_SIRA_TOHUMU')!r}; bulunan: {tohum!r})")
    if d.get("sira_algoritmasi") != SIRA_ALGORITMASI:
        h.ekle("sira_algoritmasi", f"{SIRA_ALGORITMASI} olmalı (bulunan: {d.get('sira_algoritmasi')!r})")
    mim = d.get("mimariler")
    if not (isinstance(mim, list) and mim == c.mimariler and len(mim) == 2 and len(set(mim)) == 2):
        h.ekle("mimariler", f"yapılandırmadaki iki farklı mimariyle aynı sırada olmalı (KOSU_MIMARILER={c.mimariler}; bulunan: {mim!r})")
        mim = None
    if d.get("eszamanli") is not False:
        h.ekle("eszamanli", "false olmalı: koşular eşzamanlı çalıştırılmaz")
    if not (tam_sayi_mi(d.get("arac_sayisi")) and d["arac_sayisi"] == len(c.arac_kimlikleri)):
        h.ekle("arac_sayisi", f"UAV_SYS_IDS sayısıyla ({len(c.arac_kimlikleri)}) aynı olmalı (bulunan: {d.get('arac_sayisi')!r})")
    for k in ("sahne_listesi_sha256", "yapilandirma_sha256"):
        if not (isinstance(d.get(k), str) and SHA_RE.match(d[k])):
            h.ekle(k, "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
    ciftler = d.get("ciftler")
    if not (isinstance(ciftler, list) and ciftler):
        h.ekle("ciftler", "boş olmayan liste olmalı")
        return h.liste
    gorulen, cift_mod = set(), {}
    for i, g in enumerate(ciftler, 1):
        y = f"ciftler[{i - 1}]"
        if not alan_denetle(h, y, g, ["cift", "sahne_kimligi", "sahne_sha256", "sira_biti", "mod_sirasi"]):
            continue
        if g["cift"] != i:
            h.ekle(f"{y}.cift", f"{i} olmalı (çiftler 1'den ardışık; bulunan: {g['cift']!r})")
        s = g["sahne_kimligi"]
        if not (isinstance(s, str) and KIMLIK_RE.match(s)):
            h.ekle(f"{y}.sahne_kimligi", "geçerli kimlik olmalı")
            continue
        if s in gorulen:
            h.ekle(f"{y}.sahne_kimligi", f"'{s}' iki kez planlanmış (her sahne bir çift)")
        gorulen.add(s)
        if not (isinstance(g["sahne_sha256"], str) and SHA_RE.match(g["sahne_sha256"])):
            h.ekle(f"{y}.sahne_sha256", "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
        if tohum is not None and g["sira_biti"] != kosu_sira_biti(tohum, s):
            h.ekle(f"{y}.sira_biti", f"tohum {tohum} ve '{s}' ile türetilen bit {kosu_sira_biti(tohum, s)} olmalı (bulunan: {g['sira_biti']!r})")
        elif mim is not None and g["mod_sirasi"] != (mim if g["sira_biti"] == 0 else mim[::-1]):
            h.ekle(f"{y}.mod_sirasi", f"sıra biti {g['sira_biti']} için {mim if g['sira_biti'] == 0 else mim[::-1]} olmalı (bulunan: {g['mod_sirasi']!r})")
        cift_mod[i] = (s, g["mod_sirasi"])
    if kp.get("sahne") is not None and [g.get("sahne_kimligi") for g in ciftler if isinstance(g, dict)] != [kp["sahne"]]:
        h.ekle("ciftler", f"kapsam.sahne '{kp['sahne']}' iken tek çift o sahne olmalı")
    if kp.get("cift_sayisi") is not None and len(ciftler) != kp["cift_sayisi"]:
        h.ekle("ciftler", f"kapsam.cift_sayisi {kp['cift_sayisi']} iken {kp['cift_sayisi']} çift olmalı (bulunan: {len(ciftler)})")
    if d.get("bolum") == "test" and kp.get("sahne") is None and kp.get("cift_sayisi") is None:
        n = c.h.get("KOSU_TEST_SAHNE_SAYISI", "")
        if not (n.isdigit() and len(ciftler) == int(n)):
            h.ekle("ciftler", f"test bölümünün tam planı KOSU_TEST_SAHNE_SAYISI ({n!r}) çift olmalı (bulunan: {len(ciftler)})")
    kosular = d.get("kosular")
    if not (isinstance(kosular, list) and kosular):
        h.ekle("kosular", "boş olmayan liste olmalı")
        return h.liste
    ilk_deneme, anahtarlar = [], set()
    for i, k in enumerate(kosular, 1):
        y = f"kosular[{i - 1}]"
        if not alan_denetle(h, y, k, ["plan_sira", "cift", "sahne_kimligi", "mod", "cift_ici_sira", "deneme"]):
            continue
        if k["plan_sira"] != i:
            h.ekle(f"{y}.plan_sira", f"{i} olmalı (koşular 1'den ardışık, sırayla; bulunan: {k['plan_sira']!r})")
        if not (tam_sayi_mi(k["deneme"]) and k["deneme"] >= 1):
            h.ekle(f"{y}.deneme", "pozitif tam sayı olmalı")
            continue
        a = (k["cift"], k["mod"], k["deneme"])
        if a in anahtarlar:
            h.ekle(y, f"(çift {k['cift']}, mod {k['mod']!r}, deneme {k['deneme']}) iki kez planlanmış")
        anahtarlar.add(a)
        if k["cift"] not in cift_mod or k["sahne_kimligi"] != cift_mod[k["cift"]][0]:
            h.ekle(f"{y}.sahne_kimligi", f"çift {k['cift']!r} ile tutarlı sahne olmalı (bulunan: {k['sahne_kimligi']!r})")
        elif k["deneme"] == 1:
            ilk_deneme.append(k)
    beklenen = [(c_, s, m, j) for c_, (s, ms) in sorted(cift_mod.items()) if isinstance(ms, list) for j, m in enumerate(ms, 1)]
    bulunan = [(k["cift"], k["sahne_kimligi"], k["mod"], k["cift_ici_sira"]) for k in ilk_deneme]
    if bulunan != beklenen:
        h.ekle("kosular", "ilk denemeler çift sırasıyla, her çiftte iki mod bir kez ve çiftin mod_sirasi ile planlanmalı (sahne 1 → mod A, mod B; sahne 2 → …; eşzamanlı yok)")
    sd_ = d.get("sira_dagilimi")
    if mim is not None:
        say = {f"{m}_once": sum(1 for g in ciftler if isinstance(g, dict) and isinstance(g.get("mod_sirasi"), list) and g["mod_sirasi"][:1] == [m]) for m in mim}
        if sd_ != say:
            h.ekle("sira_dagilimi", f"çiftlerden sayılanla aynı olmalı ({say}; bulunan: {sd_!r})")
    return h.liste


def _an_denetle(h, yol, z):
    zaman_nesnesi_denetle(h, yol, z)


def dogrula_kosu_otomasyon_kaydi(c, d):
    """Otomasyon kaydının tek satırını denetler."""
    h = Hatalar()
    if not isinstance(d, dict):
        h.ekle("", "nesne (sözlük) olmalı")
        return h.liste
    olay = d.get("olay")
    ortak = ["surum", "tur", "olay", "an"]
    kosu = ["plan_sira", "cift", "sahne_kimligi", "mod", "deneme"]
    alanlar = {"oturum_basi": ortak + ["plan_sha256", "bolum", "kosu_sayisi", "pid"],
               "kosu_basi": ortak + kosu,
               "kosu_sonu": ortak + kosu + ["kosu_kimligi", "baslangic", "bitis", "sonuc", "neden", "baslat_cikis", "bekle_cikis", "durdur_cikis", "bitis_durumu",
                                            "kosu_olcum_durumu", "kosu_olcum_neden", "olcum_tamamlandi", "hazirlik_s", "rtf", "arac_sayisi", "artik_yok", "xid_izi", "uyarilar"],
               "oturum_sonu": ortak + ["durum", "neden", "kosulan"]}
    if olay not in alanlar:
        h.ekle("olay", f"{OTOMASYON_OLAYLARI} değerlerinden biri olmalı (bulunan: {olay!r})")
        return h.liste
    if not alan_denetle(h, "", d, alanlar[olay]):
        return h.liste
    ust_alanlar(h, d, "kosu_otomasyon_kaydi")
    _an_denetle(h, "an", d["an"])
    mutlak_yol_tara(h, "", d)
    if olay == "oturum_basi":
        if not (isinstance(d["plan_sha256"], str) and SHA_RE.match(d["plan_sha256"])):
            h.ekle("plan_sha256", "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
        if d["bolum"] not in c.bolumler:
            h.ekle("bolum", f"{c.bolumler} değerlerinden biri olmalı")
        for k in ("kosu_sayisi", "pid"):
            if not (tam_sayi_mi(d[k]) and d[k] >= 1):
                h.ekle(k, "pozitif tam sayı olmalı")
        return h.liste
    if olay == "oturum_sonu":
        if d["durum"] not in OTURUM_DURUMLARI:
            h.ekle("durum", f"{OTURUM_DURUMLARI} değerlerinden biri olmalı")
        if not (d["neden"] is None or (isinstance(d["neden"], str) and d["neden"])):
            h.ekle("neden", "boş olmayan metin ya da null olmalı")
        if not (tam_sayi_mi(d["kosulan"]) and d["kosulan"] >= 0):
            h.ekle("kosulan", "negatif olmayan tam sayı olmalı")
        return h.liste
    for k in ("plan_sira", "cift", "deneme"):
        if not (tam_sayi_mi(d[k]) and d[k] >= 1):
            h.ekle(k, "pozitif tam sayı olmalı")
    if not (isinstance(d["sahne_kimligi"], str) and KIMLIK_RE.match(d["sahne_kimligi"])):
        h.ekle("sahne_kimligi", "geçerli kimlik olmalı")
    if d["mod"] not in c.mimariler:
        h.ekle("mod", f"KOSU_MIMARILER ({c.mimariler}) değerlerinden biri olmalı (bulunan: {d['mod']!r})")
    if olay == "kosu_basi":
        return h.liste
    # kosu_sonu
    if not (d["kosu_kimligi"] is None or (isinstance(d["kosu_kimligi"], str) and re.fullmatch(r"kosu_[0-9]{8}_[0-9]{6}", d["kosu_kimligi"]))):
        h.ekle("kosu_kimligi", "'kosu_YYYYMMDD_HHMMSS' ya da null (koşu klasörü açılmadı) olmalı")
    _an_denetle(h, "baslangic", d["baslangic"])
    _an_denetle(h, "bitis", d["bitis"])
    if isinstance(d["baslangic"], dict) and isinstance(d["bitis"], dict) and tam_sayi_mi(d["baslangic"].get("monotonik_ns")) and tam_sayi_mi(d["bitis"].get("monotonik_ns")) \
            and d["bitis"]["monotonik_ns"] < d["baslangic"]["monotonik_ns"] and d["sonuc"] != "kesildi":
        h.ekle("bitis", "başlangıçtan önce olamaz")
    s = d["sonuc"]
    if s not in KOSU_SONUCLARI:
        h.ekle("sonuc", f"{KOSU_SONUCLARI} değerlerinden biri olmalı (bulunan: {s!r})")
    if not (d["neden"] is None or (isinstance(d["neden"], str) and d["neden"])):
        h.ekle("neden", "boş olmayan metin ya da null olmalı")
    for k in ("baslat_cikis", "bekle_cikis", "durdur_cikis"):
        if not (d[k] is None or (tam_sayi_mi(d[k]) and d[k] >= 0)):
            h.ekle(k, "negatif olmayan tam sayı (çıkış kodu) ya da null (çağrılmadı) olmalı")
    if s == "tamamlandi" and not (d["baslat_cikis"] == 0 and d["bekle_cikis"] == 0):
        h.ekle("sonuc", "'tamamlandi' yalnız baslat ve bekle çıkışı 0 iken yazılır")
    if s == "tamamlanamadi" and not (d["baslat_cikis"] == 0 and tam_sayi_mi(d["bekle_cikis"]) and d["bekle_cikis"] != 0):
        h.ekle("sonuc", "'tamamlanamadi' yalnız baslat çıkışı 0 ve bekle çıkışı ≠ 0 iken yazılır")
    if s == "baslatilamadi" and not (tam_sayi_mi(d["baslat_cikis"]) and d["baslat_cikis"] != 0 and d["bekle_cikis"] is None):
        h.ekle("sonuc", "'baslatilamadi' yalnız baslat çıkışı ≠ 0 iken (bekle çağrılmadan) yazılır")
    if d["bitis_durumu"] is not None and d["bitis_durumu"] not in BITIS_DURUMLARI:
        h.ekle("bitis_durumu", f"{BITIS_DURUMLARI} değerlerinden biri ya da null olmalı (kosu.json)")
    od = d["kosu_olcum_durumu"]
    if od not in KOSU_OLCUM_DURUMLARI:
        h.ekle("kosu_olcum_durumu", f"{KOSU_OLCUM_DURUMLARI} değerlerinden biri olmalı")
    elif od == "uygulanmaz" and d["kosu_kimligi"] is not None:
        h.ekle("kosu_olcum_durumu", "'uygulanmaz' yalnız koşu klasörü yokken (kosu_kimligi null) yazılır; koşu varsa kosu_olcum her koşudan sonra çağrılır")
    elif od != "uygulanmaz" and d["kosu_kimligi"] is None:
        h.ekle("kosu_olcum_durumu", "koşu klasörü yokken (kosu_kimligi null) 'uygulanmaz' olmalı")
    if od == "kosu_olcum_yok" and not (isinstance(d["kosu_olcum_neden"], str) and d["kosu_olcum_neden"]):
        h.ekle("kosu_olcum_neden", "'kosu_olcum_yok' iken neden metni zorunlu")
    if od != "kosu_olcum_yok" and d["kosu_olcum_neden"] is not None:
        h.ekle("kosu_olcum_neden", "yalnız 'kosu_olcum_yok' iken dolu olur")
    if not (d["olcum_tamamlandi"] is None or isinstance(d["olcum_tamamlandi"], bool)):
        h.ekle("olcum_tamamlandi", "bool ya da null olmalı (kosu_olcum.json tamamlandi)")
    if od != "yazildi" and d["olcum_tamamlandi"] is not None:
        h.ekle("olcum_tamamlandi", "kosu_olcum.json yazılmadıysa null olmalı")
    for k in ("hazirlik_s", "rtf"):
        if not (d[k] is None or (sayi_mi(d[k]) and d[k] >= 0)):
            h.ekle(k, "negatif olmayan sayı ya da null olmalı")
    if not (tam_sayi_mi(d["arac_sayisi"]) and d["arac_sayisi"] == len(c.arac_kimlikleri)):
        h.ekle("arac_sayisi", f"UAV_SYS_IDS sayısıyla ({len(c.arac_kimlikleri)}) aynı olmalı")
    for k in ("artik_yok", "xid_izi"):
        if not (d[k] is None or isinstance(d[k], bool)):
            h.ekle(k, "bool ya da null (denetlenmedi) olmalı")
    if not (isinstance(d["uyarilar"], list) and all(isinstance(u, str) and u for u in d["uyarilar"])):
        h.ekle("uyarilar", "boş olmayan metinlerin listesi olmalı")
    return h.liste


def dogrula_kosu_otomasyon_kaydi_dosyasi(c, satirlar):
    """Dosya düzeyi kurallar: boş satır yok, ilk satır oturum_basi. Aynı anda en çok bir açık koşu vardır (kosu_basi ile
    aynı plan_sira'lı kosu_sonu arası, eşzamanlı koşu yok). Bir koşunun sonu en çok bir kez yazılır. Oturum içinde
    monotonik zaman geriye gitmez ve koşu aralıkları ayrıktır (kesilen koşu yeni oturumda kapatılabilir)."""
    hatalar, acik, biten, son_ns, ilk = [], None, set(), None, True
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        hs = dogrula_kosu_otomasyon_kaydi(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        o = d["olay"]
        if ilk and o != "oturum_basi":
            hatalar.append(f"satır {no}: ilk kayıt 'oturum_basi' olmalı")
        ilk = False
        ns = d["an"]["monotonik_ns"]
        if o == "oturum_basi":
            # Yeni oturum (yeniden başlatma sonrası monotonik saat sıfırlanmış olabilir).
            son_ns = ns
            continue
        if son_ns is not None and ns < son_ns:
            hatalar.append(f"satır {no}: an.monotonik_ns oturum içinde geriye gidemez")
        son_ns = ns
        if o == "kosu_basi":
            if acik is not None:
                hatalar.append(f"satır {no}: plan_sira {acik} bitmeden plan_sira {d['plan_sira']} başlamış (koşular eşzamanlı çalıştırılmaz)")
            if (d["plan_sira"], d["deneme"]) in biten:
                hatalar.append(f"satır {no}: plan_sira {d['plan_sira']} (deneme {d['deneme']}) zaten bitmişti; yeniden başlatılamaz")
            acik = d["plan_sira"]
        elif o == "kosu_sonu":
            if acik != d["plan_sira"]:
                hatalar.append(f"satır {no}: kosu_sonu plan_sira {d['plan_sira']} açık koşuyla ({acik!r}) eşleşmiyor")
            if (d["plan_sira"], d["deneme"]) in biten:
                hatalar.append(f"satır {no}: plan_sira {d['plan_sira']} (deneme {d['deneme']}) için ikinci kosu_sonu")
            biten.add((d["plan_sira"], d["deneme"]))
            acik = None
        elif o == "oturum_sonu" and acik is not None:
            hatalar.append(f"satır {no}: oturum_sonu yazılmadan önce açık koşu (plan_sira {acik}) kapatılmalı")
    if ilk and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


# --- Ortak zaman aşımı H hesap kaydı (`tur: h_hesabi`) ---
H_FORMULU = "H = 60 * tavan(2 * max(Tp, Sp + 8*Dp/C) / 60)  [s; Tp, Sp saniye; Dp MB = 1e6 bayt; C Mbit/s]"
# Doğrulama bölümünden 3 sahne, her biri iki modla.
H_BEKLENEN_SAHNE = 3


def h_tam_hesap(tp_ns, sp_ns, dp_bayt, c_metin):
    """Girdilerden H hesaplanır: tam sayı ve kesirli aritmetik kullanılır (kayan nokta yok). Dönüş: (hesap sözlüğü
    Fraction, h_sn)."""
    from fractions import Fraction
    c = Fraction(c_metin)
    tp, sp, dp = Fraction(tp_ns, 10 ** 9), Fraction(sp_ns, 10 ** 9), Fraction(dp_bayt, 10 ** 6)
    sekiz = 8 * dp / c
    t_kolu, sd_kolu = tp, sp + sekiz
    iki = 2 * max(t_kolu, sd_kolu)
    h = 60 * math.ceil(iki / 60)
    return {"tp_s": tp, "sp_s": sp, "dp_mb": dp, "sekiz_dp_c_s": sekiz, "t_kolu_s": t_kolu, "sd_kolu_s": sd_kolu, "buyuk_kol": "t" if t_kolu >= sd_kolu else "s_d", "iki_kat_max_s": iki}, h


def dogrula_h_hesabi(c, d):
    h = Hatalar()
    zorunlu = ["surum", "tur", "formul", "girdiler", "kaynak", "hesap", "pilot_klasoru", "pilot_dosyalari", "kosular", "hesap_ani"]
    if not alan_denetle(h, "", d, zorunlu):
        return h.liste
    ust_alanlar(h, d, "h_hesabi")
    mutlak_yol_tara(h, "", d)
    if d.get("formul") != H_FORMULU:
        h.ekle("formul", f"kural metni şu olmalı: {H_FORMULU!r}")
    zaman_nesnesi_denetle(h, "hesap_ani", d.get("hesap_ani"))
    if not (isinstance(d.get("pilot_klasoru"), str) and d["pilot_klasoru"] and ".." not in d["pilot_klasoru"].split("/")):
        h.ekle("pilot_klasoru", "boş olmayan göreli yol olmalı ('..' içeremez)")
    pd = d.get("pilot_dosyalari")
    if not (isinstance(pd, dict) and {"kosu_plani.json", "kosu_otomasyon_kaydi.jsonl"} <= set(pd)):
        h.ekle("pilot_dosyalari", "kosu_plani.json ve kosu_otomasyon_kaydi.jsonl özetlerini içermeli")
    else:
        for k, v in pd.items():
            if not (isinstance(v, str) and SHA_RE.match(v)):
                h.ekle(f"pilot_dosyalari.{k}", "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
    g = d.get("girdiler")
    girdi_ok = alan_denetle(h, "girdiler", g, ["tp_ns", "sp_ns", "dp_bayt", "c_mbit_s"])
    c_metin = c.h.get("LINK_RATE_MBIT")
    if girdi_ok:
        for k in ("tp_ns", "sp_ns", "dp_bayt"):
            if not (tam_sayi_mi(g[k]) and g[k] > 0):
                h.ekle(f"girdiler.{k}", "pozitif tam sayı olmalı")
                girdi_ok = False
        if g["c_mbit_s"] != c_metin:
            h.ekle("girdiler.c_mbit_s", f"yapılandırmadaki LINK_RATE_MBIT ile aynı metin olmalı ({c_metin!r}; bulunan: {g['c_mbit_s']!r})")
            girdi_ok = False
    kosular = d.get("kosular")
    kosu_ok = isinstance(kosular, list) and len(kosular) == H_BEKLENEN_SAHNE * len(c.mimariler)
    if not kosu_ok:
        h.ekle("kosular", f"{H_BEKLENEN_SAHNE} sahne × {len(c.mimariler)} mod = {H_BEKLENEN_SAHNE * len(c.mimariler)} pilot koşusu olmalı (bulunan: {len(kosular) if isinstance(kosular, list) else kosular!r})")
    else:
        sahne_mod = {}
        for i, k in enumerate(kosular, 1):
            y = f"kosular[{i - 1}]"
            if not alan_denetle(h, y, k, ["plan_sira", "kosu_kimligi", "sahne_kimligi", "mod", "t_ns", "s_ns", "d_bayt", "kosu_json_sha256", "kosu_olcum_json_sha256"]):
                kosu_ok = False
                continue
            if k["plan_sira"] != i:
                h.ekle(f"{y}.plan_sira", f"{i} olmalı (1'den ardışık)")
            if not (isinstance(k["kosu_kimligi"], str) and re.match(r"^kosu_[0-9]{8}_[0-9]{6}$", k["kosu_kimligi"])):
                h.ekle(f"{y}.kosu_kimligi", "kosu_<GGAAYYYY>_<SSDDSS> biçiminde kimlik olmalı")
            if not (isinstance(k["sahne_kimligi"], str) and k["sahne_kimligi"].startswith("S-DOGRULAMA-")):
                h.ekle(f"{y}.sahne_kimligi", "doğrulama sahnesi olmalı (test sahnesi pilota girmez)")
            for a in ("t_ns", "s_ns", "d_bayt"):
                if not (tam_sayi_mi(k[a]) and k[a] > 0):
                    h.ekle(f"{y}.{a}", "pozitif tam sayı olmalı")
                    kosu_ok = False
            for a in ("kosu_json_sha256", "kosu_olcum_json_sha256"):
                if not (isinstance(k[a], str) and SHA_RE.match(k[a])):
                    h.ekle(f"{y}.{a}", "64 karakterlik küçük harf onaltılık SHA-256 olmalı")
            sahne_mod.setdefault(k["sahne_kimligi"], []).append(k["mod"])
        if len(sahne_mod) != H_BEKLENEN_SAHNE or any(sorted(m) != sorted(c.mimariler) for m in sahne_mod.values()):
            h.ekle("kosular", f"{H_BEKLENEN_SAHNE} sahnenin her birinde {c.mimariler} modları bir kez bulunmalı (bulunan: {sahne_mod})")
        if len({k.get("kosu_kimligi") for k in kosular if isinstance(k, dict)}) != len(kosular):
            h.ekle("kosular", "koşu kimlikleri tekil olmalı")
    if girdi_ok and kosu_ok:
        kaynak = d.get("kaynak")
        if alan_denetle(h, "kaynak", kaynak, ["tp", "sp", "dp"]):
            for ad, alan in (("tp", "t_ns"), ("sp", "s_ns"), ("dp", "d_bayt")):
                try:
                    en = max(kosular, key=lambda x: (x[alan], -x["plan_sira"]))
                except (KeyError, TypeError):
                    continue
                if g[{"tp": "tp_ns", "sp": "sp_ns", "dp": "dp_bayt"}[ad]] != en[alan]:
                    h.ekle(f"girdiler.{ad}", f"koşulardaki en büyük {alan} değeri ({en[alan]}) olmalı")
                if kaynak[ad] != {"plan_sira": en["plan_sira"], "kosu_kimligi": en["kosu_kimligi"]}:
                    h.ekle(f"kaynak.{ad}", f"en büyük değerin koşusu (eşitlikte küçük plan_sira) olmalı: plan_sira {en['plan_sira']}, {en['kosu_kimligi']}")
        try:
            tam, h_sn = h_tam_hesap(g["tp_ns"], g["sp_ns"], g["dp_bayt"], g["c_mbit_s"])
        except (ValueError, ZeroDivisionError) as e:
            h.ekle("girdiler.c_mbit_s", f"sayı olmalı: {e}")
            return h.liste
        hs = d.get("hesap")
        if alan_denetle(h, "hesap", hs, ["tp_s", "sp_s", "dp_mb", "sekiz_dp_c_s", "t_kolu_s", "sd_kolu_s", "buyuk_kol", "iki_kat_max_s", "h_sn"]):
            for a, v in tam.items():
                if a == "buyuk_kol":
                    if hs[a] != v:
                        h.ekle(f"hesap.{a}", f"{v!r} olmalı (bulunan: {hs[a]!r})")
                elif not (sayi_mi(hs[a]) and abs(hs[a] - float(v)) <= 1e-9 * max(1.0, abs(float(v)))):
                    h.ekle(f"hesap.{a}", f"girdilerden yeniden hesapla {float(v):.9f} olmalı (bulunan: {hs[a]!r})")
            if not (tam_sayi_mi(hs["h_sn"]) and hs["h_sn"] == h_sn):
                h.ekle("hesap.h_sn", f"girdilerden tam sayı aritmetiğiyle yeniden hesap {h_sn} olmalı (bulunan: {hs['h_sn']!r}); H 60'ın katıdır, tavan tam hesaplanır")
    return h.liste


# --- Dosya türüne göre denetleyiciler ---
TURLER = {"sahne": dogrula_sahne, "bolge_rota": dogrula_bolge_rota, "kamera_kalibrasyon": dogrula_kalibrasyon, "hedef_listesi": dogrula_hedef_listesi,
          "kosu_ustveri": dogrula_kosu_ustveri, "cpu_esleme": dogrula_cpu_esleme, "nihai_rapor": dogrula_nihai_rapor, "kosu_olcum": dogrula_kosu_olcum, "sayac_kaydi": dogrula_sayac_kaydi,
          "sahne_listesi": dogrula_sahne_listesi, "veri_kumesi": dogrula_veri_kumesi,
          "etiket_kontrol": dogrula_etiket_kontrol, "egitim_kaydi": dogrula_egitim_kaydi, "egitim_pilot": dogrula_egitim_pilot,
          "epoch_secimi": dogrula_epoch_secimi, "kosu_plani": dogrula_kosu_plani, "h_hesabi": dogrula_h_hesabi}


def dogrula_kuyruk_tasmasi(c, d):
    """Tek bir kuyruk taşması kaydı: disk destekli uygulama kuyruğu taştı (yazma hatası ya da boş alan alt sınırın
    altında). Öğe atılmadı ama kuyruğa da alınmadı, bileşen açık hatayla durdu."""
    h = Hatalar()
    if not alan_denetle(h, "", d, ["surum", "tur", "kuyruk", "n", "mono_ns", "neden", "oge_bayt", "ileti", "kuyruk_bayt", "bos_alan_bayt", "alt_sinir_bayt"]):
        return h.liste
    ust_alanlar(h, d, "kuyruk_tasmasi")
    if not (isinstance(d.get("kuyruk"), str) and re.fullmatch(r"(kamera|gonderim|isleme)_\d+", d["kuyruk"])):
        h.ekle("kuyruk", f"'kamera_<araç>', 'gonderim_<araç>' ya da 'isleme_<araç>' biçiminde olmalı (bulunan: {d.get('kuyruk')!r})")
    elif int(d["kuyruk"].rpartition("_")[2]) not in c.arac_kimlikleri:
        h.ekle("kuyruk", f"araç kimliği UAV_SYS_IDS değerlerinden biri olmalı ({c.arac_kimlikleri}; bulunan: {d['kuyruk']!r})")
    if not ((tam_sayi_mi(d.get("n")) and d["n"] >= 0) or d.get("n") == "bilinmiyor"):
        h.ekle("n", "negatif olmayan tam sayı ya da 'bilinmiyor' olmalı")
    if not (tam_sayi_mi(d.get("mono_ns")) and d["mono_ns"] > 0):
        h.ekle("mono_ns", "pozitif tam sayı (CLOCK_MONOTONIC, ns) olmalı")
    if not (isinstance(d.get("neden"), str) and d["neden"]):
        h.ekle("neden", "boş olmayan metin olmalı")
    for alan in ("oge_bayt", "ileti", "kuyruk_bayt", "alt_sinir_bayt"):
        if not (tam_sayi_mi(d.get(alan)) and d[alan] >= 0):
            h.ekle(alan, "negatif olmayan tam sayı olmalı")
    if not (d.get("bos_alan_bayt") is None or (tam_sayi_mi(d.get("bos_alan_bayt")) and d["bos_alan_bayt"] >= 0)):
        h.ekle("bos_alan_bayt", "negatif olmayan tam sayı ya da null (okunamadı) olmalı")
    return h.liste


def dogrula_kuyruk_tasmasi_dosyasi(c, satirlar):
    """Taşma kaydı dosyası (kuyruk başına bir dosya): tek kuyruk adı, zaman geriye gitmez, boş satır yok. Taşan kuyruk
    sonraki öğeleri kabul etmediği için tipik olarak tek kayıt vardır."""
    hatalar, kuyruk, son, dolu = [], None, None, 0
    for no, ham in enumerate(satirlar, 1):
        if not ham.strip():
            hatalar.append(f"satır {no}: boş satır olamaz")
            continue
        try:
            d = json.loads(ham)
        except json.JSONDecodeError as e:
            hatalar.append(f"satır {no}: JSON geçersiz: {e}")
            continue
        dolu += 1
        hs = dogrula_kuyruk_tasmasi(c, d)
        hatalar.extend(f"satır {no}: {x}" for x in hs)
        if hs:
            continue
        if kuyruk is None:
            kuyruk = d["kuyruk"]
        elif d["kuyruk"] != kuyruk:
            hatalar.append(f"satır {no}: kuyruk: dosyadaki kayıtların kuyruğu aynı olmalı ('{kuyruk}' ile '{d['kuyruk']}' karışık)")
        if son is not None and d["mono_ns"] < son:
            hatalar.append(f"satır {no}: mono_ns geriye gidemez")
        son = d["mono_ns"]
    if dolu == 0 and not hatalar:
        hatalar.append("dosya boş: en az bir kayıt olmalı")
    return hatalar


# --- Kare başına aşama damgaları: koşu klasöründeki bütün kare olay dosyaları birlikte (kareyi gören tek dosya yoktur)
# ---
ASAMA_SIRASI = ("uretim", "kuyruga_giris", "aktarim_tamam", "cikarim_basi", "cikarim_sonu", "kullanilabilir")
# Sonuç durumuna göre zorunlu olaylar: sonuc ve tespit_yok için altısı da. islem_hatasi için çıkarım aşamaları
# (cikarim_basi, cikarim_sonu) isteğe bağlıdır, çünkü hata işlemeden önce olabilir. kare_alinamadi için kare hiç
# üretilip taşınmadığından yalnız alıcının `kayip_tespit` kaydı ve yer istasyonunun `kullanilabilir` kaydı gerekir
# (aktarım iletisi merkezi modda yine de gelir, yazılmışsa denetlenir).
ASAMA_ZORUNLU = {"sonuc": ASAMA_SIRASI, "tespit_yok": ASAMA_SIRASI, "islem_hatasi": ("uretim", "kuyruga_giris", "aktarim_tamam", "kullanilabilir"), "kare_alinamadi": ("kayip_tespit", "kullanilabilir")}


def _jsonl_oku_yumusak(yol):
    if not os.path.isfile(yol):
        return []
    sonuc = []
    with open(yol, encoding="utf-8") as f:
        for ham in f:
            if ham.strip():
                try:
                    d = json.loads(ham)
                except json.JSONDecodeError:
                    continue
                if isinstance(d, dict):
                    sonuc.append(d)
    return sonuc


def kare_asamalari_oku(klasor):
    """Koşu klasörü `kayit/` altındaki kare olay dosyalarından şunları okur: {(araç, n): {olay: mono_ns |
    'uygulanmaz'}}, {(araç, n): sonuç durumu} ve yinelenen (araç, n, olay) listesi. Aşama olaylarına ek olarak merkezi
    moddaki `gonderim_kuyrugu` ve `gonderim` tanı kayıtları alt süre hesabı için okunur (`arac_sureci_<araç>.jsonl`,
    yalnız `aktarim_tamam` sayısalsa anlamlıdır)."""
    kayit = os.path.join(klasor, "kayit")
    dosyalar = [os.path.join(kayit, "gazebo_damga.jsonl"), os.path.join(kayit, "yer_istasyonu_kare.jsonl")]
    if os.path.isdir(kayit):
        dosyalar += sorted(os.path.join(kayit, f) for f in os.listdir(kayit) if re.fullmatch(r"(kamera_alici|cikarim_iscisi|arac_sureci)_\d+\.jsonl", f))
    asama, durum, tekrar = {}, {}, []
    alinan = ASAMA_SIRASI + ("kayip_tespit", "gonderim_kuyrugu", "gonderim")
    for yol in dosyalar:
        for d in _jsonl_oku_yumusak(yol):
            if d.get("tur") != "kare_olay" or not isinstance(d.get("n"), int) or d.get("olay") not in alinan:
                continue
            anahtar = (d.get("arac_kimligi"), d["n"])
            o = asama.setdefault(anahtar, {})
            if d["olay"] in o and d["olay"] != "kayip_tespit":
                # İkinci kayıt gizlenmez (hata).
                tekrar.append((anahtar[0], anahtar[1], d["olay"]))
                continue
            o[d["olay"]] = d.get("mono_ns")
            if d["olay"] == "kullanilabilir":
                durum[anahtar] = d.get("sonuc_durumu")
    return asama, durum, tekrar


def _mimari_oku(klasor):
    try:
        with open(os.path.join(klasor, "kosu.json"), encoding="utf-8") as f:
            return json.load(f).get("mimari_modu")
    except (OSError, json.JSONDecodeError):
        return None


def dogrula_kare_asamalari(klasor, kimlikler=None):
    """Koşu klasöründeki kare aşama damgaları: (a) `kosu.json` mimari moduna göre `aktarim_tamam` türü (merkezi sayısal,
    uçta `"uygulanmaz"`), (b) aynı (araç, n, olay) ikinci kez yok,
    (c) sonuç durumuna göre zorunlu olaylar ve sıra, (d) tarama bitişi bildirilmiş her araç için [n_ilk, n_son] içindeki
        her numarada `kullanilabilir` kaydı var. Dönen: (hata listesi, özet {araç: {durum: kare sayısı}})."""
    asama, durum, tekrar = kare_asamalari_oku(klasor)
    hatalar, ozet = [], {}
    mimari = _mimari_oku(klasor)
    if mimari not in ("ucta", "merkezi"):
        hatalar.append(f"kosu.json mimari_modu okunamadı ya da geçersiz ({mimari!r}); `aktarim_tamam` türü denetlenemez")
    for k, n, o in tekrar:
        if kimlikler is None or k in kimlikler:
            hatalar.append(f"araç {k} n {n}: '{o}' olayı ikinci kez yazılmış (her aşama bir kez)")
    for (k, n), sd in sorted(durum.items(), key=lambda x: (x[0][0] or 0, x[0][1])):
        if kimlikler is not None and k not in kimlikler:
            continue
        ozet.setdefault(k, {}).setdefault(sd, 0)
        ozet[k][sd] += 1
        gerekli = ASAMA_ZORUNLU.get(sd)
        if gerekli is None:
            hatalar.append(f"araç {k} n {n}: bilinmeyen sonuç durumu {sd!r}")
            continue
        olaylar = asama[(k, n)]
        eksik = [o for o in gerekli if o not in olaylar]
        if eksik:
            hatalar.append(f"araç {k} n {n} ({sd}): eksik aşama damgası: {', '.join(eksik)}")
            continue
        if "aktarim_tamam" in olaylar and mimari in ("ucta", "merkezi"):
            a = olaylar["aktarim_tamam"]
            sayisal = isinstance(a, int) and not isinstance(a, bool)
            if mimari == "ucta" and a != "uygulanmaz":
                hatalar.append(f"araç {k} n {n} ({sd}): uçta modda aktarim_tamam 'uygulanmaz' olmalı (bulunan: {a!r})")
            elif mimari == "merkezi" and not sayisal:
                hatalar.append(f"araç {k} n {n} ({sd}): merkezi modda aktarim_tamam sayısal olmalı (bulunan: {a!r})")
        sayisal_z = [(o, olaylar[o]) for o in ASAMA_SIRASI if isinstance(olaylar.get(o), int) and not isinstance(olaylar.get(o), bool)]
        for (o1, t1), (o2, t2) in zip(sayisal_z, sayisal_z[1:]):
            if t2 < t1:
                hatalar.append(f"araç {k} n {n} ({sd}): aşama sırası bozuk: {o2} ({t2}) < {o1} ({t1})")
                break
    # (d) Bildirilen aralıkta sonuçsuz görev karesi aranır.
    for d in _jsonl_oku_yumusak(os.path.join(klasor, "kayit", "yer_istasyonu_gorev.jsonl")):
        if d.get("olay") == "tarama_bitisi" and isinstance(d.get("n_ilk"), int) and isinstance(d.get("n_son"), int) and (kimlikler is None or d.get("arac_kimligi") in kimlikler):
            k = d.get("arac_kimligi")
            yok = [n for n in range(d["n_ilk"], d["n_son"] + 1) if (k, n) not in durum]
            if yok:
                hatalar.append(f"araç {k}: [{d['n_ilk']}, {d['n_son']}] aralığında 'kullanilabilir' kaydı olmayan {len(yok)} görev karesi (ilk: {yok[:5]})")
    return hatalar, ozet


def asama_sureleri(klasor, kimlikler=None):
    """Aşama sürelerini (ms listeleri) hesaplar. Yalnız `sonuc` ve `tespit_yok` kareleri sayılır. Süreler:
    kuyrukta_bekleme (uçta: cikarim_basi - kuyruga_giris, merkezi: cikarim_basi - aktarim_tamam), aktarim (merkezi:
    aktarim_tamam - kuyruga_giris, uçta 'uygulanmaz' ise yok), cikarim (cikarim_sonu - cikarim_basi) ve sonuc_sonrasi
    (kullanilabilir - cikarim_sonu). Merkezi modda aktarim üç alt süreden oluşur: aktarim_hazirlik (poz ve kodlama:
    gonderim_kuyrugu - kuyruga_giris), aktarim_gonderim_kuyrugu (gonderim - gonderim_kuyrugu) ve aktarim_tel
    (aktarim_tamam - gonderim, `gonderim` çekirdek arabelleği sınırıyla). Dönen: {araç: {ad: [ms, ...]}}."""
    asama, durum, _ = kare_asamalari_oku(klasor)
    sonuc = {}
    for (k, n), sd in durum.items():
        if sd not in ("sonuc", "tespit_yok") or (kimlikler is not None and k not in kimlikler):
            continue
        o = asama[(k, n)]
        sayi = lambda a: o.get(a) if isinstance(o.get(a), int) and not isinstance(o.get(a), bool) else None  # noqa: E731
        gir, akt, cb, cs, ku = sayi("kuyruga_giris"), sayi("aktarim_tamam"), sayi("cikarim_basi"), sayi("cikarim_sonu"), sayi("kullanilabilir")
        d = sonuc.setdefault(k, {"kuyrukta_bekleme": [], "aktarim": [], "aktarim_hazirlik": [], "aktarim_gonderim_kuyrugu": [], "aktarim_tel": [], "cikarim": [], "sonuc_sonrasi": []})
        if cb is not None:
            ref = akt if akt is not None else gir
            if ref is not None:
                d["kuyrukta_bekleme"].append((cb - ref) / 1e6)
        if gir is not None and akt is not None:
            d["aktarim"].append((akt - gir) / 1e6)
            # Merkezi mod alt süreleri (toplamı `aktarim`: hazırlık, gönderim kuyruğunda bekleme ve tel).
            gq, gon = sayi("gonderim_kuyrugu"), sayi("gonderim")
            if gq is not None and gon is not None:
                d["aktarim_hazirlik"].append((gq - gir) / 1e6)
                d["aktarim_gonderim_kuyrugu"].append((gon - gq) / 1e6)
                d["aktarim_tel"].append((akt - gon) / 1e6)
        if cb is not None and cs is not None:
            d["cikarim"].append((cs - cb) / 1e6)
        if cs is not None and ku is not None:
            d["sonuc_sonrasi"].append((ku - cs) / 1e6)
    return sonuc



JSONL_TURLERI = {"arac_durum_kaydi": dogrula_arac_durum_dosyasi, "kare_sonuc": dogrula_kare_sonuc_dosyasi, "isci_kaynak": dogrula_isci_kaynak_dosyasi, "isci_baslangic": dogrula_isci_baslangic_dosyasi, "gorev_olay": dogrula_gorev_olay_dosyasi,
                "telemetri": dogrula_telemetri_dosyasi, "kare_poz": dogrula_kare_poz_dosyasi, "kuyruk_durumu": dogrula_kuyruk_durumu_dosyasi,
                 "isleme_kuyrugu": lambda c, satirlar: dogrula_kuyruk_durumu_dosyasi(c, satirlar, "isleme_kuyrugu"), "kuyruk_tasmasi": dogrula_kuyruk_tasmasi_dosyasi,
                 "veri_kare": dogrula_veri_kare_dosyasi, "kosu_otomasyon_kaydi": dogrula_kosu_otomasyon_kaydi_dosyasi}


def json_oku(yol):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def ana(argv):
    yap_yolu = None
    sahne_yolu = None
    uret = None
    dosya = None
    asama_klasoru = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--yapilandirma" and i + 1 < len(argv):
            yap_yolu = argv[i + 1]; i += 2; continue
        if a == "--sahne" and i + 1 < len(argv):
            sahne_yolu = argv[i + 1]; i += 2; continue
        if a == "--hedef-listesi-uret" and i + 1 < len(argv):
            uret = argv[i + 1]; i += 2; continue
        if a == "--kare-asamalari" and i + 1 < len(argv):
            asama_klasoru = argv[i + 1]; i += 2; continue
        if a.startswith("--") or dosya is not None:
            print(f"Bilinmeyen/yinelenen argüman: {a}", file=sys.stderr)
            return 2
        dosya = a
        i += 1
    if yap_yolu is None:
        yap_yolu = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "yapilandirma", "deney.env")
    try:
        c = Yapilandirma(yapilandirma_yukle(yap_yolu))
    except YapilandirmaTutarsiz as e:
        print(f"Yapılandırma tutarsız ({yap_yolu}): {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"Yapılandırma okunamadı ({yap_yolu}): {e}", file=sys.stderr)
        return 2
    # Koşu klasörü: kare başına aşama damgası tamlığı ve sırası.
    if asama_klasoru:
        hatalar, ozet = dogrula_kare_asamalari(asama_klasoru, c.arac_kimlikleri)
        for ln in hatalar:
            print(f"HATA {asama_klasoru}: {ln}")
        say = {k: dict(v) for k, v in ozet.items()}
        if hatalar or not say:
            print(f"SONUÇ: GEÇERSİZ ({len(hatalar) or 1} hata; kare sayıları {say})" if hatalar else f"SONUÇ: GEÇERSİZ (hiç kullanilabilir kare yok; {asama_klasoru})")
            return 1
        print(f"SONUÇ: GEÇERLİ (kare aşamaları, {sum(sum(v.values()) for v in say.values())} kare; {say})")
        return 0
    try:
        if uret:
            d = json_oku(uret)
            hatalar = dogrula_sahne(c, d)
            if hatalar:
                for ln in hatalar:
                    print(f"HATA {uret}: {ln}", file=sys.stderr)
                return 1
            print(json.dumps(hedef_listesi_uret(d), ensure_ascii=False, indent=2))
            return 0
        if not dosya:
            print(__doc__, file=sys.stderr)
            return 2
        if dosya.endswith(".jsonl"):
            with open(dosya, encoding="utf-8") as f:
                satirlar = f.read().split("\n")
            if satirlar and satirlar[-1] == "":
                # Son satır sonundan kalan boş öğe.
                satirlar.pop()
            tur_ad = "kare_olay"
            # Dosya türü ilk dolu satırdaki "tur" alanından anlaşılır (öntanımlı: kare_olay).
            for ham in satirlar:
                if ham.strip():
                    try:
                        ilk = json.loads(ham)
                        if isinstance(ilk, dict) and ilk.get("tur") in JSONL_TURLERI:
                            tur_ad = ilk["tur"]
                    except json.JSONDecodeError:
                        pass
                    break
            hatalar = JSONL_TURLERI.get(tur_ad, dogrula_kare_olay_dosyasi)(c, satirlar)
            for ln in hatalar:
                print(f"HATA {dosya}: {ln}")
            if hatalar:
                print(f"SONUÇ: GEÇERSİZ ({len(hatalar)} hata)")
                return 1
            print(f"SONUÇ: GEÇERLİ ({tur_ad}, {len(satirlar)} satır, {dosya})")
            return 0
        d = json_oku(dosya)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Dosya okunamadı/JSON geçersiz ({uret or dosya}): {e}", file=sys.stderr)
        return 2
    if not isinstance(d, dict) or d.get("tur") not in TURLER:
        print(f"HATA {dosya}: tur: {sorted(TURLER)} değerlerinden biri olmalı (bulunan: {d.get('tur') if isinstance(d, dict) else None!r})")
        print("SONUÇ: GEÇERSİZ (1 hata)")
        return 1
    if d["tur"] == "hedef_listesi":
        sahne = None
        if sahne_yolu:
            try:
                sahne = json_oku(sahne_yolu)
            except (OSError, json.JSONDecodeError) as e:
                print(f"Sahne dosyası okunamadı ({sahne_yolu}): {e}", file=sys.stderr)
                return 2
            if dogrula_sahne(c, sahne):
                print(f"Sahne dosyası geçersiz ({sahne_yolu}); önce sahneyi doğrulayın", file=sys.stderr)
                return 2
        hatalar = dogrula_hedef_listesi(c, d, sahne)
    # Aynı klasörde egitim_kaydi.json varsa seçim ondan yeniden hesaplanır.
    elif d["tur"] == "epoch_secimi":
        hatalar = dogrula_epoch_secimi(c, d, os.path.dirname(os.path.abspath(dosya)))
    else:
        hatalar = TURLER[d["tur"]](c, d)
    for ln in hatalar:
        print(f"HATA {dosya}: {ln}")
    if hatalar:
        print(f"SONUÇ: GEÇERSİZ ({len(hatalar)} hata)")
        return 1
    print(f"SONUÇ: GEÇERLİ ({d['tur']}, {dosya})")
    return 0


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
