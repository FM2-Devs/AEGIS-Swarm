#!/usr/bin/env python3
"""Sahne dünyasının Gazebo'dan alınmış vitrin görüntülerini üretir (sentetik görüntü, gerçek fotoğraf değildir).

Yalnız Gazebo sunucusu başlatılır (PX4 ve ROS 2 gerekmez). Dünyaya geçici kamera modelleri eklenir, kareler gz-transport
ile alınır, 1920x1080 JPEG olarak yazılır, kamera ve sahne bilgisi gorseller.json dosyasına kaydedilir. Kamera
konumları sahne verisinden (hedefler, binalar, güneş yönü, alan) hesaplanır.

Kullanım (projenin .venv Python'u ile):
  dunya/uretim/gorsel_cek.py [--sahne S-TEST-0001] [--cikti dunya/gorseller] [--kuru-calistir] [--aday ad ...]
    --kuru-calistir  Kamera poz listesini yazdırır, Gazebo başlatmaz.
    --aday           Yalnız verilen adayları üretir (öntanımlı: hepsi). "ust" adayı haritanın zemini için düz tepeden
                     kare görüntüdür (ust.jpg) ve eşleme bilgisi ust.json dosyasına yazılır; yalnız istenirse üretilir
                     (örnek: --aday ust).
    --kalite         JPEG kalitesi (öntanımlı 88).
    --render-motoru  Gazebo çizim motoru (öntanımlı ogre2).
Gazebo, kendi GZ_PARTITION değeriyle ve 127.0.0.1 üzerinde başlar, işin sonunda yalnız bu betiğin başlattığı süreç grubu
kapatılır. Başka bir gz sim süreci yaşıyorsa betik reddeder.
"""
import argparse
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# --- Adlandırılmış sabitler (sahne verisinden hesaplanamayan seçimler) ---
GENISLIK, YUKSEKLIK = 1920, 1080
YAKIN_M, UZAK_M = 0.1, 1500.0
HAVA_HFOV = 1.30              # tüm alanı gören geniş çekim (rad)
HAVA_ALAN_PAYI = 1.0         # alanın kameradan görünen genişliğine eklenen pay
HAVA_YUKSEKLIK_ORANI = 0.5    # kamera yüksekliği / alan genişliği (yüksek eğik bakış)
HAVA_AZIMUT_SAPMA_DERECE = 30.0
SOKAK_HFOV = 1.30
SOKAK_YUKSEKLIK_M = 3.5       # göz hizasına yakın alçak irtifa
SOKAK_UCTAN_IC_M = 25.0       # kamera yol şeridinin ucundan bu kadar içeride
SOKAK_SERIT_KAYMA_M = 2.5     # yol ekseninden yana kayma
SOKAK_BAKIS_MESAFE_M = 90.0
SOKAK_SERIT_ORANI = 0.8       # en uzun yolun bu oranındaki yollar aday sayılır
BINA_ENGEL_M = 22.0           # kamera bir binanın merkezine bu kadardan yakın olmaz
SOKAK_BAKIS_YUKSEKLIK_M = -6.0   # hafif aşağı bakış: gökyüzü payı azalır
YAKIN_HFOV = 0.85
INSAN_YUKSEKLIK_ORANI = 0.25  # kamera yüksekliği / mesafe
ENKAZ_YUKSEKLIK_ORANI = 0.4
KADRAJ_PAYI = 0.85
MIN_YAKIN_MESAFE_M = 9.0
YAKIN_KADRAJ_PAYI_M = 2.0     # insan kümesinin çapına eklenen kadraj payı
ENKAZ_KADRAJ_PAYI_M = 30.0    # enkaz modeli kendi başına bu kadar yer kaplar
INSAN_GRUP_YARICAP_M = 18.0   # insan grubu: bu yarıçaptaki insanlar aynı karede aranır
ENKAZ_GRUP_YARICAP_M = 20.0
YAKIN_AZIMUT_SAPMA_DERECE = 35.0   # güneşin tam arkasından biraz yandan bakış (gölge kabartması için)
HEDEF_YUKSEKLIK_M = 1.0       # bakış noktasının yerden yüksekliği (enkazda biraz daha yüksek)
ENKAZ_BAKIS_YUKSEKLIK_M = 2.5
ISINMA_KARE = 6               # çizim ısınması için en az kare
KARE_BEKLEME_SN = 180
KARARLI_ESIK = 1.2            # iki ardışık karenin ortalama mutlak farkı (0-255) bunun altında ise kare kararlı sayılır
GAZEBO_HAZIR_SN = 120
GOKYUZU_RENGI = "0.50 0.68 0.90 1"   # dünya dosyasının geçici kopyasında arka plan rengi (yalnız görüntü için)

