#!/usr/bin/env bash
# 40_python_ortami.sh: .venv oluşturur ve PyTorch (CUDA), Ultralytics, MAVSDK, ONNX Runtime, ONNX (onnxslim ile),
# NumPy ve SciPy paketlerini kurar.
# Sürümler kurulum/surumler/versions.env dosyasındadır. Kilit dosyaları kurulum/surumler/python-requirements.lock.txt
# ve model/ozetler/agirlik-sha256.txt dosyalarıdır.
# Kullanım: kurulum/adimlar/40_python_ortami.sh [--dry-run | --verify | --update-lock | -h]
#   (argümansız)  kurar (sudo gerekmez, yalnız proje içine yazar) ve sonda doğrular. Kuruluysa atlar. Kilit dosyası
#                 varsa bütün pip kurulumları kısıtlayıcıyla (-c kilit) yapılır ve kilit üzerine yazılmaz. Kurulumdan
#                 sonra paket listesi .generated/python-freeze.txt dosyasına yazılır ve kilitle karşılaştırılır
#   --update-lock kilidi bilerek güncellemek için: kısıtlayıcı kullanılmaz, kurulumdan sonra paket listesi kilide
#   yazılır.
#                 Ağırlık özet listesi de mevcut dosyalardan yeniden yazılır
#   --dry-run     hiçbir şey kurmaz ya da değiştirmez, yapacağı komutları yazar
#   --verify      yalnız denetim yapar (ağ ve sudo gerektirmez): sürümler, CUDA, sm_120, YOLO çıkarımı, mavsdk_server,
#                 onnxruntime ve scipy. Ultralytics'i çağıran doğrulama süreci YOLO_OFFLINE=1 ile çalışır, anonim olay
#                 gönderilmez
# Ağırlıklar (kurulum ağ gerektirir, doğrulama gerektirmez): yapilandirma/deney.env içindeki TRAIN_MODEL (ön eğitimli
# YOLO26L, eğitimin başlangıç modeli), INF_CPU_MODEL (CPU arka ucu modeli) ve CPU arka ucunun ONNX dosyası ISCI_CPU_ONNX
# yoksa indirilir ya da aktarılır. .pt dosyalarının SHA-256 özeti model/ozetler/agirlik-sha256.txt ile doğrulanır ve
# uyuşmazlık (-) olarak yazılır. ONNX aktarımı bayt bayt aynı çıkmaz, bu yüzden ONNX dosyasının özeti listeye girmez.
# Listede kaynak .pt özeti ve aktarım ayarları tutulur. --verify ONNX dosyasının varlığını ve geçerli şemasını denetler.
# Deney çıkarımında kullanılan eğitilmiş model INF_GPU_MODEL indirilemez ve kurulumda temin edilmez. Özeti
# model/ozetler/model-veri-sha256.txt dosyasındadır. --verify o listedeki dosyaları denetler. Dosya bu makinede yoksa
# (!) uyarısı, varsa ve özeti farklıysa (-) yazar.
set -Eeuo pipefail
# shellcheck source=lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"
# --update-lock bu betiğe özgü bayraktır, ortak ayrıştırıcıya geçmeden ayrılır.
UPDATE_LOCK=0
ARGS=()
for a in "$@"; do
    if [[ "$a" == "--update-lock" ]]; then UPDATE_LOCK=1; else ARGS+=("$a"); fi
done
parse_common_args "${ARGS[@]+"${ARGS[@]}"}"
if [[ "$UPDATE_LOCK" -eq 1 && "$MODE" == "verify" ]]; then echo "--update-lock ile --verify birlikte kullanılamaz" >&2; exit 2; fi
COMPONENT_NAME="Python ortamı"
require_not_root
load_versions

