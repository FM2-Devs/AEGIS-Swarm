#!/usr/bin/env python3
"""Koşu CPU eşlemesi: plan, koşu ortasında gerçek değerlerin kaydı ve kayıt denetimi.

Her çıkarım işçisine, diğer işçilerle çakışmayan ve aynı fiziksel çekirdeğe ait iki mantıksal CPU verilir. Gazebo, PX4
SITL, araç ve yer istasyonu süreçleri ile izleme süreçleri bu kümelerin dışında kalır. Eşleme uçta ve merkezi modda
aynıdır.

Kullanım:
  python3 -I cpu_esleme.py plan --arac N [--yapilandirma <deney.env>]
      Planı `anahtar=değer` satırlarıyla yazar: `sabitleme=1|0`. Sabitleme açıksa ayrıca `izinli=<cpulist>`,
      `diger=<cpulist>` ve `isci_<k>=<cpulist>` yazılır (k araç sırası). Plan kurulamazsa (iki mantıksal CPU'lu çekirdek
      kümesi yok ya da diğer süreçlere CPU kalmıyor) nedeni stderr'e yazar ve 1 ile çıkar. Sessiz yedek yoktur.
  python3 -I cpu_esleme.py kaydet <koşu_klasörü> [--bekle-sn S] [--yapilandirma <deney.env>]
      Koşunun süreç gruplarındaki (kosu.json `surecler`) bütün süreçlerin ve iş parçacıklarının gerçek CPU kümesini
      (sched_getaffinity) okur ve <koşu_klasörü>/kayit/cpu_esleme.json'a atomik olarak yazar. Şunlar tamamlanana dek en
      çok S sn bekler (öntanımlı ISCI_HAZIR_SN):
      beklenen işçiler çalışıyor, planlanan kümeye sabitlenmiş ve hazır (isci_kaynak kaydı başlamış), araç süreci başına
      bir mavsdk_server ayakta. Beklenen işçi sayısı uçta araç süreci başına bir, merkezi modda yer istasyonunda araç
      başına birdir. Süre dolarsa ya da bir süreç grubu yaşamıyorsa eksikleri `eksik` alanına yazarak kaydeder ve 1 ile
      çıkar.
`denetle` ve `karsilastir` işlevleri kayıt denetimi için dışarıdan çağrılır. Yalnız standart kitaplığı ve
swarm_vehicle'ın saf yardımcılarını kullanır. """
import datetime
import json
import os
import sys
import time

BURASI = os.path.dirname(os.path.abspath(__file__))
KOK = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, os.path.join(KOK, "suru", "swarm_vehicle"))
sys.path.insert(0, BURASI)
from swarm_vehicle import cikarim_yardimci as Y  # noqa: E402
from sozlesme_dogrula import yapilandirma_yukle  # noqa: E402

ISCI_MODULU = "swarm_vehicle.cikarim_isci"
KAYIT_ADI = os.path.join("kayit", "cpu_esleme.json")


# --- Plan ---
def plan_kur(ham, n_arac, kumeler=None, izinli=None, kimlikler=None):
    """Sabitleme açıksa cpu_plani (Y) sonucunu araç kimlikleriyle birlikte döndürür, kapalıysa None. Yetersizlikte
    Y.CpuPlaniHatasi fırlatır."""
    if ham.get("ISCI_CPU_SABITLE", "0") != "1":
        return None
    kumeler = Y.cpu_cekirdek_kumeleri() if kumeler is None else [tuple(k) for k in kumeler]
    izinli = Y.cpu_izinli() if izinli is None else set(izinli)
    p = Y.cpu_plani(n_arac, kumeler, int(ham["ISCI_MANTIKSAL_CPU"]), izinli)
    if kimlikler is not None:
        for i in p["isciler"]:
            i["arac_kimligi"] = kimlikler[i["arac_sirasi"] - 1]
    return p


