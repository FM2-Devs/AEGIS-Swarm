#!/usr/bin/env python3
"""YOLO modelini eğitir. Pilot ve tam eğitim aynı kod ve aynı ayarlarla çalışır, aralarındaki tek fark epoch sayısıdır.

Nasıl çalışır:
  1. Ayarlar yalnız yapilandirma/deney.env dosyasından okunur ve eğitim çağrısına açıkça verilir: 50 epoch, batch=16,
     640 piksel, nms=False, save=True, save_period=1. Anahtarlar TRAIN_MODEL, TRAIN_IMGSZ, TRAIN_BATCH,
     TRAIN_SAVE_PERIOD, TRAIN_NMS, EGITIM_EPOCH ve EGITIM_PILOT_EPOCH, EGITIM_TOHUM, EGITIM_VERI_KUMESI,
     EGITIM_CIKTI_KOK, MODEL_SINIFLAR'dır. İşçi sayısı TRAIN_WORKERS_MAX ve .generated/hardware.env ile belirlenir.
     Verilmeyen ayarlar (optimizer, lr0, amp, cos_lr gibi) Ultralytics varsayılanında kalır ve eğitim kaydına geçer.
  2. Başlamadan önce gz sim süreci varsa eğitim başlamaz. Eğitim ana koşularla eşzamanlı yapılmaz, çünkü Gazebo ile
     aynı ekran kartı kullanılır.
  3. Kümenin sha256.txt kilidi (sha256sum -c eşdeğeri) ve bölüm sayıları (SAHNE_<BÖLÜM>_SAYISI × VERI_KARE_SAHNE)
     denetlenir. Ultralytics çevrim dışı olmalıdır (YOLO_OFFLINE=1, olay gönderimi kapalı).
     Eğitim sırasında loopback dışı ağ bağlantısı görülürse eğitim durdurulur.
  4. nms=False doğrulanır: eğitimin yazdığı args.yaml'da `nms: false` olmalı ve her epoch'un eğitim içi doğrulamasında
     uçtan uca başlık ([B, max_det, 6]) görülmelidir. Doğrulanamazsa eğitim durur (çıkış 1).

Kullanım:
  model/egitim/egitim.py veri-yaml
        Ultralytics veri tanımını kümenin dışına yazar (<EGITIM_CIKTI_KOK>/veri/<küme adı>.yaml) ve yolunu yazdırır.
  model/egitim/egitim.py egit --kip pilot|tam --ad <ad>
        Küme kilidi ve sayılar denetlenir, eğitim <EGITIM_CIKTI_KOK>/<ad>/ altında koşar, egitim_kaydi.json yazılır.
  model/egitim/egitim.py ozet <eğitim klasörü>
        Eğitim kaydından EGITIM_EPOCH epoch süresini ve disk ihtiyacını tahmin eder, egitim_pilot.json yazar.
        Mozaikli ve mozaiksiz epoch'lar ayrı hesaplanır (close_mosaic args.yaml'dan okunur).
  model/egitim/egitim.py sec <eğitim klasörü> [--kopyala]
        Epoch seçimi: egitim_kaydi.json'daki ap50_ortalama değerini en çoklayan epoch seçilir (eşitlikte erken olan).
        epoch_secimi.json yazılır. Aynı kayıt aynı baytları verir, farklı içerikle varsa üzerine yazılmaz.
        --kopyala seçilen ağırlığı INF_GPU_MODEL yoluna kopyalar. Aynı özetle varsa dokunmaz, farklı özetle varsa durur.
  model/egitim/egitim.py ozet-listesi <eğitim klasörü> [--check]
        Model–veri özet listesini model/ozetler/model-veri-sha256.txt dosyasına (sha256sum biçimi) yazar.
        --check ile mevcut dosyayı denetler.
Çıkış: 0 başarılı, 1 hata ya da ret, 2 kullanım hatası.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
import sozlesme_dogrula as SD  # noqa: E402

DENEY_ENV = os.path.join(KOK, "yapilandirma", "deney.env")
AD_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VERI_ALT = "veri"                     # <EGITIM_CIKTI_KOK>/veri/ veri tanımlarını tutar, eğitim adı olarak kullanılamaz
BOLUMLER = ("egitim", "dogrulama")    # Ultralytics: train = egitim, val = dogrulama
KIPLER = ("pilot", "tam")
DETERMINISTIC = True                  # Ultralytics varsayılanıyla aynı değer, yeniden üretilebilirlik için açıkça verilir
# Kayda geçen Ultralytics varsayılanları, değiştirilmez
VARSAYILAN_ANAHTARLAR = ("optimizer", "lr0", "lrf", "momentum", "weight_decay", "warmup_epochs", "warmup_momentum", "warmup_bias_lr", "cos_lr",
                         "amp", "nbs", "patience", "close_mosaic", "mosaic", "mixup", "cutmix", "copy_paste", "fliplr", "flipud", "degrees", "translate",
                         "scale", "shear", "perspective", "hsv_h", "hsv_s", "hsv_v", "box", "cls", "dfl", "cache", "rect", "multi_scale", "fraction",
                         "single_cls", "pretrained", "val", "plots", "conf", "iou", "max_det", "half", "compile", "time")


def bilgi(m):
    print(f"(i) {m}", flush=True)


def basari(m):
    print(f"(+) {m}", flush=True)


def hata(m):
    print(f"(-) {m}", flush=True)


def sha256_dosya(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def goreli(yol):
    return os.path.relpath(os.path.abspath(yol), KOK)


def mutlak(yol):
    return yol if os.path.isabs(yol) else os.path.join(KOK, yol)


def json_yaz(yol, d):
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(gecici, yol)


def zaman_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# Yapılandırma
def ayar(env=None):
    """deney.env'den eğitim ayarlarını okur. Sabit değerler (imgsz 640, batch 16, save_period 1, nms=False, 50 epoch)
    değiştirilmişse ValueError verir."""
    env = env if env is not None else SD.yapilandirma_yukle(DENEY_ENV)
    try:
        a = {"model": env["TRAIN_MODEL"], "imgsz": int(env["TRAIN_IMGSZ"]), "batch": int(env["TRAIN_BATCH"]), "save_period": int(env["TRAIN_SAVE_PERIOD"]),
             "nms": env["TRAIN_NMS"], "epoch": {"tam": int(env["EGITIM_EPOCH"]), "pilot": int(env["EGITIM_PILOT_EPOCH"])}, "tohum": int(env["EGITIM_TOHUM"]),
             "kume": env["EGITIM_VERI_KUMESI"], "cikti_kok": env["EGITIM_CIKTI_KOK"], "siniflar": env["MODEL_SINIFLAR"].split(),
             "workers_max": int(env["TRAIN_WORKERS_MAX"]), "inf_gpu_model": env["INF_GPU_MODEL"],
             "beklenen": {"egitim": int(env["SAHNE_EGITIM_SAYISI"]) * int(env["VERI_KARE_SAHNE"]),
                          "dogrulama": int(env["SAHNE_DOGRULAMA_SAYISI"]) * int(env["VERI_KARE_SAHNE"])}}
    except KeyError as e:
        raise ValueError(f"deney.env içinde {e.args[0]} tanımsız") from None
    except ValueError as e:
        raise ValueError(f"deney.env eğitim anahtarı geçersiz: {e}") from None
    if (a["imgsz"], a["batch"], a["save_period"], a["nms"], a["epoch"]["tam"]) != (640, 16, 1, "False", 50):
        raise ValueError("kilitli eğitim ayarları değiştirilmiş: TRAIN_IMGSZ 640, TRAIN_BATCH 16, TRAIN_SAVE_PERIOD 1, TRAIN_NMS False, EGITIM_EPOCH 50 olmalı")
    if not 2 <= a["epoch"]["pilot"] < a["epoch"]["tam"]:
        raise ValueError("EGITIM_PILOT_EPOCH 2 ile EGITIM_EPOCH arasında olmalı (ilk epoch tahmin dışı)")
    if len(a["siniflar"]) != 2:
        raise ValueError("MODEL_SINIFLAR iki sınıf olmalı")
    for k in ("kume", "cikti_kok", "model", "inf_gpu_model"):
        if os.path.isabs(a[k]):
            raise ValueError(f"{k}: depo köküne göreli yol olmalı ({a[k]})")
    return a


# Küme denetimi ve veri tanımı
def kume_denetle(klasor, beklenen):
    """Kümenin sha256.txt kilidini denetler: dosyanın özeti veri_kumesi.json'daki sha256_listesi_sha256 ile aynı olmalı,
    her dosyanın SHA-256'sı listedekiyle aynı olmalıdır. Bölüm sayıları da denetlenir (görüntü = etiket = beklenen).
    Dönüş: (veri_kumesi.json içeriği ya da None, hata listesi)."""
    hatalar = []
    try:
        with open(os.path.join(klasor, "veri_kumesi.json"), encoding="utf-8") as f:
            uv = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return None, [f"veri_kumesi.json okunamadı: {e}"]
    liste = os.path.join(klasor, "sha256.txt")
    if not os.path.isfile(liste):
        return uv, ["sha256.txt yok"]
    if sha256_dosya(liste) != uv.get("sha256_listesi_sha256"):
        hatalar.append("sha256.txt özeti veri_kumesi.json sha256_listesi_sha256 ile aynı değil")
    satirlar = []
    with open(liste, encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                h, _, y = ln.rstrip("\n").partition("  ")
                satirlar.append((h, y))
    uyusmayan, eksik = [], []
    for h, y in satirlar:
        p = os.path.join(klasor, y)
        if not os.path.isfile(p):
            eksik.append(y)
        elif sha256_dosya(p) != h:
            uyusmayan.append(y)
    if eksik:
        hatalar.append(f"sha256.txt: {len(eksik)} dosya yok (ilk: {eksik[0]})")
    if uyusmayan:
        hatalar.append(f"sha256.txt: {len(uyusmayan)} dosyanın SHA-256'sı uyuşmuyor (ilk: {uyusmayan[0]})")
    listede = {y for _, y in satirlar}
    for b in BOLUMLER:
        n = beklenen[b]
        for alt, uz in (("images", ".png"), ("labels", ".txt")):
            d = os.path.join(klasor, b, alt)
            dosyalar = sorted(f for f in os.listdir(d) if f.endswith(uz)) if os.path.isdir(d) else []
            if len(dosyalar) != n:
                hatalar.append(f"{b}/{alt}: {n} dosya olmalı (bulunan {len(dosyalar)})")
            disarida = [f for f in dosyalar if f"{b}/{alt}/{f}" not in listede]
            if disarida:
                hatalar.append(f"{b}/{alt}: {len(disarida)} dosya sha256.txt kilidinde yok (ilk: {disarida[0]})")
        if (uv.get("bolumler") or {}).get(b, {}).get("kare") != n:
            hatalar.append(f"veri_kumesi.json bolumler.{b}.kare {n} olmalı")
    return uv, hatalar


def veri_yaml_yolu(a):
    return os.path.join(mutlak(a["cikti_kok"]), VERI_ALT, os.path.basename(os.path.normpath(a["kume"])) + ".yaml")


def veri_yaml_metni(a, uv):
    """Ultralytics veri tanımı. Zaman damgası yoktur, aynı küme aynı baytları verir.
    Sınıf adları ve sırası MODEL_SINIFLAR'dan gelir (insan 0, enkaz 1)."""
    sat = ["# Ultralytics veri tanımı: model/egitim/egitim.py veri-yaml üretir; elle değiştirilmez",
           f"# küme: {a['kume']}  sha256_listesi_sha256: {uv['sha256_listesi_sha256']}",
           f"path: {mutlak(a['kume'])}", "train: egitim/images", "val: dogrulama/images", "names:"]
    sat += [f"  {i}: {s}" for i, s in enumerate(a["siniflar"])]
    sat.append(f"sha256_listesi_sha256: {uv['sha256_listesi_sha256']}")
    return "\n".join(sat) + "\n"


