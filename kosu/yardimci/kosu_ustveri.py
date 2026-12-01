#!/usr/bin/env python3
"""Koşu üst verisi (kosu.json) yazıcısı. kosu.sh tarafından çağrılır. Yalnız standart kitaplığı kullanır.

Kullanım:
  kosu_ustveri.py baslangic <kosu.json> <kosu_kimligi> <arac_sayisi> "<arac_kimlikleri>" <gz_partition> <dunya> <model> [<yapilandirma_dosyasi>]
  kosu_ustveri.py mimari <kosu.json> <ucta|merkezi>   koşu modunu `mimari_modu` alanına yazar
  kosu_ustveri.py sahne <kosu.json> <sahne_kimligi> <sahne.json> <dünya.sdf>   sahne kimliğini ve iki dosyanın SHA-256 özetini yazar (yollar yazılmaz)
  kosu_ustveri.py test-anahtarlari <kosu.json> [<yapilandirma_dosyasi>]   ortamda dolu test anahtarlarının ve deney.env'den farklı değerli
                  GCS_UST_SN / ZAMAN_ASIMI_H_SN geçersiz kılmalarının adlarını `test_anahtarlari` alanına yazar
                  (değerler yazılmaz)
  kosu_ustveri.py surec-ekle <kosu.json> <ad> <pid> <grup>
  kosu_ustveri.py bitir <kosu.json> <tamamlandi|zorla_kapatildi|yarida_kaldi> [<zorla_kapatilan_ad> ...]
  kosu_ustveri.py surecler <kosu.json>          süreçleri "ad pid grup" satırları olarak yazar
  kosu_ustveri.py durum-alani <kosu.json> <alan>  üst düzey bir alanı yazar (null için boş satır)
  kosu_ustveri.py esitlik <kosu.json> <koşu_klasörü> <deney.env> <dünya.sdf> <px4_derleme> "<kalkış pozları>" <gz seçeneği> [...]
                  Uçta ve merkezi modun aynı simülasyon ayarlarıyla koştuğunu göstermek için kaynak ayarlarını
                  `esitlik_ayarlari` alanına yazar:
                  deney ayarları (INF_/ISCI_/CAM_/SIM_/ROTA_, tohumlar, araç kimlikleri ve kalkış pozları), Gazebo
                  sunucu seçenekleri, dünya fiziği, araç modelindeki kamera, koşu için üretilen sunucu yapılandırması ve
                  araç modeli özetleri (koşu klasörü yolu `<kosu>` ile değiştirilir), PX4 örnek sayısı, PX4'e verilen
                  kalkış pozları, PX4 başlangıç dosyaları ve ikili özetleri.
Süre CLOCK_MONOTONIC ile ölçülür (time.monotonic_ns()). Mutlak yol, kullanıcı ve makine adı yazılmaz.
"""
import datetime
import hashlib
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sozlesme_dogrula import yapilandirma_yukle  # noqa: E402


def sha256(yol):
    """Dosyanın SHA-256 özetini (onaltılık) döndürür."""
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def kaynak_ozeti():
    """Kaynak kodun içerik özeti (SHA-256). Git'in izlediği (`--cached`) ve henüz izlenmeyen ama yok sayılmayan
    (`--others --exclude-standard`) dosyaların "yol + içerik SHA-256" satırları sıralanıp özetlenir. Git commit'inden
    bağımsızdır: commit edilmemiş değişiklik ve yeni dosya varken de doğru kalır, çalışma ağacında silinmiş dosya
    atlanır. Derlenen kaynağın kanıtıdır (kosu.sh derlemeyi hemen önce yapar)."""
    cikti = subprocess.run(["git", "-C", KOK, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "suru"], capture_output=True, check=True).stdout
    h = hashlib.sha256()
    for yol in sorted({p for p in cikti.split(b"\0") if p}):
        tam = os.path.join(KOK, yol.decode("utf-8"))
        if os.path.isfile(tam):
            h.update(yol + b"\0" + sha256(tam).encode() + b"\n")
    return h.hexdigest()


# Koşu üst verisine yazılan deney ayarları (önek ya da tam ad). Değerler deney.env'den olduğu gibi alınır.
ESITLIK_ONEKLERI = ("INF_", "ISCI_", "CAM_", "SIM_", "ROTA_")
ESITLIK_ANAHTARLARI = ("UAV_SYS_IDS", "UAV_START_POSES", "MODEL_SINIFLAR")


def esitlik_anahtari_mi(k):
    """Anahtar, üst veriye yazılacak deney ayarlarından biri mi."""
    return k.startswith(ESITLIK_ONEKLERI) or k in ESITLIK_ANAHTARLARI or "TOHUM" in k


def normal_sha256(yol, kosu_klasoru):
    """Metin dosyasının özeti. Koşu klasörünün mutlak yolu `<kosu>` ile değiştirilir, böylece iki koşunun aynı ayarları
    bayt eşit özet verir."""
    with open(yol, "rb") as f:
        b = f.read()
    return hashlib.sha256(b.replace(os.path.abspath(kosu_klasoru).encode(), b"<kosu>")).hexdigest()