# Düz tepeden görüntü ("ust"): iğne deliği kamerası düz zeminde aşağı baktığı için dünya→piksel eşlemesi doğrusaldır.
UST_PIKSEL = 1600             # kare çıktı kenarı
UST_CEVRE_M = 30.0            # sahne alanının her kenarına eklenen çevre payı
UST_YUKSEKLIK_M = 400.0       # kamera yüksekliği; iğne deliği kamerasında eşlemeyi değil yalnız kesme düzlemlerini etkiler
UST_YAKIN_M = 50.0
UST_UZAK_PAYI_M = 200.0       # uzak kesme düzlemi = yükseklik + pay
UST_KALITE = 86
UST_YON_YAW = math.pi / 2     # yaw 90° ve pitch 90°: görüntüde yukarı kuzey, sağ doğu

BASLIKLAR = {
    "hava": "Yıkık şehir alanı, yüksekten eğik bakış",
    "sokak": "Yıkık şehir sokağı ve binalar, alçak irtifa",
    "insanlar": "Enkaz çevresindeki insan hedefleri, yakın plan",
    "enkaz": "Çökmüş yapı, moloz ve araçlar, yakın plan",
    "ust": "Alanın düz tepeden görüntüsü (harita zemini)",
}


def sahne_oku(kok, sahne_kimligi):
    klasor = None
    for bolum in sorted(os.listdir(os.path.join(kok, "dunya", "dunyalar"))):
        d = os.path.join(kok, "dunya", "dunyalar", bolum, sahne_kimligi)
        if os.path.isdir(d):
            klasor = d
    if klasor is None:
        raise SystemExit(f"(-) sahne bulunamadı: {sahne_kimligi}")
    with open(os.path.join(klasor, "sahne.json"), encoding="utf-8") as f:
        sahne = json.load(f)
    sdf_yol = os.path.join(klasor, "dunya.sdf")
    with open(sdf_yol, encoding="utf-8") as f:
        sdf = f.read()
    dunya_adi = re.search(r'<world name="([^"]+)"', sdf).group(1)
    yon = re.search(r"<light[^>]*>.*?<direction>([^<]*)</direction>", sdf, re.S).group(1).split()
    gunes_yonu = tuple(float(v) for v in yon)
    binalar = []
    for uri, ad, poz in re.findall(r"<uri>model://(sahne_(?:bina|buyuk)[^<]*)</uri>\s*<name>([^<]*)</name>\s*<pose>([^<]*)</pose>", sdf):
        p = [float(v) for v in poz.split()]
        binalar.append({"ad": ad, "model": uri, "x": p[0], "y": p[1]})
    return sahne, sdf_yol, dunya_adi, gunes_yonu, binalar, klasor


def bak(kamera, hedef):
    """Kameradan hedef noktaya bakış (yaw, pitch; pitch pozitifse aşağı bakar, SDF kuralı)."""
    dx, dy, dz = (hedef[i] - kamera[i] for i in range(3))
    yaw = math.atan2(dy, dx)
    pitch = math.atan2(-dz, math.hypot(dx, dy))
    return yaw, pitch


def yatay_birim(v, sapma_derece=0.0):
    a = math.atan2(v[1], v[0]) + math.radians(sapma_derece)
    return math.cos(a), math.sin(a)