def veri_yaml_yaz(a, uv):
    yol = veri_yaml_yolu(a)
    kume = os.path.realpath(mutlak(a["kume"]))
    if os.path.commonpath([os.path.realpath(os.path.dirname(yol)), kume]) == kume:
        raise ValueError("veri tanımı kümenin içine yazılamaz")
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    metin = veri_yaml_metni(a, uv)
    eski = None
    if os.path.isfile(yol):
        with open(yol, encoding="utf-8") as f:
            eski = f.read()
    if eski != metin:
        with open(yol + ".tmp", "w", encoding="utf-8") as f:
            f.write(metin)
        os.replace(yol + ".tmp", yol)
    return yol, sha256_dosya(yol)


# Ön koşullar: gz süreci
def gz_surecleri(proc_kok="/proc"):
    """Çalışan gz sim süreçlerini [(pid, komut satırı)] olarak döndürür. Süreç adı `gz` ise ya da komut satırında
    `gz` (yol adı) öğesini `sim` izliyorsa süreç sayılır."""
    out = []
    try:
        pidler = [p for p in os.listdir(proc_kok) if p.isdigit()]
    except OSError:
        return out
    for p in pidler:
        try:
            with open(os.path.join(proc_kok, p, "cmdline"), "rb") as f:
                arg = [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
            with open(os.path.join(proc_kok, p, "comm"), encoding="utf-8", errors="replace") as f:
                ad = f.read().strip()
        except OSError:
            continue
        gz_sim = any(os.path.basename(x) == "gz" and i + 1 < len(arg) and arg[i + 1] == "sim" for i, x in enumerate(arg))
        if ad == "gz" or gz_sim:
            out.append((int(p), " ".join(arg)[:200]))
    return out


# Eğitim çağrısı
def egitim_argumanlari(a, kip, ad, veri_yaml, workers):
    """model.train() argümanları: hepsi deney.env'den ve açıkça verilir, nms=False varsayılana bırakılmaz."""
    if kip not in KIPLER:
        raise ValueError(f"kip {KIPLER} değerlerinden biri olmalı")
    return {"data": veri_yaml, "epochs": a["epoch"][kip], "batch": a["batch"], "imgsz": a["imgsz"], "nms": a["nms"] == "True", "save": True,
            "save_period": a["save_period"], "seed": a["tohum"], "deterministic": DETERMINISTIC, "workers": workers, "device": 0,
            "project": mutlak(a["cikti_kok"]), "name": ad, "exist_ok": False}


def mozaik_acik(ds):
    """Eğitim veri kümesinin dönüşümlerinde olasılığı sıfırdan büyük bir Mosaic artırımı var mı?
    Ultralytics close_mosaic dönüşümleri mosaic=0 ile yeniden kurar, Mosaic nesnesi kalır ama p = 0 olur."""
    gorulen, yigin = set(), [getattr(ds, "transforms", None)]
    while yigin:
        t = yigin.pop()
        if t is None or id(t) in gorulen:
            continue
        gorulen.add(id(t))
        if type(t).__name__ == "Mosaic":
            if float(getattr(t, "p", 0) or 0) > 0:
                return True
            continue
        alt = getattr(t, "transforms", None)
        if isinstance(alt, (list, tuple)):
            yigin.extend(alt)
        for ad in ("pre_transform",):
            yigin.append(getattr(t, ad, None))
    return False


def train_cagir(model, kw):
    return model.train(**kw)


def _args_yaml_oku(yol):
    import yaml
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _sayi(x, n=3):
    return None if x is None else round(float(x), n)


def _surumler():
    import platform

    import torch
    import ultralytics
    from egitim_ortak import nvsmi
    return {"python": platform.python_version(), "ultralytics": ultralytics.__version__, "torch": torch.__version__, "cuda": torch.version.cuda,
            "surucu": nvsmi("driver_version").splitlines()[0].strip(), "ekran_karti": torch.cuda.get_device_name(0)}


def komut_egit(kip, ad, a=None, gz_bul=gz_surecleri):
    """Eğitim: ön koşullar, küme denetimi, veri tanımı, eğitim ve kayıt. Ön koşul reddedilirse ultralytics ve torch hiç
    yüklenmez."""
    if kip not in KIPLER or not AD_RE.match(ad or "") or ad == VERI_ALT:
        hata(f"kip {KIPLER} ve ad [A-Za-z0-9_-]{{1,64}} olmalı ('{VERI_ALT}' kullanılamaz)")
        return 2
    a = a or ayar()
    gz = gz_bul()
    if gz:
        hata(f"gz sim süreci çalışıyor; eğitim başlamaz (eğitim Gazebo/ana koşularla eşzamanlı yapılmaz): {gz[:3]}")
        return 1
    basari("gz sim süreci yok")
    klasor = os.path.join(mutlak(a["cikti_kok"]), ad)
    if os.path.exists(klasor):
        hata(f"eğitim klasörü zaten var: {goreli(klasor)} (üzerine yazılmaz; başka ad verin)")
        return 1
    kume = mutlak(a["kume"])
    t = time.monotonic()
    uv, hatalar = kume_denetle(kume, a["beklenen"])
    if hatalar:
        for x in hatalar[:20]:
            hata(f"küme {a['kume']}: {x}")
        hata("küme denetimi geçmedi; eğitim başlamaz")
        return 1
    basari(f"küme kilidi ve sayılar: sha256.txt geçerli, egitim {a['beklenen']['egitim']}, dogrulama {a['beklenen']['dogrulama']} görüntü "
           f"({time.monotonic() - t:.1f} s)")
    veri_yaml, veri_yaml_sha = veri_yaml_yaz(a, uv)
    bilgi(f"veri tanımı: {goreli(veri_yaml)} (sha256 {veri_yaml_sha[:12]})")

    os.environ["YOLO_OFFLINE"] = "1"                      # Ultralytics anonim olay göndermez, indirme yapmaz (kitaplık yüklenmeden önce ayarlanmalı)
    os.environ.setdefault("YOLO_AUTOINSTALL", "False")
    import warnings
    warnings.filterwarnings("ignore")
    from egitim_ortak import SurecIzleyici, calisma_isci, dogrulayici_kaydi, gizlilik_durumu
    gizlilik = gizlilik_durumu()
    if gizlilik.pop("sorun"):
        hata(f"Ultralytics çevrim içi/olay gönderimi aktif görünüyor; eğitim başlamaz: {gizlilik}")
        return 1
    basari(f"gizlilik: {gizlilik}")
    import torch
    from ultralytics import YOLO

    model_yol = mutlak(a["model"])
    kayit = {"surum": 1, "tur": "egitim_kaydi", "ad": ad, "kip": kip, "durum": "hata", "hata": None, "baslangic_iso": zaman_iso(), "bitis_iso": None,
             "tohum": a["tohum"], "resume": False, "ayarlar": None, "ultralytics_varsayilanlari": {}, "etkin_ayarlar": {},
             "model_sha256": sha256_dosya(model_yol),
             "veri_kumesi": {"yol": a["kume"], "sha256_listesi_sha256": uv["sha256_listesi_sha256"], "egitim": a["beklenen"]["egitim"],
                             "dogrulama": a["beklenen"]["dogrulama"]},
             "veri_yaml": {"yol": goreli(veri_yaml), "sha256": veri_yaml_sha}, "args_yaml": None, "surumler": _surumler(), "epochlar": [],
             "son_dogrulama": None, "son_agirliklar": {}, "nms_dogrulama": None, "gizlilik": dict(gizlilik, uzak_baglantilar=[]),
             "izleyici": None, "hazirlik_s": None, "toplam_sure_s": None}
    workers = calisma_isci(a["workers_max"], KOK)
    kw = egitim_argumanlari(a, kip, ad, veri_yaml, workers)
    kayit["ayarlar"] = dict(kw, data=goreli(veri_yaml), project=a["cikti_kok"], model=a["model"])
    bilgi(f"eğitim çağrısı: {kayit['ayarlar']}")

    izleyici = SurecIzleyici().basla()
    d = {"t_cagri": 0.0, "t_ep": 0.0, "t_eg": 0.0, "t_v0": 0.0, "val": {}, "trainer": None, "ep": None, "son": None}

    def dur_dis_baglanti():
        if izleyici.uzak:
            raise RuntimeError(f"loopback dışı ağ bağlantısı görüldü: {sorted(izleyici.uzak)}")

    def on_pretrain_routine_start(tr):
        d["trainer"] = tr
        ay = _args_yaml_oku(os.path.join(tr.save_dir, "args.yaml"))
        if ay.get("nms") is not False:
            raise RuntimeError(f"args.yaml nms değeri false değil ({ay.get('nms')!r}); eğitim durduruldu")

    def on_train_start(tr):
        kayit["hazirlik_s"] = _sayi(time.monotonic() - d["t_cagri"])

    def on_train_epoch_start(tr):
        torch.cuda.reset_peak_memory_stats()
        izleyici.sifirla()
        d["t_ep"] = time.monotonic()
        d["ep"] = {"epoch": tr.epoch + 1}

    def on_train_batch_end(tr):
        dur_dis_baglanti()

    def on_train_epoch_end(tr):
        d["t_eg"] = time.monotonic()
        d["ep"].update({"egitim_s": _sayi(d["t_eg"] - d["t_ep"]), "iterasyon": len(tr.train_loader),
                        "mozaik": mozaik_acik(getattr(tr.train_loader, "dataset", None))})

    def on_val_start(v):
        d["t_v0"] = time.monotonic()
        d["val"] = {}
        dogrulayici_kaydi(v, d["val"], n_sekil=1)
        d["val"]["egitim_ici"] = bool(getattr(v, "training", False))

    def on_val_end(v):
        d["val"]["sure_s"] = _sayi(time.monotonic() - d["t_v0"])
        m = getattr(v, "metrics", None)
        ap = {s: None for s in a["siniflar"]}
        try:
            for i, c in enumerate(m.ap_class_index):
                ap[v.names[int(c)]] = _sayi(m.box.ap50[i], 6)
            d["val"]["map50"], d["val"]["map50_95"] = _sayi(m.box.map50, 6), _sayi(m.box.map, 6)
        except (AttributeError, IndexError, KeyError, TypeError):
            d["val"]["map50"] = d["val"]["map50_95"] = None
        d["val"]["ap50"] = ap

    def dogrulayici_ozet(val):
        sek = (val.get("postprocess_girdi_sekilleri") or [None])[0]
        cikti = list(sek[0]) if isinstance(sek, list) and sek and isinstance(sek[0], tuple) else None
        uctan_uca = bool(val.get("postprocess_sirasinda_validator_end2end")) and cikti is not None and len(cikti) == 3 and cikti[2] == 6
        return {"args_nms": val.get("validator_args_nms"), "uctan_uca": uctan_uca, "cikti_sekli": cikti}

    def on_fit_epoch_end(tr):
        val = d["val"]
        if d["ep"] is None:                                   # nihai doğrulama (best.pt, eğitim döngüsü dışında)
            d["son"] = {"agirlik": "weights/best.pt", "sure_s": val.get("sure_s"), "dogrulayici": dogrulayici_ozet(val)}
            return
        e = d["ep"]
        ap = val.get("ap50") or {s: None for s in a["siniflar"]}
        ort = _sayi(sum(ap.values()) / len(ap), 6) if all(x is not None for x in ap.values()) else None
        e.update({"dogrulama_s": val.get("sure_s"), "epoch_s": _sayi(time.monotonic() - d["t_ep"]),
                  "tepe_ayrilan_mib": _sayi(torch.cuda.max_memory_allocated() / 2**20, 1),
                  "tepe_rezerve_mib": _sayi(torch.cuda.max_memory_reserved() / 2**20, 1),
                  "nvidia_smi_tepe_mib": _sayi(izleyici.donem_tepe_mib, 1), "agirlik": f"weights/epoch{tr.epoch}.pt",
                  "metrikler": {"ap50": ap, "ap50_ortalama": ort, "map50": val.get("map50"), "map50_95": val.get("map50_95")},
                  "dogrulayici": dogrulayici_ozet(val)})
        kayit["epochlar"].append(e)
        d["ep"] = None
        if not e["dogrulayici"]["uctan_uca"] or e["dogrulayici"]["args_nms"] is not False:
            raise RuntimeError(f"epoch {e['epoch']}: eğitim içi doğrulama uçtan uca (nms=False) başlıkla çalışmadı: {val}")
        bilgi(f"epoch {e['epoch']}/{kw['epochs']}: eğitim {e['egitim_s']:.1f} s, doğrulama {e['dogrulama_s']:.1f} s, toplam {e['epoch_s']:.1f} s; "
              f"tepe ayrılan {e['tepe_ayrilan_mib']:.0f} MiB, rezerve {e['tepe_rezerve_mib']:.0f} MiB, nvidia-smi {e['nvidia_smi_tepe_mib']:.0f} MiB; "
              f"AP50 {ap}, ortalama {ort}; mozaik {e['mozaik']}")
        dur_dis_baglanti()

    model = YOLO(model_yol)
    for ad_, fn in (("on_pretrain_routine_start", on_pretrain_routine_start), ("on_train_start", on_train_start),
                    ("on_train_epoch_start", on_train_epoch_start), ("on_train_batch_end", on_train_batch_end), ("on_train_epoch_end", on_train_epoch_end),
                    ("on_val_start", on_val_start), ("on_val_end", on_val_end), ("on_fit_epoch_end", on_fit_epoch_end)):
        model.add_callback(ad_, fn)
    d["t_cagri"] = time.monotonic()
    try:
        train_cagir(model, kw)
        kayit["durum"] = "tamamlandi"
    except Exception as ex:  # bellek yetersizliği dahil, kayıt yine yazılır
        kayit["hata"] = f"{type(ex).__name__}: {str(ex)[:400]}"
    kayit["toplam_sure_s"] = _sayi(time.monotonic() - d["t_cagri"])
    time.sleep(1.0)
    izleyici.durdur()
    kayit["gizlilik"]["uzak_baglantilar"] = sorted(izleyici.uzak)
    kayit["izleyici"] = {"yoklama": izleyici.yoklama, "nvidia_smi_ornek": izleyici.ornek, "ag_yoklama": izleyici.ag_yoklama,
                         "son_hata": izleyici.son_hata}
    if izleyici.uzak and kayit["durum"] == "tamamlandi":
        kayit["durum"], kayit["hata"] = "hata", f"loopback dışı ağ bağlantısı görüldü: {sorted(izleyici.uzak)}"
    tr = d["trainer"]
    if tr is None or not os.path.isdir(str(tr.save_dir)):
        hata(f"eğitim klasörü oluşmadı; kayıt yazılamadı: {kayit['hata']}")
        return 1
    klasor = str(tr.save_dir)
    ay = _args_yaml_oku(os.path.join(klasor, "args.yaml"))
    kayit["args_yaml"] = {"yol": "args.yaml", "sha256": sha256_dosya(os.path.join(klasor, "args.yaml")), "nms": ay.get("nms")}
    kayit["ultralytics_varsayilanlari"] = {k: ay.get(k) for k in VARSAYILAN_ANAHTARLAR}
    kayit["etkin_ayarlar"] = {"optimizer": getattr(tr.args, "optimizer", None), "lr0": getattr(tr.args, "lr0", None),
                              "optimizer_sinifi": type(getattr(tr, "optimizer", None)).__name__, "amp": bool(getattr(tr, "amp", False))}
    for e in kayit["epochlar"]:
        p = os.path.join(klasor, e["agirlik"])
        e["agirlik_bayt"], e["agirlik_sha256"] = (os.path.getsize(p), sha256_dosya(p)) if os.path.isfile(p) else (None, None)
    for n in ("last.pt", "best.pt"):
        p = os.path.join(klasor, "weights", n)
        if os.path.isfile(p):
            kayit["son_agirliklar"][n] = {"bayt": os.path.getsize(p), "sha256": sha256_dosya(p)}
    kayit["son_dogrulama"] = d["son"]
    ici = bool(kayit["epochlar"]) and all(e["dogrulayici"]["uctan_uca"] and e["dogrulayici"]["args_nms"] is False for e in kayit["epochlar"])
    kayit["nms_dogrulama"] = {"args_yaml_nms": ay.get("nms"), "egitim_ici_uctan_uca": ici, "dogrulandi": ay.get("nms") is False and ici}
    if kayit["durum"] == "tamamlandi" and len(kayit["epochlar"]) != kw["epochs"]:
        kayit["durum"], kayit["hata"] = "hata", f"{kw['epochs']} epoch beklenirken {len(kayit['epochlar'])} epoch kaydedildi"
    if kayit["durum"] == "tamamlandi" and not kayit["nms_dogrulama"]["dogrulandi"]:
        kayit["durum"], kayit["hata"] = "hata", "nms=False doğrulanamadı"
    kayit["bitis_iso"] = zaman_iso()
    yol = os.path.join(klasor, "egitim_kaydi.json")
    json_yaz(yol, kayit)
    bilgi(f"eğitim kaydı: {goreli(yol)}")
    if kayit["durum"] != "tamamlandi":
        hata(f"eğitim tamamlanmadı: {kayit['hata']}")
        return 1
    basari(f"eğitim tamamlandı: {len(kayit['epochlar'])} epoch, toplam {kayit['toplam_sure_s']:.1f} s; args.yaml nms={ay.get('nms')}, "
           f"eğitim içi doğrulama uçtan uca={ici}")
    return 0


# Özet: EGITIM_EPOCH epoch süre ve disk tahmini
def ozet_hesapla(kayit, hedef_epoch, kayit_sha256, close_mosaic, kayit_adi="egitim_kaydi.json"):
    """Pilot kaydından süre ve disk tahmini yapar. İki rejim vardır: Ultralytics close_mosaic ayarına göre son
    close_mosaic epoch mozaik artırımı kapalı koşar. Süre = (ilk epoch hariç mozaikli epoch ortalaması) × (hedef −
    close_mosaic) + (mozaiksiz epoch ortalaması) × close_mosaic + ilk epoch ısınma farkı (ilk epoch − mozaikli
    ortalama). Sabit ek olarak hazırlık ve nihai doğrulama süresi eklenir. Disk = ortalama epoch ağırlığı × hedef + son
    ağırlıklar (last.pt, best.pt). Pilotun epoch'ları ilk epoch dışında en az bir mozaikli ve en az bir mozaiksiz epoch
    içermelidir. Değerler 3 ondalığa yuvarlanmış sürelerden hesaplanır."""
    ep = kayit["epochlar"]
    if kayit.get("durum") != "tamamlandi" or len(ep) < 3:
        raise ValueError("tahmin için tamamlanmış ve en az 3 epoch'lu eğitim kaydı gerekir")
    if not (isinstance(close_mosaic, int) and not isinstance(close_mosaic, bool) and 0 < close_mosaic < hedef_epoch):
        raise ValueError(f"close_mosaic 1 ile hedef epoch arasında tam sayı olmalı (bulunan {close_mosaic!r})")
    sure = [round(e["epoch_s"], 3) for e in ep]
    mozaik = [bool(e.get("mozaik")) for e in ep]
    beklenen = [True] * (len(ep) - close_mosaic) + [False] * min(close_mosaic, len(ep))
    if mozaik != beklenen:
        raise ValueError(f"epoch mozaik durumu close_mosaic={close_mosaic} ile uyuşmuyor ({mozaik})")
    mz = [x for x, m in zip(sure[1:], mozaik[1:]) if m]
    mzs = [x for x, m in zip(sure, mozaik) if not m]
    if not mz or not mzs:
        raise ValueError(f"pilot ilk epoch dışında en az bir mozaikli ve bir mozaiksiz epoch içermeli (EGITIM_PILOT_EPOCH > close_mosaic + 1; "
                         f"mozaikli {len(mz)}, mozaiksiz {len(mzs)})")
    mz_ort, mzs_ort = sum(mz) / len(mz), sum(mzs) / len(mzs)
    fark = sure[0] - mz_ort
    tahmin_epoch = mz_ort * (hedef_epoch - close_mosaic) + mzs_ort * close_mosaic + fark
    hazirlik = round(kayit.get("hazirlik_s") or 0.0, 3)
    son = round(((kayit.get("son_dogrulama") or {}).get("sure_s")) or 0.0, 3)
    toplam = tahmin_epoch + hazirlik + son
    agirlik = [e["agirlik_bayt"] for e in ep]
    if any(x is None for x in agirlik):
        raise ValueError("eğitim kaydında epoch ağırlık boyutu eksik")
    agirlik_ort = round(sum(agirlik) / len(agirlik))
    son_bayt = sum(x["bayt"] for x in kayit.get("son_agirliklar", {}).values())
    uyari = []
    if len(mz) == 1:
        uyari.append("ilk epoch hariç mozaikli epoch ortalaması tek epoch'a dayanıyor")
    return {"surum": 1, "tur": "egitim_pilot", "ad": kayit["ad"], "egitim_kaydi": kayit_adi, "egitim_kaydi_sha256": kayit_sha256,
            "pilot_epoch": len(ep), "hedef_epoch": hedef_epoch, "close_mosaic": close_mosaic, "epoch_s": sure, "epoch_mozaik": mozaik,
            "ilk_epoch_s": sure[0], "mozaikli_epoch_ort_s": round(mz_ort, 3), "mozaiksiz_epoch_ort_s": round(mzs_ort, 3),
            "ilk_epoch_farki_s": round(fark, 3), "tahmin_epoch_s": round(tahmin_epoch, 3), "hazirlik_s": hazirlik, "son_dogrulama_s": son,
            "tahmin_toplam_s": round(toplam, 3), "tahmin_toplam_saat": round(toplam / 3600, 3),
            "disk": {"epoch_agirlik_bayt_ort": agirlik_ort, "epoch_agirliklari_bayt": agirlik_ort * hedef_epoch, "son_agirliklar_bayt": son_bayt,
                     "toplam_bayt": agirlik_ort * hedef_epoch + son_bayt}, "uyarilar": uyari}


def args_close_mosaic(klasor, kayit):
    """close_mosaic değerini eğitimin kaydettiği args.yaml'dan okur. Dosyanın özeti eğitim kaydındakiyle, değer de
    kayıttaki değerle aynı olmalıdır."""
    yol = os.path.join(klasor, "args.yaml")
    if sha256_dosya(yol) != (kayit.get("args_yaml") or {}).get("sha256"):
        raise ValueError("args.yaml özeti eğitim kaydındakiyle aynı değil")
    with open(yol, encoding="utf-8") as f:
        m = re.search(r"^close_mosaic:\s*(\d+)\s*$", f.read(), re.M)
    if not m:
        raise ValueError("args.yaml içinde close_mosaic yok")
    cm = int(m.group(1))
    if cm != (kayit.get("ultralytics_varsayilanlari") or {}).get("close_mosaic"):
        raise ValueError("args.yaml close_mosaic eğitim kaydındakiyle aynı değil")
    return cm


def komut_ozet(klasor, a=None):
    a = a or ayar()
    yol = os.path.join(klasor, "egitim_kaydi.json")
    with open(yol, encoding="utf-8") as f:
        kayit = json.load(f)
    oz = ozet_hesapla(kayit, a["epoch"]["tam"], sha256_dosya(yol), args_close_mosaic(klasor, kayit))
    cikti = os.path.join(klasor, "egitim_pilot.json")
    json_yaz(cikti, oz)
    bilgi(f"pilot ölçüm kaydı: {goreli(cikti)}")
    cm, n = oz["close_mosaic"], oz["hedef_epoch"]
    basari(f"{n} epoch tahmini: {oz['tahmin_toplam_saat']:.2f} saat ({oz['tahmin_toplam_s']:.0f} s; epoch'lar {oz['tahmin_epoch_s']:.0f} s = mozaikli "
           f"{oz['mozaikli_epoch_ort_s']:.1f} s × {n - cm} + mozaiksiz {oz['mozaiksiz_epoch_ort_s']:.1f} s × {cm} + ilk epoch farkı "
           f"{oz['ilk_epoch_farki_s']:.1f} s; + hazırlık {oz['hazirlik_s']:.0f} s + nihai doğrulama {oz['son_dogrulama_s']:.0f} s); close_mosaic {cm} (args.yaml)")
    basari(f"disk: epoch ağırlığı ort. {oz['disk']['epoch_agirlik_bayt_ort'] / 2**20:.1f} MiB × {n} = "
           f"{oz['disk']['epoch_agirliklari_bayt'] / 2**30:.2f} GiB + son ağırlıklar {oz['disk']['son_agirliklar_bayt'] / 2**20:.1f} MiB = "
           f"{oz['disk']['toplam_bayt'] / 2**30:.2f} GiB")
    for u in oz["uyarilar"]:
        print(f"(!) {u}", flush=True)
    return 0


# Epoch seçimi ve model–veri özet listesi
OZET_LISTESI = os.path.join(KOK, "model", "ozetler", "model-veri-sha256.txt")
SECIM_ADI = "epoch_secimi.json"


def _yapilandirma():
    return SD.Yapilandirma(SD.yapilandirma_yukle(DENEY_ENV))


def _kayit_oku(klasor):
    with open(os.path.join(klasor, "egitim_kaydi.json"), "rb") as f:
        ham = f.read()
    return json.loads(ham.decode("utf-8")), hashlib.sha256(ham).hexdigest()


def json_metni(d):
    """json_yaz ile aynı biçim. Aynı sözlük aynı baytları verir."""
    return json.dumps(d, ensure_ascii=False, indent=1) + "\n"


def metni_yaz(yol, metin):
    """Dosya yoksa yazar ('yazildi'). Aynı baytlarla varsa dokunmaz ('guncel'). Farklıysa üzerine yazmaz
    (ValueError)."""
    b = metin.encode("utf-8")
    if os.path.exists(yol):
        with open(yol, "rb") as f:
            if f.read() == b:
                return "guncel"
        raise ValueError(f"{goreli(yol)} farklı içerikle zaten var; üzerine yazılmaz (bilinçli güncellemek için önce dosyayı kaldırın)")
    gecici = yol + ".tmp"
    with open(gecici, "wb") as f:
        f.write(b)
    os.replace(gecici, yol)
    return "yazildi"


def secim_uret(klasor, a, c):
    """Eğitim kaydından epoch seçer. Kayıt doğrulayıcıdan geçmeli ve önkoşullar sağlanmalıdır: tam kip, tamamlanmış
    eğitim, EGITIM_EPOCH epoch, iki sınıfın AP50 değeri sayı, nms=False doğrulanmış. Seçilen ağırlık dosyası yeniden
    özetlenir ve kayıttaki özetle aynı olmalıdır. Ağırlıklar yeniden değerlendirilmez."""
    kayit, ks = _kayit_oku(klasor)
    hatalar = SD.dogrula_egitim_kaydi(c, kayit)
    if hatalar:
        raise ValueError(f"eğitim kaydı sözleşmeden geçmiyor ({len(hatalar)} hata; ilki: {hatalar[0]})")
    d = SD.epoch_secimi_hesapla(kayit, a["siniflar"], a["epoch"]["tam"], ks)
    yol = os.path.join(klasor, d["secilen"]["agirlik"])
    bulunan = sha256_dosya(yol)
    if bulunan != d["secilen"]["agirlik_sha256"]:
        raise ValueError(f"seçilen ağırlığın özeti kayıttakiyle aynı değil: {d['secilen']['agirlik']} (dosya {bulunan[:12]}…, kayıt "
                         f"{d['secilen']['agirlik_sha256'][:12]}…)")
    hatalar = SD.dogrula_epoch_secimi(c, d, klasor)
    if hatalar:
        raise ValueError(f"epoch seçimi sözleşmeden geçmiyor ({len(hatalar)} hata; ilki: {hatalar[0]})")
    return d


def agirlik_kopyala(kaynak, hedef, beklenen):
    """Seçilen ağırlığı sabit yola kopyalar (bağlantı değil). Hedef aynı özetle varsa dokunmaz ('guncel'), farklı özetle
    ya da bağlantı olarak varsa durur (ValueError). Kopyanın özeti beklenenle aynı olmalıdır."""
    if os.path.islink(hedef) or (os.path.exists(hedef) and not os.path.isfile(hedef)):
        raise ValueError(f"{goreli(hedef)} bağlantı ya da düzenli dosya değil; dokunulmaz")
    if os.path.exists(hedef):
        bulunan = sha256_dosya(hedef)
        if bulunan == beklenen:
            return "guncel"
        raise ValueError(f"{goreli(hedef)} farklı özetle zaten var ({bulunan[:12]}…, beklenen {beklenen[:12]}…); üzerine yazılmaz")
    os.makedirs(os.path.dirname(hedef), exist_ok=True)
    gecici = hedef + ".tmp"
    shutil.copyfile(kaynak, gecici)
    if sha256_dosya(gecici) != beklenen:
        os.remove(gecici)
        raise ValueError(f"kopyanın özeti kaynakla aynı değil: {goreli(hedef)}")
    os.replace(gecici, hedef)
    return "kopyalandi"


def komut_sec(klasor, kopyala=False, a=None, c=None):
    a = a or ayar()
    c = c or _yapilandirma()
    d = secim_uret(klasor, a, c)
    s = d["secilen"]
    durum = metni_yaz(os.path.join(klasor, SECIM_ADI), json_metni(d))
    bilgi(f"epoch seçimi kaydı: {goreli(os.path.join(klasor, SECIM_ADI))} ({'yazıldı' if durum == 'yazildi' else 'zaten güncel, değişmedi'})")
    basari(f"seçilen epoch {s['epoch']} ({s['agirlik']}, SHA-256 {s['agirlik_sha256'][:12]}…): ap50_ortalama {s['ap50_ortalama']} "
           f"({', '.join(f'{k} {v}' for k, v in s['ap50'].items())}); eşit değerde başka epoch: {d['esitler'] or 'yok'}; ağırlık özeti dosyayla aynı")
    bilgi(f"best.pt seçilen ağırlıkla bayt bayt aynı mı: {'evet' if d['best_pt']['secilenle_ayni'] else 'hayır'} (best.pt seçimde kullanılmaz)")
    if kopyala:
        hedef = mutlak(a["inf_gpu_model"])
        if os.path.abspath(hedef) == os.path.abspath(mutlak(a["model"])):
            raise ValueError(f"INF_GPU_MODEL ön eğitimli başlangıç ağırlığını (TRAIN_MODEL) gösteriyor: {a['inf_gpu_model']}; kopya yazılmaz")
        k = agirlik_kopyala(os.path.join(klasor, s["agirlik"]), hedef, s["agirlik_sha256"])
        basari(f"çıkarım ağırlığı (INF_GPU_MODEL) {a['inf_gpu_model']}: {'kopyalandı' if k == 'kopyalandi' else 'zaten aynı özetle var, değişmedi'} "
               f"(SHA-256 {s['agirlik_sha256'][:12]}…)")
    return 0


def ozet_listesi_metni(klasor, a, c, zincir=True):
    """Model–veri özet listesini üretir (sha256sum biçimi, yollar depo köküne göreli, zaman damgası yok). Her dosyanın
    özeti kayıtlarla çapraz denetlenir. Çıkarım ağırlığı (INF_GPU_MODEL) ve kaynağı seçilen ağırlıkla, egitim_kaydi.json
    epoch_secimi'ndeki özetle, args.yaml ve veri yaml'ı eğitim kaydındaki özetle, kümenin sha256.txt'si kayıt ve
    veri_kumesi.json'daki özetle aynı olmalıdır. zincir=True ise kümenin her dosyası sha256.txt ile yeniden
    denetlenir."""
    with open(os.path.join(klasor, SECIM_ADI), encoding="utf-8") as f:
        d = json.load(f)
    hatalar = SD.dogrula_epoch_secimi(c, d, klasor)
    if hatalar:
        raise ValueError(f"{SECIM_ADI} sözleşmeden geçmiyor ({len(hatalar)} hata; ilki: {hatalar[0]})")
    kayit, _ = _kayit_oku(klasor)
    s = d["secilen"]
    # Kayıt, veri kümesi yeniden adlandırılmadan önce yazıldı; listeye kümenin ve veri yaml'ının yeni adlı yolu yazılır.
    kume_yol = SD.egitim_veri_guncel_yol(kayit["veri_kumesi"]["yol"])
    kume = mutlak(kume_yol)
    veri_yaml = mutlak(SD.egitim_veri_guncel_yol(kayit["veri_yaml"]["yol"]))
    liste_sha = kayit["veri_kumesi"]["sha256_listesi_sha256"]
    with open(os.path.join(kume, "veri_kumesi.json"), encoding="utf-8") as f:
        if json.load(f).get("sha256_listesi_sha256") != liste_sha:
            raise ValueError("veri_kumesi.json'daki sha256_listesi_sha256 eğitim kaydındakiyle aynı değil")
    beklenen = {mutlak(a["inf_gpu_model"]): s["agirlik_sha256"], os.path.join(klasor, s["agirlik"]): s["agirlik_sha256"],
                os.path.join(klasor, "egitim_kaydi.json"): d["egitim_kaydi_sha256"], os.path.join(klasor, SECIM_ADI): None,
                os.path.join(klasor, kayit["args_yaml"]["yol"]): kayit["args_yaml"]["sha256"], veri_yaml: kayit["veri_yaml"]["sha256"],
                os.path.join(kume, "sha256.txt"): liste_sha, os.path.join(kume, "veri_kumesi.json"): None}
    satirlar = []
    for yol, bek in beklenen.items():
        oz = sha256_dosya(yol)
        if bek is not None and oz != bek:
            raise ValueError(f"{goreli(yol)} özeti kayıttakiyle aynı değil (dosya {oz[:12]}…, kayıt {bek[:12]}…)")
        satirlar.append(f"{oz}  {goreli(yol)}")
    with open(os.path.join(kume, "sha256.txt"), encoding="utf-8") as f:
        n_dosya = sum(1 for x in f if x.strip())
    if zincir:
        _, kh = kume_denetle(kume, {"egitim": kayit["veri_kumesi"]["egitim"], "dogrulama": kayit["veri_kumesi"]["dogrulama"]})
        if kh:
            raise ValueError(f"küme zinciri bozuk ({len(kh)} hata; ilki: {kh[0]})")
    bas = [
        "# Model ve veri dosyaları SHA-256 özet listesi (model ağırlıkları ve veri listeleri bu özet listesinde tutulur; depoda saklanmayan büyük "
        "dosyalar özetleriyle izlenir). Biçim: sha256sum (özet, iki boşluk, depo köküne göre yol).",
        f"# Üretim ve denetim: python3 model/egitim/egitim.py ozet-listesi {goreli(klasor)} [--check]. Dosyalar depoya girmez (.generated/); bu liste depodadır.",
        f"# Eğitim {d['ad']}: seçilen epoch {s['epoch']} ({s['agirlik']}; ölçüt {d['olcut']}, eşitlikte erken epoch; {SECIM_ADI}). "
        f"Çıkarım ağırlığı INF_GPU_MODEL = {a['inf_gpu_model']} (seçilen ağırlığın kopyası, kaynağıyla aynı özet).",
        f"# Veri kümesi {kume_yol}: {n_dosya} görüntü ve etiket dosyası sha256.txt ile, sha256.txt'nin özeti veri_kumesi.json ile zincirle "
        "kilitlidir (dosyalar tek tek burada yinelenmez).",
        "# Ön eğitimli başlangıç ağırlığı (TRAIN_MODEL) ve B planı CPU ağırlığı model/ozetler/agirlik-sha256.txt içindedir (burada yinelenmez).",
    ]
    return "\n".join(bas + satirlar) + "\n"


def komut_ozet_listesi(klasor, denetle=False, a=None, c=None, liste=OZET_LISTESI, zincir=True):
    a = a or ayar()
    c = c or _yapilandirma()
    metin = ozet_listesi_metni(klasor, a, c, zincir)
    n = sum(1 for x in metin.splitlines() if x and not x.startswith("#"))
    if not denetle:
        durum = metni_yaz(liste, metin)
        basari(f"model–veri özet listesi {goreli(liste)}: {'yazıldı' if durum == 'yazildi' else 'zaten güncel, değişmedi'} ({n} dosya"
               f"{'; küme zinciri yeniden denetlendi' if zincir else ''})")
        return 0
    if not os.path.isfile(liste):
        hata(f"özet listesi yok: {goreli(liste)}")
        return 1
    with open(liste, encoding="utf-8") as f:
        eski = f.read()
    if eski == metin:
        basari(f"model–veri özet listesi doğrulandı: {goreli(liste)} ({n} dosyanın özeti eşleşiyor{'; küme zinciri yeniden denetlendi' if zincir else ''})")
        return 0
    yeni_s = {x.split("  ", 1)[1]: x.split("  ", 1)[0] for x in metin.splitlines() if x and not x.startswith("#")}
    eski_s = {x.split("  ", 1)[1]: x.split("  ", 1)[0] for x in eski.splitlines() if "  " in x and not x.startswith("#")}
    for y in sorted(set(yeni_s) | set(eski_s)):
        if yeni_s.get(y) != eski_s.get(y):
            hata(f"özet farklı ya da eksik/fazla: {y} (listede {(eski_s.get(y) or '-')[:12]}…, dosya {(yeni_s.get(y) or '-')[:12]}…)")
    if yeni_s == eski_s:
        hata("özetler aynı, açıklama satırları farklı")
    return 1


def main(argv):
    try:
        if argv == ["veri-yaml"]:
            a = ayar()
            uv, hatalar = kume_denetle(mutlak(a["kume"]), a["beklenen"])
            if hatalar:
                for x in hatalar[:20]:
                    hata(f"küme {a['kume']}: {x}")
                return 1
            yol, sha = veri_yaml_yaz(a, uv)
            print(goreli(yol), sha)
            return 0
        if argv and argv[0] == "egit" and len(argv) == 5:
            ops = dict(zip(argv[1::2], argv[2::2]))
            if set(ops) == {"--kip", "--ad"}:
                return komut_egit(ops["--kip"], ops["--ad"])
        if len(argv) == 2 and argv[0] == "ozet":
            return komut_ozet(os.path.abspath(argv[1]))
        if argv and argv[0] == "sec" and (len(argv) == 2 or (len(argv) == 3 and argv[2] == "--kopyala")):
            return komut_sec(os.path.abspath(argv[1]), kopyala=len(argv) == 3)
        if argv and argv[0] == "ozet-listesi" and (len(argv) == 2 or (len(argv) == 3 and argv[2] == "--check")):
            return komut_ozet_listesi(os.path.abspath(argv[1]), denetle=len(argv) == 3)
    except (OSError, KeyError, ValueError) as e:
        hata(f"{argv[0]}: {e}")
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
