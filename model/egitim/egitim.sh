#!/usr/bin/env bash
# egitim.sh — YOLO modelini eğitir: süre pilotu ve tam eğitim. model/egitim/egitim.py için sarmalayıcıdır.
# Eğitim 50 epoch, batch=16, 640 piksel, nms=False, save=True, save_period=1 ayarlarıyla koşar.
# Eğitim ana koşularla eşzamanlı yapılmaz.
# Kullanım: model/egitim/egitim.sh [--dry-run | --verify | -h] [pilot | tam --ad AD]
#   pilot (öntanımlı)  EGITIM_PILOT_EPOCH epoch eğitim yapar (ad: pilot_<zaman>), ardından `egitim.py ozet` ile
#                      EGITIM_EPOCH epoch süre tahmini ve disk ihtiyacını yazar (egitim_pilot.json).
#                      Eğitim ve pilot kayıtları biçim doğrulamasından geçmelidir.
#   tam --ad AD        EGITIM_EPOCH epoch eğitim yapar. <EGITIM_CIKTI_KOK>/AD klasörü önceden varsa başlamaz.
#   --dry-run          hiçbir süreç başlatmaz, hiçbir dosya yazmaz, ne yapacağını yazar
#   --verify           hafif önkoşul denetimi yapar (ekran kartı, venv, model, küme dosyaları, hardware.env), süreç
#                      başlatmaz
# Pilot ile tam eğitim aynı kodu ve aynı ayarları kullanır (yapilandirma/deney.env TRAIN_*, EGITIM_*). Tek fark epoch
# sayısıdır. Başlamadan önce gz sim süreci varsa durur, çünkü eğitim ile Gazebo aynı ekran kartında birlikte
# çalıştırılmaz. Küme kilidi ve sayılar Python tarafında denetlenir. Bittikten sonra kümenin `sha256sum -c` ve
# `veri_uret.py dogrula` sonuçları yeniden alınır (Ultralytics'in yazdığı labels.cache kilidi bozmamalı). Ekran kartında
# ve süreç listesinde artık eğitim süreci kalmamalıdır. Eğitim süreci YOLO_OFFLINE=1 ile `setsid` altında ayrı süreç
# grubunda çalışır. Her çıkışta (hata, Ctrl-C dahil) grup durdurulur. Çıktılar .generated/ altında kalır (depoya
# girmez). Kurulum betikleri sırasına girmez.
set -Eeuo pipefail
# shellcheck source=lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../../kurulum/lib/common.sh"