def kamera_kur(ad, baslik, hedef, mesafe, yukseklik, yatay_yon, hfov, sapma, merkez=None, binalar=()):
    """Güneşi arkaya alan konuma yerleştirir (güneş yönünün tersi), sapma derecesiyle yandan bakar.
    merkez verilirse sapma adayları arasında bakışı alanın içine doğru olan seçilir (ufuktaki boşluk azalır)."""
    sapmalar = [sapma]
    if merkez is not None:
        sapmalar = [-abs(sapma) - 40, -abs(sapma), abs(sapma), abs(sapma) + 40, -20.0, 20.0, 0.0]
    en = None
    for sp in sapmalar:
        bx, by = yatay_birim(yatay_yon, sp)
        konum = (hedef[0] - bx * mesafe, hedef[1] - by * mesafe, yukseklik)
        puan = 0.0
        if merkez is not None:
            ix, iy = merkez[0] - hedef[0], merkez[1] - hedef[1]
            puan = (bx * ix + by * iy) / (math.hypot(ix, iy) or 1.0)
        if any(math.hypot(b["x"] - konum[0], b["y"] - konum[1]) < BINA_ENGEL_M for b in binalar):
            puan -= 10.0   # kamera bir binanın yakınında ya da içinde kalmasın
        if en is None or puan > en[0] + 1e-9:
            en = (puan, konum)
    konum = en[1]
    yaw, pitch = bak(konum, hedef)
    return {"ad": ad, "baslik": baslik, "konum": [round(v, 2) for v in konum], "hedef": [round(v, 2) for v in hedef],
            "yaw": yaw, "pitch": pitch, "hfov": hfov}


def kume(hedefler, sinif, yaricap, haric=()):
    """Aynı sınıftan, yarıçap içinde en çok komşusu olan hedefin kümesi (kimlikler, ağırlık merkezi, en uzak iki hedef arası)."""
    ad = [h for h in hedefler if h["sinif"] == sinif]
    en = None
    for h in ad:
        if h["kimlik"] in haric:
            continue
        grup = [g for g in ad if math.hypot(g["x"] - h["x"], g["y"] - h["y"]) <= yaricap and g["kimlik"] not in haric]
        cx = sum(g["x"] for g in grup) / len(grup)
        cy = sum(g["y"] for g in grup) / len(grup)
        yayilim = sum(math.hypot(g["x"] - cx, g["y"] - cy) for g in grup) / len(grup)
        anahtar = (len(grup), -yayilim)   # eşitlikte daha sıkı küme
        if en is None or anahtar > en[0]:
            capi = max(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for a in grup for b in grup)
            en = (anahtar, [g["kimlik"] for g in grup], cx, cy, capi)
    return en[1], en[2], en[3], en[4]


def yol_seritleri(sdf):
    """Dünya dosyasındaki yol karolarından (y_ görsel adları) kuzey-güney ve doğu-batı şeritleri: (eksen, sabit koordinat, en küçük, en büyük)."""
    karolar = [(float(m[0]), float(m[1])) for m in re.findall(r'<visual name="y_[^"]*"><pose>(\S+) (\S+) ', sdf)]
    seritler = []
    for eksen, sabit, degisen in (("ns", 0, 1), ("ew", 1, 0)):
        sayac = {}
        for k in karolar:
            sayac.setdefault(round(k[sabit], 1), []).append(k[degisen])
        for c, liste in sayac.items():
            seritler.append((eksen, c, min(liste), max(liste), len(liste)))
    return seritler