VENV="$ROOT_DIR/.venv"
PY="$VENV/bin/python"
LOCK_FILE="$SETUP_DIR/surumler/python-requirements.lock.txt"
FREEZE_FILE="$GENERATED_DIR/python-freeze.txt"
# Ağırlıkların adı ve yeri yalnız yapilandirma/deney.env dosyasından okunur (TRAIN_MODEL, INF_CPU_MODEL, ISCI_CPU_ONNX).
# DENEY_ENV ve AGIRLIK_LISTESI ortam değişkenleri, asıl dosyalara dokunmadan deneme yapmak için yapılandırmayı ve
# listeyi yalnız o çağrı için değiştirir.
DENEY_DOSYASI="${DENEY_ENV:-$ROOT_DIR/yapilandirma/deney.env}"
# shellcheck source=/dev/null
source "$DENEY_DOSYASI"
GPU_PT="$ROOT_DIR/$TRAIN_MODEL"   # ön eğitimli YOLO26L (indirilebilir). Eğitilmiş INF_GPU_MODEL ayrıca izlenir (MODEL_VERI_LISTESI)
CPU_PT="$ROOT_DIR/$INF_CPU_MODEL"
MODELS_DIR="$(dirname "$GPU_PT")"
MODEL_NAME="$(basename "$GPU_PT")"
WEIGHT_LOCK="${AGIRLIK_LISTESI:-$ROOT_DIR/model/ozetler/agirlik-sha256.txt}"
MODEL_VERI_LISTESI="${MODEL_VERI_LISTESI:-$ROOT_DIR/model/ozetler/model-veri-sha256.txt}"
TORCH_FULL="${TORCH_VERSION}+${TORCH_CUDA_TAG}"
TV_FULL="${TORCHVISION_VERSION}+${TORCH_CUDA_TAG}"
TORCH_INDEX="https://download.pytorch.org/whl/${TORCH_CUDA_TAG}"
START=$SECONDS

pkg_version() { # <paket>: venv içindeki sürüm (yoksa boş)
    [[ -x "$PY" ]] || return 0
    "$PY" -m pip show "$1" 2>/dev/null | sed -n 's/^Version: //p' || true
}

want_installed() { # <paket> <sürüm>: kurulu sürüm istenenle aynı mı
    [[ "$(pkg_version "$1")" == "$2" ]]
}

# Kilit varsa ve --update-lock verilmediyse bütün pip install komutlarına -c eklenir, böylece dolaylı bağımlılıklar da
# kilitten gelir.
CONSTRAINT=()
if [[ -f "$LOCK_FILE" && "$UPDATE_LOCK" -eq 0 ]]; then CONSTRAINT=(-c "$LOCK_FILE"); fi

# --- Ağırlıklar ---------------------------------------------------------------
rel_yol() { printf '%s' "${1#"$ROOT_DIR"/}"; }

lock_sha() { # <göreli_yol>: listedeki özet (yoksa boş). # ile başlayan satırlar açıklamadır
    [[ -f "$WEIGHT_LOCK" ]] || return 0
    awk -v p="$1" '$0 !~ /^#/ && $2 == p {print $1; exit}' "$WEIGHT_LOCK"
}

weight_check() { # <pt_yolu>: dosyanın varlığını ve SHA-256 özetini listeyle denetler
    local f="$1" rel got want
    rel="$(rel_yol "$f")"
    if [[ ! -f "$f" ]]; then log_fail "Ağırlık yok: $rel (kurulum: ./kurulum/adimlar/40_python_ortami.sh)"; return 0; fi
    got="$(sha256sum "$f" | cut -d' ' -f1)"
    want="$(lock_sha "$rel")"
    if [[ -z "$want" ]]; then
        log_fail "Ağırlık özet listesinde yok: $rel (${WEIGHT_LOCK#"$ROOT_DIR"/}; özet $got)"
    elif [[ "$got" == "$want" ]]; then
        log_ok "Ağırlık SHA-256 listeyle uyuşuyor: $rel (${got:0:16}…)"
    else
        log_fail "Ağırlık SHA-256 UYUŞMUYOR: $rel (bulunan ${got:0:16}…, listede ${want:0:16}…): dosya bozuk ya da kaynak değişmiş"
    fi
}

