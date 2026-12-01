#!/usr/bin/env bash
# kosu.sh: koşu başlatır, durdurur, durumunu gösterir ya da temizler. Koşu: başsız Gazebo sunucusu, N PX4 SITL örneği, koşu klasörü ve üst veri.
# Kullanım: kosu/kosu.sh [--dry-run] baslat [--arac N] [--yer-istasyonu var|yok] [--mimari ucta|merkezi] [--sahne
# KIMLIK|sahne.json] | durdur | durum | temizle | bekle [--sure-sn S]
#   baslat    Yeni koşu klasörü (.generated/kosular/<koşu kimliği>/) açar. Gazebo sunucusunu, sonra N PX4 örneğini ayrı
#             süreç gruplarında (setsid) başlatır. Hazır olmazsa başlattıklarını geri alır. Başarılı olursa koşu arka
#             planda yaşar. Başka gz sim, ruby, px4, mavsdk_server süreci ya da bitmemiş koşu varsa reddeder.
#             --yer-istasyonu verilmezse yalnız Gazebo ve PX4 başlar. var: ardından yer istasyonu görev koordinatörü
#             (python -m swarm_gcs.gorev_koordinatoru) ve N araç süreci (arac_<k>, python -m swarm_vehicle.arac k)
#             başlar (kurulum/ortam.sh, GZ_IP=127.0.0.1, kendi SWARM_BIND_ADDR'leri). yok: araç süreçleri başlar,
#             koordinatör başlamaz (deneme koordinatörüyle yapılan olumsuz testler için). Günlükler koşu klasöründedir.
#             --mimari (öntanımlı ucta, değerler KOSU_MIMARILER): koşu modu. kosu.json'daki mimari_modu alanına yazılır,
#             araç ve yer istasyonu süreçlerine MIMARI_MODU ile verilir. merkezi modda araçta çıkarım işçisi başlamaz,
#             araç başına TCP görüntü kanalı yer istasyonuna gider ve çıkarım orada yapılır (yalnız --yer-istasyonu var
#             ile). --sahne: sahne kimliği (.generated/sahneler/<bölüm>/ altında aranır) ya da sahne .json yolu. Gazebo
#             sunucusu sahnenin dünya dosyasıyla (yanındaki .sdf, dünya adı SIM_WORLD) başlar.
#             kosu/yardimci/kosu_sahne.py önce (--dry-run'da da) sahnenin doğrulayıcıdan geçtiğini (kalkış alanı dahil),
#             dünya dosyasının sahneden yeniden üretilenle bayt bayt aynı olduğunu ve dünya adının SIM_WORLD olduğunu
#             denetler. Biri tutmazsa koşu başlamaz. Verilmezse PX4'ün SIM_WORLD dünyası yüklenir. kosu.json'a
#             sahne_kimligi, sahne_sha256, dunya_sha256 yazılır. CPU eşlemesi (ISCI_CPU_SABITLE=1, cpu_esleme.py plan):
#             araç k'nın işçi kümesi topolojinin k. çekirdek kümesidir. Diğer küme, izinli CPU'lardan işçi CPU'ları
#             çıkarılarak bulunur. Kurulamazsa koşu başlamaz. Başlatılan her süreç grubu taskset ile diğer kümeye
#             bağlanır, işçiler kendi çiftlerine geçer (KOSU_CPU_IZINLI). Bütün süreçler ayaktayken gerçek kümeler
#             kayit/cpu_esleme.json'a yazılır. Plan iki modda aynıdır.
#   durdur    Önce araç süreçlerini ve yer istasyonunu, sonra MAVSDK_GRPC_PORTS üzerinde dinleyen yetim mavsdk_server
#             süreçlerini, sonra PX4'leri ve en son Gazebo'yu SIGTERM ile kapatır. KOSU_KAPANIS_SN dolarsa SIGKILL
#             uygular ve kosu.json'a "zorla_kapatildi" yazar. Yetim sunucular kosu.json süreç listesine
#             "mavsdk_server_<gRPC portu>" adıyla yazılır.
#   bekle     Yer istasyonu çıkana dek bekler (--sure-sn S: en çok S sn, öntanımlı GCS_UST_SN + KOSU_BEKLE_PAYI_SN) ve
#             onun çıkış kodunu döndürür. 0 tamam, 1 zaman aşımı ya da hata, 124 bekleme süresi doldu, 3 koordinatör
#             çıkış kodu yazmadan öldü.
#   durum     Yaşayan koşuyu, süreçleri ve dinleyen portları gösterir. Ölü süreç varsa (-) yazar ve 1 ile çıkar.
#   temizle   Yarım kalmış koşunun yalnız bu betiğin başlattığı süreç gruplarını ve yetim mavsdk_server'ları kapatır.
#             Klasörü silmez, "yarida_kaldi" yazar.
# Kimlik, port, başlangıç pozu, dünya ve model yalnız yapilandirma/deney.env'den okunur. Bekleme süreleri KOSU_*
# anahtarlarıdır. Aynı adlı ortam değişkeni yapılandırmayı yalnız o çağrı için geçersiz kılar (test için). GCS_UST_SN ve
# ZAMAN_ASIMI_H_SN için de aynı kural geçerlidir. sudo gerekmez.
set -Eeuo pipefail
# shellcheck source=../kurulum/lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../kurulum/lib/common.sh"
# shellcheck source=../kurulum/lib/derleme.sh
source "$SETUP_DIR/lib/derleme.sh"

