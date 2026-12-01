#!/usr/bin/env python3
"""Koşu ölçüm özeti yazıcısı: bir koşu bittikten (kosu.sh durdur) sonra koşu kayıtlarından `<koşu
klasörü>/kosu_olcum.json` yazar.

İki mod aynı işlevi (`uret`) kullanır. Yer istasyonunun kritik yolunda çalışmaz: kayıtlar diskten okunur ve Gazebo damga
kaydı ancak Gazebo kapanınca tamamlanır. Koşu otomasyonu bu işlevi her koşudan sonra çağırır.

Kullanım (eşleştirme numpy ve scipy ister, bu yüzden kilitli sanal ortamda çalıştırın):
  python3 -I kosu_olcum.py <koşu_klasörü> [--hedef-listesi <hedef_listesi.json>] [--yapilandirma yapilandirma/deney.env] [--yazma]
  --hedef-listesi  Verilmezse sahne kimliğine göre hedef listesi aranır (tek eşleşme gerekir).
  --yazma          Dosya yazmaz, özeti standart çıktıya basar.
Çıkış: 0 yazıldı. 1 ölçüm hatası (kayıt eksik ya da tutarsız, sayaç okunamadı): özet yazılmaz, neden (-) satırında
yazılır. 2 kullanım hatası.

Tanımlar:
  T = t1 - t0 (s, monotonik). kayit/yer_istasyonu_gorev.jsonl dosyasındaki t0 ve t1 yayım anlarından alınır. D =
  sınırlayıcının t0 ve t1 okumalarındaki gönderilmiş bayt farkı (kayit/sayac_kaydi.json `d_bayt`, MB = 10⁶ bayt). t1
  okuması COMPLETE'ten önce yapılır. COMPLETE baytları D'ye girmez, `complete_bayt` olarak ayrı yazılır. B = 8·D/T
  (Mbit/s). L = t_kullanılabilir - t_üretim. Üretim, Gazebo damga bileşeninin `uretim` olayıdır
  (kayit/gazebo_damga.jsonl). Kullanılabilir, yer istasyonunun `kullanilabilir` olayıdır
  (kayit/yer_istasyonu_kare.jsonl): uçta modda kare sonucunun DDS ile, merkezi modda merkezdeki sonucun kabul edildiği
  an. İki olay araç ve kare numarasıyla eşlenir. Yalnız `sonuc` ve `tespit_yok` kareleri L'ye girer. "Kare alınamadı" ve
  işlem hatası girmez, gecikme sıfır yazılmaz. Ortanca ve 95. yüzdelik doğrusal ara değerle hesaplanır (numpy
  varsayılanı). Beklenen kareler: her aracın tarama bitişindeki [n_ilk, n_son] aralığı. Durum sayıları yer istasyonu
  kaydından (aralık içi) alınır. Geç gelen kareler, kamera alıcısının `gec_geldi` kaydı olan aralık içi tekil
  numaralardır. ek_ciktilar: Eşleştirme (analiz/degerlendirme/eslestirme.py) ile N, TP, FP, precision (TP+FP = 0 ise
  null), konumsuz rapor ve eşleşen TP'lerin konum hatası. hazirlik_s = t0 - ilk görev ataması (Mission yayımı): kalkış
  ve ilk noktaya gidiş bu süreye dahildir, model ısınması ve bağlantı kurulumu dahil değildir. rtf = gerçekleşen
  simülasyon ilerleme hızı (t1 - t0 penceresinde sim saati farkı / monotonik fark, ölçekleme yok). gpu = işçi başına
  t0-t1 penceresindeki işçi kaynak kaydı (ortalama ve tepe).
Tamamlanamayan koşuda (t1 yok) T, D, B ve COMPLETE null olur. `tamamlanamadi` alanı şunları içerir: neden (zaman_asimi
olayı varsa
  zaman_asimi, kuyruk taşması kaydı varsa kuyruk_tasmasi, araç süreci erken çıktıysa surec_olumu, aksi halde diger),
  gozlenen_sure_s (yer istasyonunun son görev olayı - t0, t0 yoksa koşu başlangıcından) ve kismi_trafik_mb (sayac_kaydi
  `son` - t0).
"""
import glob
import json
import os
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
KOK = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, BURASI)
import sozlesme_dogrula as sd  # noqa: E402

