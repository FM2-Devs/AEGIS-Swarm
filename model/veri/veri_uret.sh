#!/usr/bin/env bash
# veri_uret.sh — eğitim ve doğrulama görüntüsü ve etiketlerini üretir. Her sahne ayrı bir başsız Gazebo oturumunda
# çalışır, görüntü ve etiketleri model/veri/veri_uret.py üretir. Sahne başına 120 görüntü alınır. İrtifa (30 m) ve
# kamera ayarları test koşularıyla aynıdır. Test sahnelerinde kutu üretilmez. Kare seçimi VERI_* anahtarlarıyla
# (yapilandirma/deney.env) ayarlanır. Kullanım: model/veri/veri_uret.sh [--dry-run | --verify | -h] [deneme | uret
# --bolum egitim|dogrulama [--sahne KİMLİK ...] [--cikti KLASÖR]]
#   deneme (öntanımlı)  DENEME_SAHNELER kümesi iki kez bağımsız üretilir (.generated/veri_deneme/<zaman>/a ve b, her
#                       sahne ayrı Gazebo oturumunda). İki üretim `veri_uret.py dogrula` ile doğrulanır ve
#                       `veri_uret.py karsilastir` ile karşılaştırılır. Poz planı ve etiketler bayt eşit olmalıdır,
#                       görüntü piksel farkı yalnız raporlanır.
#   uret                bölümün sahneleri (öntanımlı: bölümün bütün sahneleri, sahne listesi sırasıyla) tek kümeye
#                       üretilir ve doğrulanır. Öntanımlı çıktı .generated/veri/<zaman>/
#   --dry-run           hiçbir süreç başlatmaz, hiçbir dosya yazmaz, ne yapacağını yazar
#   --verify            hafif önkoşul denetimi yapar (araçlar, etiketli sahne modelleri, sahne dosyaları, kamera
#                       ayarları), süreç başlatmaz
# Sahne ve dünya dosyaları .generated/sahneler/<bölüm>/ altındadır (python3 dunya/uretim/sahne_listesi.py uret ile
# üretilir). SHA-256'ları yapilandirma/sahne_listesi.json ile denetlenir.
# Dünya dosyası ana deney koşularıyla aynıdır. Veri kamerası çalışma anında çağrılır. Çıktılar depoya girmez.
# Kurulum betikleri sırasına girmez. Her oturum kendi GZ_PARTITION değerini kullanır. Süreçler `setsid` ile ayrı grupta
# çalışır, sahne bitince SIGTERM ile (3 sn sonra SIGKILL) durdurulur.
set -Eeuo pipefail
# shellcheck source=lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../../kurulum/lib/common.sh"

