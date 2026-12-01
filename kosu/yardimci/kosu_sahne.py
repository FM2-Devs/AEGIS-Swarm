#!/usr/bin/env python3
"""Koşu sahnesini çözer ve koşudan önce denetler. kosu.sh baslat --sahne tarafından çağrılır. Yalnız standart kitaplığı
kullanır.

Kullanım:
  kosu_sahne.py denetle <sahne kimliği | sahne.json yolu> [--yapilandirma <deney.env>] [--klasor <sahne kökü>]
        Başarılıysa standart çıktıya üç satır yazar: sahne kimliği, sahne dosyası, dünya dosyası. Yollar yalnız betik
        içindir, koşu kaydına yazılmaz. Hata olursa (-) satırları standart hataya yazılır ve çıkış kodu 1 olur. Kullanım
        hatasında çıkış kodu 2'dir.

Çözüm: `.json` ile biten ya da `/` içeren argüman dosya yolu sayılır. Aksi halde argüman sahne kimliğidir ve <sahne
kökü>/<bölüm>/<kimlik>.json aranır (öntanımlı kök .generated/sahneler, tam eşleşme gerekir). Dünya dosyası, sahne
dosyasının yanındaki aynı adlı `.sdf` dosyasıdır. Denetimler:
  1. Sahne dosyası sozlesme_dogrula.py sahne kurallarından geçer. Kalkış alanı da denetlenir: UAV_START_POSES
     noktalarının her birinin SAHNE_KALKIS_YARICAP_M yarıçapında bina, araç, bariyer, moloz ve hedef yoktur. Noktalar
     kosu.sh'ın PX4'e verdiği değerlerle aynıdır.
  2. Kimlikle çözüldüyse dosyadaki sahne_kimligi aynı kimliktir.
  3. Dünya dosyası, sahne_uret.py --dunya ile yeniden üretilen dosyayla bayt bayt aynıdır.
  4. Dünya dosyasının dünya adı SIM_WORLD ile aynıdır ve dosya `<plugin>` öğesi içermez.
"""
import argparse
import glob
import os
import re
import subprocess
import sys
import tempfile

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sozlesme_dogrula as SD  # noqa: E402

SAHNE_URET = os.path.join(KOK, "dunya", "uretim", "sahne_uret.py")
DUNYALAR = os.path.join(KOK, "dunya", "dunyalar")
ESKI_SAHNE_KOKU = os.path.join(KOK, ".generated", "sahneler")
DUNYA_ADI_RE = re.compile(rb'<world\s+name="([^"]*)"')


class SahneHatasi(Exception):
    pass


def sahne_dosyalari(kimlik, eski_klasor=ESKI_SAHNE_KOKU, bolum=None):
    """Bir sahne kimliğinin dosyalarını [(bölüm, sahne.json, dünya.sdf, hedefler.json)] olarak döndürür. Önce
    dunya/dunyalar/<bölüm>/<kimlik>/ altına bakar. Bulamazsa yedek konumda <eski_klasor>/<bölüm>/<kimlik>.json, .sdf ve
    _hedefler.json arar."""
    b = glob.escape(bolum) if bolum else "*"
    sonuc = []
    for y in sorted(glob.glob(os.path.join(DUNYALAR, b, glob.escape(kimlik), "sahne.json"))):
        d = os.path.dirname(y)
        sonuc.append((os.path.basename(os.path.dirname(d)), y, os.path.join(d, "dunya.sdf"), os.path.join(d, "hedefler.json")))
    if sonuc:
        return sonuc
    for y in sorted(glob.glob(os.path.join(glob.escape(eski_klasor), b, f"{glob.escape(kimlik)}.json"))):
        taban = os.path.splitext(y)[0]
        sonuc.append((os.path.basename(os.path.dirname(y)), y, taban + ".sdf", taban + "_hedefler.json"))
    return sonuc


def coz(arg, klasor):
    """Argümandan (sahne dosyası, dünya dosyası, beklenen kimlik ya da None) üçlüsünü üretir."""
    if arg.endswith(".json") or "/" in arg:
        yol = os.path.abspath(arg)
        if not os.path.isfile(yol):
            raise SahneHatasi(f"sahne dosyası yok: {arg}")
        beklenen = None
        dunya = os.path.join(os.path.dirname(yol), "dunya.sdf") if os.path.basename(yol) == "sahne.json" else os.path.splitext(yol)[0] + ".sdf"
    else:
        if not SD.KIMLIK_RE.match(arg):
            raise SahneHatasi(f"sahne kimliği geçersiz: {arg!r} (1-64 karakter, yalnız harf/rakam/_/-)")
        bulunan = sahne_dosyalari(arg, klasor)
        if not bulunan:
            raise SahneHatasi(f"sahne kimliği bulunamadı: {arg} (dunya/dunyalar/<bölüm>/{arg}/sahne.json ve {os.path.relpath(klasor, KOK)}/<bölüm>/{arg}.json yok)")
        if len(bulunan) > 1:
            raise SahneHatasi(f"sahne kimliği birden çok bölümde: {', '.join(os.path.relpath(b[1], KOK) for b in bulunan)}")
        _, yol, dunya, _ = bulunan[0]
        beklenen = arg
    if not os.path.isfile(dunya):
        raise SahneHatasi(f"dünya dosyası yok: {kisa(dunya)} (sahne_uret.py --dunya ile üretilir)")
    return yol, dunya, beklenen


