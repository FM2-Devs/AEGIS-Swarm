#!/usr/bin/env bash
# ortam.sh: proje ortamını kabuğa yükler (ROS 2, Python sanal ortamı, RMW, alan kimliği).
# Doğrudan çalıştırılmaz, kabuğa alınır: source kurulum/ortam.sh Sırayla ROS 2 setup.bash dosyasını, .venv
# etkinleştirmesini ve RMW ile ROS_DOMAIN_ID ayarlarını uygular. Birden çok kez kaynaklanması zararsızdır ve set -u
# kullanan kabukları bozmaz. ROS_LOCALHOST_ONLY ayarlanmaz, çünkü araçlar arası trafik sürü ağı üzerinden akar. Fast DDS
# için yapilandirma/fastdds_profil.xml dosyası kullanılır. Profildeki ${SWARM_BIND_ADDR} yer tutucusu her sürecin kendi
# sürü adresidir. Bu değişkeni süreci başlatan betik ayarlar, burada ayarlanmaz. Değişken tanımsızsa Fast DDS bir hata
# satırı basar ve profili yüklemeden varsayılan ayarlarla çalışır. Bu yüzden başlatıcılar değişkeni her zaman açıkça
# verir.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo "Bu dosya doğrudan çalıştırılmaz; kabuğa alın:  source kurulum/ortam.sh" >&2
    exit 1
fi

_proje_env_main() {
    local here root distro ros_setup venv_act
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    root="$(dirname "$here")"
    distro="$(sed -n 's/^ROS_DISTRO="\(.*\)"/\1/p' "$here/surumler/versions.env" 2>/dev/null | sed -n 1p)"
    ros_setup="/opt/ros/${distro}/setup.bash"
    venv_act="$root/.venv/bin/activate"

    # ROS ve venv betikleri set -u ile uyumlu değildir, geçici olarak kapatılır.
    local had_u=0
    [[ $- == *u* ]] && had_u=1
    set +u

    if [[ -n "$distro" && -f "$ros_setup" ]]; then
        # shellcheck disable=SC1090
        source "$ros_setup"
    else
        echo "(!) ROS 2 ${distro:-?} kurulu değil: ${ros_setup} yok (kurulum/adimlar/10_ros2_jazzy.sh)" >&2
    fi

    if [[ -f "$venv_act" ]]; then
        if [[ "${VIRTUAL_ENV:-}" != "$root/.venv" ]]; then
            # shellcheck disable=SC1090
            source "$venv_act"
        fi
    else
        echo "(!) Python venv yok: $root/.venv (kurulum/adimlar/40_python_ortami.sh)" >&2
    fi

    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
    export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}"
    local dds_profile="$root/yapilandirma/fastdds_profil.xml"
    if [[ -f "$dds_profile" ]]; then
        export FASTRTPS_DEFAULT_PROFILES_FILE="$dds_profile"
        export RMW_FASTRTPS_USE_QOS_FROM_XML=1
    else
        echo "(!) Fast DDS profili yok: $dds_profile" >&2
    fi
    export ROOT_DIR="$root"
    export PROJE_ROOT="$root"

    [[ "$had_u" -eq 1 ]] && set -u
    return 0
}
_proje_env_main
unset -f _proje_env_main