def agac_sha256(kok, kosu_klasoru=None):
    """Klasör ağacının özeti: sıralı "göreli yol, içerik SHA-256" satırlarının SHA-256'sı (koşu klasörü yolu
    normalleştirilir)."""
    satirlar = []
    for d, _alt, dosyalar in os.walk(kok):
        for ad in dosyalar:
            tam = os.path.join(d, ad)
            ozet = normal_sha256(tam, kosu_klasoru) if kosu_klasoru else sha256(tam)
            satirlar.append(f"{os.path.relpath(tam, kok)}\0{ozet}\n")
    h = hashlib.sha256()
    for x in sorted(satirlar):
        h.update(x.encode())
    return h.hexdigest()


def _sayi(e):
    """XML öğesinin metnini sayıya çevirir. Öğe ya da sayı yoksa None döndürür."""
    if e is None or e.text is None:
        return None
    try:
        return float(e.text.strip())
    except ValueError:
        return None


def fizik_oku(dunya_sdf):
    """Dünya dosyasındaki <physics> öğesini okur: tür, adım, gerçek zaman faktörü hedefi, güncelleme hızı (yoksa
    None)."""
    f = ET.parse(dunya_sdf).getroot().find(".//world/physics")
    if f is None:
        return None
    return {"tur": f.get("type"), "max_step_size": _sayi(f.find("max_step_size")), "real_time_factor": _sayi(f.find("real_time_factor")),
            "real_time_update_rate": _sayi(f.find("real_time_update_rate"))}


def kamera_oku(model_klasoru):
    """Koşu için üretilen araç modelindeki kamera algılayıcısı (Gazebo'ya verilen değerler)."""
    for d, _alt, dosyalar in sorted(os.walk(model_klasoru)):
        for ad in sorted(dosyalar):
            if not ad.endswith(".sdf"):
                continue
            kok = ET.parse(os.path.join(d, ad)).getroot()
            for link in kok.iter("link"):
                sen = link.find("sensor[@type='camera']")
                if sen is None:
                    continue
                cam = sen.find("camera")
                img = cam.find("image") if cam is not None else None
                poz = link.find("pose")
                return {"model": os.path.relpath(os.path.join(d, ad), model_klasoru), "algilayici": sen.get("name"), "update_rate": _sayi(sen.find("update_rate")),
                        "horizontal_fov": _sayi(cam.find("horizontal_fov")) if cam is not None else None,
                        "width": int(_sayi(img.find("width"))) if img is not None and _sayi(img.find("width")) is not None else None,
                        "height": int(_sayi(img.find("height"))) if img is not None and _sayi(img.find("height")) is not None else None,
                        "format": img.find("format").text.strip() if img is not None and img.find("format") is not None and img.find("format").text else None,
                        "clip_near": _sayi(cam.find("clip/near")) if cam is not None else None, "clip_far": _sayi(cam.find("clip/far")) if cam is not None else None,
                        "poz": [float(x) for x in poz.text.split()] if poz is not None and poz.text else None}
    return None


def esitlik_ayarlari(kosu_klasoru, deney_env, dunya_sdf, px4_derleme, pozlar, gz_secenekleri, arac_sayisi):
    """`esitlik_ayarlari` alanının içeriğini toplar (ayrıntı için modül açıklamasına bakın)."""
    ham = yapilandirma_yukle(deney_env)
    uretim = os.path.join(kosu_klasoru, "uretim")
    return {
        "deney_ayarlari": {k: ham[k] for k in sorted(ham) if esitlik_anahtari_mi(k)},
        "gz_sunucu_secenekleri": list(gz_secenekleri),
        "fizik": fizik_oku(dunya_sdf),
        "kamera": kamera_oku(os.path.join(uretim, "modeller")),
        "sunucu_yapilandirma_sha256": normal_sha256(os.path.join(uretim, "server.config"), kosu_klasoru),
        "arac_modeli_sha256": agac_sha256(os.path.join(uretim, "modeller"), kosu_klasoru),
        "px4_ornek_sayisi": int(arac_sayisi),
        "px4_kalkis_pozlari": [[float(v) for v in p.split(",")] for p in pozlar.split()[:int(arac_sayisi)]],
        "px4_etc_sha256": agac_sha256(os.path.join(px4_derleme, "etc")),
        "px4_ikili_sha256": sha256(os.path.join(px4_derleme, "bin", "px4")),
    }


def zaman():
    """Anlık zamanı (UTC duvar saati ve monotonik) döndürür."""
    return {"duvar_iso": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "monotonik_ns": time.monotonic_ns()}


def git(*arg):
    """Depoda git komutu çalıştırıp standart çıktısını döndürür."""
    return subprocess.run(["git", "-C", KOK, *arg], capture_output=True, text=True, check=True).stdout


def oku(yol):
    """JSON dosyasını okur."""
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