def komut_plan(n_arac, ham):
    """plan komutu: planı `anahtar=değer` satırlarıyla basar. Kurulamazsa 1 döndürür."""
    try:
        p = plan_kur(ham, n_arac)
    except Y.CpuPlaniHatasi as e:
        print(f"CPU planı kurulamıyor: {e}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"CPU topolojisi ya da izinli küme okunamadı: {e}", file=sys.stderr)
        return 1
    if p is None:
        print("sabitleme=0")
        return 0
    print("sabitleme=1")
    print(f"izinli={Y.cpu_listesi_yaz(Y.cpu_izinli())}")
    print(f"diger={Y.cpu_listesi_yaz(p['diger'])}")
    for i in p["isciler"]:
        print(f"isci_{i['arac_sirasi']}={Y.cpu_listesi_yaz(i['cpu'])}")
    return 0


# --- Gerçek değerler ---
def _stat(pid):
    """(komut adı, süreç grubu) ya da None (süreç yok)."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            s = f.read()
    except OSError:
        return None
    i, j = s.find("("), s.rfind(")")
    alanlar = s[j + 2:].split()
    # /proc/<pid>/stat alanları: [0] durum, [1] ebeveyn, [2] süreç grubu.
    return s[i + 1:j], int(alanlar[2])


def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
    except OSError:
        return []


def _arg(cmd, ad):
    return int(cmd[cmd.index(ad) + 1]) if ad in cmd and cmd.index(ad) + 1 < len(cmd) and cmd[cmd.index(ad) + 1].isdigit() else None


def surecleri_oku(gruplar):
    """Verilen süreç gruplarındaki ({pgid: grup adı}) süreçlerin gerçek CPU kümelerini okur. Okunurken kapanan süreç
    atlanır."""
    kayitlar = []
    for ad in os.listdir("/proc"):
        if not ad.isdigit():
            continue
        pid = int(ad)
        st = _stat(pid)
        if st is None or st[1] not in gruplar:
            continue
        cmd = _cmdline(pid)
        isci = any(x == ISCI_MODULU for x in cmd)
        try:
            cpu = sorted(os.sched_getaffinity(pid))
            tlar = []
            for t in os.listdir(f"/proc/{pid}/task"):
                try:
                    tlar.append(tuple(sorted(os.sched_getaffinity(int(t)))))
                except OSError:
                    pass
        except OSError:
            continue
        kayitlar.append({"grup": gruplar[st[1]], "ad": st[0], "pid": pid, "tur": "isci" if isci else "diger",
                         "arac_sirasi": _arg(cmd, "--arac-sirasi") if isci else None, "arac_kimligi": _arg(cmd, "--arac-kimligi") if isci else None,
                         "cpu": cpu, "is_parcacigi_sayisi": len(tlar), "is_parcacigi_cpu": [list(x) for x in sorted(set(tlar))]})
    return sorted(kayitlar, key=lambda r: (r["grup"], r["pid"]))


def beklenen_sayilar(kosu):
    """(beklenen işçi sayısı, beklenen mavsdk_server sayısı) döndürür. Uçta araç süreci başına bir işçi, merkezi modda
    yer istasyonunda araç başına bir işçi beklenir. Araç süreci başına bir mavsdk_server beklenir."""
    adlar = [s["ad"] for s in kosu.get("surecler", [])]
    arac = sum(1 for a in adlar if a.startswith("arac_"))
    if kosu.get("mimari_modu") == "merkezi":
        isci = int(kosu.get("arac_sayisi") or 0) if "yer_istasyonu" in adlar else 0
    else:
        isci = arac
    return isci, arac


def eksikler(surecler, plan, n_isci, n_mavsdk, kayit_klasoru):
    """Beklenen durumdan eksik olanların iletilerini listeler (işçi sayısı, planlanan küme, isci_kaynak kaydı,
    mavsdk_server)."""
    e = []
    isciler = [s for s in surecler if s["tur"] == "isci"]
    if len(isciler) != n_isci:
        e.append(f"çalışan işçi {len(isciler)} (beklenen {n_isci})")
    plan_cpu = {i["arac_sirasi"]: i["cpu"] for i in plan["isciler"]} if plan else {}
    for s in isciler:
        if plan and s["cpu"] != plan_cpu.get(s["arac_sirasi"]):
            e.append(f"işçi {s['arac_sirasi']} henüz planlanan kümede değil ({s['cpu']})")
        yol = os.path.join(kayit_klasoru, f"isci_kaynak_{s['arac_kimligi']}.jsonl")
        if not (os.path.isfile(yol) and os.path.getsize(yol) > 0):
            e.append(f"işçi {s['arac_sirasi']} hazır değil (isci_kaynak kaydı yok)")
    m = sum(1 for s in surecler if s["ad"] == "mavsdk_server")
    if m < n_mavsdk:
        e.append(f"mavsdk_server {m} (beklenen {n_mavsdk})")
    return e


def _zaman():
    return {"duvar_iso": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "monotonik_ns": time.monotonic_ns()}


def komut_kaydet(klasor, ham, bekle_sn):
    """kaydet komutu: gerçek CPU kümelerini koşu klasörüne yazar. Eksik varsa 1 döndürür."""
    with open(os.path.join(klasor, "kosu.json"), encoding="utf-8") as f:
        kosu = json.load(f)
    n = int(kosu["arac_sayisi"])
    kimlikler = list(kosu["arac_kimlikleri"])
    kumeler = Y.cpu_cekirdek_kumeleri()
    izinli = sorted(Y.cpu_izinli())
    sabit = ham.get("ISCI_CPU_SABITLE", "0") == "1"
    try:
        plan = plan_kur(ham, n, kumeler, izinli, kimlikler)
    except Y.CpuPlaniHatasi as e:
        print(f"CPU planı kurulamıyor: {e}", file=sys.stderr)
        return 1
    gruplar = {int(s["grup"]): s["ad"] for s in kosu.get("surecler", [])}
    n_isci, n_mavsdk = beklenen_sayilar(kosu)
    kdir = os.path.join(klasor, "kayit")
    son = time.monotonic() + bekle_sn
    while True:
        surecler = surecleri_oku(gruplar)
        eks = eksikler(surecler, plan, n_isci, n_mavsdk, kdir)
        olu = sorted(ad for g, ad in gruplar.items() if not any(x["grup"] == ad for x in surecler))
        # Bir grup bitti (erken çıkış ya da hata): beklemek anlamsız, eksik olarak yazılır.
        if olu:
            eks.append(f"süreç grubu yaşamıyor: {olu}")
        if not eks or olu or time.monotonic() >= son:
            break
        time.sleep(0.5)
    kayit = {"surum": 1, "tur": "cpu_esleme", "kosu_kimligi": kosu["kosu_kimligi"], "mimari_modu": kosu.get("mimari_modu"), "arac_sayisi": n, "arac_kimlikleri": kimlikler,
             "sabitleme": sabit, "mantiksal_cpu": int(ham["ISCI_MANTIKSAL_CPU"]), "topoloji": {"cekirdek_kumeleri": [list(k) for k in kumeler], "izinli": izinli},
             "plan": plan, "gruplar": sorted(gruplar.values()), "alinma": _zaman(), "tam": not eks, "eksik": eks, "surecler": surecler}
    gecici = os.path.join(kdir, ".cpu_esleme.json.tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(kayit, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(gecici, os.path.join(klasor, KAYIT_ADI))
    isc = ", ".join(f"{s['arac_kimligi']}:{Y.cpu_listesi_yaz(s['cpu'])}" for s in surecler if s["tur"] == "isci")
    print(f"{len(surecler)} süreç, işçiler (araç:CPU) {isc or '-'}; diğer küme {Y.cpu_listesi_yaz(plan['diger']) if plan else 'sabitleme kapalı'}" + (f"; EKSİK: {'; '.join(eks)}" if eks else ""))
    return 0 if not eks else 1


# --- Kayıt denetimi ---
def denetle(k, mod=None):
    """Tek koşu kaydını denetler ve [(geçti, ad, ayrıntı)] döndürür. Denetlenenler: kayıt tam ve gerçek değer içeriyor,
    sabitleme açık, plan topolojiden yeniden hesaplanınca aynı, işçi kümeleri ISCI_MANTIKSAL_CPU mantıksal CPU'dan ve
    tek fiziksel çekirdekten oluşuyor ve ikişer ikişer ayrık, her işçinin gerçek kümesi (iş parçacıkları dahil) plana
    eşit, hiçbir diğer süreç ya da iş parçacığı işçi CPU'suna dokunmuyor ve hepsi diğer kümeye bağlı, beklenen süreç
    türlerinin hepsi kayıtta."""
    s = []
    sur = k.get("surecler") or []
    s.append((bool(k.get("tam")) and not k.get("eksik") and bool(sur), "cpu_kayit_tam",
              f"koşu ortasında {len(sur)} süreç okundu ({(k.get('alinma') or {}).get('duvar_iso')}); eksik {k.get('eksik') or 'yok'}"
              if sur else "kayıtta gerçek değer yok (yalnız plan)"))
    if mod is not None:
        s.append((k.get("mimari_modu") == mod, "cpu_mod", f"kayıt modu {k.get('mimari_modu')} (koşu {mod})"))
    plan = k.get("plan")
    s.append((k.get("sabitleme") is True and plan is not None, "cpu_sabitleme_acik", "ISCI_CPU_SABITLE=1, plan kayıtta" if plan else "sabitleme kapalı ya da plan yok"))
    if plan is None:
        return s
    topo = k.get("topoloji") or {}
    kumeler = [tuple(x) for x in topo.get("cekirdek_kumeleri") or []]
    adet = k.get("mantiksal_cpu")
    try:
        yeni = plan_kur({"ISCI_CPU_SABITLE": "1", "ISCI_MANTIKSAL_CPU": str(adet)}, int(k.get("arac_sayisi") or 0), kumeler, topo.get("izinli") or [], k.get("arac_kimlikleri"))
        s.append((yeni == plan, "cpu_plan_yeniden_hesap", f"topolojiden (cpu_plani) yeniden hesaplanan plan kayıttakiyle {'aynı' if yeni == plan else 'FARKLI: ' + json.dumps(yeni)}"))
    except (Y.CpuPlaniHatasi, ValueError, TypeError, IndexError) as e:
        s.append((False, "cpu_plan_yeniden_hesap", f"topolojiden plan kurulamıyor (kümeler yetersiz): {e}"))
    isci_plan = {i["arac_sirasi"]: i["cpu"] for i in plan.get("isciler", [])}
    kotu = [(a, c) for a, c in isci_plan.items() if len(c) != adet or not any(set(c) <= set(x) for x in kumeler)]
    s.append((bool(isci_plan) and not kotu, "cpu_isci_ayni_cekirdek",
              f"işçi kümeleri {isci_plan}: her biri {adet} mantıksal CPU ve tek fiziksel çekirdeğin kardeşleri" + (f"; UYMAYAN {kotu}" if kotu else "")))
    cak = [(a, b) for a in isci_plan for b in isci_plan if a < b and set(isci_plan[a]) & set(isci_plan[b])]
    s.append((not cak, "cpu_isci_ayrik", f"işçi kümeleri ikişer ikişer ayrık" + (f"; ÇAKIŞAN {cak}" if cak else "")))
    tum_isci = set().union(*map(set, isci_plan.values())) if isci_plan else set()
    diger = plan.get("diger") or []
    s.append((bool(diger) and not (set(diger) & tum_isci), "cpu_diger_kume_ayrik", f"diğer süreç kümesi {Y.cpu_listesi_yaz(diger)} ({len(diger)} CPU) işçi CPU'larıyla kesişmiyor"))
    # Gerçek değerler: işçiler.
    isciler = [x for x in sur if x["tur"] == "isci"]
    sira = sorted(x["arac_sirasi"] for x in isciler if x.get("arac_sirasi") is not None)
    bozuk = [(x["arac_sirasi"], x["cpu"], x["is_parcacigi_cpu"]) for x in isciler
             if x["cpu"] != isci_plan.get(x["arac_sirasi"]) or any(t != isci_plan.get(x["arac_sirasi"]) for t in x["is_parcacigi_cpu"])]
    kim = {i["arac_sirasi"]: i.get("arac_kimligi") for i in plan.get("isciler", [])}
    kim_bozuk = [x["arac_sirasi"] for x in isciler if x.get("arac_kimligi") != kim.get(x["arac_sirasi"])]
    s.append((sira == sorted(isci_plan) and not bozuk and not kim_bozuk, "cpu_isci_gercek_plan",
              f"çalışan işçiler (araç sırası:kimlik:pid:CPU) {[(x['arac_sirasi'], x['arac_kimligi'], x['pid'], Y.cpu_listesi_yaz(x['cpu'])) for x in isciler]}; "
              f"iş parçacıkları {sum(x['is_parcacigi_sayisi'] for x in isciler)}" + (f"; PLANDAN FARKLI {bozuk}" if bozuk else "") + (f"; kimlik uyuşmuyor {kim_bozuk}" if kim_bozuk else "")
              + ("" if sira == sorted(isci_plan) else f"; beklenen sıralar {sorted(isci_plan)}, bulunan {sira}")))
    # Gerçek değerler: diğer süreçler.
    digerler = [x for x in sur if x["tur"] == "diger"]
    deg = [(x["grup"], x["ad"], x["pid"], x["cpu"]) for x in digerler if set(x["cpu"]) & tum_isci or any(set(t) & tum_isci for t in x["is_parcacigi_cpu"])]
    s.append((bool(digerler) and not deg, "cpu_diger_isci_cpu_yok", f"{len(digerler)} diğer süreç ({sum(x['is_parcacigi_sayisi'] for x in digerler)} iş parçacığı): hiçbiri işçi CPU'larına ({Y.cpu_listesi_yaz(tum_isci)}) dokunmuyor"
              + (f"; DOKUNAN {deg[:6]}" if deg else "")))
    farkli = [(x["grup"], x["ad"], x["pid"], Y.cpu_listesi_yaz(x["cpu"])) for x in digerler if x["cpu"] != diger or any(t != diger for t in x["is_parcacigi_cpu"])]
    s.append((bool(digerler) and not farkli, "cpu_diger_gercek_plan", "her diğer süreç ve iş parçacığı diğer kümeye bağlı (sched_getaffinity = plan)" + (f"; FARKLI {farkli[:6]}" if farkli else "")))
    # Süreç türleri.
    gruplar = k.get("gruplar") or []
    yok = [g for g in gruplar if not any(x["grup"] == g for x in sur)]
    n_arac_grup = sum(1 for g in gruplar if g.startswith("arac_"))
    n_mav = sum(1 for x in sur if x["ad"] == "mavsdk_server")
    turler = sorted({x["grup"].rstrip("0123456789").rstrip("_") for x in sur})
    s.append((bool(gruplar) and not yok and n_mav == n_arac_grup, "cpu_surec_turleri",
              f"kayıttaki süreç grupları {gruplar} hepsi okundu (türler {turler}); mavsdk_server {n_mav} (araç süreci {n_arac_grup})" + (f"; OKUNMAYAN {yok}" if yok else "")))
    return s


def isci_eslemesi(k):
    """Karşılaştırma alanı: plan.isciler (araç sırası, araç kimliği, CPU) için anahtarları sıralı JSON metni."""
    return json.dumps((k.get("plan") or {}).get("isciler"), sort_keys=True, separators=(",", ":"))


def gercek_isci_eslemesi(k):
    """Çalışan işçilerin (araç sırası, araç kimliği, CPU) eşlemesini JSON metni olarak döndürür."""
    return json.dumps(sorted([x["arac_sirasi"], x["arac_kimligi"], x["cpu"]] for x in k.get("surecler") or [] if x["tur"] == "isci"), separators=(",", ":"))


def karsilastir(k1, k2):
    """İki koşu kaydını (iki mod) karşılaştırır: araç, işçi, CPU eşlemesi (plan ve gerçek) ile diğer süreç kümesi aynı
    olmalı. [(geçti, ad, ayrıntı)] döndürür."""
    s = []
    a, b = isci_eslemesi(k1), isci_eslemesi(k2)
    s.append((a == b and a != "null", "cpu_iki_mod_isci_eslemesi", f"{k1.get('mimari_modu')} {k1.get('kosu_kimligi')} ↔ {k2.get('mimari_modu')} {k2.get('kosu_kimligi')}: plan.isciler "
              + ("bayt bayt aynı: " + a if a == b else f"FARKLI: {a} ↔ {b}")))
    a, b = gercek_isci_eslemesi(k1), gercek_isci_eslemesi(k2)
    s.append((a == b and a != "[]", "cpu_iki_mod_gercek_isci", "çalışan işçilerin (sıra, kimlik, CPU) eşlemesi " + ("aynı: " + a if a == b else f"FARKLI: {a} ↔ {b}")))
    d1, d2 = (k1.get("plan") or {}).get("diger"), (k2.get("plan") or {}).get("diger")
    s.append((d1 == d2 and bool(d1), "cpu_iki_mod_diger_kume", "diğer süreç kümesi " + (f"aynı: {Y.cpu_listesi_yaz(d1)}" if d1 == d2 and d1 else f"FARKLI: {d1} ↔ {d2}")))
    return s


def ana(argv):
    """Komut satırını ayrıştırır ve plan ya da kaydet komutunu çalıştırır."""
    a = list(argv)
    if not a or a[0] in ("-h", "--help") or a[0] not in ("plan", "kaydet"):
        print(__doc__, file=sys.stderr)
        return 2
    komut = a.pop(0)
    yap = os.path.join(KOK, "yapilandirma", "deney.env")
    n_arac = bekle = klasor = None
    while a:
        x = a.pop(0)
        if x == "--arac" and a and a[0].isdigit():
            n_arac = int(a.pop(0))
        elif x == "--bekle-sn" and a and a[0].isdigit():
            bekle = int(a.pop(0))
        elif x == "--yapilandirma" and a:
            yap = a.pop(0)
        elif komut == "kaydet" and klasor is None and not x.startswith("-"):
            klasor = x
        else:
            print(__doc__, file=sys.stderr)
            return 2
    ham = yapilandirma_yukle(yap)
    if komut == "plan":
        if n_arac is None or n_arac < 1:
            print(__doc__, file=sys.stderr)
            return 2
        return komut_plan(n_arac, ham)
    if klasor is None or not os.path.isfile(os.path.join(klasor, "kosu.json")):
        print(__doc__, file=sys.stderr)
        return 2
    return komut_kaydet(klasor, ham, float(bekle if bekle is not None else ham["ISCI_HAZIR_SN"]))


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