KOMUT="deneme"
BOLUM=""
CIKTI=""
SAHNELER=()
ARGS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        deneme|uret) KOMUT="$1"; shift ;;
        --bolum) [[ $# -ge 2 ]] || { echo "--bolum değer ister" >&2; exit 2; }; BOLUM="$2"; shift 2 ;;
        --cikti) [[ $# -ge 2 ]] || { echo "--cikti değer ister" >&2; exit 2; }; CIKTI="$2"; shift 2 ;;
        --sahne)
            shift
            while [[ $# -gt 0 && "$1" != -* && "$1" != deneme && "$1" != uret ]]; do SAHNELER+=("$1"); shift; done ;;
        *) ARGS+=("$1"); shift ;;
    esac
done
parse_common_args "${ARGS[@]+"${ARGS[@]}"}"
COMPONENT_NAME="Eğitim/doğrulama görüntüsü ve etiket üretimi"
require_not_root
export LC_NUMERIC=C   # Türkçe yerelde ondalık ayracı virgül olmasın

trap 'exit 130' INT
trap 'exit 143' TERM

DENEY_ENV="$ROOT_DIR/yapilandirma/deney.env"
LISTE="$ROOT_DIR/yapilandirma/sahne_listesi.json"
ENV_SH="$SETUP_DIR/ortam.sh"
VENV_PY="$ROOT_DIR/.venv/bin/python"
VERI="$ROOT_DIR/model/veri/veri_uret.py"
VARLIK="$ROOT_DIR/dunya/uretim/varlik_kur.py"
SAHNE_KOK="$ROOT_DIR/.generated/sahneler"
PX4_BUILD="$ROOT_DIR/third_party/PX4-Autopilot/build/px4_sitl_default"
DENEME_SAHNELER=(S-EGITIM-0001:egitim S-EGITIM-0002:egitim S-DOGRULAMA-0001:dogrulama)   # yalnız eğitim ve doğrulama, test bölümü kullanılamaz
TMP_DIR=""
OUT_DIR=""
PGIDS=()
LAST_PG=""

fail_stop() { log_fail "$1"; component_failed "$COMPONENT_NAME"; exit 1; }

stop_group() { # stop_group <pgid>: önce TERM, 3 sn sonra KILL
    local pg="$1" i
    kill -TERM -- "-$pg" 2>/dev/null || true
    for ((i = 0; i < 30; i++)); do
        kill -0 -- "-$pg" 2>/dev/null || break
        sleep 0.1
    done
    kill -KILL -- "-$pg" 2>/dev/null || true
}
stop_all() {
    local i
    for ((i = ${#PGIDS[@]} - 1; i >= 0; i--)); do stop_group "${PGIDS[$i]}"; done
    PGIDS=()
}
# shellcheck disable=SC2317  # common.sh EXIT tuzağı dolaylı çağırır
exit_hook() {
    [[ "${DRY_RUN:-0}" -eq 0 && "${MODE:-install}" != verify ]] || return 0   # --dry-run ve --verify hiçbir süreç başlatmaz
    stop_all
    if [[ -n "$TMP_DIR" && -d "$TMP_DIR" ]]; then rm -rf "$TMP_DIR"; fi
    TMP_DIR=""
}
start_group() { # start_group <günlük> <komut...>: LAST_PG grup liderini tutar
    local log="$1"; shift
    setsid "$@" > "$log" 2>&1 < /dev/null &
    LAST_PG=$!
    PGIDS+=("$LAST_PG")
}
dump_log() {
    local f="$1" line
    log_info "---- tam çıktı: $f ----"
    while IFS= read -r line; do log_info "  | $line"; done < <(tail -n 40 "$f")
    log_info "---- çıktı sonu ----"
}

# Yapılandırma ve sahne seçimi
[[ -f "$DENEY_ENV" ]] || fail_stop "Yapılandırma yok: $DENEY_ENV"
# shellcheck source=/dev/null
source "$DENEY_ENV"
for v in SIM_WORLD CAM_WIDTH CAM_HEIGHT CAM_HFOV_RAD CAM_RATE_HZ ROTA_IRTIFA_M SAHNE_VARLIK_KOK VERI_KARE_SAHNE; do
    [[ -n "${!v:-}" ]] || fail_stop "$DENEY_ENV içinde $v tanımsız"
done
VARLIK_KOK="$ROOT_DIR/$SAHNE_VARLIK_KOK/modeller"

# bolum_sahneleri <bölüm>: sahne listesindeki bölüm sahnelerini liste sırasıyla yazar
bolum_sahneleri() {
    python3 -I -c 'import json, sys; [print(s["kimlik"]) for s in json.load(open(sys.argv[1], encoding="utf-8"))["sahneler"] if s["bolum"] == sys.argv[2]]' "$LISTE" "$1"
}
SECIM=()   # "kimlik:bölüm"
if [[ "$KOMUT" == deneme ]]; then
    [[ -z "$BOLUM" && -z "$CIKTI" && "${#SAHNELER[@]}" -eq 0 ]] || { echo "deneme --bolum/--sahne/--cikti almaz" >&2; exit 2; }
    SECIM=("${DENEME_SAHNELER[@]}")
else
    case "$BOLUM" in
        egitim|dogrulama) ;;
        test) fail_stop "test bölümü veri üretiminde kullanılamaz (test sahnelerinde kutu üretilmez)" ;;
        *) echo "uret --bolum egitim|dogrulama ister" >&2; exit 2 ;;
    esac
    if [[ "${#SAHNELER[@]}" -eq 0 ]]; then mapfile -t SAHNELER < <(bolum_sahneleri "$BOLUM"); fi
    for s in "${SAHNELER[@]}"; do SECIM+=("$s:$BOLUM"); done
    [[ "${#SECIM[@]}" -gt 0 ]] || fail_stop "$BOLUM bölümünde sahne yok"
fi

# sahne_denetle: seçilen sahnelerin sahne listesinde doğru bölümde olduğunu ve sahne ile dünya SHA-256'larının listeyle
# aynı olduğunu denetler (çıktı: hata satırları)
sahne_denetle() {
    python3 -I - "$LISTE" "$SAHNE_KOK" "${SECIM[@]}" <<'PY'
import hashlib, json, os, sys
liste, kok, secim = sys.argv[1], sys.argv[2], sys.argv[3:]
S = {s["kimlik"]: s for s in json.load(open(liste, encoding="utf-8"))["sahneler"]}
for x in secim:
    k, b = x.split(":")
    s = S.get(k)
    if s is None or s["bolum"] != b or b not in ("egitim", "dogrulama"):
        print(f"{k}: sahne listesinde '{b}' bölümünde değil (yalnız egitim/dogrulama)"); continue
    for uz, alan in ((".json", "sahne_sha256"), (".sdf", "dunya_sha256")):
        yol = os.path.join(kok, b, k + uz)
        if not os.path.isfile(yol):
            print(f"{k}{uz}: yok"); continue
        if hashlib.sha256(open(yol, "rb").read()).hexdigest() != s[alan]:
            print(f"{k}{uz}: SHA-256 sahne listesindekiyle aynı değil")
PY
}

check_prereqs() {
    local c out
    for c in gz python3 setsid timeout; do check "Araç mevcut: $c" command -v "$c"; done
    check "venv Python (.venv)" test -x "$VENV_PY"
    check "PX4 gz_env.sh (rootfs)" test -f "$PX4_BUILD/rootfs/gz_env.sh"
    for c in "$VERI" "$VARLIK" "$LISTE"; do check "Dosya: ${c#"$ROOT_DIR"/}" test -f "$c"; done
    check "gz.transport13, gz.msgs10 (sınır kutusu iletisi), numpy, PIL (venv)" "$VENV_PY" -c \
        'from gz.transport13 import Node; from gz.msgs10.annotated_axis_aligned_2d_box_v_pb2 import AnnotatedAxisAligned2DBox_V; import numpy, PIL'
    check "Kurulu sahne modelleri etiketli ve listeyle aynı (python3 dunya/uretim/varlik_kur.py kur)" python3 "$VARLIK" kontrol
    check "Veri kamerası araç kamerasıyla aynı (python3 model/veri/veri_uret.py kamera)" python3 "$VERI" kamera
    out="$(sahne_denetle 2>&1)" || out="denetim çalışmadı: $out"
    if [[ -z "$out" ]]; then
        log_ok "Sahneler (${#SECIM[@]}): sahne ve dünya dosyası SHA-256'ları sahne listesiyle aynı"
    else
        log_fail "Sahneler: $(tr '\n' ';' <<< "$out") (python3 dunya/uretim/sahne_listesi.py uret)"
    fi
}

print_plan() {
    log_info "[dry-run] komut: $KOMUT; sahneler (${#SECIM[@]}): ${SECIM[*]}"
    if [[ "$KOMUT" == deneme ]]; then
        log_info "[dry-run] çıktılar: .generated/veri_deneme/<zaman>/a ve .../b (iki bağımsız üretim; her sahne ayrı gz sim -s oturumu)"
    else
        log_info "[dry-run] çıktı: ${CIKTI:-.generated/veri/<zaman>}"
    fi
    log_info "[dry-run] her sahne: gz sim -r -s <bölüm>/<kimlik>.sdf (PX4 sunucu yapılandırması, GZ_SIM_RESOURCE_PATH += ${VARLIK_KOK#"$ROOT_DIR"/}); python model/veri/veri_uret.py uret --bolum <bölüm> --sahne <kimlik> --cikti <klasör>; SIGTERM ile kapanış"
    log_info "[dry-run] veri kamerası /world/$SIM_WORLD/create, pozlar /world/$SIM_WORLD/set_pose/blocking; ${CAM_WIDTH}x${CAM_HEIGHT}, HFOV $CAM_HFOV_RAD rad, ${ROTA_IRTIFA_M} m, $CAM_RATE_HZ Hz; sahne başına $VERI_KARE_SAHNE kare"
    log_info "[dry-run] sonunda: veri_uret.py dogrula$([[ "$KOMUT" == deneme ]] && echo " (a, b) + veri_uret.py karsilastir a b (plan ve etiket bayt eşit; görüntü farkı bilgi)")"
    log_info "[dry-run] Hiçbir süreç başlatılmadı, hiçbir dosya yazılmadı"
}

if [[ "$MODE" == "verify" ]]; then
    check_prereqs
    component_finish "$COMPONENT_NAME"
fi
if [[ "$DRY_RUN" -eq 1 ]]; then
    print_plan
    component_finish "$COMPONENT_NAME"
fi

check_prereqs
[[ "$COUNT_FAIL" -eq 0 ]] || fail_stop "Önkoşullar eksik"
TMP_DIR="$(mktemp -d)"
ZAMAN="$(date +%Y%m%d_%H%M%S)"
if [[ "$KOMUT" == deneme ]]; then
    OUT_DIR="$ROOT_DIR/.generated/veri_deneme/$ZAMAN"
else
    OUT_DIR="${CIKTI:-$ROOT_DIR/.generated/veri/$ZAMAN}"
    OUT_DIR="$(realpath -m "$OUT_DIR")"
fi
mkdir -p "$OUT_DIR"
log_info "Çıktılar: ${OUT_DIR#"$ROOT_DIR"/}"

# gz_baslat <ad> <dünya.sdf>: OTURUM_PART ayarlanır, sunucu PX4'ün yapılandırmasıyla (gz_env.sh) başsız başlar
OTURUM_PART=""
gz_baslat() {
    local ad="$1" dunya="$2"
    OTURUM_PART="veri_${ad}_$$"
    # shellcheck disable=SC2016  # tek tırnak bilerek kullanıldı, $1.. alt kabukta açılır
    start_group "$TMP_DIR/$ad.gz.log" env LC_NUMERIC=C GZ_PARTITION="$OTURUM_PART" GZ_IP=127.0.0.1 \
        bash -c '. "$1/rootfs/gz_env.sh"; export GZ_SIM_RESOURCE_PATH="${GZ_SIM_RESOURCE_PATH}:$3"; exec gz sim -r -s -v 4 "$2"' _ "$PX4_BUILD" "$dunya" "$VARLIK_KOK"
}
# gz_bekle: simülasyon saati gelene kadar (en çok 120 sn) bekler ve yükleme süresini YUK_SN'ye yazar
YUK_SN=""
gz_bekle() {
    local i out t_bas
    t_bas="$(date +%s.%N)"
    for ((i = 0; i < 1200; i++)); do
        out="$(GZ_PARTITION="$OTURUM_PART" GZ_IP=127.0.0.1 timeout 3 gz topic -e -t "/world/$SIM_WORLD/clock" -n 1 2>/dev/null || true)"
        if [[ "$out" == *"sec:"* ]]; then
            YUK_SN="$(awk -v a="$t_bas" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b - a}')"
            return 0
        fi
        kill -0 -- "-$LAST_PG" 2>/dev/null || return 1
        sleep 0.1
    done
    return 1
}
# py <ad> <süre> <günlük klasörü> <komut...>: venv Python'unu ortam.sh ile, oturumun bölümünde çalıştırır.
# SONUC, (i) ve (!) satırlarını günlüğe yazar.
py() {
    local ad="$1" tmo="$2" gk="$3" rc=0 line; shift 3
    # shellcheck disable=SC2016  # tek tırnak bilerek kullanıldı, $1 alt kabukta açılır
    env GZ_PARTITION="$OTURUM_PART" GZ_IP=127.0.0.1 timeout -k 3 "$tmo" bash -c 'source "$1"; shift; exec python -W ignore "$@"' _ "$ENV_SH" "$@" > "$TMP_DIR/$ad.py.log" 2>&1 || rc=$?
    while IFS= read -r line; do
        case "$line" in
            "SONUC gecti "*) log_ok "$ad: ${line#SONUC gecti }" ;;
            "SONUC kaldi "*) log_fail "$ad: ${line#SONUC kaldi }" ;;
            "(i) "*) log_info "$ad: ${line#(i) }" ;;
            "(!) "*) log_warn "$ad: ${line#(!) }" ;;
            "(-) "*) log_fail "$ad: ${line#(-) }" ;;
        esac
    done < "$TMP_DIR/$ad.py.log"
    mkdir -p "$gk"
    cp "$TMP_DIR/$ad.py.log" "$gk/$ad.log"
    [[ "$rc" -eq 0 ]] || { log_fail "$ad: Python çıkış kodu $rc"; dump_log "$TMP_DIR/$ad.py.log"; }
    return "$rc"
}
gz_hata_say() { # gz_hata_say <günlük>: [Err] satır sayısını yazar
    local out
    out="$(sed 's/\x1b\[[0-9;]*m//g' "$1" | grep -c '\[Err\]' || true)"
    echo "${out:-0}"
}
# oturum_bitir <ad> <günlük klasörü>: süreçleri durdurur (SIGTERM), günlüğü kopyalar, [Err] sayar
oturum_bitir() {
    local ad="$1" gk="$2" hata
    stop_all
    mkdir -p "$gk"
    cp "$TMP_DIR/$ad.gz.log" "$gk/$ad.gz.log"
    hata="$(gz_hata_say "$TMP_DIR/$ad.gz.log")"
    if [[ "$hata" -eq 0 ]]; then log_ok "$ad: Gazebo günlüğünde hata ([Err]) yok"; else log_fail "$ad: Gazebo günlüğünde $hata hata satırı"; dump_log "$TMP_DIR/$ad.gz.log"; fi
}