KOMUT="pilot"
AD=""
ARGS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        pilot|tam) KOMUT="$1"; shift ;;
        --ad) [[ $# -ge 2 ]] || { echo "--ad değer ister" >&2; exit 2; }; AD="$2"; shift 2 ;;
        *) ARGS+=("$1"); shift ;;
    esac
done
parse_common_args "${ARGS[@]+"${ARGS[@]}"}"
COMPONENT_NAME="Model eğitimi ($KOMUT)"
require_not_root
export LC_NUMERIC=C   # Türkçe yerelde ondalık ayracı virgül olmasın

trap 'exit 130' INT
trap 'exit 143' TERM

DENEY_ENV="$ROOT_DIR/yapilandirma/deney.env"
VENV_PY="$ROOT_DIR/.venv/bin/python"
PY_EGITIM="$ROOT_DIR/model/egitim/egitim.py"
PY_DOGRULA="$ROOT_DIR/kosu/yardimci/sozlesme_dogrula.py"
PY_VERI="$ROOT_DIR/model/veri/veri_uret.py"
HW_ENV="$ROOT_DIR/.generated/hardware.env"
PGIDS=()

fail_stop() { log_fail "$1"; component_failed "$COMPONENT_NAME"; exit 1; }

stop_group() { # stop_group <pgid>: önce TERM, 10 sn sonra KILL
    local pg="$1" i
    kill -TERM -- "-$pg" 2>/dev/null || true
    for ((i = 0; i < 100; i++)); do
        kill -0 -- "-$pg" 2>/dev/null || break
        sleep 0.1
    done
    kill -KILL -- "-$pg" 2>/dev/null || true
}
# shellcheck disable=SC2317  # common.sh EXIT tuzağı dolaylı çağırır
exit_hook() {
    [[ "${DRY_RUN:-0}" -eq 0 && "${MODE:-install}" != verify ]] || return 0   # --dry-run ve --verify hiçbir süreç başlatmaz
    local i
    for ((i = ${#PGIDS[@]} - 1; i >= 0; i--)); do stop_group "${PGIDS[$i]}"; done
    PGIDS=()
}

# Yapılandırma
[[ -f "$DENEY_ENV" ]] || fail_stop "Yapılandırma yok: $DENEY_ENV"
# shellcheck source=/dev/null
source "$DENEY_ENV"
for v in TRAIN_MODEL TRAIN_IMGSZ TRAIN_BATCH TRAIN_SAVE_PERIOD TRAIN_NMS TRAIN_WORKERS_MAX EGITIM_EPOCH EGITIM_PILOT_EPOCH EGITIM_TOHUM \
         EGITIM_VERI_KUMESI EGITIM_CIKTI_KOK; do
    [[ -n "${!v:-}" ]] || fail_stop "$DENEY_ENV içinde $v tanımsız"
done
KUME="$ROOT_DIR/$EGITIM_VERI_KUMESI"
CIKTI_KOK="$ROOT_DIR/$EGITIM_CIKTI_KOK"
case "$KOMUT" in
    pilot) [[ -z "$AD" ]] || { echo "pilot kipinde --ad verilmez (ad: pilot_<zaman>)" >&2; exit 2; }
           EPOCH="$EGITIM_PILOT_EPOCH"; AD="pilot_$(date +%Y%m%d_%H%M%S)" ;;
    tam)   [[ -n "$AD" ]] || { echo "tam kipi --ad AD ister" >&2; exit 2; }
           EPOCH="$EGITIM_EPOCH" ;;
esac
[[ "$AD" =~ ^[A-Za-z0-9_-]{1,64}$ && "$AD" != veri ]] || { echo "ad [A-Za-z0-9_-]{1,64} olmalı ('veri' kullanılamaz): $AD" >&2; exit 2; }
KLASOR="$CIKTI_KOK/$AD"
GUNLUK="$CIKTI_KOK/gunluk/$AD.log"

check_prereqs() {
    local c sync
    for c in nvidia-smi setsid sha256sum pgrep; do check "Araç mevcut: $c" command -v "$c"; done
    check "venv Python (.venv)" test -x "$VENV_PY"
    check "Python kodları (egitim.py, sozlesme_dogrula.py, veri_uret.py)" test -f "$PY_EGITIM" -a -f "$PY_DOGRULA" -a -f "$PY_VERI"
    check "Eğitim modeli ($TRAIN_MODEL)" test -f "$ROOT_DIR/$TRAIN_MODEL"
    check "venv: torch CUDA, ultralytics, psutil, yaml" "$VENV_PY" -W ignore -c 'import torch, ultralytics, psutil, yaml; assert torch.cuda.is_available()'
    check ".generated/hardware.env (DataLoader işçi sayısı için)" test -f "$HW_ENV"
    check "Küme: $EGITIM_VERI_KUMESI (veri_kumesi.json, sha256.txt)" test -f "$KUME/veri_kumesi.json" -a -f "$KUME/sha256.txt"
    check "Eğitim ayarları (kilitli değerler, deney.env)" "$VENV_PY" -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import egitim; egitim.ayar()' "$ROOT_DIR/model/egitim"
    sync="$("$VENV_PY" -W ignore -c 'from ultralytics import settings; print(settings["sync"])' 2>/dev/null || echo '?')"
    if [[ "$sync" == "True" ]]; then
        log_warn "Ultralytics ayarında sync=True (anonim olay gönderimi); eğitim süreci YOLO_OFFLINE=1 ile çalışır, ayar dosyasına dokunulmaz"
    else
        log_info "Ultralytics ayarında sync=$sync"
    fi
}

gz_listesi() { # çalışan gz sim süreçlerini satır satır yazar
    pgrep -a -x gz || true
    pgrep -af '[g]z sim' || true
}

print_plan() {
    log_info "[dry-run] kip $KOMUT: $EPOCH epoch, batch $TRAIN_BATCH, imgsz $TRAIN_IMGSZ, nms=$TRAIN_NMS, save_period $TRAIN_SAVE_PERIOD, tohum $EGITIM_TOHUM, model $TRAIN_MODEL"
    log_info "[dry-run] önce: gz sim süreci varsa durur; küme ${EGITIM_VERI_KUMESI} kilidi (sha256.txt) ve sayılar denetlenir; klasör ${KLASOR#"$ROOT_DIR"/} varsa durur"
    log_info "[dry-run] eğitim: setsid env YOLO_OFFLINE=1 $VENV_PY model/egitim/egitim.py egit --kip $KOMUT --ad $AD (günlük ${GUNLUK#"$ROOT_DIR"/})"
    if [[ "$KOMUT" == pilot ]]; then
        log_info "[dry-run] sonra: egitim.py ozet → egitim_pilot.json ($EGITIM_EPOCH epoch süre tahmini, disk ihtiyacı); iki kayıt sozlesme_dogrula.py'den geçmeli"
    else
        log_info "[dry-run] sonra: egitim_kaydi.json sozlesme_dogrula.py'den geçmeli"
    fi
    log_info "[dry-run] sonra: kümede sha256sum -c ve veri_uret.py dogrula; ekran kartında ve süreç listesinde artık eğitim süreci yok"
    log_info "[dry-run] Hiçbir süreç başlatılmadı"
}

if [[ "$MODE" == "verify" ]]; then
    check_prereqs
    component_finish "$COMPONENT_NAME"
fi
if [[ "$DRY_RUN" -eq 1 ]]; then
    print_plan
    component_finish "$COMPONENT_NAME" "dry-run tamamlandı (hiçbir süreç başlatılmadı)"
fi

check_prereqs
[[ "$COUNT_FAIL" -eq 0 ]] || fail_stop "Önkoşullar eksik"
gz="$(gz_listesi)"
[[ -z "$gz" ]] || fail_stop "gz sim süreci çalışıyor; eğitim başlamaz: $(tr '\n' '|' <<< "$gz")"
log_ok "gz sim süreci yok"
[[ ! -e "$KLASOR" ]] || fail_stop "Eğitim klasörü zaten var: ${KLASOR#"$ROOT_DIR"/}"
mkdir -p "$(dirname "$GUNLUK")"
gpu_once="$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | LC_ALL=C sort | tr '\n' ' ' || true)"
log_info "GPU: $(nvidia-smi --query-gpu=name,memory.used,memory.total,driver_version --format=csv,noheader 2>/dev/null | head -1 || true)"
log_info "Eğitim başlıyor: kip $KOMUT, $EPOCH epoch, ad $AD; günlük ${GUNLUK#"$ROOT_DIR"/}"

# Eğitim
rc=0
setsid env LC_NUMERIC=C YOLO_OFFLINE=1 YOLO_AUTOINSTALL=False ROOT_DIR="$ROOT_DIR" \
    "$VENV_PY" -W ignore "$PY_EGITIM" egit --kip "$KOMUT" --ad "$AD" > "$GUNLUK" 2>&1 < /dev/null &
pg=$!
PGIDS+=("$pg")
wait "$pg" || rc=$?
stop_group "$pg"
PGIDS=()
while IFS= read -r line; do
    case "$line" in "(+)"*|"(-)"*|"(i)"*|"(!)"*) log_info "egitim.py | $line" ;; esac
done < "$GUNLUK"
if [[ "$rc" -eq 0 ]]; then log_ok "Eğitim tamamlandı (çıkış 0)"; else log_fail "Eğitim başarısız (çıkış $rc); günlük sonu: $(tail -n 5 "$GUNLUK" | tr '\n' '|')"; fi

# Kayıtlar ve doğrulama
kayit_dogrula() { # kayit_dogrula <dosya>
    local out
    if out="$(python3 -I "$PY_DOGRULA" "$1" 2>&1)"; then
        log_ok "Sözleşme: ${1#"$ROOT_DIR"/} ($(tail -n 1 <<< "$out"))"
    else
        log_fail "Sözleşme: ${1#"$ROOT_DIR"/} geçersiz: $(tr '\n' '|' <<< "$out")"
    fi
}
if [[ -f "$KLASOR/egitim_kaydi.json" ]]; then
    kayit_dogrula "$KLASOR/egitim_kaydi.json"
    if [[ -f "$KLASOR/args.yaml" ]]; then log_info "args.yaml: $(grep -E '^nms:' "$KLASOR/args.yaml" || echo 'nms satırı yok')"; fi
else
    log_fail "Eğitim kaydı yok: ${KLASOR#"$ROOT_DIR"/}/egitim_kaydi.json"
fi
if [[ "$KOMUT" == pilot && "$rc" -eq 0 ]]; then
    if out="$("$VENV_PY" -I "$PY_EGITIM" ozet "$KLASOR" 2>&1)"; then
        while IFS= read -r line; do log_info "ozet | $line"; done <<< "$out"
        kayit_dogrula "$KLASOR/egitim_pilot.json"
    else
        log_fail "Pilot özeti yazılamadı: $(tr '\n' '|' <<< "$out")"
    fi
fi

# Küme bütünlüğü (eğitimden sonra)
if out="$(cd "$KUME" && sha256sum -c --quiet sha256.txt 2>&1)"; then
    log_ok "Küme sha256sum -c: $(wc -l < "$KUME/sha256.txt") dosya, 0 hata"
else
    log_fail "Küme sha256sum -c hatası: $(head -n 5 <<< "$out" | tr '\n' '|')"
fi
if out="$("$VENV_PY" -I "$PY_VERI" dogrula "$KUME" 2>&1)"; then
    log_ok "Küme veri_uret.py dogrula: $(tail -n 1 <<< "$out")"
else
    log_fail "Küme veri_uret.py dogrula: $(grep -E '^\(-\)|^SONUC' <<< "$out" | head -n 5 | tr '\n' '|')"
fi
cache="$(find "$KUME" -maxdepth 2 -name '*.cache' -printf '%P ' 2>/dev/null || true)"
log_info "Kümedeki Ultralytics önbellek dosyaları (kilit dışı): ${cache:-yok}"

# Temizlik denetimi
sleep 1
gpu_sonra="$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | LC_ALL=C sort | tr '\n' ' ' || true)"
if [[ "$gpu_once" == "$gpu_sonra" ]]; then log_ok "Ekran kartında artık süreç yok (compute-apps başlangıçla aynı)"; else log_fail "Ekran kartı süreç listesi değişti: önce='$gpu_once' sonra='$gpu_sonra'"; fi
if pgrep -f '[m]odel/egitim/egitim[.]py egit' >/dev/null; then log_fail "Artık eğitim süreci var"; else log_ok "Artık eğitim süreci yok"; fi

component_finish "$COMPONENT_NAME" "tamamlandı (${KLASOR#"$ROOT_DIR"/})"