def adaylar_hesapla(sahne, gunes_yonu, binalar, sdf):
    hedefler = sahne["hedefler"]
    alan = sahne["alan"]
    cx, cy = alan["merkez_m"]
    genislik = max(alan["genislik_m"], alan["yukseklik_m"])
    gy = gunes_yonu[:2]
    merkez = (cx, cy)
    sonuc = []

    # ust: alan ve çevre payı kareye sığar; görüş açısı yarım kenar ve yükseklikten hesaplanır
    yarim = genislik / 2 + UST_CEVRE_M
    ust_hfov = 2 * math.atan(yarim / UST_YUKSEKLIK_M)
    sonuc.append({"ad": "ust", "baslik": BASLIKLAR["ust"], "konum": [round(cx, 2), round(cy, 2), UST_YUKSEKLIK_M],
                  "hedef": [round(cx, 2), round(cy, 2), 0.0], "yaw": UST_YON_YAW, "pitch": math.pi / 2, "hfov": ust_hfov,
                  "piksel": UST_PIKSEL, "yakin": UST_YAKIN_M, "uzak": UST_YUKSEKLIK_M + UST_UZAK_PAYI_M,
                  "yarim_kenar_m": yarim, "yalniz_istenirse": True})

    # hava: alan kadrajı doldurur; mesafe alan genişliği ve yatay görüş açısından hesaplanır
    mesafe = HAVA_ALAN_PAYI * (genislik / 2) / math.tan(HAVA_HFOV / 2)
    yuk = HAVA_YUKSEKLIK_ORANI * genislik
    yatay = math.sqrt(max(mesafe ** 2 - yuk ** 2, 1.0))
    sonuc.append(kamera_kur("hava", BASLIKLAR["hava"], (cx, cy, 0.0), yatay, yuk, gy, HAVA_HFOV, HAVA_AZIMUT_SAPMA_DERECE))
    sonuc.append(kamera_kur("hava_2", BASLIKLAR["hava"], (cx, cy, 0.0), yatay * 0.85, yuk * 0.7, gy, HAVA_HFOV, -HAVA_AZIMUT_SAPMA_DERECE - 40))

    # sokak: güneşin gittiği yöne en yakın eksendeki en uzun yol şeridi; kamera şeridin başında, bakış şerit boyunca
    seritler = [s for s in yol_seritleri(sdf)]
    def yon_puani(s):
        eksen = (0.0, 1.0) if s[0] == "ns" else (1.0, 0.0)
        return abs(eksen[0] * gy[0] + eksen[1] * gy[1])
    en = max(seritler, key=lambda s: (s[4], yon_puani(s)))
    uzun = [s for s in seritler if s[0] == en[0] and s[4] >= SOKAK_SERIT_ORANI * en[4]]
    en_ns = min(uzun, key=lambda s: abs(s[1] - (cy if s[0] == "ew" else cx)))   # alanın ortasına en yakın uzun yol
    for i, (ad, yuk_m, geri) in enumerate((("sokak", SOKAK_YUKSEKLIK_M, 0.0), ("sokak_2", SOKAK_YUKSEKLIK_M * 1.7, 35.0))):
        eksen, c, lo, hi, _ = en_ns
        yonu = (0.0, 1.0) if eksen == "ns" else (1.0, 0.0)
        # güneşi arkaya almak için bakış yönü güneşin gittiği yöne göre seçilir
        isaret = 1.0 if (yonu[0] * gy[0] + yonu[1] * gy[1]) >= 0 else -1.0
        bas = (lo if isaret > 0 else hi) + isaret * (SOKAK_UCTAN_IC_M + geri)
        if eksen == "ns":
            konum = (c + SOKAK_SERIT_KAYMA_M * (1 if i == 0 else -1), bas, yuk_m)
        else:
            konum = (bas, c + SOKAK_SERIT_KAYMA_M * (1 if i == 0 else -1), yuk_m)
        hedef = (konum[0] + yonu[0] * isaret * SOKAK_BAKIS_MESAFE_M, konum[1] + yonu[1] * isaret * SOKAK_BAKIS_MESAFE_M, SOKAK_BAKIS_YUKSEKLIK_M)
        yaw, pitch = bak(konum, hedef)
        sonuc.append({"ad": ad, "baslik": BASLIKLAR["sokak"], "konum": [round(v, 2) for v in konum], "hedef": [round(v, 2) for v in hedef],
                      "yaw": yaw, "pitch": pitch, "hfov": SOKAK_HFOV})

    # insanlar ve enkaz yakın planları; mesafe kümenin çapı ve görüş açısından hesaplanır
    for ad, sinif, yaricap, pay, oran, hy in (("insanlar", "insan", INSAN_GRUP_YARICAP_M, YAKIN_KADRAJ_PAYI_M, INSAN_YUKSEKLIK_ORANI, HEDEF_YUKSEKLIK_M),
                                              ("enkaz", "enkaz", ENKAZ_GRUP_YARICAP_M, ENKAZ_KADRAJ_PAYI_M, ENKAZ_YUKSEKLIK_ORANI, ENKAZ_BAKIS_YUKSEKLIK_M)):
        gorulen = ()
        for sonek, kat, yk in (("", 1.0, 1.0), ("_2", 1.0, 1.3)):
            kim, x, y, capi = kume(hedefler, sinif, yaricap, gorulen)
            gorulen = tuple(gorulen) + tuple(kim)   # ikinci aday başka bir küme gösterir
            gen = capi + pay
            m = max(MIN_YAKIN_MESAFE_M, KADRAJ_PAYI * (gen / 2) / math.tan(YAKIN_HFOV / 2))
            k = kamera_kur(ad + sonek, BASLIKLAR[ad], (x, y, hy), m * kat, m * kat * oran * yk, gy, YAKIN_HFOV, YAKIN_AZIMUT_SAPMA_DERECE, merkez, binalar)
            k["hedef_kimlikleri"] = kim
            sonuc.append(k)
    return sonuc