def kisa(yol):
    r = os.path.relpath(yol, KOK)
    return yol if r.startswith("..") else r


def dunya_icerik_denetle(bayt, sim_world):
    """Dünya dosyası içeriğini denetler: tek dünya olmalı, adı SIM_WORLD olmalı, `<plugin>` bulunmamalı. Hata
    iletilerini liste olarak döndürür."""
    hatalar = []
    adlar = [a.decode("utf-8", "replace") for a in DUNYA_ADI_RE.findall(bayt)]
    if adlar != [sim_world]:
        hatalar.append(f"dünya adı SIM_WORLD ({sim_world!r}) ile aynı tek dünya olmalı (bulunan: {adlar})")
    if b"<plugin" in bayt:
        hatalar.append("dünya dosyası <plugin> öğesi içeremez (eklentiler sunucu yapılandırmasından yüklenir)")
    return hatalar


def denetle(arg, yap_yolu, klasor):
    """Bütün denetimleri yapar ve (kimlik, sahne yolu, dünya yolu) döndürür. Hata varsa bütün hataları içeren
    SahneHatasi fırlatır."""
    c = SD.Yapilandirma(SD.yapilandirma_yukle(yap_yolu))
    yol, dunya, beklenen = coz(arg, klasor)
    try:
        sahne = SD.json_oku(yol)
    except (OSError, ValueError) as e:
        raise SahneHatasi(f"sahne dosyası okunamadı ({kisa(yol)}): {e}")
    hatalar = [f"sahne doğrulayıcı: {h}" for h in SD.dogrula_sahne(c, sahne)]
    kimlik = sahne.get("sahne_kimligi") if isinstance(sahne, dict) else None
    if beklenen is not None and kimlik != beklenen:
        hatalar.append(f"sahne dosyasındaki sahne_kimligi ({kimlik!r}) istenen kimlikle ({beklenen}) aynı değil")
    # Geçersiz sahneden dünya dosyası yeniden üretilemez.
    if hatalar:
        raise SahneHatasi("\n".join(hatalar))
    with open(dunya, "rb") as f:
        mevcut = f.read()
    with tempfile.TemporaryDirectory(prefix="kosu_sahne_") as gecici:
        cikti = os.path.join(gecici, "dunya.sdf")
        r = subprocess.run([sys.executable, "-I", SAHNE_URET, "--dunya", yol, "--cikti", cikti, "--yapilandirma", yap_yolu],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SahneHatasi(f"dünya dosyası yeniden üretilemedi (sahne_uret.py --dunya çıkış {r.returncode}): {r.stderr.strip()}")
        with open(cikti, "rb") as f:
            yeniden = f.read()
    if mevcut != yeniden:
        hatalar.append(f"dünya dosyası ({kisa(dunya)}, {len(mevcut)} bayt) sahne dosyasından yeniden üretilenle ({len(yeniden)} bayt) bayt eşit değil; "
                       "dünya dosyası eski ya da değiştirilmiş (sahne_uret.py --dunya ile yeniden üretin)")
    hatalar += dunya_icerik_denetle(mevcut, c.h.get("SIM_WORLD"))
    if hatalar:
        raise SahneHatasi("\n".join(hatalar))
    return kimlik, yol, dunya


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("komut", choices=["denetle"])
    ap.add_argument("sahne")
    ap.add_argument("--yapilandirma", default=os.path.join(KOK, "yapilandirma", "deney.env"))
    ap.add_argument("--klasor", default=os.path.join(KOK, ".generated", "sahneler"))
    ns = ap.parse_args(argv)
    try:
        kimlik, yol, dunya = denetle(ns.sahne, ns.yapilandirma, ns.klasor)
    except SahneHatasi as e:
        for satir in str(e).splitlines():
            print(f"(-) {satir}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"(-) Yapılandırma okunamadı: {e}", file=sys.stderr)
        return 2
    print(kimlik)
    print(yol)
    print(dunya)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