NS = 10 ** 9
DOSYA = "kosu_olcum.json"
GOREV = os.path.join("kayit", "yer_istasyonu_gorev.jsonl")
YER_KARE = os.path.join("kayit", "yer_istasyonu_kare.jsonl")
DAMGA = os.path.join("kayit", "gazebo_damga.jsonl")
SAYAC = os.path.join("kayit", "sayac_kaydi.json")


class OlcumHatasi(ValueError):
    """Ölçüm özeti üretilemez (kayıt eksik ya da tutarsız). Sessiz atlama yoktur, hata açıkça bildirilir."""


def yuzdelik(x, q):
    """Doğrusal ara değerli yüzdelik (Hyndman-Fan tip 7, numpy varsayılanı)."""
    x = sorted(x)
    if not x:
        return None
    k = (len(x) - 1) * q / 100
    a, b = int(k // 1), -int(-k // 1)
    return x[a] + (x[b] - x[a]) * (k - a)


def jsonl(yol):
    """JSON Lines dosyasını kayıt listesi olarak okur. Dosya yoksa boş liste döndürür."""
    if not os.path.isfile(yol):
        return []
    with open(yol, encoding="utf-8") as f:
        return [json.loads(s) for s in f if s.strip()]


def json_oku(yol):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


# --- D, T, B (saf işlevler) ---
def dtb(sayac, t0_mono, t1_mono):
    """Sayaç kaydı (t1 dolu) ile görev olayı t0/t1 yayım anlarından (d_mb, t_s, b_mbit_s, complete_bayt) hesaplar.
    Tutarsızlıkta OlcumHatasi fırlatır."""
    if t0_mono is None or t1_mono is None:
        raise OlcumHatasi("t0 ya da t1 yayım anı yok")
    if t1_mono <= t0_mono:
        raise OlcumHatasi(f"t1 ({t1_mono}) t0'dan ({t0_mono}) sonra olmalı")
    if sayac is None:
        raise OlcumHatasi("kayit/sayac_kaydi.json yok (t0 ya da t1 sınırlayıcı okuması yapılamadı): D hesaplanamaz")
    if sayac.get("t1") is None:
        raise OlcumHatasi("sayaç kaydında t1 okuması yok (sınırlayıcı okunamadı): D hesaplanamaz")
    o0, o1, oc = sayac["t0"], sayac["t1"], sayac.get("complete_sonrasi")
    if o0["mono_ns"] > t0_mono:
        raise OlcumHatasi(f"t0 sayaç okuması ScanStart yayımından sonra ({o0['mono_ns']} > {t0_mono})")
    if o1["mono_ns"] > t1_mono:
        raise OlcumHatasi(f"t1 sayaç okuması COMPLETE yayımından sonra ({o1['mono_ns']} > {t1_mono}): COMPLETE baytları D'ye karışmış olabilir")
    d_bayt = o1["gonderilen_bayt"] - o0["gonderilen_bayt"]
    if d_bayt < 0:
        raise OlcumHatasi(f"sayaç geriye gitti (t0 {o0['gonderilen_bayt']}, t1 {o1['gonderilen_bayt']})")
    if d_bayt != sayac.get("d_bayt"):
        raise OlcumHatasi(f"sayaç kaydı d_bayt ({sayac.get('d_bayt')}) okuma farkına ({d_bayt}) eşit değil")
    if oc is None:
        raise OlcumHatasi("COMPLETE sonrası okuma yok: complete_bayt ayrı kaydedilemedi")
    cb = oc["gonderilen_bayt"] - o1["gonderilen_bayt"]
    if cb < 0:
        raise OlcumHatasi("sayaç t1 → COMPLETE sonrası geriye gitti")
    t_s = (t1_mono - t0_mono) / NS
    d_mb = d_bayt / 1e6
    return d_mb, t_s, 8 * d_mb / t_s, cb


# --- L ve kare sayıları (saf işlevler) ---
def kare_ozeti(araliklar, kullanilabilir, uretim, gec_geldi):
    """Kare sayılarını ve L değerlerini hesaplar. araliklar {araç: (n_ilk, n_son)}, kullanilabilir: yer istasyonu
    `kullanilabilir` kayıtları, uretim {(araç, n): mono_ns}, gec_geldi: {(araç, n)}. Dönen: (kare_sayilari, l,
    l_listesi_s, uretimsiz). uretimsiz, başarılı olup üretim anı bulunamayan karelerdir (L'ye giremez)."""
    ks = {"beklenen": sum(b - a + 1 for a, b in araliklar.values()), "pozitif": 0, "negatif": 0, "kare_alinamadi": 0, "islem_hatasi": 0, "gec_geldi": 0}
    alan = {"sonuc": "pozitif", "tespit_yok": "negatif", "kare_alinamadi": "kare_alinamadi", "islem_hatasi": "islem_hatasi"}
    L, uretimsiz, gorulen = [], [], set()
    for r in kullanilabilir:
        k, n = r.get("arac_kimligi"), r.get("n")
        if k not in araliklar or not isinstance(n, int) or not araliklar[k][0] <= n <= araliklar[k][1] or (k, n) in gorulen:
            # Aralık dışı ya da yinelenen kayıt sayılmaz (sonuç defteri de kabul etmez).
            continue
        gorulen.add((k, n))
        ks[alan[r["sonuc_durumu"]]] += 1
        if r["sonuc_durumu"] in ("sonuc", "tespit_yok"):
            u = uretim.get((k, n))
            if u is None:
                uretimsiz.append((k, n))
            else:
                L.append((r["mono_ns"] - u) / NS)
    ks["gec_geldi"] = sum(1 for (k, n) in gec_geldi if k in araliklar and araliklar[k][0] <= n <= araliklar[k][1])
    l = {"ornek_sayisi": len(L), "ortanca_s": yuzdelik(L, 50), "p95_s": yuzdelik(L, 95)}
    return ks, l, L, uretimsiz


def oranlar(ks):
    """(sonuç oranı, kare alınamadı oranı) döndürür. Beklenen kare yoksa (None, None)."""
    if ks["beklenen"] == 0:
        return None, None
    return (ks["pozitif"] + ks["negatif"]) / ks["beklenen"], ks["kare_alinamadi"] / ks["beklenen"]


def gpu_ozeti(kaynaklar, bas_ns, son_ns):
    """İşçi başına GPU kullanımı ve belleği (t0-t1 penceresi, pencere sınırı yoksa bütün kayıt). kaynaklar {araç:
    [isci_kaynak kaydı]}."""
    out = []
    for k in sorted(kaynaklar):
        r = [x for x in kaynaklar[k] if (bas_ns is None or x["mono_ns"] >= bas_ns) and (son_ns is None or x["mono_ns"] <= son_ns)]
        o = {"arac_kimligi": k, "ornek_sayisi": len(r)}
        for alan, ad in (("gpu_kullanim_yuzde", "kullanim"), ("gpu_bellek_mib", "bellek")):
            v = [float(x[alan]) for x in r if x.get(alan) is not None]
            o[f"{ad}_ort_{'yuzde' if ad == 'kullanim' else 'mib'}"] = sum(v) / len(v) if v else None
            o[f"{ad}_tepe_{'yuzde' if ad == 'kullanim' else 'mib'}"] = max(v) if v else None
        out.append(o)
    return out


def konum_hatasi(eslesmeler):
    """Eşleşen TP'lerin konum hatası özeti (örnek sayısı, ortalama, ortanca ve en büyük uzaklık, metre)."""
    u = [e["uzaklik_m"] for e in eslesmeler]
    return {"ornek_sayisi": len(u), "ortalama_m": sum(u) / len(u) if u else None, "ortanca_m": yuzdelik(u, 50), "en_buyuk_m": max(u) if u else None}


def eslestirme_ozeti(klasor, sahne, hedef_yolu, yapilandirma):
    """Eşleştirme sonuçlarını (N, TP, FP, precision, konumsuz rapor, konum hatası) hesaplar. Nihai rapor yoksa hepsi
    null olur."""
    bos = {"n": None, "tp": None, "fp": None, "precision": None, "konumsuz_rapor": None, "konum_hatasi": None}
    nr_yol = os.path.join(klasor, "nihai_rapor.json")
    if not os.path.isfile(nr_yol) or sahne is None:
        return bos
    if hedef_yolu is None:
        # Hedef listesi önce dunya/dunyalar/<bölüm>/<kimlik>/hedefler.json altında, yoksa yedek sahne konumunda aranır.
        import kosu_sahne  # noqa: PLC0415
        aday = [d[3] for d in kosu_sahne.sahne_dosyalari(sahne) if os.path.isfile(d[3])]
        if len(aday) != 1:
            raise OlcumHatasi(f"sahne {sahne} için hedef listesi tek değil: {len(aday)} aday")
        hedef_yolu = aday[0]
    sys.path.insert(0, os.path.join(KOK, "analiz", "degerlendirme"))
    # numpy ve scipy (kilitli ortam) yalnız burada gerekir.
    import eslestirme as es  # noqa: PLC0415
    c, esik = es.yapilandirma_yukle(yapilandirma)
    try:
        s = es.degerlendir(c, esik, json_oku(nr_yol), json_oku(hedef_yolu))
    except es.GirdiHatasi as e:
        raise OlcumHatasi(f"eşleştirme girdisi geçersiz: {e}") from None
    return {"n": s["n"], "tp": s["tp"], "fp": s["fp"], "precision": s["precision"], "konumsuz_rapor": s["konumsuz_rapor"], "konum_hatasi": konum_hatasi(s["eslesmeler"])}


def uret(klasor, hedef_yolu=None, yapilandirma=None):
    """Koşu klasöründen ölçüm özeti nesnesini üretir ve doğrulayıcıdan geçirir. Hata olursa OlcumHatasi fırlatır."""
    kj_yol = os.path.join(klasor, "kosu.json")
    if not os.path.isfile(kj_yol):
        raise OlcumHatasi("kosu.json yok")
    kj = json_oku(kj_yol)
    gorev = jsonl(os.path.join(klasor, GOREV))
    if not gorev:
        raise OlcumHatasi(f"{GOREV} yok ya da boş (yer istasyonu koşusu değil)")
    tek = lambda ad: next((g for g in gorev if g["olay"] == ad), None)  # noqa: E731
    t0, t1 = tek("t0"), tek("t1")
    t0_mono, t1_mono = (t0 or {}).get("mono_ns"), (t1 or {}).get("mono_ns")
    araliklar = {g["arac_kimligi"]: (g["n_ilk"], g["n_son"]) for g in gorev if g["olay"] == "tarama_bitisi"}
    sayac_yol = os.path.join(klasor, SAYAC)
    sayac = json_oku(sayac_yol) if os.path.isfile(sayac_yol) else None
    c = sd.Yapilandirma(sd.yapilandirma_yukle(yapilandirma or os.path.join(KOK, "yapilandirma", "deney.env")))
    if sayac is not None:
        h = sd.dogrula_sayac_kaydi(c, sayac)
        if h:
            raise OlcumHatasi(f"sayac_kaydi sözleşmeden geçmedi: {h[:3]}")

    kimlikler = kj.get("arac_kimlikleri") or sorted(araliklar)
    uretim = {(r["arac_kimligi"], r["n"]): r["mono_ns"] for r in jsonl(os.path.join(klasor, DAMGA)) if r.get("olay") == "uretim" and isinstance(r.get("n"), int)}
    yer = [r for r in jsonl(os.path.join(klasor, YER_KARE)) if r.get("olay") == "kullanilabilir"]
    kamera_yollari = [os.path.join("kayit", f"kamera_alici_{k}.jsonl") for k in kimlikler]
    gec = {(r["arac_kimligi"], r["n"]) for y in kamera_yollari for r in jsonl(os.path.join(klasor, y)) if r.get("olay") == "gec_geldi" and isinstance(r.get("n"), int)}
    ks, l, _, uretimsiz = kare_ozeti(araliklar, yer, uretim, gec)
    if uretimsiz:
        raise OlcumHatasi(f"{len(uretimsiz)} başarılı karenin Gazebo üretim anı yok (ilk: {uretimsiz[:3]}): L eksik hesaplanırdı")
    so, kao = oranlar(ks)

    tamam = t1 is not None
    d = {"surum": 1, "tur": "kosu_olcum", "kosu_kimligi": kj["kosu_kimligi"], "sahne_kimligi": kj.get("sahne_kimligi"), "mod": kj.get("mimari_modu"),
         "tamamlandi": tamam, "tamamlanamadi": None, "t0_mono_ns": t0_mono, "t1_mono_ns": t1_mono, "t_s": None, "d_mb": None, "complete_bayt": None, "b_mbit_s": None}
    if tamam:
        d_mb, t_s, b, cb = dtb(sayac, t0_mono, t1_mono)
        d.update(t_s=t_s, d_mb=d_mb, complete_bayt=cb, b_mbit_s=b)
    else:
        son = max(g["mono_ns"] for g in gorev)
        bas = t0_mono if t0_mono is not None else kj["baslangic"]["monotonik_ns"]
        if tek("zaman_asimi"):
            neden = "zaman_asimi"
        elif glob.glob(os.path.join(klasor, "kayit", "kuyruk_tasmasi_*.jsonl")):
            neden = "kuyruk_tasmasi"
        elif any(g["olay"] == "hata" and g.get("neden") == "arac_erken_cikti" for g in gorev):
            neden = "surec_olumu"
        else:
            neden = "diger"
        kismi = None
        if sayac is not None and sayac.get("son") is not None:
            kismi = (sayac["son"]["gonderilen_bayt"] - sayac["t0"]["gonderilen_bayt"]) / 1e6
        d["tamamlanamadi"] = {"neden": neden, "gozlenen_sure_s": (son - bas) / NS, "kismi_trafik_mb": kismi}
    d.update(l=l, kare_sayilari=ks, sonuc_orani=so, kare_alinamadi_orani=kao,
             kaynak_kayitlar={"gorev_olay": GOREV, "kare_olay": [DAMGA, YER_KARE] + kamera_yollari, "sayac_kaydi": SAYAC})

    atama = [g["mono_ns"] for g in gorev if g["olay"] == "gorev_atandi"]
    rtf = None
    if tamam and t0.get("sim_ns") is not None and t1.get("sim_ns") is not None:
        rtf = (t1["sim_ns"] - t0["sim_ns"]) / (t1_mono - t0_mono)
    pencere_son = t1_mono if tamam else max(g["mono_ns"] for g in gorev)
    kaynaklar = {k: jsonl(os.path.join(klasor, "kayit", f"isci_kaynak_{k}.jsonl")) for k in kimlikler}
    d["ek_ciktilar"] = {**eslestirme_ozeti(klasor, d["sahne_kimligi"], hedef_yolu, yapilandirma),
                        "hazirlik_s": (t0_mono - min(atama)) / NS if t0_mono is not None and atama else None,
                        "rtf": rtf,
                        "gpu": gpu_ozeti(kaynaklar, t0_mono, pencere_son)}
    hatalar = sd.dogrula_kosu_olcum(c, d)
    if hatalar:
        raise OlcumHatasi(f"üretilen özet sözleşmeden geçmedi: {hatalar[:4]}")
    return d


def yaz(klasor, d):
    """Özeti geçici dosyaya yazıp yerine taşır (atomik) ve dosya yolunu döndürür."""
    yol = os.path.join(klasor, DOSYA)
    with open(yol + ".gecici", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(yol + ".gecici", yol)
    return yol


def ana(argv):
    """Komut satırını ayrıştırır, özeti üretir ve yazar ya da basar. Dönüş: çıkış kodu."""
    klasor, hedef, yap, yazma = None, None, None, True
    a = list(argv)
    while a:
        k = a.pop(0)
        if k == "--hedef-listesi" and a:
            hedef = a.pop(0)
        elif k == "--yapilandirma" and a:
            yap = a.pop(0)
        elif k == "--yazma":
            yazma = False
        elif not k.startswith("-") and klasor is None:
            klasor = k
        else:
            print(__doc__, file=sys.stderr)
            return 2
    if not klasor or not os.path.isdir(klasor):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        d = uret(klasor, hedef, yap)
    except (OlcumHatasi, OSError, ValueError, KeyError) as e:
        print(f"(-) koşu ölçüm özeti üretilemedi ({os.path.basename(os.path.normpath(klasor))}): {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if not yazma:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    yol = yaz(klasor, d)
    e = d["ek_ciktilar"]
    print(f"(+) {os.path.relpath(yol, KOK) if yol.startswith(KOK) else DOSYA}: tamamlandi={d['tamamlandi']} T={d['t_s']} s D={d['d_mb']} MB B={d['b_mbit_s']} Mbit/s "
          f"complete_bayt={d['complete_bayt']} L ortanca/p95={d['l']['ortanca_s']}/{d['l']['p95_s']} s (n={d['l']['ornek_sayisi']}) kare={d['kare_sayilari']} "
          f"TP/FP={e['tp']}/{e['fp']} precision={e['precision']} hazirlik={e['hazirlik_s']} s RTF={e['rtf']}")
    return 0


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