model_veri_check() { # model ve veri özet listesi: dosya yoksa (!) uyarısı, özet farklıysa (-) yazar
    local rel="${MODEL_VERI_LISTESI#"$ROOT_DIR"/}" want path got n_ok=0 n_yok=0
    if [[ ! -f "$MODEL_VERI_LISTESI" ]]; then log_warn "Model–veri özet listesi yok: $rel (python3 model/egitim/egitim.py ozet-listesi <eğitim klasörü>)"; return 0; fi
    while read -r want path; do
        [[ -z "$want" || "$want" == \#* ]] && continue
        if [[ ! -f "$ROOT_DIR/$path" ]]; then
            log_warn "Model–veri listesindeki dosya bu makinede yok: $path (eğitim çıktısı; listedeki özetle getirilip denetlenir)"
            n_yok=$((n_yok + 1)); continue
        fi
        got="$(sha256sum "$ROOT_DIR/$path" | cut -d' ' -f1)"
        if [[ "$got" == "$want" ]]; then n_ok=$((n_ok + 1)); else log_fail "Model–veri SHA-256 UYUŞMUYOR: $path (bulunan ${got:0:16}…, listede ${want:0:16}…)"; fi
    done < "$MODEL_VERI_LISTESI"
    if [[ "$n_ok" -gt 0 ]]; then log_ok "Model–veri özet listesi: $n_ok dosyanın SHA-256'sı eşleşiyor ($rel; yok: $n_yok)"; fi
    log_info "Çıkarım ağırlığı INF_GPU_MODEL=$INF_GPU_MODEL (eğitilmiş model; kurulumda indirilmez, özet listesi: $rel)"
}

weight_fetch() { # <pt_yolu>: yoksa indirir (YOLO_OFFLINE=1 ile anonim olay gönderilmez), sonra özeti listeyle karşılaştırır
    local f="$1" rel
    rel="$(rel_yol "$f")"
    if [[ -f "$f" ]]; then
        log_ok "Ağırlık zaten var: $rel"
    elif [[ "$DRY_RUN" -eq 1 ]]; then
        log_info "[dry-run] (cd $(rel_yol "$(dirname "$f")") && YOLO_OFFLINE=1 $PY -c \"from ultralytics import YOLO; YOLO('$(basename "$f")')\")"
        return 0
    else
        mkdir -p "$(dirname "$f")"
        run "Ağırlık indiriliyor ($(basename "$f"))" bash -c 'cd "$1" && YOLO_OFFLINE=1 "$2" -c "from ultralytics import YOLO; YOLO(\"$3\")"' _ "$(dirname "$f")" "$PY" "$(basename "$f")"
    fi
    if [[ "$DRY_RUN" -eq 0 ]]; then weight_check "$f"; fi
}

weights_install() {
    weight_fetch "$GPU_PT"
    weight_fetch "$CPU_PT"
    if [[ "$DRY_RUN" -eq 0 && ( ! -f "$WEIGHT_LOCK" || "$UPDATE_LOCK" -eq 1 ) ]]; then weights_write_lock; fi
}

weights_write_lock() { # özet listesini mevcut dosyalardan yazar (yalnız liste yoksa ya da --update-lock ile)
    local f tmp="$WEIGHT_LOCK.tmp"
    [[ -f "$GPU_PT" && -f "$CPU_PT" ]] || { log_warn "Ağırlıklardan biri yok: özet listesi yazılmadı"; return 0; }
    {
        echo "# Model ağırlıkları SHA-256 listesi (kaynak: Ultralytics indirme; takım kuralı: ağırlıklar depoya girmez, özetle izlenir). Biçim: sha256sum (özet, iki boşluk, proje köküne göre yol)."
        echo "# Yalnız bilinçli güncellenir: ./kurulum/adimlar/40_python_ortami.sh --update-lock"
        (cd "$ROOT_DIR" && sha256sum -- "$(rel_yol "$GPU_PT")" "$(rel_yol "$CPU_PT")")
    } > "$tmp"
    mv "$tmp" "$WEIGHT_LOCK"
    log_ok "Ağırlık özet listesi yazıldı: ${WEIGHT_LOCK#"$ROOT_DIR"/}"
}

# --- Kurulum -----------------------------------------------------------------
install_component() {
    # 1) venv
    if [[ -x "$PY" ]]; then
        log_ok "venv zaten var: $VENV"
    elif python3 -c "import ensurepip" >/dev/null 2>&1; then
        run "venv oluşturuluyor" python3 -m venv --system-site-packages "$VENV"
    elif [[ "$DRY_RUN" -eq 1 ]]; then
        log_warn "python3-venv (ensurepip) yok: gerçek modda durulur; önce 05_temel_paketler.sh çalıştırılmalı"
        log_info "[dry-run] python3 -m venv --system-site-packages $VENV"
    else
        log_fail "python3-venv (ensurepip) yok: önce 05_temel_paketler.sh (python3-venv) çalıştırılmalı"
        component_failed "$COMPONENT_NAME"
        exit 1
    fi

    # 2) PyTorch ve torchvision (CUDA sürümleri)
    if want_installed torch "$TORCH_FULL" && want_installed torchvision "$TV_FULL"; then
        log_ok "torch $TORCH_FULL ve torchvision $TV_FULL zaten kurulu"
    else
        run "PyTorch kuruluyor ($TORCH_FULL)" "$PY" -m pip install --disable-pip-version-check --no-input \
            "${CONSTRAINT[@]}" --index-url "$TORCH_INDEX" "torch==$TORCH_FULL" "torchvision==$TV_FULL"
    fi

    # 3) PyPI paketleri (sabit sürümler). Yalnız sürümü uyuşmayan ya da eksik olanlar kurulur (aşağı sürüme geçiş
    #    dahil). torch ve ultralytics gibi doğru sürümdeki paketler yeniden kurulmaz.
    local spec pkg want
    local -a todo=()
    for spec in "ultralytics==$ULTRALYTICS_VERSION" "mavsdk==$MAVSDK_VERSION" "onnxruntime==$ONNXRUNTIME_VERSION" \
                "onnx==$ONNX_VERSION" "onnxslim==$ONNXSLIM_VERSION" "numpy==$NUMPY_VERSION" "scipy==$SCIPY_VERSION"; do
        pkg="${spec%%==*}"; want="${spec#*==}"
        if want_installed "$pkg" "$want"; then
            log_ok "$pkg $want zaten kurulu"
        else
            log_info "$pkg: kurulu '$(pkg_version "$pkg")', istenen '$want'"
            todo+=("$spec")
        fi
    done
    if [[ "${#todo[@]}" -gt 0 ]]; then
        run "PyPI paketleri kuruluyor: ${todo[*]}" "$PY" -m pip install --disable-pip-version-check --no-input "${CONSTRAINT[@]}" "${todo[@]}"
    fi

    # 4) Kilit dosyası: depodaki kilit üzerine yazılmaz (yalnız ilk üretimde ya da --update-lock ile).
    #    Kurulumdan sonra paket listesi .generated/ altına yazılır ve kilitle karşılaştırılır.
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_info "[dry-run] $PY -m pip freeze --local > ${FREEZE_FILE#"$ROOT_DIR"/}; kilitle karşılaştırılır"
        if [[ ! -f "$LOCK_FILE" || "$UPDATE_LOCK" -eq 1 ]]; then log_info "[dry-run] freeze → ${LOCK_FILE#"$ROOT_DIR"/} (kilit yok veya --update-lock)"; fi
    else
        freeze_pkgs "$PY" "$FREEZE_FILE"
        if [[ ! -f "$LOCK_FILE" || "$UPDATE_LOCK" -eq 1 ]]; then
            mkdir -p "$(dirname "$LOCK_FILE")"
            cp "$FREEZE_FILE" "$LOCK_FILE.tmp"; mv "$LOCK_FILE.tmp" "$LOCK_FILE"
            log_ok "Kilit dosyası yazıldı: ${LOCK_FILE#"$ROOT_DIR"/} ($(wc -l < "$LOCK_FILE") paket)"
        else
            lock_report "venv" "$LOCK_FILE" "$FREEZE_FILE"
        fi
    fi

    # 5) Ön eğitimli ağırlıklar (bir kez): GPU yolu (.pt), CPU arka ucu (.pt) ve CPU arka ucunun NMS'siz ONNX dosyası.
    #    .pt özetleri listeyle doğrulanır
    weights_install
}

# --- Doğrulama ---------------------------------------------------------------
read -r -d '' PY_VERIFY <<'PYCODE' || true
import os, sys, time, subprocess
import importlib.metadata as md

def out(kind, msg):
    print(f"{kind} {msg}", flush=True)

def section(fn):
    try:
        fn()
    except Exception as e:  # her bölüm bağımsız; biri düşse de diğerleri çalışır
        out("FAIL", f"{fn.__name__}: {type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}")

E = os.environ
expected = [
    ("torch", f"{E['TORCH_VERSION']}+{E['TORCH_CUDA_TAG']}"),
    ("torchvision", f"{E['TORCHVISION_VERSION']}+{E['TORCH_CUDA_TAG']}"),
    ("ultralytics", E["ULTRALYTICS_VERSION"]),
    ("mavsdk", E["MAVSDK_VERSION"]),
    ("onnxruntime", E["ONNXRUNTIME_VERSION"]),
    ("onnx", E["ONNX_VERSION"]),
    ("onnxslim", E["ONNXSLIM_VERSION"]),
    ("numpy", E["NUMPY_VERSION"]),
    ("scipy", E["SCIPY_VERSION"]),
]

def versions():
    for name, want in expected:
        try:
            got = md.version(name)
        except md.PackageNotFoundError:
            got = None
        if got == want:
            out("OK", f"{name} {got} (beklenen)")
        else:
            out("FAIL", f"{name} sürümü {want} olmalı; bulunan: {got}")

def info_versions():
    for name in ("grpcio", "protobuf", "aiogrpc"):
        try:
            out("INFO", f"{name} {md.version(name)}")
        except md.PackageNotFoundError:
            out("INFO", f"{name} kurulu değil")

def cuda():
    import torch
    out("INFO", f"torch {torch.__version__}, torch CUDA {torch.version.cuda}")
    if not torch.cuda.is_available():
        out("FAIL", "torch.cuda.is_available() yanlış")
        return
    out("OK", "torch.cuda.is_available() doğru")
    name = torch.cuda.get_device_name(0)
    smi = E.get("NVSMI_GPU", "")
    if smi and name == smi:
        out("OK", f"GPU adı nvidia-smi ile aynı: {name}")
    else:
        out("FAIL", f"GPU adı uyuşmuyor: torch='{name}' nvidia-smi='{smi}'")
    cap = torch.cuda.get_device_capability(0)
    if cap == (12, 0):
        out("OK", f"get_device_capability() = {cap}")
    else:
        out("WARN", f"get_device_capability() = {cap} (RTX 50 serisi için (12, 0) beklenir)")
    arch = torch.cuda.get_arch_list()
    out("INFO", f"get_arch_list() = {arch}")
    if "sm_120" in arch or "compute_120" in arch:
        out("OK", "arch listesinde sm_120/compute_120 var")
    else:
        out("FAIL", "arch listesinde sm_120/compute_120 yok")
    g = torch.Generator().manual_seed(0)
    a = torch.randn(512, 512, generator=g)
    b = torch.randn(512, 512, generator=g)
    gpu = (a.cuda() @ b.cuda()).cpu()
    cpu = a @ b
    if torch.allclose(gpu, cpu, rtol=1e-3, atol=1e-3):
        out("OK", f"GPU matris çarpımı CPU ile uyuşuyor (en büyük fark {float((gpu - cpu).abs().max()):.2e})")
    else:
        out("FAIL", f"GPU matris çarpımı CPU ile uyuşmuyor (en büyük fark {float((gpu - cpu).abs().max()):.2e})")

def yolo():
    import numpy as np
    from ultralytics import YOLO
    out("OK", "from ultralytics import YOLO")
    # Gizlilik: bu süreç YOLO_OFFLINE=1 ile çalışır. Ultralytics anonim olay göndermemeli (settings sync=True olsa bile)
    import ultralytics.utils as U
    from ultralytics.utils.events import events
    if not U.ONLINE and not events.enabled:
        out("OK", f"Ultralytics çevrimdışı: YOLO_OFFLINE={os.environ.get('YOLO_OFFLINE')} ONLINE={U.ONLINE} olay gönderimi aktif={events.enabled} (settings sync={U.SETTINGS['sync']})")
    else:
        out("FAIL", f"Ultralytics çevrimdışı DEĞİL: ONLINE={U.ONLINE} olay gönderimi aktif={events.enabled}")
        return
    path = os.path.join(E["MODELS_DIR"], E["MODEL_NAME"])
    if not os.path.isfile(path):
        out("WARN", f"ağırlık dosyası yok ({path}); çıkarım denetimi atlandı (kur modunda indirilir)")
        return
    model = YOLO(path)
    out("OK", f"{E['MODEL_NAME']} yüklendi")
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)  # 640x480 RGB (yükseklik 480, genişlik 640)
    kw = dict(imgsz=640, conf=0.25, nms=False, device=0, batch=1, half=False, verbose=False)
    res = model.predict(img, **kw)
    ok = isinstance(res, list) and len(res) == 1 and hasattr(res[0], "boxes") and res[0].boxes.xyxy.shape[-1] == 4
    if not ok:
        out("FAIL", "predict çıktı biçimi beklenen değil")
        return
    out("OK", f"predict çalıştı; çıktı biçimi uygun ({len(res[0].boxes)} kutu)")
    import torch
    for _ in range(30):  # ısınma
        model.predict(img, **kw)
    torch.cuda.synchronize()
    n = 30
    t0 = time.perf_counter()
    for _ in range(n):
        model.predict(img, **kw)
    torch.cuda.synchronize()
    ms = (time.perf_counter() - t0) / n * 1000.0
    fps = 1000.0 / ms
    with open(os.path.join(E["GENERATED_DIR"], "gpu_hizi.txt"), "w") as f:
        f.write(f"model={E['MODEL_NAME']} imgsz=640 batch=1 half=False nms=False\n")
        f.write(f"gpu={torch.cuda.get_device_name(0)} torch={torch.__version__}\n")
        f.write(f"isinma=30 olcum={n}\n")
        f.write(f"ortalama_cikarim_ms={ms:.2f}\nfps={fps:.1f}\n")
        f.write("not=Tek süreç, boşta GPU; gerçek koşul (3 işçi + Gazebo) ayrı bir ölçümde belirlenecek.\n")
    out("INFO", f"çıkarım (30 ısınma + {n} ölçüm): ortalama {ms:.2f} ms/kare, {fps:.1f} FPS (yalnız bilgi)")

def _free_port(kind):
    import socket
    s = socket.socket(socket.AF_INET, kind)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port

def _heartbeat(seq):
    # Asgari MAVLink v2 HEARTBEAT (sysid 1, compid 1), crc_extra = 50
    import struct
    payload = struct.pack("<IBBBBB", 0, 2, 3, 0, 4, 3)
    body = bytes([9, 0, 0, seq & 0xFF, 1, 1, 0, 0, 0]) + payload
    c = 0xFFFF
    for b in body + bytes([50]):
        t = b ^ (c & 0xFF)
        t = (t ^ (t << 4)) & 0xFF
        c = ((c >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF
    return b"\xfd" + body + struct.pack("<H", c)

def mavsdk_server():
    import mavsdk, socket
    exe = os.path.join(os.path.dirname(mavsdk.__file__), "bin", "mavsdk_server")
    if not os.access(exe, os.X_OK):
        out("FAIL", f"mavsdk_server yok veya çalıştırılabilir değil: {exe}")
        return
    out("OK", "mavsdk_server ikilisi var ve çalıştırılabilir")
    r = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=30)
    if r.returncode == 0 and "-p" in r.stdout:
        out("OK", "mavsdk_server --help çalışıyor")
    else:
        out("FAIL", f"mavsdk_server --help beklenmeyen sonuç (çıkış kodu {r.returncode})")
        return
    # Duman testi (PX4 yok): `-p <gRPC portu> udpin://127.0.0.1:<udp>`. gRPC portu bir MAVLink
    # sistemi keşfedilince açılır, bu yüzden sahte HEARTBEAT gönderilir.
    gport = _free_port(socket.SOCK_STREAM)
    uport = _free_port(socket.SOCK_DGRAM)
    p = subprocess.Popen([exe, "-p", str(gport), "udpin://127.0.0.1:%d" % uport],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t0 = time.time()
        up = False
        seq = 0
        while time.time() - t0 < 4 and not up:
            if p.poll() is not None:
                break
            udp.sendto(_heartbeat(seq), ("127.0.0.1", uport)); seq += 1
            time.sleep(0.25)
            c = socket.socket()
            c.settimeout(0.2)
            try:
                c.connect(("127.0.0.1", gport)); up = True
            except OSError:
                pass
            c.close()
        udp.close()
        if up:
            out("OK", f"mavsdk_server duman testi: gRPC portu 127.0.0.1:{gport} dinliyor ({time.time() - t0:.1f} sn)")
        else:
            out("FAIL", f"mavsdk_server duman testi: gRPC portu {gport} açılmadı (süreç çıkış kodu: {p.poll()})")
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill(); p.wait()
    out("OK" if p.poll() is not None else "FAIL", "mavsdk_server süreci temizlendi")

def numerics():
    import numpy as np
    import onnx
    import onnxruntime as ort
    from scipy.optimize import linear_sum_assignment
    out("OK", f"import onnx {onnx.__version__} (ONNX dışa aktarımı için)")
    prov = ort.get_available_providers()
    if "CPUExecutionProvider" in prov:
        out("OK", f"onnxruntime sağlayıcıları: {prov}")
    else:
        out("FAIL", f"onnxruntime CPUExecutionProvider yok: {prov}")
    cost = np.array([[4, 1, 3], [2, 0, 5], [3, 2, 2]])
    r, c = linear_sum_assignment(cost)
    if list(c) == [1, 0, 2] and int(cost[r, c].sum()) == 5:
        out("OK", "scipy linear_sum_assignment beklenen atamayı verdi")
    else:
        out("FAIL", f"scipy linear_sum_assignment beklenmeyen sonuç: {list(c)}")

for fn in (versions, info_versions, cuda, yolo, mavsdk_server, numerics):
    section(fn)
PYCODE

verify_component() {
    if [[ ! -x "$PY" ]]; then
        log_fail "venv yok: $VENV"
        return 0
    fi
    log_ok "venv var: $VENV"
    local pyver
    pyver="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    if [[ "$pyver" == "$PYTHON_REQUIRED" ]]; then log_ok "venv Python sürümü: $pyver"; else log_fail "venv Python sürümü $PYTHON_REQUIRED olmalı; bulunan: $pyver"; fi
    check "pip check temiz" "$PY" -m pip check
    if [[ ! -f "$WEIGHT_LOCK" ]]; then log_fail "Ağırlık özet listesi yok: ${WEIGHT_LOCK#"$ROOT_DIR"/}"; fi
    weight_check "$GPU_PT"
    weight_check "$CPU_PT"
    model_veri_check
    freeze_pkgs "$PY" "$FREEZE_FILE"
    lock_report "venv" "$LOCK_FILE" "$FREEZE_FILE"

    local smi_name="" line
    if have_cmd nvidia-smi; then smi_name="$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | sed -n 1p || true)"; fi
    mkdir -p "$MODELS_DIR"
    local prev=""
    while IFS= read -r line; do
        if [[ "$line" == "$prev" ]]; then continue; fi   # yinelenen (ör. Ultralytics) uyarılar bir kez yazılır
        prev="$line"
        case "$line" in
            "OK "*)   log_ok "${line#OK }" ;;
            "FAIL "*) log_fail "${line#FAIL }" ;;
            "WARN "*) log_warn "${line#WARN }" ;;
            "INFO "*) log_info "${line#INFO }" ;;
            *)        log_info "  $line" ;;
        esac
    done < <(YOLO_OFFLINE=1 TORCH_VERSION="$TORCH_VERSION" TORCH_CUDA_TAG="$TORCH_CUDA_TAG" TORCHVISION_VERSION="$TORCHVISION_VERSION" \
             ULTRALYTICS_VERSION="$ULTRALYTICS_VERSION" MAVSDK_VERSION="$MAVSDK_VERSION" \
             ONNXRUNTIME_VERSION="$ONNXRUNTIME_VERSION" ONNX_VERSION="$ONNX_VERSION" ONNXSLIM_VERSION="$ONNXSLIM_VERSION" NUMPY_VERSION="$NUMPY_VERSION" SCIPY_VERSION="$SCIPY_VERSION" \
             NVSMI_GPU="$smi_name" MODELS_DIR="$MODELS_DIR" MODEL_NAME="$MODEL_NAME" GENERATED_DIR="$GENERATED_DIR" \
             "$PY" -c "$PY_VERIFY" 2>>"$LOG_FILE")
}

if [[ "$MODE" == "install" ]]; then
    install_component
fi
if [[ "$MODE" == "verify" || "$DRY_RUN" -eq 0 ]]; then
    verify_component
fi
log_info "Geçen süre: $((SECONDS - START)) sn"
component_finish "$COMPONENT_NAME"
