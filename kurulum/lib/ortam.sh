#!/usr/bin/env bash
# ortam.sh (lib): ortam kaydı işlevleri. Kurulu apt paketlerini ve NVIDIA/CUDA sürümlerini okur.
# common.sh'ten sonra kaynak alınır ve rapor.sh tarafından kullanılır.
# Kayıtlar yalnız izleme içindir, kurulumu kısıtlamaz. Tarih, makine adı ve kullanıcı adı içermez, LC_ALL=C ile
# sıralıdır.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo "Bu dosya doğrudan çalıştırılmaz; bir betikten 'source' edilir." >&2
    exit 1
fi

# shellcheck disable=SC2034  # değişkenler bu kitaplığı kaynaklayan betiklerde kullanılır
ORTAM_APT_FILE="$SETUP_DIR/surumler/apt-surumleri.txt"
# shellcheck disable=SC2034
ORTAM_NV_FILE="$SETUP_DIR/surumler/nvidia-cuda.txt"

# Kurulu paketleri "paket sürüm mimari" satırları olarak yazar (sırasız). İsteğe bağlı dpkg-query desenleri alır.
# Kurulu sayılan durumlar: "ii" (kurulu) ve "hi" (kurulu ve apt-mark hold'lu).
# Desen eşleşmezse hata göstermeden boş çıktı verir.
ortam_dpkg_kurulu() {
    dpkg-query -W -f='${db:Status-Abbrev} ${Package} ${Version} ${Architecture}\n' "$@" 2>/dev/null \
        | awk '$1 == "ii" || $1 == "hi" { print $2, $3, $4 }' || true
}

# Kurulu (hold'lu dahil) bütün apt paketlerini "paket sürüm mimari" biçiminde sıralı yazar.
ortam_apt_now() {
    ortam_dpkg_kurulu | LC_ALL=C sort
}

# Kurulu en yeni çekirdek sürümünü yazar (ör. "7.0.0-43-generic"). Yoksa boş bırakır.
ortam_en_yeni_cekirdek() {
    ortam_dpkg_kurulu 'linux-image-[0-9]*' | awk '{ sub(/^linux-image-/, "", $1); print $1 }' | sort -V | tail -n 1 || true
}

# İlk satıra "sürücü=… cuda=…" yazar. Sonra adı nvidia, libnvidia ya da cuda ile başlayan apt paketlerini listeler
# (yoksa "apt: yok").
ortam_nvidia_now() {
    local drv cuda pk
    drv="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | sed -n 1p || true)"
    cuda="$(nvidia-smi 2>/dev/null | sed -n 's/.*CUDA Version: *\([0-9][0-9.]*\).*/\1/p' | sed -n 1p || true)"
    echo "sürücü=${drv:-yok} cuda=${cuda:-yok}"
    pk="$(ortam_apt_now | awk '$1 ~ /^(nvidia|libnvidia|cuda)/')"
    if [[ -n "$pk" ]]; then echo "$pk"; else echo "apt: yok"; fi
    echo "# not: torch CUDA kütüphaneleri pip ile gelir; sürümleri kurulum/surumler/python-requirements.lock.txt içindedir"
}

# İki paket listesi arasındaki farkı sıralı yazar: "+ paket sürüm mimari" (eklenen), "- …" (kaldırılan),
# "~ paket eski -> yeni mimari" (sürümü değişen).
ortam_apt_diff() {
    awk '
        FNR == NR { old[$1 " " $3] = $2; next }
        { k = $1 " " $3; seen[k] = 1
          if (!(k in old)) print "+ " $1 " " $2 " " $3
          else if (old[k] != $2) print "~ " $1 " " old[k] " -> " $2 " " $3 }
        END { for (k in old) if (!(k in seen)) { split(k, a, " "); print "- " a[1] " " old[k] " " a[2] } }
    ' "$1" "$2" | LC_ALL=C sort -k2
}