usage() { sed -n '2,28p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

ALT=""
ARAC_ARG=""
YER_IST=""
MIMARI_ARG=""
SAHNE_ARG=""
BEKLE_SN=""
# shellcheck disable=SC2034  # common.sh (component_done) okur
MODE="install"
DRY_RUN=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        baslat|durdur|durum|temizle|bekle) [[ -z "$ALT" ]] || { echo "Yalnız bir alt komut verilebilir" >&2; exit 2; }; ALT="$1" ;;
        --arac) [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || { echo "--arac için sayı gerekli" >&2; exit 2; }; ARAC_ARG="$2"; shift ;;
        --yer-istasyonu) [[ $# -ge 2 && "$2" =~ ^(var|yok)$ ]] || { echo "--yer-istasyonu için var|yok gerekli" >&2; exit 2; }; YER_IST="$2"; shift ;;
        --mimari) [[ $# -ge 2 && "$2" =~ ^[a-z]+$ ]] || { echo "--mimari için ucta|merkezi gerekli" >&2; exit 2; }; MIMARI_ARG="$2"; shift ;;
        --sahne) [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || { echo "--sahne için sahne kimliği ya da sahne .json yolu gerekli" >&2; exit 2; }; SAHNE_ARG="$2"; shift ;;
        --sure-sn) [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || { echo "--sure-sn için sayı gerekli" >&2; exit 2; }; BEKLE_SN="$2"; shift ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Bilinmeyen argüman: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done
[[ -n "$ALT" ]] || { usage >&2; exit 2; }
[[ -z "$ARAC_ARG" || "$ALT" == baslat ]] || { echo "--arac yalnız baslat ile kullanılır" >&2; exit 2; }
[[ -z "$YER_IST" || "$ALT" == baslat ]] || { echo "--yer-istasyonu yalnız baslat ile kullanılır" >&2; exit 2; }
[[ -z "$MIMARI_ARG" || "$ALT" == baslat ]] || { echo "--mimari yalnız baslat ile kullanılır" >&2; exit 2; }
[[ -z "$SAHNE_ARG" || "$ALT" == baslat ]] || { echo "--sahne yalnız baslat ile kullanılır" >&2; exit 2; }
[[ -z "$BEKLE_SN" || "$ALT" == bekle ]] || { echo "--sure-sn yalnız bekle ile kullanılır" >&2; exit 2; }
COMPONENT_NAME="Koşu: $ALT"
require_not_root
load_versions
# Ondalık ayracı nokta olsun (tr_TR yerel ayarı virgül kullanır).
export LC_NUMERIC=C

trap 'exit 130' INT
trap 'exit 143' TERM

DENEY_ENV="${DENEY_ENV:-$ROOT_DIR/yapilandirma/deney.env}"
HELPER="$ROOT_DIR/kosu/yardimci/kosu_ustveri.py"
CPU_ESLEME="$ROOT_DIR/kosu/yardimci/cpu_esleme.py"
SAHNE_DENETLE="$ROOT_DIR/kosu/yardimci/kosu_sahne.py"
PX4_BUILD="$ROOT_DIR/third_party/PX4-Autopilot/build/px4_sitl_default"
PX4_BIN="$PX4_BUILD/bin/px4"
# gz sim seçenekleri: hemen başlat, yalnız sunucu (grafik arayüz yok), ayrıntı düzeyi 2.
# Aynı dizi kosu.json esitlik_ayarlari'na yazılır.
GZ_SUNUCU_SECENEKLERI=(-r -s -v 2)
YAYIM_SRC="$ROOT_DIR/suru/yayim_damga"
YAYIM_BUILD="$GENERATED_DIR/yayim_damga/build"
KAMERA_URET="$ROOT_DIR/model/veri/kamera_uret.py"
ENV_SH="$SETUP_DIR/ortam.sh"
KOSU_KOK="$GENERATED_DIR/kosular"
AKTIF="$KOSU_KOK/aktif"

fail_stop() { log_fail "$1"; component_failed "$COMPONENT_NAME"; exit 1; }

# --- Yapılandırma (ortamda verilmiş KOSU_* değerleri korunur) ---
for v in KOSU_ARAC_SAYISI KOSU_GZ_HAZIR_SN KOSU_PX4_HAZIR_SN KOSU_KAPANIS_SN; do
    if [[ -n "${!v+x}" ]]; then declare "ONCEKI_$v=${!v}"; fi
done
[[ -f "$DENEY_ENV" ]] || fail_stop "Yapılandırma yok: $DENEY_ENV"
# Test için geçersiz kılma: yapılandırmayı yalnız o çağrı için ezer, yer istasyonu süreci bu ortamla başlar.
GCS_UST_ONCEKI="${GCS_UST_SN:-}"
# Zaman aşımı H için de aynı kural (yalnız test).
H_ONCEKI="${ZAMAN_ASIMI_H_SN:-}"
# shellcheck source=/dev/null
source "$DENEY_ENV"
if [[ -n "$GCS_UST_ONCEKI" ]]; then export GCS_UST_SN="$GCS_UST_ONCEKI"; fi
if [[ -n "$H_ONCEKI" ]]; then export ZAMAN_ASIMI_H_SN="$H_ONCEKI"; fi
for v in KOSU_ARAC_SAYISI KOSU_GZ_HAZIR_SN KOSU_PX4_HAZIR_SN KOSU_KAPANIS_SN; do
    o="ONCEKI_$v"
    if [[ -n "${!o+x}" ]]; then declare "$v=${!o}"; fi
    [[ -n "${!v:-}" && "${!v}" =~ ^[0-9]+$ ]] || fail_stop "$DENEY_ENV içinde $v tanımsız ya da sayı değil"
done
for v in UAV_SYS_IDS UAV_START_POSES MAVSDK_GRPC_PORTS SIM_WORLD SIM_MODEL CAM_RATE_HZ ISCI_CPU_SABITLE ISCI_HAZIR_SN SAHNE_VARLIK_KOK GCS_UST_SN ZAMAN_ASIMI_H_SN; do
    [[ -n "${!v:-}" ]] || fail_stop "$DENEY_ENV içinde $v tanımsız"
done
for v in KOSU_YI_HAZIR_SN KOSU_ARAC_HAZIR_SN KOSU_BEKLE_PAYI_SN KOSU_ARAC_BITIS_SN; do
    [[ -n "${!v:-}" && "${!v}" =~ ^[0-9]+$ ]] || fail_stop "$DENEY_ENV içinde $v tanımsız ya da sayı değil"
done
# Sahne varlıkları (varlik_kur.py kur ile kurulur): model kökü Gazebo kaynak yoluna eklenir, çünkü sahne dünyaları
# model://sahne_* kullanır.
SAHNE_MODELLERI="$ROOT_DIR/$SAHNE_VARLIK_KOK/modeller"
read -r -a SYS_IDS <<< "$UAV_SYS_IDS"
read -r -a POSES <<< "$UAV_START_POSES"
read -r -a GRPC_PORTS <<< "$MAVSDK_GRPC_PORTS"
N_MAKS="${#SYS_IDS[@]}"
[[ "${#POSES[@]}" -eq "$N_MAKS" ]] || fail_stop "UAV_START_POSES ile UAV_SYS_IDS aynı uzunlukta olmalı"
N_ARAC="${ARAC_ARG:-$KOSU_ARAC_SAYISI}"
MIMARI="${MIMARI_ARG:-ucta}"
if [[ "$ALT" == baslat ]]; then
    [[ " $KOSU_MIMARILER " == *" $MIMARI "* ]] || fail_stop "Mimari '$MIMARI' geçersiz; KOSU_MIMARILER: $KOSU_MIMARILER"
    [[ "$MIMARI" != merkezi || "$YER_IST" == var ]] || fail_stop "--mimari merkezi yalnız --yer-istasyonu var ile kullanılır (çıkarım yer istasyonunda yapılır)"
fi
if [[ "$ALT" == baslat ]]; then
    [[ "$N_ARAC" -ge 1 && "$N_ARAC" -le "$N_MAKS" ]] || fail_stop "Araç sayısı 1..$N_MAKS olmalı (verilen: $N_ARAC)"
fi

# --- Süreç grubu yardımcıları ---
# Bu çağrıda başlatılan gruplar (baslat geri alma için).
GRUP_AD=()
GRUP_ID=()
# cpu_plan_kur doldurur (ISCI_CPU_SABITLE=1): kosu.sh'ın başlattığı bütün süreçlerin CPU kümesi (taskset -c biçimi).
CPU_DIGER=""
# Koşunun izinli CPU'ları. Araç ve yer istasyonu süreçlerine KOSU_CPU_IZINLI ile verilir, işçi kendi çiftine bu kümeden
# geçer.
CPU_IZINLI=""

# Komutu yeni bir süreç grubunda başlatır. Argümanlar: ad, günlük dosyası, komut. LAST_PG grup lideri olur (pid = pgid).
start_group() {
    local ad="$1" log="$2"; shift 2
    if [[ -n "$CPU_DIGER" ]]; then
        # taskset exec eder, pid ve grup değişmez. Çocuklar ve iş parçacıkları kümeyi miras alır.
        setsid taskset -c "$CPU_DIGER" "$@" > "$log" 2>&1 < /dev/null &
    else
        setsid "$@" > "$log" 2>&1 < /dev/null &
    fi
    LAST_PG=$!
    local pg="" k
    # setsid() çağrısı fork'tan hemen sonra tamamlanmamış olabilir.
    for ((k = 0; k < 20; k++)); do
        pg="$(ps -o pgid= -p "$LAST_PG" 2>/dev/null | tr -d ' ' || true)"
        [[ "$pg" == "$LAST_PG" ]] && break
        sleep 0.05
    done
    GRUP_AD+=("$ad"); GRUP_ID+=("$LAST_PG")
    [[ "$pg" == "$LAST_PG" ]] || { log_fail "$ad: süreç grubu lideri olmadı (pid $LAST_PG, pgid '$pg')"; return 1; }
    python3 -I "$HELPER" surec-ekle "$KOSU_DIR/kosu.json" "$ad" "$LAST_PG" "$LAST_PG"
}

# Süreç grubunda yaşayan süreç var mı.
group_alive() { kill -0 -- "-$1" 2>/dev/null; }

# Grubu SIGTERM ile kapatır, süre dolarsa SIGKILL uygular. Argümanlar: pgid, bekleme sn. Dönüş: 0 kendiliğinden kapandı,
# 3 SIGKILL gerekti.
stop_group() {
    local pg="$1" sn="$2" i rc=0
    group_alive "$pg" || return 0
    kill -TERM -- "-$pg" 2>/dev/null || true
    for ((i = 0; i < sn * 10; i++)); do
        group_alive "$pg" || return 0
        sleep 0.1
    done
    if group_alive "$pg"; then
        kill -KILL -- "-$pg" 2>/dev/null || true
        rc=3
        for ((i = 0; i < 50; i++)); do group_alive "$pg" || break; sleep 0.1; done
    fi
    return "$rc"
}

# Günlükte ERE desenini arar. Argümanlar: dosya, desen, sn, pgid. Grup ölürse erken 1 döner.
wait_for_log() {
    local f="$1" re="$2" secs="$3" pg="$4" i out
    for ((i = 0; i < secs * 10; i++)); do
        # grep -q ile pipefail birlikte kullanılmaz, çıktı önce değişkene alınır.
        out="$(cat "$f" 2>/dev/null || true)"
        if [[ "$out" =~ $re ]]; then return 0; fi
        group_alive "$pg" || return 1
        sleep 0.1
    done
    return 1
}

# Günlük dosyasının tamamını log satırları olarak basar.
dump_log() {
    local f="$1" line
    log_info "---- tam çıktı: ${f#"$ROOT_DIR"/} ----"
    while IFS= read -r line; do log_info "  | $line"; done < "$f"
    log_info "---- çıktı sonu ----"
}

# Simülasyon saatini (sn) basar. Argüman: GZ_PARTITION. Okunamazsa boş basar.
gz_saat_sn() {
    GZ_PARTITION="$1" GZ_IP=127.0.0.1 timeout 5 gz topic -e -t "/world/$SIM_WORLD/clock" -n 1 2>/dev/null \
        | awk '/sim *\{/ {f=1} f && /sec:/ {print $2; exit}' || true
}

# Başlatılmış gz sim, ruby, px4 ve mavsdk_server süreçlerini satır satır basar.
diger_surecler() {
    local c
    for c in gz ruby px4 mavsdk_server; do pgrep -a -x "$c" || true; done
    pgrep -af '[g]z sim' || true
}

# Verilen pid'in dinleyen UDP/TCP soketlerini basar.
dinleyen_portlar() {
    ss -H -l -n -u -t -p 2>/dev/null | awk -v p="pid=$1," 'index($0, p) {print $1, $5}' | LC_ALL=C sort -u | tr '\n' ';' || true
}

# Verilen başlangıç zamanından (ns) bu yana geçen gerçek süreyi (sn) basar.
sure_sn() { awk -v a="$1" -v b="$(date +%s%N)" 'BEGIN {printf "%.1f", (b - a) / 1e9}'; }

# Aktif koşunun kimliğini basar.
aktif_kosu() { if [[ -f "$AKTIF" ]]; then cat "$AKTIF"; fi; }

# Bu koşu için araç modelini (PX4 modellerine dokunmadan) ve Gazebo sunucu yapılandırmasını (PX4'ün yapılandırması +
# damga bileşeni) üretir.
uretim_hazirla() {
    local kd="$1" px4_cfg onek ud="$1/uretim" kimlikler
    # shellcheck disable=SC2016  # tek tırnak bilerek: $1 alt kabukta açılır
    px4_cfg="$(bash -c '. "$1/rootfs/gz_env.sh" >/dev/null 2>&1; printf "%s" "$PX4_GZ_SERVER_CONFIG"' _ "$PX4_BUILD")"
    [[ -f "$px4_cfg" ]] || { log_fail "PX4 sunucu yapılandırması bulunamadı: $px4_cfg"; return 1; }
    mkdir -p "$ud/modeller"
    python3 -I "$KAMERA_URET" model "$ud/modeller" > /dev/null || { log_fail "araç modeli üretilemedi"; return 1; }
    onek="${SIM_MODEL#gz_}_"
    kimlikler="${SYS_IDS[*]}"
    # PX4'ün yapılandırmasındaki bütün eklentiler korunur (fizik, sensörler, IMU, köprü eklentileri...). Damga bileşeni
    # sona eklenir.
    awk -v ek="    <plugin entity_name=\"*\" entity_type=\"world\" filename=\"libYayimDamga.so\" name=\"yayim::YayimDamga\">
      <cikti_yolu>$kd/kayit/gazebo_damga.jsonl</cikti_yolu><hz>$CAM_RATE_HZ</hz><model_onek>$onek</model_onek><arac_kimlikleri>$kimlikler</arac_kimlikleri>
    </plugin>" '/<\/plugins>/ {print ek} {print}' "$px4_cfg" > "$ud/server.config"
    grep -c '<plugin ' "$ud/server.config" > /dev/null || return 1
}

# --- baslat ---
KOSU_DIR=""
BASLAT_BASLADI=0
BASLAT_TAMAM=0

# baslat tamamlanmadan çıkılırsa (hata, Ctrl-C) başlatılanları geri alır.
exit_hook() {
    [[ "$ALT" == baslat && "$BASLAT_BASLADI" -eq 1 && "$BASLAT_TAMAM" -eq 0 ]] || return 0
    local i
    for ((i = ${#GRUP_ID[@]} - 1; i >= 0; i--)); do stop_group "${GRUP_ID[$i]}" 3 || true; done
    if [[ -n "$KOSU_DIR" && -f "$KOSU_DIR/kosu.json" ]]; then python3 -I "$HELPER" bitir "$KOSU_DIR/kosu.json" yarida_kaldi || true; fi
    rm -f "$AKTIF"
}

# --sahne verildiyse sahneyi çözer ve denetler (kosu_sahne.py). SAHNE_KIMLIK, SAHNE_JSON ve DUNYA_SDF dolar. Dosya
# yazmaz.
SAHNE_KIMLIK=""; SAHNE_JSON=""; DUNYA_SDF=""
sahne_hazirla() {
    local out hata satir rc=0
    [[ -n "$SAHNE_ARG" ]] || return 0
    hata="$(mktemp)"
    out="$(python3 -I "$SAHNE_DENETLE" denetle "$SAHNE_ARG" --yapilandirma "$DENEY_ENV" 2>"$hata")" || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        log_fail "Sahne reddedildi ($SAHNE_ARG; çıkış $rc); koşu başlatılmaz:"
        while IFS= read -r satir; do log_info "  | $satir"; done < "$hata"
        rm -f "$hata"
        component_failed "$COMPONENT_NAME"; exit 1
    fi
    rm -f "$hata"
    { read -r SAHNE_KIMLIK; read -r SAHNE_JSON; read -r DUNYA_SDF; } <<< "$out"
    [[ -n "$SAHNE_KIMLIK" && -f "$SAHNE_JSON" && -f "$DUNYA_SDF" ]] || fail_stop "Sahne denetimi beklenen çıktıyı vermedi"
    log_ok "Sahne $SAHNE_KIMLIK denetlendi: sahne doğrulayıcıdan geçti (kalkış alanı dahil), dünya dosyası sahneden yeniden üretilenle bayt eşit, dünya adı $SIM_WORLD (${DUNYA_SDF#"$ROOT_DIR"/})"
}

# CPU planını (cpu_esleme.py plan) kurar. CPU_DIGER ve CPU_IZINLI dolar. Kurulamazsa açık hata verir, sessiz yedek
# yoktur.
cpu_plan_kur() {
    local out hata satir rc=0 isci=()
    hata="$(mktemp)"
    out="$(python3 -I "$CPU_ESLEME" plan --arac "$N_ARAC" --yapilandirma "$DENEY_ENV" 2>"$hata")" || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        log_fail "CPU planı kurulamadı; koşu başlatılmaz:"
        while IFS= read -r satir; do log_info "  | $satir"; done < "$hata"
        rm -f "$hata"
        component_failed "$COMPONENT_NAME"; exit 1
    fi
    rm -f "$hata"
    while IFS='=' read -r k v; do
        case "$k" in
            izinli) CPU_IZINLI="$v" ;;
            diger) CPU_DIGER="$v" ;;
            isci_*) isci+=("araç ${k#isci_} → CPU $v") ;;
        esac
    done <<< "$out"
    if [[ "$ISCI_CPU_SABITLE" == 1 ]]; then
        [[ -n "$CPU_DIGER" && -n "$CPU_IZINLI" && "${#isci[@]}" -eq "$N_ARAC" ]] || fail_stop "CPU planı beklenen çıktıyı vermedi"
        log_ok "CPU planı: işçiler ${isci[*]}; diğer süreçler CPU $CPU_DIGER (izinli $CPU_IZINLI; çalışma anında topolojiden)"
    else
        log_info "CPU sabitleme kapalı (ISCI_CPU_SABITLE=0): süreçler kümeye bağlanmaz; kayıtta 'sabitleme kapalı'"
    fi
}

komut_baslat() {
    local i part id derece pg out
    sahne_hazirla
    cpu_plan_kur
    if [[ "$DRY_RUN" -eq 1 ]]; then
        if [[ -n "$SAHNE_KIMLIK" ]]; then
            log_info "[dry-run] koşu klasörü: ${KOSU_KOK#"$ROOT_DIR"/}/<koşu kimliği>/ ; GZ_PARTITION koşu kimliğinden; sahne $SAHNE_KIMLIK, dünya dosyası ${DUNYA_SDF#"$ROOT_DIR"/} (dünya adı $SIM_WORLD), model $SIM_MODEL (başsız); kosu.json sahne_kimligi, sahne_sha256, dunya_sha256"
        else
            log_info "[dry-run] koşu klasörü: ${KOSU_KOK#"$ROOT_DIR"/}/<koşu kimliği>/ ; GZ_PARTITION koşu kimliğinden; dünya $SIM_WORLD (PX4 dünya klasörü; sahne yok, sahne_kimligi null), model $SIM_MODEL (başsız)"
        fi
        log_info "[dry-run] önce reddedilir: başka gz sim/ruby/px4/mavsdk_server süreci ya da bitmemiş koşu varsa"
        log_info "[dry-run] süreçler başlamadan önce proje derlenir (colcon: ${PROJE_PAKETLERI[*]}; değişiklik yoksa hızlı); derleme başarısızsa koşu başlamaz; derlenen kaynağın SHA-256 özeti kosu.json'a kaynak_sha256 olarak yazılır (dry-run'da derlenmez/yazılmaz)"
        log_info "[dry-run] damga bileşeni güncel değilse derlenir (${YAYIM_BUILD#"$ROOT_DIR"/}); koşu için araç modeli ($SIM_MODEL, yapilandirma/deney.env'den) ve sunucu yapılandırması (PX4'ün yapılandırması + damga bileşeni) ${KOSU_KOK#"$ROOT_DIR"/}/<koşu kimliği>/uretim/ altına üretilir; kosu.json esitlik_ayarlari (gz sim ${GZ_SUNUCU_SECENEKLERI[*]}, dünya fiziği, kamera, üretilen dosya ve PX4 özetleri, kalkış pozları) yazılır"
        log_info "[dry-run] gz sunucusu (setsid, gz_sunucu.log); hazır ölçütü: simülasyon saati ilerliyor (en çok ${KOSU_GZ_HAZIR_SN} sn); damga kaydı kayit/gazebo_damga.jsonl"
        for ((i = 0; i < N_ARAC; i++)); do
            log_info "[dry-run] araç $((i + 1)): px4 -i $i (MAV_SYS_ID ${SYS_IDS[$i]}, konum ${POSES[$i]}), px4_$i.log; hazır: başlangıç betiği tamam (en çok ${KOSU_PX4_HAZIR_SN} sn)"
        done
        if [[ -n "$YER_IST" ]]; then
            if [[ "$YER_IST" == var ]]; then log_info "[dry-run] sıra: gz_sunucu → px4_0..px4_$((N_ARAC - 1)) → yer_istasyonu (python -m swarm_gcs.gorev_koordinatoru --arac $N_ARAC; yer_istasyonu.out; çıkış kodu yer_istasyonu.cikis; hazır: 'KOORDINATOR hazir') → arac_1..arac_$N_ARAC (python -m swarm_vehicle.arac k; arac_k.out; hazır: arac günlüğü 'basladi')"
            else log_info "[dry-run] sıra: gz_sunucu → px4_0..px4_$((N_ARAC - 1)) → arac_1..arac_$N_ARAC (yer istasyonu BAŞLATILMAZ: deneme koordinatörü için); araç süreçleri kendi Mission'larını bekler"; fi
            log_info "[dry-run] mimari: $MIMARI (kosu.json mimari_modu; araç ve yer istasyonu süreçlerine MIMARI_MODU ortam değişkeni)"
            log_info "[dry-run] ortam: kurulum/ortam.sh + install/setup.bash, GZ_PARTITION koşu kimliği, GZ_IP=127.0.0.1; durdur sırası: araç süreçleri → yer istasyonu → (yetim mavsdk_server) → PX4'ler → gz_sunucu"
        else
            log_info "[dry-run] --yer-istasyonu verilmedi: yalnız gz_sunucu ve PX4 örnekleri başlar (araç süreci ve yer istasyonu yok)"
        fi
        log_info "[dry-run] kosu.json: kimlik, sürüm, zamanlar, depo, SHA-256'lar, araçlar, süreçler; hazır olamazsa geri alınır"
        if [[ -n "$CPU_DIGER" ]]; then log_info "[dry-run] her süreç grubu taskset -c $CPU_DIGER ile başlar; araç ve yer istasyonuna KOSU_CPU_IZINLI=$CPU_IZINLI; bütün süreçler ayaktayken kayit/cpu_esleme.json (en çok ${ISCI_HAZIR_SN} sn beklenir)"; fi
        log_info "[dry-run] Hiçbir süreç başlatılmadı, hiçbir dosya yazılmadı"
        component_finish "$COMPONENT_NAME"
    fi
    check "Araç mevcut: gz" command -v gz
    check "PX4 SITL ikilisi" test -x "$PX4_BIN"
    check "PX4 gz_env.sh (rootfs)" test -f "$PX4_BUILD/rootfs/gz_env.sh"
    if [[ -n "$DUNYA_SDF" ]]; then
        check "Sahne dünya dosyası: ${DUNYA_SDF#"$ROOT_DIR"/}" test -f "$DUNYA_SDF"
        check "Sahne varlıkları kurulu (${SAHNE_MODELLERI#"$ROOT_DIR"/})" test -d "$SAHNE_MODELLERI"
    else
        check "Dünya dosyası: $SIM_WORLD" test -f "$ROOT_DIR/third_party/PX4-Autopilot/Tools/simulation/gz/worlds/$SIM_WORLD.sdf"
    fi
    check "Araç kamerası üretim aracı" test -f "$KAMERA_URET"
    check "Araç: cmake" command -v cmake
    if [[ -n "$CPU_DIGER" ]]; then check "Araç: taskset (CPU eşlemesi)" command -v taskset; fi
    check "colcon mevcut (proje her koşuda derlenir)" command -v colcon
    check "ROS 2 setup.bash ($ROS_DISTRO)" test -f "/opt/ros/$ROS_DISTRO/setup.bash"
    if [[ -n "$YER_IST" ]]; then
        check "kurulum/ortam.sh" test -f "$ENV_SH"
        check "venv Python (.venv)" test -x "$ROOT_DIR/.venv/bin/python"
    fi
    [[ "$COUNT_FAIL" -eq 0 ]] || fail_stop "Önkoşullar eksik"

    id="$(aktif_kosu)"
    if [[ -n "$id" ]]; then
        log_fail "Bitmemiş koşu var ($id); ikinci koşu başlatılmaz. Yaşıyorsa 'durdur', çökmüşse 'temizle' çalıştırın."
        component_failed "$COMPONENT_NAME"; exit 1
    fi
    out="$(diger_surecler)"
    if [[ -n "$out" ]]; then
        log_fail "Başka gz sim/ruby/px4/mavsdk_server süreci yaşıyor; koşu başlatılmaz:"
        while IFS= read -r i; do log_info "  | ${i:0:160}"; done <<< "$out"
        component_failed "$COMPONENT_NAME"; exit 1
    fi
    if [[ -n "$YER_IST" ]]; then
        out="$(pgrep -af 'swarm_vehicle[.]arac|swarm_gcs[.]gorev_koordinatoru|koordinator_deneme[.]py' || true)"
        if [[ -n "$out" ]]; then
            log_fail "Yaşayan araç süreci ya da koordinatör var; koşu başlatılmaz:"
            while IFS= read -r i; do log_info "  | ${i:0:160}"; done <<< "$out"
            component_failed "$COMPONENT_NAME"; exit 1
        fi
    fi
    if pgrep -f '[r]os2-daemon' >/dev/null; then
        derece="$(tc qdisc show dev lo 2>/dev/null || true)"
        if [[ "$derece" != *htb* ]]; then
            log_warn "ros2 daemon yaşıyor ve lo üzerinde sürü ağı (tc) uygulanmamış; ölçülen ağ bozulabilir (tc'yi uygulamak kullanıcı işidir)"
        fi
    fi

    # Koşular her zaman güncel kodla çalışır: süreçler başlamadan önce proje derlenir (kopyalama kipi, değişiklik yoksa
    # hızlıdır). Başarısızsa koşu başlamaz.
    log_info "Proje derleniyor (${PROJE_PAKETLERI[*]}; değişiklik yoksa hızlıdır)"
    t_derle="$(date +%s%N)"
    if proje_derle "$GENERATED_DIR/proje_derleme.log"; then
        log_ok "Proje derlendi ($(awk -v a="$t_derle" -v b="$(date +%s%N)" 'BEGIN {printf "%.1f", (b - a) / 1e9}') sn; günlük: .generated/proje_derleme.log)"
    else
        log_fail "Proje derlemesi BAŞARISIZ: koşu başlatılmaz; günlük: .generated/proje_derleme.log"
        tail -n 15 "$GENERATED_DIR/proje_derleme.log" | while IFS= read -r i; do log_info "  | $i"; done
        component_failed "$COMPONENT_NAME"; exit 1
    fi
    id="kosu_$(date +%Y%m%d_%H%M%S)"
    while [[ -e "$KOSU_KOK/$id" ]]; do sleep 1; id="kosu_$(date +%Y%m%d_%H%M%S)"; done
    part="$id"
    KOSU_DIR="$KOSU_KOK/$id"
    mkdir -p "$KOSU_DIR/calisma" "$KOSU_DIR/kayit"
    cp "$GENERATED_DIR/proje_derleme.log" "$KOSU_DIR/derleme.log"
    BASLAT_BASLADI=1
    python3 -I "$HELPER" baslangic "$KOSU_DIR/kosu.json" "$id" "$N_ARAC" "${SYS_IDS[*]:0:$N_ARAC}" "$part" "$SIM_WORLD" "$SIM_MODEL" "$DENEY_ENV" \
        || fail_stop "kosu.json yazılamadı"
    python3 -I "$HELPER" mimari "$KOSU_DIR/kosu.json" "$MIMARI" || fail_stop "kosu.json mimari_modu yazılamadı"
    python3 -I "$HELPER" test-anahtarlari "$KOSU_DIR/kosu.json" "$DENEY_ENV" || fail_stop "kosu.json test_anahtarlari yazılamadı"
    if [[ -n "$SAHNE_KIMLIK" ]]; then
        python3 -I "$HELPER" sahne "$KOSU_DIR/kosu.json" "$SAHNE_KIMLIK" "$SAHNE_JSON" "$DUNYA_SDF" || fail_stop "kosu.json sahne alanları yazılamadı"
    fi
    printf '%s\n' "$id" > "$AKTIF"
    log_info "Koşu $id (GZ_PARTITION=$part), $N_ARAC araç; klasör ${KOSU_DIR#"$ROOT_DIR"/}"
    damga_derle "$YAYIM_SRC" "$YAYIM_BUILD" "$GENERATED_DIR/yayim_damga" || exit 1
    uretim_hazirla "$KOSU_DIR" || fail_stop "Koşu üretimi hazırlanamadı"
    # Uçta ve merkezi modun aynı simülasyon ayarlarıyla koştuğu gösterilebilsin diye bu koşunun kaynak ayarları
    # kosu.json'a yazılır:
    # Gazebo seçenekleri, dünya fiziği, kamera, üretilen dosyaların ve PX4'ün özetleri, kalkış pozları.
    local dunya_kayit="$DUNYA_SDF"
    # shellcheck disable=SC2016  # tek tırnak bilerek: $1 alt kabukta açılır
    [[ -n "$dunya_kayit" ]] || dunya_kayit="$(bash -c '. "$1/rootfs/gz_env.sh" >/dev/null 2>&1; printf "%s" "$PX4_GZ_WORLDS"' _ "$PX4_BUILD")/$SIM_WORLD.sdf"
    python3 -I "$HELPER" esitlik "$KOSU_DIR/kosu.json" "$KOSU_DIR" "$DENEY_ENV" "$dunya_kayit" "$PX4_BUILD" "${POSES[*]:0:$N_ARAC}" "${GZ_SUNUCU_SECENEKLERI[@]}" \
        || fail_stop "kosu.json esitlik_ayarlari yazılamadı"

    if [[ -d "$SAHNE_MODELLERI" ]]; then
        log_info "Sahne varlıkları Gazebo kaynak yoluna eklendi: ${SAHNE_MODELLERI#"$ROOT_DIR"/}"
    else
        log_warn "Sahne varlıkları kurulu değil (${SAHNE_MODELLERI#"$ROOT_DIR"/} yok; python3 dunya/uretim/varlik_kur.py kur): sahne dünyaları (model://sahne_*) yüklenemez"
    fi
    # Gazebo sunucusu (başsız). PX4 örnekleri çalışan dünyaya bağlanır, sunucu ayrı grupta olduğundan en son
    # kapatılabilir. Dünya: --sahne ile sahnenin dünya dosyası ($6, dünya adı SIM_WORLD, <plugin> yok, eklentiler sunucu
    # yapılandırmasından gelir), yoksa PX4'ün SIM_WORLD dünyası.
    if [[ -n "$DUNYA_SDF" ]]; then log_info "Gazebo dünyası: sahne $SAHNE_KIMLIK (${DUNYA_SDF#"$ROOT_DIR"/})"; else log_info "Gazebo dünyası: PX4 $SIM_WORLD (sahne yok)"; fi
    local t_gz t_px4
    t_gz="$(date +%s%N)"
    # shellcheck disable=SC2016  # tek tırnak bilerek: $1/$2 alt kabukta açılır
    start_group gz_sunucu "$KOSU_DIR/gz_sunucu.log" env LC_NUMERIC=C GZ_PARTITION="$part" GZ_IP=127.0.0.1 \
        bash -c '. "$1/rootfs/gz_env.sh"; export GZ_SIM_RESOURCE_PATH="${GZ_SIM_RESOURCE_PATH}:$5"; export GZ_SIM_SERVER_CONFIG_PATH="$3/server.config"; export GZ_SIM_SYSTEM_PLUGIN_PATH="${GZ_SIM_SYSTEM_PLUGIN_PATH:+$GZ_SIM_SYSTEM_PLUGIN_PATH:}$4"; exec gz sim "${@:7}" "${6:-$PX4_GZ_WORLDS/$2.sdf}"' \
        _ "$PX4_BUILD" "$SIM_WORLD" "$KOSU_DIR/uretim" "$YAYIM_BUILD" "$SAHNE_MODELLERI" "$DUNYA_SDF" "${GZ_SUNUCU_SECENEKLERI[@]}" || exit 1
    pg="$LAST_PG"
    local t0 t1 ok=0
    for ((i = 0; i < KOSU_GZ_HAZIR_SN * 2; i++)); do
        group_alive "$pg" || break
        t0="$(gz_saat_sn "$part")"
        if [[ -n "$t0" ]]; then
            sleep 1
            t1="$(gz_saat_sn "$part")"
            if [[ -n "$t1" && "$t1" -gt "$t0" ]]; then ok=1; break; fi
        else
            sleep 0.5
        fi
    done
    if [[ "$ok" -ne 1 ]]; then
        log_fail "Gazebo simülasyon saati ${KOSU_GZ_HAZIR_SN} sn içinde ilerlemedi"; dump_log "$KOSU_DIR/gz_sunucu.log"; exit 1
    fi
    log_ok "Gazebo sunucusu hazır (simülasyon saati ilerliyor: $t0 → $t1 sn; başlatmadan $(sure_sn "$t_gz") sn)"
    if [[ -f "$KOSU_DIR/kayit/gazebo_damga.jsonl" ]]; then log_ok "Damga bileşeni yüklendi (kayit/gazebo_damga.jsonl açıldı)"; else log_fail "Damga bileşeni yüklenmedi (kayit/gazebo_damga.jsonl yok)"; dump_log "$KOSU_DIR/gz_sunucu.log"; exit 1; fi

    for ((i = 0; i < N_ARAC; i++)); do
        mkdir -p "$KOSU_DIR/calisma/px4_$i"
        t_px4="$(date +%s%N)"
        # shellcheck disable=SC2016  # tek tırnak bilerek: $1/$2/$3 alt kabukta açılır
        start_group "px4_$i" "$KOSU_DIR/px4_$i.log" env LC_NUMERIC=C GZ_PARTITION="$part" GZ_IP=127.0.0.1 HEADLESS=1 \
            PX4_SIM_MODEL="$SIM_MODEL" PX4_GZ_WORLD="$SIM_WORLD" PX4_GZ_MODEL_POSE="${POSES[$i]}" \
            bash -c '. "$1/rootfs/gz_env.sh"; export PX4_GZ_MODELS="$4"; cd "$2"; exec "$1/bin/px4" -i "$3" -d -s "$1/etc/init.d-posix/rcS" "$1/etc"' _ \
            "$PX4_BUILD" "$KOSU_DIR/calisma/px4_$i" "$i" "$KOSU_DIR/uretim/modeller" || exit 1
        pg="$LAST_PG"
        if ! wait_for_log "$KOSU_DIR/px4_$i.log" 'Startup script returned successfully' "$KOSU_PX4_HAZIR_SN" "$pg"; then
            log_fail "PX4 örneği $i ${KOSU_PX4_HAZIR_SN} sn içinde hazır olmadı"; dump_log "$KOSU_DIR/px4_$i.log"; exit 1
        fi
        log_ok "PX4 örneği $i hazır (MAV_SYS_ID ${SYS_IDS[$i]}, konum ${POSES[$i]}; başlatmadan $(sure_sn "$t_px4") sn)"
    done
    if [[ -n "$YER_IST" ]]; then
        if [[ "$YER_IST" == var ]]; then
            # Yer istasyonunun çıkış kodu yer_istasyonu.cikis dosyasına yazılır (bekle alt komutu okur).
            # shellcheck disable=SC2016  # tek tırnak bilerek: $1.. alt kabukta açılır
            start_group yer_istasyonu "$KOSU_DIR/yer_istasyonu.out" env -u VIRTUAL_ENV LC_NUMERIC=C GZ_PARTITION="$part" GZ_IP=127.0.0.1 MIMARI_MODU="$MIMARI" KOSU_CPU_IZINLI="$CPU_IZINLI" \
                bash -c 'source "$1" >/dev/null 2>&1; source "$2/install/setup.bash"; cd "$2"; python -m swarm_gcs.gorev_koordinatoru --arac "$4"; rc=$?; echo "$rc" > "$3/yer_istasyonu.cikis"; exit "$rc"' _ \
                "$ENV_SH" "$ROOT_DIR" "$KOSU_DIR" "$N_ARAC" || exit 1
            pg="$LAST_PG"
            if ! wait_for_log "$KOSU_DIR/yer_istasyonu.out" 'KOORDINATOR hazir' "$KOSU_YI_HAZIR_SN" "$pg"; then
                log_fail "Yer istasyonu ${KOSU_YI_HAZIR_SN} sn içinde hazır olmadı"; dump_log "$KOSU_DIR/yer_istasyonu.out"; exit 1
            fi
            log_ok "Yer istasyonu hazır (Mission'lar yayımlandı)"
        fi
        for ((i = 1; i <= N_ARAC; i++)); do
            # shellcheck disable=SC2016  # tek tırnak bilerek: $1.. alt kabukta açılır
            start_group "arac_$i" "$KOSU_DIR/arac_$i.out" env -u VIRTUAL_ENV LC_NUMERIC=C GZ_PARTITION="$part" GZ_IP=127.0.0.1 MIMARI_MODU="$MIMARI" KOSU_CPU_IZINLI="$CPU_IZINLI" \
                bash -c 'source "$1" >/dev/null 2>&1; source "$2/install/setup.bash"; cd "$2"; python -m swarm_vehicle.arac "$3"; rc=$?; echo "$rc" > "$4/.arac_$3.cikis.tmp" && mv -f "$4/.arac_$3.cikis.tmp" "$4/arac_$3.cikis"; exit "$rc"' _ "$ENV_SH" "$ROOT_DIR" "$i" "$KOSU_DIR" || exit 1
            pg="$LAST_PG"
            if ! wait_for_log "$KOSU_DIR/arac_${SYS_IDS[$((i - 1))]}.log" ' basladi ' "$KOSU_ARAC_HAZIR_SN" "$pg"; then
                log_fail "Araç süreci $i ${KOSU_ARAC_HAZIR_SN} sn içinde başlamadı"; dump_log "$KOSU_DIR/arac_$i.out"; exit 1
            fi
            log_ok "Araç süreci $i başladı (kimlik ${SYS_IDS[$((i - 1))]}; kendi Mission'ını bekliyor)"
        done
    fi
    # Son denetim: bütün gruplar yaşıyor mu.
    for ((i = 0; i < ${#GRUP_ID[@]}; i++)); do
        group_alive "${GRUP_ID[$i]}" || { log_fail "${GRUP_AD[$i]} hazır olduktan sonra öldü"; exit 1; }
    done
    # CPU eşleme kaydı: bütün süreçler ayaktayken gerçek kümeler yazılır (kayıt süreci de diğer kümede çalışır). Eksik
    # kalırsa koşu sürer, kayıt eksikleri belirtir.
    local cpu_cmd=(python3 -I "$CPU_ESLEME" kaydet "$KOSU_DIR" --bekle-sn "$ISCI_HAZIR_SN" --yapilandirma "$DENEY_ENV")
    if [[ -n "$CPU_DIGER" ]]; then cpu_cmd=(taskset -c "$CPU_DIGER" env KOSU_CPU_IZINLI="$CPU_IZINLI" "${cpu_cmd[@]}"); fi
    if out="$("${cpu_cmd[@]}" 2>&1)"; then
        log_ok "CPU eşleme kaydı (kayit/cpu_esleme.json): $out"
    else
        log_warn "CPU eşleme kaydı eksik (kayit/cpu_esleme.json): ${out:0:400}"
    fi
    # Bundan sonra çıkış tuzağı süreçlere dokunmaz, koşu arka planda yaşar.
    BASLAT_TAMAM=1
    log_ok "Koşu başladı: $id (süreç grupları: ${GRUP_AD[*]})"
    component_finish "$COMPONENT_NAME" "tamamlandı (koşu $id yaşıyor)"
}

# --- Koşu bilgisi okuma ---
# AKTIF'ten KOSU_DIR ve süreç listesini yükler. Aktif koşu yoksa 1, kosu.json yoksa 2 döner.
kosu_yukle() {
    local id
    id="$(aktif_kosu)"
    [[ -n "$id" ]] || return 1
    KOSU_DIR="$KOSU_KOK/$id"
    [[ -f "$KOSU_DIR/kosu.json" ]] || { log_fail "Aktif koşu işaretli ($id) ama kosu.json yok"; return 2; }
    SUR_AD=(); SUR_PID=(); SUR_GRUP=()
    local ad pid grup
    while read -r ad pid grup; do SUR_AD+=("$ad"); SUR_PID+=("$pid"); SUR_GRUP+=("$grup"); done < <(python3 -I "$HELPER" surecler "$KOSU_DIR/kosu.json")
    KOSU_ID="$id"
}

komut_durum() {
    local i rc=0
    if [[ "$DRY_RUN" -eq 1 ]]; then log_info "[dry-run] aktif koşu işaretini, süreçleri ve dinleyen portları gösterirdi"; component_finish "$COMPONENT_NAME"; fi
    kosu_yukle || rc=$?
    if [[ "$rc" -eq 1 ]]; then log_info "Yaşayan koşu yok"; component_finish "$COMPONENT_NAME" "yaşayan koşu yok"; fi
    [[ "$rc" -eq 0 ]] || fail_stop "Koşu bilgisi okunamadı"
    log_info "Koşu $KOSU_ID; klasör ${KOSU_DIR#"$ROOT_DIR"/}; GZ_PARTITION=$(python3 -I "$HELPER" durum-alani "$KOSU_DIR/kosu.json" gz_partition)"
    for ((i = 0; i < ${#SUR_AD[@]}; i++)); do
        if group_alive "${SUR_GRUP[$i]}"; then
            log_ok "${SUR_AD[$i]}: yaşıyor (pid ${SUR_PID[$i]}, grup ${SUR_GRUP[$i]}); dinleyen: $(dinleyen_portlar "${SUR_PID[$i]}")"
        else
            log_fail "${SUR_AD[$i]}: ÖLÜ (pid ${SUR_PID[$i]}, grup ${SUR_GRUP[$i]}); koşu bozuk, 'temizle' çalıştırın"
        fi
    done
    component_finish "$COMPONENT_NAME" "tamamlandı"
}

# Süreçleri ters sırada kapatır. Argümanlar: bekleme sn, küme (uygulama, sistem ya da hepsi, öntanımlı hepsi). Her
# çağrıda ZORLA (SIGKILL gerekenler) ve OLU_BULUNAN dizilerini yeniden doldurur. uygulama: araç süreçleri (arac_*) ve
# yer istasyonu. sistem: geri kalanlar (PX4'ler, gz_sunucu, yetim mavsdk_server kayıtları).
ZORLA=(); OLU_BULUNAN=()
surecleri_kapat() {
    local sn="$1" kume="${2:-hepsi}" i rc uyg
    ZORLA=(); OLU_BULUNAN=()
    for ((i = ${#SUR_AD[@]} - 1; i >= 0; i--)); do
        uyg=0; [[ "${SUR_AD[$i]}" == arac_* || "${SUR_AD[$i]}" == yer_istasyonu ]] && uyg=1
        if [[ "$kume" == uygulama && "$uyg" -eq 0 ]] || [[ "$kume" == sistem && "$uyg" -eq 1 ]]; then continue; fi
        if ! group_alive "${SUR_GRUP[$i]}"; then
            if [[ "$uyg" -eq 1 && -f "$KOSU_DIR/${SUR_AD[$i]}.cikis" && "$(cat "$KOSU_DIR/${SUR_AD[$i]}.cikis")" == 0 ]]; then
                log_ok "${SUR_AD[$i]}: görevini tamamlayıp kendiliğinden çıkmıştı (çıkış 0)"; continue
            fi
            OLU_BULUNAN+=("${SUR_AD[$i]}"); log_warn "${SUR_AD[$i]}: kapatma öncesi zaten ölüydü"; continue
        fi
        rc=0; stop_group "${SUR_GRUP[$i]}" "$sn" || rc=$?
        if [[ "$rc" -eq 3 ]]; then
            ZORLA+=("${SUR_AD[$i]}"); log_warn "${SUR_AD[$i]}: ${sn} sn içinde kapanmadı, SIGKILL uygulandı"
        elif [[ "$rc" -eq 0 ]]; then
            log_ok "${SUR_AD[$i]}: kapandı"
        fi
        if group_alive "${SUR_GRUP[$i]}"; then log_fail "${SUR_AD[$i]}: kapatılamadı (grup ${SUR_GRUP[$i]})"; fi
    done
}

# MAVSDK_GRPC_PORTS üzerinde dinleyen mavsdk_server süreçlerini (yalnız süreç adı mavsdk_server ise) kosu.json'a
# "mavsdk_server_<port>" adıyla yazar ve SIGTERM ile kapatır, süre dolarsa SIGKILL uygular. Argüman: bekleme sn. SIGKILL
# gerekenler YETIM_ZORLA dizisine girer.
YETIM_ZORLA=()
YETIM_SAYI=0
yetim_mavsdk_kapat() {
    local sn="$1" port out pid ad pgid i
    YETIM_ZORLA=(); YETIM_SAYI=0
    for port in "${GRPC_PORTS[@]}"; do
        out="$(ss -H -l -n -t -p "sport = :$port" 2>/dev/null || true)"
        pid="$(sed -n 's/.*pid=\([0-9]*\),.*/\1/p' <<< "$out" | head -n 1 || true)"
        [[ -n "$pid" ]] || continue
        if [[ "$(cat "/proc/$pid/comm" 2>/dev/null || true)" != mavsdk_server ]]; then
            log_warn "gRPC portu $port mavsdk_server olmayan bir süreç tarafından dinleniyor (pid $pid); dokunulmadı"
            continue
        fi
        ad="mavsdk_server_$port"
        pgid="$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d ' ' || true)"
        python3 -I "$HELPER" surec-ekle "$KOSU_DIR/kosu.json" "$ad" "$pid" "${pgid:-$pid}"
        YETIM_SAYI=$((YETIM_SAYI + 1))
        log_warn "$ad: yetim süreç (pid $pid, gRPC portu $port); bağdaştırıcı kapatmamış, SIGTERM gönderiliyor"
        kill -TERM "$pid" 2>/dev/null || true
        for ((i = 0; i < sn * 10; i++)); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
        if kill -0 "$pid" 2>/dev/null; then
            kill -KILL "$pid" 2>/dev/null || true
            YETIM_ZORLA+=("$ad")
            log_warn "$ad: ${sn} sn içinde kapanmadı, SIGKILL uygulandı"
        else
            log_ok "$ad: kapandı"
        fi
    done
    [[ "$YETIM_SAYI" -gt 0 ]] || log_info "Yetim mavsdk_server yok (gRPC portları: ${GRPC_PORTS[*]})"
}

komut_durdur() {
    local rc=0 durum
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_info "[dry-run] sıra: araç süreçleri (arac_*) → yer istasyonu → gRPC portlarında (${GRPC_PORTS[*]}) dinleyen yetim mavsdk_server süreçleri (SIGTERM, kosu.json'a yazılır) → PX4'ler → gz sunucusu (en son)"
        log_info "[dry-run] grup başına SIGTERM, en çok ${KOSU_KAPANIS_SN} sn beklenir; dolarsa SIGKILL + kosu.json 'zorla_kapatildi'"
        log_info "[dry-run] Hiçbir süreç durdurulmadı"; component_finish "$COMPONENT_NAME"
    fi
    kosu_yukle || rc=$?
    if [[ "$rc" -eq 1 ]]; then log_info "Yaşayan koşu yok; yapılacak bir şey yok"; component_finish "$COMPONENT_NAME" "yaşayan koşu yok"; fi
    [[ "$rc" -eq 0 ]] || fail_stop "Koşu bilgisi okunamadı"
    log_info "Koşu $KOSU_ID durduruluyor (bekleme üst sınırı ${KOSU_KAPANIS_SN} sn)"
    local zorla_uyg=() olu_uyg=()
    # Araç süreçleri, sonra yer istasyonu (bağdaştırıcılar kendi mavsdk_server'larını kapatır).
    surecleri_kapat "$KOSU_KAPANIS_SN" uygulama
    zorla_uyg=("${ZORLA[@]+"${ZORLA[@]}"}"); olu_uyg=("${OLU_BULUNAN[@]+"${OLU_BULUNAN[@]}"}")
    yetim_mavsdk_kapat "$KOSU_KAPANIS_SN"
    # PX4'ler, sonra gz_sunucu (en son).
    surecleri_kapat "$KOSU_KAPANIS_SN" sistem
    ZORLA=("${zorla_uyg[@]+"${zorla_uyg[@]}"}" "${YETIM_ZORLA[@]+"${YETIM_ZORLA[@]}"}" "${ZORLA[@]+"${ZORLA[@]}"}")
    OLU_BULUNAN=("${olu_uyg[@]+"${olu_uyg[@]}"}" "${OLU_BULUNAN[@]+"${OLU_BULUNAN[@]}"}")
    if [[ "${#ZORLA[@]}" -gt 0 ]]; then durum=zorla_kapatildi
    elif [[ "${#OLU_BULUNAN[@]}" -gt 0 ]]; then durum=yarida_kaldi; log_warn "Kapatma öncesi ölü süreç vardı (${OLU_BULUNAN[*]}); koşu 'yarida_kaldi' yazıldı"
    else durum=tamamlandi; fi
    python3 -I "$HELPER" bitir "$KOSU_DIR/kosu.json" "$durum" "${ZORLA[@]+"${ZORLA[@]}"}"
    rm -f "$AKTIF"
    log_info "Bitiş durumu: $durum"
    if [[ "$durum" == zorla_kapatildi ]]; then log_warn "Zorla kapatılan: ${ZORLA[*]} (kosu.json'a yazıldı)"; fi
    component_finish "$COMPONENT_NAME" "tamamlandı (bitiş durumu: $durum)"
}

komut_temizle() {
    local rc=0
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_info "[dry-run] gRPC portlarında (${GRPC_PORTS[*]}) dinleyen yetim mavsdk_server'ları ve bu betiğin başlattığı (kosu.json'daki) süreç gruplarını kapatır; koşu klasörünü silmez; 'yarida_kaldi' yazar"
        log_info "[dry-run] Hiçbir süreç durdurulmadı"; component_finish "$COMPONENT_NAME"
    fi
    kosu_yukle || rc=$?
    if [[ "$rc" -eq 1 ]]; then log_info "Temizlenecek koşu yok"; component_finish "$COMPONENT_NAME" "temizlenecek koşu yok"; fi
    [[ "$rc" -eq 0 ]] || fail_stop "Koşu bilgisi okunamadı"
    log_info "Koşu $KOSU_ID temizleniyor (kosu.json'daki süreç grupları ve yetim mavsdk_server'lar)"
    yetim_mavsdk_kapat "$KOSU_KAPANIS_SN"
    surecleri_kapat "$KOSU_KAPANIS_SN"
    python3 -I "$HELPER" bitir "$KOSU_DIR/kosu.json" yarida_kaldi
    rm -f "$AKTIF"
    log_ok "Koşu 'yarida_kaldi' olarak işaretlendi; klasör silinmedi: ${KOSU_DIR#"$ROOT_DIR"/}"
    component_finish "$COMPONENT_NAME" "tamamlandı (koşu klasörü korundu)"
}

komut_bekle() {
    local rc=0 sn i w kod
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log_info "[dry-run] yer istasyonu çıkana dek bekler (yer_istasyonu.cikis); çıkış kodunu döndürür (en çok --sure-sn, öntanımlı GCS_UST_SN + KOSU_BEKLE_PAYI_SN)"; component_finish "$COMPONENT_NAME"
    fi
    kosu_yukle || rc=$?
    if [[ "$rc" -eq 1 ]]; then log_fail "Yaşayan koşu yok"; component_failed "$COMPONENT_NAME"; exit 2; fi
    [[ "$rc" -eq 0 ]] || fail_stop "Koşu bilgisi okunamadı"
    local yi=-1
    for ((i = 0; i < ${#SUR_AD[@]}; i++)); do [[ "${SUR_AD[$i]}" == yer_istasyonu ]] && yi="$i"; done
    [[ "$yi" -ge 0 ]] || { log_fail "Bu koşuda yer istasyonu başlatılmadı (--yer-istasyonu var ile başlatılmalı)"; component_failed "$COMPONENT_NAME"; exit 2; }
    sn="${BEKLE_SN:-$(( GCS_UST_SN + KOSU_BEKLE_PAYI_SN ))}"
    log_info "Koşu $KOSU_ID: yer istasyonu bekleniyor (en çok ${sn} sn)"
    for ((i = 0; i < sn * 2; i++)); do
        if [[ -f "$KOSU_DIR/yer_istasyonu.cikis" ]]; then
            kod="$(cat "$KOSU_DIR/yer_istasyonu.cikis")"
            if [[ "$kod" == 0 ]]; then log_ok "Yer istasyonu tamamlandı (çıkış 0)"; else log_fail "Yer istasyonu çıkış kodu $kod"; fi
            # Araç süreçleri görev tamamlandıktan sonra kendiliğinden kapanır (kapanış beklemesi, yayım onayı).
            # Günlükleri tamamlansın diye en çok KOSU_ARAC_BITIS_SN beklenir.
            if [[ "$kod" == 0 ]]; then
                for ((w = 0; w < KOSU_ARAC_BITIS_SN * 2; w++)); do
                    local canli=0 j
                    for ((j = 0; j < ${#SUR_AD[@]}; j++)); do [[ "${SUR_AD[$j]}" == arac_* ]] && group_alive "${SUR_GRUP[$j]}" && canli=1; done
                    [[ "$canli" -eq 0 ]] && break
                    sleep 0.5
                done
            fi
            component_failed_if_needed_exit "$kod"
        fi
        if ! group_alive "${SUR_GRUP[$yi]}" && [[ ! -f "$KOSU_DIR/yer_istasyonu.cikis" ]]; then
            log_fail "Yer istasyonu çıkış kodu yazmadan öldü (koşu bozuk)"; component_failed "$COMPONENT_NAME"; exit 3
        fi
        sleep 0.5
    done
    log_fail "Yer istasyonu ${sn} sn içinde bitmedi"; component_failed "$COMPONENT_NAME"; exit 124
}

# Argüman: çıkış kodu. Kodu betiğin çıkış kodu yapar, 0 ise başarı satırı yazar.
component_failed_if_needed_exit() {
    local kod="$1"
    if [[ "$kod" == 0 ]]; then component_finish "$COMPONENT_NAME" "yer istasyonu tamamlandı (çıkış 0)"; fi
    component_failed "$COMPONENT_NAME"; exit "$kod"
}

case "$ALT" in
    bekle) komut_bekle ;;
    baslat) komut_baslat ;;
    durdur) komut_durdur ;;
    durum) komut_durum ;;
    temizle) komut_temizle ;;
esac
