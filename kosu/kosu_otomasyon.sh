#!/usr/bin/env bash
# kosu_otomasyon.sh: deney koşularını plandaki sırayla tek tek yürütür ve her koşuyu kayda geçirir.
# Kullanım: kosu/kosu_otomasyon.sh [--dry-run] planla|calistir|durum [--bolum test|dogrulama] [--sahne KIMLIK]
# [--cift-sayisi K] [--cikti <klasör>]
#   planla    Koşu planını kosu/yardimci/kosu_plani.py ile <çıktı>/kosu_plani.json'a yazar. Dosya varsa yeniden
#             üretilenle bayt bayt karşılaştırır.
#   calistir  Planı sırayla yürütür. Her koşu için sırasıyla şunlar yapılır.
#             1. Önkoşul denetimi: gz, ruby, px4, mavsdk_server, araç ve yer istasyonu süreci, ros2 daemon, bitmemiş
#                koşu ve eğitim süreci olmamalı. lo üzerinde htb ve yaprak bfifo limiti LINK_QUEUE_BYTES olmalı. Sürü
#                adresli soket kalmamalı.
#             2. kosu.sh baslat --arac <UAV_SYS_IDS sayısı> --yer-istasyonu var --mimari <plandaki mod> --sahne
#                <kimlik>, sonra bekle ve durdur.
#             3. kosu_olcum.py ile ölçüm özeti, artık süreç/port/SHM denetimi ve NVIDIA Xid izi taraması.
#             Her koşu <çıktı>/kosu_otomasyon_kaydi.jsonl dosyasına yazılır. Ortamda deney.env'den farklı GCS_UST_SN ya
#             da ZAMAN_ASIMI_H_SN varsa koşu başlamadan hata verilir (planla, durum ve --dry-run yalnız uyarır). bekle
#             sıfırdan farklı çıkarsa koşu "tamamlanamadi" yazılır ve otomasyon sürer. baslat başarısızsa
#             "baslatilamadi" yazılır, otomasyon durur.
#             kosu_olcum.py başarısızsa "kosu_olcum_yok" yazılır ve otomasyon sürer. Xid izi görülürse otomasyon durur, koşu yeniden denenmez.
#             Yeniden başlatılabilir: kayıtta bitişi olan koşular atlanır. Yarıda kalan kendi koşusu temizlenir ve
#             "kesildi" yazılır. Yabancı bir aktif koşuya dokunulmaz, hata verilir. İkinci otomasyon örneği (flock) ve
#             ikinci koşu reddedilir.
#   durum     Plan ve kayıt özetini basar. Hiçbir şey yazmaz.
#   --bolum   Öntanımlı test (KOSU_TEST_SAHNE_SAYISI sahne). --sahne planı tek sahneye, --cift-sayisi K plandaki ilk K
#             çifte sınırlar.
#   --cikti   Öntanımlı .generated/kosu_otomasyon/<bölüm>[_<sahne>][_ilk<K>]. Yol sabittir, yeniden başlatma aynı kaydı
#             bulur.
#   --dry-run Süreç başlatmaz, dosya yazmaz, kilit almaz. Planı ve koşu sırasını yazar.
# Araç sayısı UAV_SYS_IDS'teki kimlik sayısıdır. Ayarlar yalnız yapilandirma/deney.env'den okunur. sudo gerekmez. Sınama
# için (üretimde kullanılmaz): KOSU_OTOMASYON_{KOSU,OLCUM,OLCUM_PY,KOSU_KOK,KILIT,SAHNE_KOK,SAHNE_LISTESI} ve DENEY_ENV.
set -Eeuo pipefail
# shellcheck source=../kurulum/lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../kurulum/lib/common.sh"

