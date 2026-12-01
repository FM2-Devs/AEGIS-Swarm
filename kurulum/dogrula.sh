#!/usr/bin/env bash
# dogrula.sh: kurulum adımlarını salt okunur olarak doğrular.
# Her adım betiğini (kurulum/adimlar/NN_*.sh) --verify ile çalıştırır. Bir adım başarısız olsa da hepsi çalışır.
# Sonda sonuç tablosunu yazar ve .generated/kurulum_raporu.md dosyasını üretir. Biri başarısızsa çıkış kodu 1 olur.
# Root ya da sudo gerekmez.
# Kullanım: kurulum/dogrula.sh [-h]
set -Eeuo pipefail
# shellcheck source=lib/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
# shellcheck source=lib/rapor.sh
source "$SETUP_DIR/lib/rapor.sh"

case "${1:-}" in
    "") ;;
    -h|--help) print_help; exit 0 ;;
    *) echo "Bilinmeyen argüman: $1" >&2; echo "Kullanım: ${0##*/} [-h]" >&2; exit 2 ;;
esac

START=$SECONDS
discover_steps
SELECTED_FILES=("${STEP_FILES[@]}")
run_steps 0 --verify

rc=0
total=$((SECONDS - START))
print_steps_table "$total" || rc=$?
load_versions
write_install_report verify "$total"
if [[ "$rc" -eq 0 ]]; then log_ok "Tüm doğrulamalar geçti"; else log_fail "Başarısız doğrulama var"; fi
exit "$rc"