def yukle_ayar(ayar_yolu):
    """Aday ayar dosyası varsa (ad -> alan geçersiz kılmaları) uygular; ince ayar için."""
    if ayar_yolu and os.path.isfile(ayar_yolu):
        with open(ayar_yolu, encoding="utf-8") as f:
            return json.load(f)
    return {}


# ---------------------------------------------------------------------------------------------
def kamera_sdf(ad, konu, k):
    x, y, z = k["konum"]
    return (f'<?xml version="1.0"?><sdf version="1.9"><model name="{ad}"><static>true</static>'
            f'<pose>{x} {y} {z} 0 {k["pitch"]} {k["yaw"]}</pose><link name="link"><sensor name="kamera" type="camera">'
            f'<always_on>1</always_on><update_rate>10</update_rate><topic>{konu}</topic><camera>'
            f'<horizontal_fov>{k["hfov"]}</horizontal_fov><image><width>{k.get("piksel", GENISLIK)}</width><height>{k.get("piksel", YUKSEKLIK)}</height>'
            f'<format>R8G8B8</format></image><clip><near>{k.get("yakin", YAKIN_M)}</near><far>{k.get("uzak", UZAK_M)}</far></clip></camera></sensor></link></model></sdf>')


def sunucu_yapilandirmasi(klasor, motor):
    yol = os.path.join(klasor, "server.config")
    with open(yol, "w", encoding="utf-8") as f:
        f.write('<server_config><plugins>\n'
                '<plugin entity_name="*" entity_type="world" filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>\n'
                '<plugin entity_name="*" entity_type="world" filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>\n'
                f'<plugin entity_name="*" entity_type="world" filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>{motor}</render_engine></plugin>\n'
                '</plugins></server_config>\n')
    return yol


def calisan_gz():
    cikti = subprocess.run(["pgrep", "-a", "-x", "gz"], capture_output=True, text=True).stdout
    cikti += subprocess.run(["pgrep", "-a", "-f", "^(gz sim|/usr/bin/ruby.*gz sim)"], capture_output=True, text=True).stdout
    return cikti.strip()