usage() { sed -n '2,21p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

ALT=""
BOLUM="test"
SAHNE=""
CIFT_SAYISI=""
CIKTI=""
# shellcheck disable=SC2034  # common.sh (component_done) okur
MODE="install"
DRY_RUN=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        planla|calistir|durum) [[ -z "$ALT" ]] || { echo "Yalnız bir alt komut verilebilir" >&2; exit 2; }; ALT="$1" ;;
        --bolum) [[ $# -ge 2 && "$2" =~ ^(test|dogrulama)$ ]] || { echo "--bolum için test|dogrulama gerekli" >&2; exit 2; }; BOLUM="$2"; shift ;;
        --sahne) [[ $# -ge 2 && "$2" =~ ^[A-Za-z0-9_-]{1,64}$ ]] || { echo "--sahne için sahne kimliği gerekli" >&2; exit 2; }; SAHNE="$2"; shift ;;
        --cift-sayisi) [[ $# -ge 2 && "$2" =~ ^[1-9][0-9]*$ ]] || { echo "--cift-sayisi için pozitif tam sayı gerekli" >&2; exit 2; }; CIFT_SAYISI="$2"; shift ;;
        --cikti) [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || { echo "--cikti için klasör gerekli" >&2; exit 2; }; CIKTI="$2"; shift ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Bilinmeyen argüman: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done
[[ -n "$ALT" ]] || { usage >&2; exit 2; }
COMPONENT_NAME="Koşu otomasyonu: $ALT"
require_not_root
load_versions
# Ondalık ayracı nokta olsun (tr_TR yerel ayarı virgül kullanır).
export LC_NUMERIC=C

trap 'exit 130' INT
trap 'exit 143' TERM

DENEY_ENV="${DENEY_ENV:-$ROOT_DIR/yapilandirma/deney.env}"
export DENEY_ENV
KOSU="${KOSU_OTOMASYON_KOSU:-$ROOT_DIR/kosu/kosu.sh}"
OLCUM="${KOSU_OTOMASYON_OLCUM:-$ROOT_DIR/kosu/yardimci/kosu_olcum.py}"
OLCUM_PY="${KOSU_OTOMASYON_OLCUM_PY:-$ROOT_DIR/.venv/bin/python}"
KOK="${KOSU_OTOMASYON_KOSU_KOK:-$GENERATED_DIR/kosular}"
KILIT="${KOSU_OTOMASYON_KILIT:-$GENERATED_DIR/kosu_otomasyon/kilit}"
SAHNE_KOK="${KOSU_OTOMASYON_SAHNE_KOK:-$GENERATED_DIR/sahneler}"
SAHNE_LISTESI="${KOSU_OTOMASYON_SAHNE_LISTESI:-$ROOT_DIR/yapilandirma/sahne_listesi.json}"
PLANI="$ROOT_DIR/kosu/yardimci/kosu_plani.py"
DEV="lo"
# tc sınıfı: ortak kapasite sınırlayıcı (kurulum/adimlar/60_ag_emulasyon_tc.sh kurar).
LIMIT_CLASS="1:10"
# Sınıfın altındaki yaprak bfifo kuyruğu.
LEAF_HANDLE="10:"
# Önceki koşudan kalan sürü adresli soketlerin (TIME-WAIT, 60 sn) kalkması için bekleme üst sınırı (sn).
SOKET_TEMIZ_UST_SN=70
GPU_HATA_DESENI='CUDA_ERROR_LAUNCH_TIMEOUT|GPU is probably locked|NVRM: Xid|cudaErrorLaunchTimeout'
# Eğitim süreci deseni: egitim*.py ve egitim*.sh betikleri ile ultralytics ya da yolo train komutları.
# Dosya adı argüman başında ya da '/' sonrasında olmalıdır, böylece yeniden_egitim.py gibi adlar eşleşmez.
# [x] ayracı pgrep'in kendi komut satırını eşlemesini önler.
EGITIM_DESENI='(^|[ /])[e]gitim(_[a-z0-9_]+)?[.](py|sh)( |$)|[u]ltralytics.*train|[y]olo .*train'

fail_stop() { log_fail "$1"; component_failed "$COMPONENT_NAME"; exit 1; }

[[ -f "$DENEY_ENV" ]] || fail_stop "Yapılandırma yok: $DENEY_ENV"
# Ana deney yapılandırması yalnız deney.env'den okunur. Ortamda deney.env'dekinden farklı GCS_UST_SN ya da
# ZAMAN_ASIMI_H_SN varsa (kosu.sh bunları yalnız test için kabul eder) calistir'da koşu başlamadan hata verilir. planla,
# durum ve --dry-run yalnız uyarır. Değerler deney.env okunmadan önce alınır.
GECERSIZ_KILMALAR=(GCS_UST_SN ZAMAN_ASIMI_H_SN)
declare -A ORTAM_DEGER=()
for v in "${GECERSIZ_KILMALAR[@]}"; do
    if [[ -n "${!v:-}" ]]; then ORTAM_DEGER[$v]="${!v}"; fi
done
# shellcheck source=/dev/null
source "$DENEY_ENV"
GECERSIZ_KILMA=""
for v in "${!ORTAM_DEGER[@]}"; do
    if [[ "${ORTAM_DEGER[$v]}" != "${!v:-}" ]]; then GECERSIZ_KILMA+="$v=${ORTAM_DEGER[$v]} (deney.env: ${!v:-boş}); "; fi
done
if [[ -n "$GECERSIZ_KILMA" ]]; then
    if [[ "$ALT" == calistir && "$DRY_RUN" -eq 0 ]]; then
        fail_stop "Ortamda deney.env'den farklı yapılandırma geçersiz kılması var: ${GECERSIZ_KILMA%; }; ana deney yapılandırması yalnız deney.env'dir, koşu başlatılmadı (değişkeni kaldırıp yeniden çalıştırın)"
    fi
    log_warn "Ortamda deney.env'den farklı yapılandırma geçersiz kılması var: ${GECERSIZ_KILMA%; }; 'calistir' bu ortamla reddedilir"
fi
for v in UAV_SYS_IDS LINK_QUEUE_BYTES SWARM_NET KOSU_ESZAMANLI KOSU_MIMARILER KOSU_SIRA_TOHUMU; do
    [[ -n "${!v:-}" ]] || fail_stop "$DENEY_ENV içinde $v tanımsız"
done
[[ "$KOSU_ESZAMANLI" == 0 ]] || fail_stop "KOSU_ESZAMANLI 0 olmalı (koşular eşzamanlı çalıştırılmaz); bulunan: $KOSU_ESZAMANLI"
read -r -a _KIMLIKLER <<< "$UAV_SYS_IDS"
# Deneyin araç sayısı. Kayıtlara da bu değer yazılır.
N_ARAC="${#_KIMLIKLER[@]}"
[[ "$N_ARAC" -ge 1 ]] || fail_stop "UAV_SYS_IDS boş"

if [[ -z "$CIKTI" ]]; then
    ad="$BOLUM"
    [[ -z "$SAHNE" ]] || ad+="_$SAHNE"
    [[ -z "$CIFT_SAYISI" ]] || ad+="_ilk$CIFT_SAYISI"
    CIKTI="$GENERATED_DIR/kosu_otomasyon/$ad"
fi
PLAN="$CIKTI/kosu_plani.json"
KAYIT="$CIKTI/kosu_otomasyon_kaydi.jsonl"
OZET="$CIKTI/kosu_otomasyon_ozet.md"
# Yürüyen kendi koşusunun kimliği. Yeniden başlatmada kendi koşusunu tanımak için tutulur, koşu sonu yazılınca silinir.
ACIK_KOSU="$CIKTI/acik_kosu"
URET_ARG=(--bolum "$BOLUM")
[[ -z "$SAHNE" ]] || URET_ARG+=(--sahne "$SAHNE")
[[ -z "$CIFT_SAYISI" ]] || URET_ARG+=(--cift-sayisi "$CIFT_SAYISI")

goreli() { echo "${1#"$ROOT_DIR"/}"; }
plani() { python3 -I "$PLANI" "$@" --sahne-listesi "$SAHNE_LISTESI"; }
kayit() { plani kayit "$KAYIT" "$@"; }

# --- Alt komut: durum ---
if [[ "$ALT" == durum ]]; then
    [[ -f "$PLAN" ]] || { log_info "Plan yok: $(goreli "$PLAN") (önce: planla)"; component_finish "$COMPONENT_NAME" "plan yok"; }
    if [[ ! -f "$KAYIT" ]]; then log_info "Kayıt yok: $(goreli "$KAYIT") (henüz koşu yapılmadı)"; fi
    out="$(python3 -I "$PLANI" ozet "$PLAN" "$KAYIT" 2>&1)" || fail_stop "Özet üretilemedi: $out"
    printf '%s\n' "$out"
    component_finish "$COMPONENT_NAME" "tamamlandı"
fi

# --- Plan ---
if [[ "$DRY_RUN" -eq 1 ]]; then
    plan_metin="$(plani uret "${URET_ARG[@]}" 2>&1)" || fail_stop "Plan üretilemedi: $plan_metin"
    log_ok "Plan üretildi (yazılmadı): $(goreli "$PLAN")"
    sira="$(python3 -I -c 'import json, sys
d = json.loads(sys.stdin.read())
print(len(d["ciftler"]), len(d["kosular"]), " ".join(f"{k}={v}" for k, v in d["sira_dagilimi"].items()))
for k in d["kosular"]:
    print(k["plan_sira"], k["cift"], k["sahne_kimligi"], k["mod"], k["deneme"])' <<< "$plan_metin")"
    read -r n_cift n_kosu dagilim <<< "$(head -n 1 <<< "$sira")"
    log_info "[dry-run] bölüm $BOLUM: $n_cift çift, $n_kosu koşu, tohum $KOSU_SIRA_TOHUMU, sıra dağılımı $dagilim; araç sayısı $N_ARAC (UAV_SYS_IDS); eşzamanlı yok"
    if [[ "$ALT" == calistir ]]; then
        log_info "[dry-run] kilit: $(goreli "$KILIT") (flock); kayıt: $(goreli "$KAYIT"); bitişi kayıtlı koşular atlanır"
        while read -r ps cf sh md dn; do
            log_info "[dry-run] koşu $ps (çift $cf, deneme $dn): önkoşul → kosu.sh baslat --arac $N_ARAC --yer-istasyonu var --mimari $md --sahne $sh → bekle → durdur → kosu_olcum.py → artık/Xid denetimi"
        done < <(tail -n +2 <<< "$sira")
    fi
    log_info "[dry-run] Hiçbir süreç başlatılmadı, hiçbir dosya yazılmadı"
    component_finish "$COMPONENT_NAME"
fi

plan_hazirla() {
    local out
    mkdir -p "$CIKTI"
    if [[ ! -f "$PLAN" ]]; then
        out="$(plani uret "${URET_ARG[@]}" --cikti "$PLAN" 2>&1)" || fail_stop "Plan yazılamadı: $out"
        log_ok "Plan yazıldı: $(goreli "$PLAN")"
    fi
    out="$(plani dogrula "$PLAN" --sahne-dosyalari "$SAHNE_KOK" 2>&1)" || fail_stop "Plan doğrulanamadı ($(goreli "$PLAN")): $out"
    log_ok "${out#(+) }"
}

if [[ "$ALT" == planla ]]; then
    plan_hazirla
    component_finish "$COMPONENT_NAME" "tamamlandı ($(goreli "$PLAN"))"
fi

# --- Alt komut: calistir ---
mkdir -p "$(dirname "$KILIT")"
exec 9>"$KILIT"
if ! flock -n 9; then exec 9>&-; COMPONENT_FINAL=1; log_fail "Başka bir koşu otomasyonu örneği çalışıyor (kilit: $(goreli "$KILIT")); ikinci örnek reddedildi"; exit 1; fi
# Kilit dosya tanıtıcısı (9) uzun ömürlü koşu süreçlerine geçmesin diye kosu.sh ve ölçüm 9>&- ile çağrılır.
kosu_cagir() { "$KOSU" "$@" 9>&-; }

TMP_DIR=""
# 1 ise yürüyen koşuyu bu örnek başlatmıştır. Çıkış kancası yalnız o durumda temizler.
KENDI_KOSU=0
BEKLE_PID=""
# kosu_basi yazılmış, kosu_sonu yazılmamış plan sırası.
ACIK_SIRA=""
OTURUM_ACIK=0
OTURUM_KOSULAN=0
GPU_DUSTU=0

# Koşu ölçümünü yazar. Sonuç OLCUM_DURUM ve OLCUM_NEDEN değişkenlerine konur. Argümanlar: koşu kimliği, günlük dosyası.
olcum_yap() {
    local id="$1" log="$2" rc=0
    OLCUM_DURUM="uygulanmaz"; OLCUM_NEDEN=""
    [[ -n "$id" && -d "$KOK/$id" ]] || return 0
    "$OLCUM_PY" -I "$OLCUM" "$KOK/$id" > "$log" 2>&1 9>&- || rc=$?
    if [[ "$rc" -eq 0 ]]; then OLCUM_DURUM="yazildi"; else OLCUM_DURUM="kosu_olcum_yok"; OLCUM_NEDEN="çıkış $rc: $(tail -n 1 "$log" | tr -d '\r' | cut -c1-300)"; fi
    [[ -n "$OLCUM_NEDEN" || "$OLCUM_DURUM" == yazildi ]] || OLCUM_NEDEN="çıkış $rc"
}

# Açık kalan kendi koşusunu temizler, ölçer ve "kesildi" yazar. Koşu yeniden koşulmaz. Argüman: neden.
kesilen_kapat() {
    local neden="$1" id="" bas
    [[ -f "$ACIK_KOSU" ]] && id="$(cat "$ACIK_KOSU")"
    if [[ "${KENDI_KOSU:-0}" -eq 1 && -f "$KOK/aktif" ]]; then kosu_cagir temizle > /dev/null 2>&1 || true; fi
    KENDI_KOSU=0
    olcum_yap "$id" "$CIKTI/kesilen_${ACIK_SIRA}_olcum.log" || true
    bas=(--plan "$PLAN" --plan-sira "$ACIK_SIRA" --kosu-kok "$KOK" --sonuc kesildi)
    [[ -z "$id" ]] || bas+=(--kosu-kimligi "$id")
    plani kosu-sonu "${bas[@]}" "$KAYIT" "neden=$neden" "kosu_olcum_durumu=$OLCUM_DURUM" "kosu_olcum_neden=${OLCUM_NEDEN:-null}" "baslat_cikis=null" || true
    rm -f "$ACIK_KOSU"
    ACIK_SIRA=""
}

# shellcheck disable=SC2317  # common.sh çıkış tuzağı (_on_exit) çağırır
exit_hook() {
    [[ "$DRY_RUN" -eq 0 && "$ALT" == calistir ]] || return 0
    if [[ -n "${BEKLE_PID:-}" ]]; then kill "$BEKLE_PID" 2>/dev/null || true; wait "$BEKLE_PID" 2>/dev/null || true; BEKLE_PID=""; fi
    if [[ -n "${ACIK_SIRA:-}" ]]; then kesilen_kapat "otomasyon sinyal ya da hatayla kesildi" || true; fi
    if [[ "${OTURUM_ACIK:-0}" -eq 1 ]]; then kayit oturum_sonu durum=hata "neden=otomasyon sinyal ya da hatayla çıktı" "kosulan=$OTURUM_KOSULAN" || true; OTURUM_ACIK=0; fi
    if [[ -f "$PLAN" && -f "$KAYIT" ]]; then python3 -I "$PLANI" ozet "$PLAN" "$KAYIT" --md "$OZET" > /dev/null 2>&1 || true; fi
    if [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]]; then rm -rf "$TMP_DIR"; fi
    TMP_DIR=""
}

# --- Koşu öncesi ve sonrası anlık görüntüler (süreç, port, SHM) ---
# lttng-ust-*: ROS 2 izleme kitaplığının kullanıcı başına bir kez açtığı kalıcı dosyadır, koşu artığı sayılmaz.
shm_list() { find /dev/shm -maxdepth 1 -printf '%f\n' 2>/dev/null | grep -v "^lttng-ust" | LC_ALL=C sort || true; }
# Süreç, port ve /dev/shm anlık görüntüsünü TMP_DIR altına <ad> adıyla yazar.
snapshot() {
    local n="$1" c
    {
        for c in px4 gz mavsdk_server ruby; do echo "proc $c $(pgrep -x -c "$c" || true)"; done
        echo "proc arac $(pgrep -f -c 'swarm_vehicle[.]arac' || true)"
        echo "proc koordinator $(pgrep -f -c 'swarm_gcs[.]gorev_koordinatoru' || true)"
        echo "proc isci $(pgrep -f -c 'swarm_vehicle[.]cikarim_isci' || true)"
    } > "$TMP_DIR/$n.proc"
    port_snapshot "$TMP_DIR/$n.ports"
    shm_list > "$TMP_DIR/$n.shm"
}
ARTIK_UYARI=""
# Koşu sonrası anlık görüntüyü koşu öncesiyle karşılaştırır. Artık yoksa 0 döner, varsa ARTIK_UYARI'ya yazar.
kalan_yok() {
    local et="$1" ok=1 yeni
    ARTIK_UYARI=""
    sleep 1
    snapshot "k_$et"
    if ! diff -q "$TMP_DIR/once.proc" "$TMP_DIR/k_$et.proc" >/dev/null; then ok=0; ARTIK_UYARI+="artık süreç: $(diff "$TMP_DIR/once.proc" "$TMP_DIR/k_$et.proc" | grep -E '^[<>]' | tr '\n' ';' || true) "; fi
    yeni="$(port_yeni "$TMP_DIR/once.ports" "$TMP_DIR/k_$et.ports")"
    if [[ -n "$yeni" ]]; then ok=0; ARTIK_UYARI+="yeni dinleyen port: $yeni "; fi
    yeni="$(comm -13 "$TMP_DIR/once.shm" "$TMP_DIR/k_$et.shm" | tr '\n' ' ')"
    if [[ -n "$yeni" ]]; then ok=0; ARTIK_UYARI+="SHM artığı (/dev/shm): $yeni "; fi
    if [[ "$ok" -eq 1 ]]; then log_ok "$et: artık süreç 0, yeni dinleyen port 0, /dev/shm artığı 0"; return 0; fi
    ARTIK_UYARI="${ARTIK_UYARI% }"
    log_fail "$et: $ARTIK_UYARI"
    return 1
}
# Çekirdek günlüğündeki NVIDIA Xid satırı sayısını basar.
xid_say() {
    local s
    s="$(journalctl -k -b --no-pager 2>/dev/null || true)"
    grep -c 'NVRM: Xid' <<< "$s" || true
}
# ss çıktısında sürü adreslerinden (SWARM_NET) birini kullanan soket satırlarını basar.
suru_soketleri() {
    # shellcheck disable=SC2016  # tek tırnak bilerek: Python kodu
    ss -tuanpH 2>/dev/null | python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import suru_soket as a
ag = a.Ag(a.env_oku(sys.argv[2]))
for s in a.ss_ayristir(sys.stdin.read().splitlines()):
    if ag.suru_mu(s["yerel"]) or ag.suru_mu(s["uzak"]):
        print(s["ham"])' "$ROOT_DIR/kosu/yardimci" "$DENEY_ENV"
}
# bfifo yaprağının limitini (bayt) basar. Okunamazsa boş basar ve 1 döner.
yaprak_limit_oku() {
    local js
    js="$(tc -s -j qdisc show dev "$DEV" 2>/dev/null)" || return 1
    python3 -I -c 'import json,sys
for q in json.loads(sys.stdin.read()):
    if q.get("kind") == "bfifo":
        print((q.get("options") or {}).get("limit", ""))
        break' <<< "$js"
}

# --- Önkoşul denetimi ---
# Her koşudan önce çalışır. Önkoşul sağlanmazsa nedenini (-) satırında yazar ve 1 döner, koşu başlamaz.
onkosul() {
    local et="$1" s i line=""
    s="$(pgrep -a -x gz; pgrep -a -x ruby; pgrep -a -x px4; pgrep -a -x mavsdk_server; pgrep -af 'swarm_vehicle[.]arac|swarm_gcs[.]gorev_koordinatoru|swarm_vehicle[.]cikarim_isci|ag_kabul_yerel[.]py' || true)"
    if [[ -n "$s" ]]; then log_fail "$et: gz/ruby/px4/mavsdk_server/araç süreci/işçi/yer istasyonu yaşıyor; koşu başlatılmadı (öldürülmez): $(head -n 3 <<< "$s" | tr '\n' ';')"; return 1; fi
    if [[ -n "$(pgrep -af '[r]os2-daemon|[_]ros2_daemon' || true)" ]]; then log_fail "$et: ros2 daemon yaşıyor (ölçülen ağa trafik basar); kendiniz durdurun (ros2 daemon stop)"; return 1; fi
    if [[ -f "$KOK/aktif" ]]; then log_fail "$et: bitmemiş bir koşu var ($(cat "$KOK/aktif")); otomasyon yabancı koşuya dokunmaz"; return 1; fi
    s="$(pgrep -af "$EGITIM_DESENI" || true)"
    if [[ -n "$s" ]]; then log_fail "$et: eğitim süreci çalışıyor (eğitim ana koşularla eşzamanlı yapılmaz); koşu başlatılmadı: $(head -n 2 <<< "$s" | cut -c1-200 | tr '\n' ';')"; return 1; fi
    s="$(tc qdisc show dev "$DEV" 2>/dev/null || true)"
    if [[ "$s" != *htb* || "$s" != *"qdisc bfifo $LEAF_HANDLE parent $LIMIT_CLASS "* ]]; then log_fail "$et: lo üzerinde htb + yaprak bfifo yok; önce kendi terminalinizde: ./kurulum/adimlar/60_ag_emulasyon_tc.sh"; return 1; fi
    s="$(yaprak_limit_oku || true)"
    if [[ "$s" != "$LINK_QUEUE_BYTES" ]]; then log_fail "$et: yaprak limiti '$s', beklenen LINK_QUEUE_BYTES=$LINK_QUEUE_BYTES; önce ./kurulum/adimlar/60_ag_emulasyon_tc.sh"; return 1; fi
    for ((i = 0; i < SOKET_TEMIZ_UST_SN; i++)); do
        line="$(suru_soketleri)" || { log_fail "$et: sürü adresli soket denetimi çalışmadı"; return 1; }
        [[ -n "$line" ]] || break
        sleep 1
    done
    if [[ -n "$line" ]]; then log_fail "$et: $SOKET_TEMIZ_UST_SN sn içinde sürü adresli soketler kalkmadı: $(head -n 3 <<< "$line" | tr -s ' ' | tr '\n' ';')"; return 1; fi
    log_ok "$et: önkoşullar tamam (boşta, eğitim yok, htb + yaprak limiti $LINK_QUEUE_BYTES B, sürü adresli soket yok; bekleme $i sn)"
    return 0
}

# --- Tek koşu --- Bir koşuyu başından sonuna yürütür. Argümanlar: plan sırası, çift, sahne, mod, deneme. Dönüş: 0
# sürdür, 2 dur (baslatilamadi).
kosu_yap() {
    local ps="$1" cf="$2" sh="$3" md="$4" dn="$5" d rc=0 id bekle_rc durdur_rc x0 x1 dosyalar sonuc neden artik xid uyarilar=() bit
    d="$CIKTI/$(printf 'kosu_%03d_%s_%s' "$ps" "$sh" "$md")"
    mkdir -p "$d"
    log_info "== koşu $ps (çift $cf, $sh, $md, deneme $dn) =="
    onkosul "koşu $ps" || fail_stop "koşu $ps: önkoşul sağlanmadı; otomasyon durdu (koşu başlatılmadı, kayda koşu satırı yazılmadı)"
    x0="$(xid_say)"
    kayit kosu_basi "plan_sira=$ps" "cift=$cf" "sahne_kimligi=$sh" "mod=$md" "deneme=$dn" || fail_stop "koşu $ps: kosu_basi yazılamadı"
    ACIK_SIRA="$ps"
    KENDI_KOSU=1
    kosu_cagir baslat --arac "$N_ARAC" --yer-istasyonu var --mimari "$md" --sahne "$sh" > "$d/baslat.log" 2>&1 || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        log_fail "koşu $ps: kosu.sh baslat başarısız (çıkış $rc; $(goreli "$d")/baslat.log); 'baslatilamadi' yazılıyor ve otomasyon duruyor"
        [[ ! -f "$KOK/aktif" ]] || kosu_cagir temizle > /dev/null 2>&1 || true
        KENDI_KOSU=0
        plani kosu-sonu --plan "$PLAN" --plan-sira "$ps" --kosu-kok "$KOK" --sonuc baslatilamadi "$KAYIT" "baslat_cikis=$rc" "neden=kosu.sh baslat çıkış $rc" \
            || log_fail "koşu $ps: kosu_sonu yazılamadı"
        ACIK_SIRA=""
        return 2
    fi
    id="$(cat "$KOK/aktif")"
    echo "$id" > "$ACIK_KOSU"
    log_ok "koşu $ps: koşu $id başladı"
    # Bekleme süresi kosu.sh bekle'nin öntanımlısıdır (GCS_UST_SN + KOSU_BEKLE_PAYI_SN). Zaman aşımı H
    # (ZAMAN_ASIMI_H_SN) koordinatörde t0'dan sayılır. Aşımda COMPLETE gelmez, çıkış 1 olur ve koşu tamamlanamadi
    # yazılır. bekle arka planda çalışır ve wait ile beklenir. Böylece Ctrl-C ya da SIGTERM bekleme sürerken hemen
    # işlenir. Çıkış kancası kendi koşusunu temizler, bekle de koşu bitince kendiliğinden çıkar.
    "$KOSU" bekle > "$d/bekle.log" 2>&1 9>&- &
    BEKLE_PID=$!
    bekle_rc=0; wait "$BEKLE_PID" || bekle_rc=$?
    BEKLE_PID=""
    if [[ "$bekle_rc" -eq 0 ]]; then log_ok "koşu $ps: yer istasyonu çıkış 0"; else log_warn "koşu $ps: kosu.sh bekle çıkış $bekle_rc (tamamlanamadı yazılır; otomasyon sürer)"; fi
    durdur_rc=0; kosu_cagir durdur > "$d/durdur.log" 2>&1 || durdur_rc=$?
    if [[ "$durdur_rc" -ne 0 ]]; then
        log_fail "koşu $ps: kosu.sh durdur çıkış $durdur_rc; kendi koşusu temizleniyor"
        uyarilar+=("kosu.sh durdur çıkış $durdur_rc")
        [[ ! -f "$KOK/aktif" ]] || kosu_cagir temizle >> "$d/durdur.log" 2>&1 || true
    fi
    KENDI_KOSU=0
    read -r bit_iso bit_ns <<< "$(python3 -I "$PLANI" an)"
    bit="{\"duvar_iso\":\"$bit_iso\",\"monotonik_ns\":$bit_ns}"
    olcum_yap "$id" "$d/olcum.log"
    if [[ "$OLCUM_DURUM" == yazildi ]]; then log_ok "koşu $ps: $(head -n 1 "$d/olcum.log" | cut -c1-300)"; else log_warn "koşu $ps: kosu_olcum_yok ($OLCUM_NEDEN)"; fi
    artik=true
    kalan_yok "koşu $ps" || { artik=false; uyarilar+=("$ARTIK_UYARI"); }
    x1="$(xid_say)"
    dosyalar="$(grep -lE "$GPU_HATA_DESENI" "$KOK/$id"/*.log "$KOK/$id"/*.out 2>/dev/null | xargs -r -n1 basename | tr '\n' ' ' || true)"
    xid=false
    if [[ "$x1" != "$x0" || -n "$dosyalar" ]]; then
        xid=true; GPU_DUSTU=1
        uyarilar+=("GPU hata izi (Xid $x0 → $x1; dosyalar: ${dosyalar:-yok})")
        log_fail "koşu $ps: GPU hata izi (Xid $x0 → $x1; dosyalar: ${dosyalar:-yok}); otomasyon duruyor, koşu yeniden denenmez, kayıt saklandı"
    fi
    if [[ "$bekle_rc" -eq 0 ]]; then sonuc=tamamlandi; neden=null; else sonuc=tamamlanamadi; neden="kosu.sh bekle çıkış $bekle_rc"; fi
    local u_metin=""
    if [[ "${#uyarilar[@]}" -gt 0 ]]; then u_metin="$(printf '%s | ' "${uyarilar[@]}")"; fi
    plani kosu-sonu --plan "$PLAN" --plan-sira "$ps" --kosu-kok "$KOK" --kosu-kimligi "$id" --sonuc "$sonuc" "$KAYIT" "neden=$neden" "baslat_cikis=0" \
        "bekle_cikis=$bekle_rc" "durdur_cikis=$durdur_rc" "bitis=$bit" "kosu_olcum_durumu=$OLCUM_DURUM" "kosu_olcum_neden=${OLCUM_NEDEN:-null}" \
        "artik_yok=$artik" "xid_izi=$xid" "uyarilar=${u_metin:-[]}" || fail_stop "koşu $ps: kosu_sonu yazılamadı"
    rm -f "$ACIK_KOSU"
    ACIK_SIRA=""
    OTURUM_KOSULAN=$((OTURUM_KOSULAN + 1))
    log_info "koşu $ps: $sonuc; kosu_olcum: $OLCUM_DURUM; kayıt: $(goreli "$KAYIT")"
    return 0
}

# --- Akış ---
for c in tc ss pgrep flock journalctl python3; do have_cmd "$c" || fail_stop "Araç yok: $c"; done
[[ -x "$KOSU" ]] || fail_stop "Koşu betiği yok: $KOSU"
[[ -f "$OLCUM" ]] || fail_stop "Ölçüm yazıcısı yok: $OLCUM"
[[ -x "$OLCUM_PY" ]] || fail_stop "Python yok: $OLCUM_PY"
plan_hazirla
TMP_DIR="$(mktemp -d)"
n_kosu="$(python3 -I -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["kosular"]))' "$PLAN")"
plan_sha="$(sha256sum "$PLAN" | cut -d' ' -f1)"
kayit oturum_basi "plan_sha256=$plan_sha" "bolum=$BOLUM" "kosu_sayisi=$n_kosu" "pid=$$" || fail_stop "Kayıt açılamadı: $(goreli "$KAYIT")"
OTURUM_ACIK=1
log_info "Çıktı: $(goreli "$CIKTI"); plan $n_kosu koşu; araç sayısı $N_ARAC (UAV_SYS_IDS); ROS $ROS_DISTRO, PX4 $PX4_TAG"

# Önceki oturumdan açık kalan koşu (kosu_basi var, kosu_sonu yok) yalnız kendi koşusuysa temizlenir ve "kesildi"
# yazılır. Yabancı aktif koşuya dokunulmaz.
durum_out="$(python3 -I "$PLANI" durum "$KAYIT")" || fail_stop "Kayıt okunamadı: $(goreli "$KAYIT")"
acik="$(sed -n 's/^acik //p' <<< "$durum_out")"
if [[ -n "$acik" ]]; then
    kendi=""; [[ -f "$ACIK_KOSU" ]] && kendi="$(cat "$ACIK_KOSU")"
    if [[ -f "$KOK/aktif" && "$(cat "$KOK/aktif")" != "$kendi" ]]; then
        fail_stop "Önceki oturumdan açık koşu $acik var ama aktif koşu ($(cat "$KOK/aktif")) kayıtlı kendi koşusu (${kendi:-yok}) değil; yabancı olabilir, dokunulmadı"
    fi
    ACIK_SIRA="$acik"
    [[ ! -f "$KOK/aktif" ]] || KENDI_KOSU=1
    log_warn "Önceki oturumda yarıda kalan koşu $acik (${kendi:-koşu klasörü yok}): temizlenip 'kesildi' yazılıyor (yeniden koşulmaz)"
    kesilen_kapat "önceki oturum yarıda kaldı"
    durum_out="$(python3 -I "$PLANI" durum "$KAYIT")" || fail_stop "Kayıt okunamadı"
fi
read -r -a BITEN <<< "$(sed -n 's/^biten//p' <<< "$durum_out")"
[[ "${#BITEN[@]}" -eq 0 ]] || log_info "Kayıtta bitişi olan ${#BITEN[@]} koşu atlanacak: ${BITEN[*]}"

[[ ! -f "$KOK/aktif" ]] || fail_stop "Bitmemiş bir koşu var ($(cat "$KOK/aktif")); otomasyon yabancı koşuya dokunmaz"
snapshot once
durum_son=tamamlandi; neden_son="null"
# Döngü girdisi fd 3'tür, koşu betikleri onu tüketmesin.
while read -r -u 3 ps cf sh md dn; do
    if [[ " ${BITEN[*]-} " == *" $ps "* ]]; then continue; fi
    rc=0; kosu_yap "$ps" "$cf" "$sh" "$md" "$dn" || rc=$?
    if [[ "$rc" -eq 2 ]]; then durum_son=hata; neden_son="koşu $ps başlatılamadı"; break; fi
    if [[ "$GPU_DUSTU" -eq 1 ]]; then durum_son=durduruldu; neden_son="koşu $ps sonrası GPU hata izi"; break; fi
done 3< <(python3 -I "$PLANI" kosular "$PLAN")

kayit oturum_sonu "durum=$durum_son" "neden=$neden_son" "kosulan=$OTURUM_KOSULAN" || log_fail "oturum_sonu yazılamadı"
OTURUM_ACIK=0
out="$(python3 -I "$PLANI" ozet "$PLAN" "$KAYIT" --md "$OZET" 2>&1)" || log_fail "Özet yazılamadı: $out"
while IFS= read -r line; do [[ "$line" != "| "* ]] || continue; [[ -z "$line" ]] || log_info "  $line"; done <<< "$out"
if out="$(python3 -I "$ROOT_DIR/kosu/yardimci/sozlesme_dogrula.py" --yapilandirma "$DENEY_ENV" "$KAYIT" 2>&1)"; then log_ok "Kayıt sözleşmeden geçti: $(tail -n 1 <<< "$out")"; else log_fail "Kayıt sözleşmeden geçmedi: $out"; fi
case "$durum_son" in
    tamamlandi) log_ok "Bu oturumda $OTURUM_KOSULAN koşu yürütüldü; özet: $(goreli "$OZET")" ;;
    *) log_fail "Otomasyon durdu: $neden_son (kayıt saklandı: $(goreli "$KAYIT"))" ;;
esac
component_finish "$COMPONENT_NAME" "tamamlandı ($OTURUM_KOSULAN koşu; özet $(goreli "$OZET"))"