# Ortamda doluysa adları kosu.json `test_anahtarlari` listesine yazılan test anahtarları.
TEST_ANAHTARLARI = ("KONUM_TEST_SAHTE", "KAMERA_ENJEKSIYON", "MERKEZI_SHA", "MERKEZI_ARAC_ENJEKSIYON", "ISCI_ENJEKSIYON", "MERKEZI_ENJEKSIYON", "KUYRUK_TEST_TASMA")
# Yapılandırma geçersiz kılmaları: deney.env'de de tanımlıdır, aynı adlı ortam değişkeni yapılandırmayı yalnız o çağrı
# için ezer (yalnız test). Ortamdaki değer deney.env'dekinden farklıysa test anahtarı sayılır ve adı `test_anahtarlari`
# listesine yazılır.
GECERSIZ_KILMALAR = ("GCS_UST_SN", "ZAMAN_ASIMI_H_SN")


def test_anahtarlari(ortam, yapilandirma):
    """Ortamda dolu test anahtarlarının ve deney.env'den farklı değerli geçersiz kılmaların adlarını döndürür (değerler
    yazılmaz)."""
    ham = yapilandirma_yukle(yapilandirma)
    return [k for k in TEST_ANAHTARLARI if ortam.get(k)] + [k for k in GECERSIZ_KILMALAR if (ortam.get(k) or "").strip() and ortam[k].strip() != (ham.get(k) or "").strip()]


def yaz(yol, d):
    """JSON dosyasını geçici dosyaya yazıp yerine taşır (atomik)."""
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(gecici, yol)


def main(a):
    """Alt komutu çalıştırır. Dönüş: çıkış kodu."""
    if len(a) >= 2 and a[0] == "baslangic" and len(a) in (8, 9):
        yol, kimlik, n, kimlikler, part, dunya, model = a[1:8]
        yap = a[8] if len(a) == 9 else os.path.join(KOK, "yapilandirma", "deney.env")
        temiz = git("status", "--porcelain").strip() == ""
        yaz(yol, {
            "surum": 1, "tur": "kosu_ustveri", "kosu_kimligi": kimlik, "baslangic": zaman(), "bitis": None,
            "depo": {"commit": git("rev-parse", "HEAD").strip(), "calisma_agaci_temiz": temiz},
            "yapilandirma_sha256": sha256(yap), "ortam_kilidi_sha256": sha256(os.path.join(KOK, "kurulum", "surumler", "sha256sums.txt")),
            "rota_sha256": sha256(os.path.join(KOK, "yapilandirma", "bolge_rota.json")), "kaynak_sha256": kaynak_ozeti(),
            "arac_sayisi": int(n), "arac_kimlikleri": [int(x) for x in kimlikler.split()], "mimari_modu": "yok", "sahne_kimligi": None,
            "dunya": dunya, "model": model, "gz_partition": part, "surecler": [], "bitis_durumu": None})
        return 0
    if len(a) == 3 and a[0] == "mimari":
        d = oku(a[1])
        d["mimari_modu"] = a[2]
        yaz(a[1], d)
        return 0
    if len(a) == 5 and a[0] == "sahne":
        d = oku(a[1])
        d["sahne_kimligi"] = a[2]
        d["sahne_sha256"] = sha256(a[3])
        d["dunya_sha256"] = sha256(a[4])
        yaz(a[1], d)
        return 0
    if len(a) >= 8 and a[0] == "esitlik":
        d = oku(a[1])
        d["esitlik_ayarlari"] = esitlik_ayarlari(a[2], a[3], a[4], a[5], a[6], a[7:], d["arac_sayisi"])
        yaz(a[1], d)
        return 0
    if len(a) in (2, 3) and a[0] == "test-anahtarlari":
        d = oku(a[1])
        # Yalnız adlar yazılır, değerler yazılmaz.
        d["test_anahtarlari"] = test_anahtarlari(os.environ, a[2] if len(a) == 3 else os.path.join(KOK, "yapilandirma", "deney.env"))
        yaz(a[1], d)
        return 0
    if len(a) == 5 and a[0] == "surec-ekle":
        d = oku(a[1])
        d["surecler"].append({"ad": a[2], "pid": int(a[3]), "grup": int(a[4])})
        yaz(a[1], d)
        return 0
    if len(a) >= 3 and a[0] == "bitir":
        d = oku(a[1])
        if d.get("bitis_durumu") is not None:
            # Zaten kapanmış: ilk yazılan durum korunur.
            return 0
        d["bitis"] = zaman()
        d["bitis_durumu"] = a[2]
        if a[2] == "zorla_kapatildi":
            d["zorla_kapatilan"] = a[3:]
        yaz(a[1], d)
        return 0
    if len(a) == 2 and a[0] == "surecler":
        for s in oku(a[1])["surecler"]:
            print(s["ad"], s["pid"], s["grup"])
        return 0
    if len(a) == 3 and a[0] == "durum-alani":
        v = oku(a[1]).get(a[2])
        print("" if v is None else v)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