def cek(args, adaylar, sdf_yol, dunya_adi, sahne_kimligi):
    import cv2
    import numpy as np
    parti = f"gorsel_{os.getpid()}"
    os.environ["GZ_PARTITION"] = parti
    os.environ["GZ_IP"] = "127.0.0.1"
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.msgs10.entity_factory_pb2 import EntityFactory
    from gz.msgs10.entity_pb2 import Entity
    from gz.msgs10.image_pb2 import Image
    from gz.transport13 import Node

    var = calisan_gz()
    if var:
        raise SystemExit(f"(-) başka gz sim süreci yaşıyor, reddedildi:\n{var}")
    gecici = tempfile.mkdtemp(prefix="gorsel_cek_")
    yapilandirma = sunucu_yapilandirmasi(gecici, args.render_motoru)
    ortam = dict(os.environ)
    varlik_kok = os.path.join(KOK, ".generated", "sahne_varliklari", "modeller")
    if not os.path.isdir(varlik_kok):
        raise SystemExit(f"(-) sahne varlıkları kurulu değil: {varlik_kok} (python3 dunya/uretim/varlik_kur.py kur)")
    ortam["GZ_SIM_RESOURCE_PATH"] = varlik_kok + (":" + ortam["GZ_SIM_RESOURCE_PATH"] if ortam.get("GZ_SIM_RESOURCE_PATH") else "")
    ortam["GZ_SIM_SERVER_CONFIG_PATH"] = yapilandirma
    ortam["LC_NUMERIC"] = "C"
    gunluk = open(os.path.join(gecici, "gz_sunucu.log"), "w")
    komut = ["gz", "sim", "-s", "-r", "-v", "2", "--render-engine", args.render_motoru]
    if args.basiz:
        komut.append("--headless-rendering")
    with open(sdf_yol, encoding="utf-8") as f:
        sdf_metin = f.read()
    sdf_metin = re.sub(r"<background>[^<]*</background>", f"<background>{GOKYUZU_RENGI}</background>", sdf_metin)
    gecici_sdf = os.path.join(gecici, "dunya.sdf")
    with open(gecici_sdf, "w", encoding="utf-8") as f:
        f.write(sdf_metin)
    komut.append(gecici_sdf)
    print(f"(i) Gazebo başlatılıyor (GZ_PARTITION={parti}, günlük {gecici}/gz_sunucu.log)", flush=True)
    surec = subprocess.Popen(komut, env=ortam, stdout=gunluk, stderr=subprocess.STDOUT, start_new_session=True)
    sonuc = []
    try:
        node = Node()
        # hazır: dünya oluşturma hizmeti yanıt verene dek bekle (boş bir istekle değil, hizmet listesine bakarak)
        t0 = time.time()
        hazir = False
        while time.time() - t0 < GAZEBO_HAZIR_SN:
            if surec.poll() is not None:
                raise RuntimeError(f"Gazebo erken çıktı (kod {surec.returncode}); günlük: {gecici}/gz_sunucu.log")
            hizmetler = node.service_list()
            if f"/world/{dunya_adi}/create" in hizmetler:
                hazir = True
                break
            time.sleep(1)
        if not hazir:
            raise RuntimeError("Gazebo hazır olmadı")
        print(f"(+) Gazebo hazır ({time.time() - t0:.0f} sn)", flush=True)
        time.sleep(3)
        for k in adaylar:
            ad = "gorsel_kamera_" + k["ad"]
            konu = "/gorsel/" + k["ad"]
            kareler = []
            kilit = threading.Lock()

            def geri(m, kareler=kareler, kilit=kilit):
                with kilit:
                    kareler.append(np.frombuffer(bytes(m.data), dtype=np.uint8).reshape(m.height, m.width, 3).copy())

            node.subscribe(Image, konu, geri)
            istek = EntityFactory()
            istek.sdf = kamera_sdf(ad, konu, k)
            ok, yanit = node.request(f"/world/{dunya_adi}/create", istek, EntityFactory, Boolean, 30000)
            if not (ok and yanit.data):
                raise RuntimeError(f"{ad} eklenemedi")
            t1 = time.time()
            kare = None
            while time.time() - t1 < KARE_BEKLEME_SN:
                time.sleep(0.5)
                with kilit:
                    n = len(kareler)
                    if n >= ISINMA_KARE:
                        fark = float(np.mean(np.abs(kareler[-1].astype(np.int16) - kareler[-2].astype(np.int16))))
                        if fark < KARARLI_ESIK:
                            kare = kareler[-1]
                            break
            node.unsubscribe(konu)
            sil = Entity()
            sil.name, sil.type = ad, 2
            node.request(f"/world/{dunya_adi}/remove", sil, Entity, Boolean, 10000)
            if kare is None:
                with kilit:
                    kare = kareler[-1] if kareler else None
                print(f"(!) {k['ad']}: kare kararlılaşmadı, son kare alındı", flush=True)
            if kare is None:
                raise RuntimeError(f"{k['ad']}: kare gelmedi")
            yol = os.path.join(args.cikti, k["ad"] + ".jpg")
            kalite = UST_KALITE if k["ad"] == "ust" else args.kalite
            cv2.imwrite(yol, cv2.cvtColor(kare, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, kalite])
            kb = os.path.getsize(yol) / 1024
            print(f"(+) {k['ad']}: {yol} ({kb:.0f} KB, {n} kare)", flush=True)
            sonuc.append(k)
    finally:
        try:
            os.killpg(surec.pid, signal.SIGTERM)
            surec.wait(timeout=20)
        except Exception:
            try:
                os.killpg(surec.pid, signal.SIGKILL)
            except Exception:
                pass
        gunluk.close()
        print("(i) Gazebo kapatıldı", flush=True)
    return sonuc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sahne", default="S-TEST-0001")
    ap.add_argument("--cikti", default=os.path.join("dunya", "gorseller"))
    ap.add_argument("--kuru-calistir", action="store_true")
    ap.add_argument("--aday", nargs="*")
    ap.add_argument("--ayar", help="aday ayar dosyası (JSON: ad -> {alan: değer})")
    ap.add_argument("--kalite", type=int, default=88)
    ap.add_argument("--render-motoru", default="ogre2")
    ap.add_argument("--basiz", action="store_true", help="--headless-rendering ekler")
    args = ap.parse_args()
    if not os.path.isabs(args.cikti):
        args.cikti = os.path.join(KOK, args.cikti)
    sahne, sdf_yol, dunya_adi, gunes_yonu, binalar, _ = sahne_oku(KOK, args.sahne)
    with open(sdf_yol, encoding="utf-8") as f:
        sdf_metin = f.read()
    adaylar = adaylar_hesapla(sahne, gunes_yonu, binalar, sdf_metin)
    ayar = yukle_ayar(args.ayar)
    for k in adaylar:
        k.update(ayar.get(k["ad"], {}))
        if "konum" in ayar.get(k["ad"], {}) or "hedef" in ayar.get(k["ad"], {}):
            k["yaw"], k["pitch"] = bak(k["konum"], k["hedef"])
    if args.aday:
        adaylar = [k for k in adaylar if k["ad"] in args.aday]
    else:
        adaylar = [k for k in adaylar if not k.get("yalniz_istenirse")]
    for k in adaylar:
        print(f"{k['ad']:<11} konum={k['konum']} hedef={k['hedef']} yaw={math.degrees(k['yaw']):.1f} pitch={math.degrees(k['pitch']):.1f} hfov={k['hfov']}")
        if k["ad"] == "ust":
            y = k["yarim_kenar_m"]
            cx, cy = k["konum"][0], k["konum"][1]
            print(f"            eşleme: {k['piksel']}x{k['piksel']} px, dünya x [{cx - y:g}, {cx + y:g}] y [{cy - y:g}, {cy + y:g}] m, "
                  f"{k['piksel'] / (2 * y):.3f} px/m, piksel = merkez + metre x ölçek (y ekseni ters)")
    if args.kuru_calistir:
        print("(i) kuru çalıştırma: Gazebo başlatılmadı")
        return 0
    os.makedirs(args.cikti, exist_ok=True)
    sonuc = cek(args, adaylar, sdf_yol, dunya_adi, args.sahne)
    json_yol = os.path.join(args.cikti, "gorseller.json")
    mevcut = {}
    if os.path.isfile(json_yol):
        with open(json_yol, encoding="utf-8") as f:
            mevcut = {g["dosya"]: g for g in json.load(f).get("gorseller", [])}
    for k in sonuc:
        if k["ad"] == "ust":
            y = k["yarim_kenar_m"]
            cx, cy = k["konum"][0], k["konum"][1]
            with open(os.path.join(args.cikti, "ust.json"), "w", encoding="utf-8") as f:
                json.dump({"sahne_kimligi": args.sahne, "dosya": "ust.jpg", "genislik_piksel": k["piksel"], "yukseklik_piksel": k["piksel"],
                           "x_min": cx - y, "x_max": cx + y, "y_min": cy - y, "y_max": cy + y,
                           "yon": "kuzey yukarı, x doğuya sağa", "kamera_yuksekligi_m": k["konum"][2],
                           "not": "Gazebo'dan alınmış sentetik tepeden görüntü; gerçek fotoğraf değildir."},
                          f, ensure_ascii=False, indent=2)
                f.write("\n")
            continue
        g = {"dosya": k["ad"] + ".jpg", "baslik": k["baslik"], "sahne_kimligi": args.sahne,
             "kamera": {"konum_m": k["konum"], "bakis_noktasi_m": k["hedef"], "yaw_derece": round(math.degrees(k["yaw"]), 2),
                        "pitch_derece": round(math.degrees(k["pitch"]), 2), "yatay_gorus_acisi_rad": k["hfov"]},
             "cozunurluk": [GENISLIK, YUKSEKLIK]}
        if "hedef_kimlikleri" in k:
            g["hedef_kimlikleri"] = k["hedef_kimlikleri"]
        mevcut[g["dosya"]] = g
    with open(json_yol, "w", encoding="utf-8") as f:
        json.dump({"sahne_kimligi": args.sahne, "not": "Gazebo'dan alınmış sentetik görüntüler; gerçek fotoğraf değildir.",
                   "gorseller": list(mevcut.values())}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"(+) {json_yol} yazıldı", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