# kume_uret <klasör> <etiket>: SECIM'deki her sahne ayrı Gazebo oturumunda klasöre üretilir.
# Bir sahne başarısızsa durulur. Günlükler <klasör>/gunluk/ altına yazılır.
kume_uret() {
    local k="$1" et="$2" x s b t0=$SECONDS gk="$1/gunluk"
    mkdir -p "$k" "$gk"
    for x in "${SECIM[@]}"; do
        s="${x%%:*}"; b="${x##*:}"
        log_info "== $et: $s ($b) =="
        gz_baslat "${et}_$s" "$SAHNE_KOK/$b/$s.sdf"
        if ! gz_bekle; then log_fail "$et $s: dünya yüklenmedi"; dump_log "$TMP_DIR/${et}_$s.gz.log"; stop_all; return 1; fi
        log_info "$s: dünya yüklendi (başlatma → ilk saat iletisi $YUK_SN sn)"
        printf '%s yukleme_sn=%s\n' "$s" "$YUK_SN" >> "$gk/yukleme.txt"
        if ! py "${et}_$s" 1800 "$gk" "$VERI" uret --bolum "$b" --sahne "$s" --cikti "$k"; then
            oturum_bitir "${et}_$s" "$gk"
            return 1
        fi
        oturum_bitir "${et}_$s" "$gk"
    done
    log_info "$et: ${#SECIM[@]} sahne, $((SECONDS - t0)) sn"
}

if [[ "$KOMUT" == deneme ]]; then
    kume_uret "$OUT_DIR/a" a || fail_stop "a üretimi durdu"
    kume_uret "$OUT_DIR/b" b || fail_stop "b üretimi durdu"
    py dogrula_a 600 "$OUT_DIR" "$VERI" dogrula "$OUT_DIR/a" --ozet "$OUT_DIR/ozet_a.json" || true
    py dogrula_b 600 "$OUT_DIR" "$VERI" dogrula "$OUT_DIR/b" --ozet "$OUT_DIR/ozet_b.json" || true
    py karsilastir 600 "$OUT_DIR" "$VERI" karsilastir "$OUT_DIR/a" "$OUT_DIR/b" || true
else
    kume_uret "$OUT_DIR" uret || fail_stop "üretim durdu"
    py dogrula 1800 "$OUT_DIR" "$VERI" dogrula "$OUT_DIR" --ozet "$OUT_DIR/ozet.json" || true
fi

component_finish "$COMPONENT_NAME" "tamamlandı ($KOMUT; ${#SECIM[@]} sahne)"
