#!/usr/bin/env python3
"""Bölge ve rota dosyasını (yapilandirma/bolge_rota.json) yapilandirma/deney.env değerlerinden üretir.

Kullanım:
  dunya/uretim/rota_uret.py                  yapilandirma/bolge_rota.json yazar ve sozlesme_dogrula.py ile doğrular
  dunya/uretim/rota_uret.py --check          dosya yapılandırmadan üretilenle bayt bayt aynı değilse çıkış 1
  dunya/uretim/rota_uret.py --cikti <yol>    başka yola yazar (--check ile birlikte: o dosyayı denetler)
  dunya/uretim/rota_uret.py --env <yol>      başka yapılandırma dosyası
Alan değerleri yapılandırmada değiştirilebilir, dosya yeniden üretilebilir. Çıktı belirlenimcidir.
Yalnız standart kitaplık kullanır.
Çıkış: 0 tamam, 1 güncel değil ya da doğrulama hatası, 2 kullanım ya da okuma hatası.
"""
import os
import subprocess
import sys

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_vehicle"))

from swarm_vehicle import rota  # noqa: E402


def ana(argv):
    kontrol, cikti, env = False, os.path.join(KOK, "yapilandirma", "bolge_rota.json"), None
    a = list(argv)
    while a:
        k = a.pop(0)
        if k == "--check":
            kontrol = True
        elif k in ("--cikti", "--env") and a:
            if k == "--cikti":
                cikti = a.pop(0)
            else:
                env = a.pop(0)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    try:
        metin = rota.json_metni(rota.uret(rota.deney_env_oku(env)))
    except (OSError, ValueError) as e:
        print(f"(-) Yapılandırma okunamadı ya da geçersiz: {e}", file=sys.stderr)
        return 2
    ad = os.path.relpath(cikti, KOK) if cikti.startswith(KOK) else os.path.basename(cikti)
    if kontrol:
        try:
            with open(cikti, encoding="utf-8") as f:
                mevcut = f.read()
        except OSError as e:
            print(f"(-) {ad} okunamadı: {e}")
            return 1
        if mevcut == metin:
            print(f"(+) {ad} güncel (yapılandırmadan üretilenle bayt bayt aynı)")
            return 0
        print(f"(-) {ad} güncel değil: yapılandırmadan üretilenden farklı (yeniden üretmek için: python3 dunya/uretim/rota_uret.py)")
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(cikti)), exist_ok=True)
    gecici = cikti + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(metin)
    os.replace(gecici, cikti)
    print(f"(i) Yazıldı: {ad}")
    sonuc = subprocess.run([sys.executable, "-I", os.path.join(KOK, "kosu", "yardimci", "sozlesme_dogrula.py"), cikti, *(["--yapilandirma", env] if env else [])],
                           capture_output=True, text=True, check=False)
    if sonuc.returncode == 0:
        print("(+) Doğrulayıcı kabul etti (sozlesme_dogrula.py: GEÇERLİ)")
        return 0
    print(f"(-) Doğrulayıcı reddetti:\n{sonuc.stdout}{sonuc.stderr}")
    return 1


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
