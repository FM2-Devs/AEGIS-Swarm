#!/usr/bin/env python3
"""Tohumdan yollu yıkık şehir sahnesi (sahne dosyası) ve ondan belirlenimci dünya dosyası üretir.

Nasıl çalışır:
  1. Tohum bölüm adıyla birleştirilir ve rastgele sayı üreteci kurulur.
  2. Sırasıyla ışık ve zemin, yol ağı, parseller, hedefler (insan ve enkaz), binalar, araçlar ve bariyerler, moloz
     yerleştirilir.
  3. Üretilen sahne sozlesme_dogrula.py ile doğrulanmadan yazılmaz. Yerleşim sığmazsa açık hata verilir,
     hedefler sessizce eksiltilmez.
  Hedefler iki sınıftır: görünür insan ve görünür enkaz yığını (çökmüş yapı). Yollar, ayakta binalar, araçlar, moloz
  ve bariyer arka plandır, etiketlenmez ve hedef listesine girmez.
  Bütün sayısal değerler yapilandirma/deney.env (Sahne bölümü) ve yapilandirma/sahne_varliklari.json dosyasından okunur.
  Dünya dosyası PX4'ün varsayılan dünyasından (SIM_WORLD) türetilir. Dünya adı ve fizik ile ortam ayarları korunur,
  güneş sahnenin ışığıyla değiştirilir, `<plugin>` öğesi eklenmez. Modeller `model://sahne_<ad>` ile çağrılır
  (GZ_SIM_RESOURCE_PATH'e SAHNE_VARLIK_KOK/modeller eklenir).

Kullanım:
  dunya/uretim/sahne_uret.py --bolum <egitim|dogrulama|test> --tohum <n> [--kimlik <sahne_kimliği>] [--cikti <klasör>]
        Sahne dosyasını ve dünya dosyasını üretir: <klasör>/<kimlik>.json, <klasör>/<kimlik>.sdf
        (öntanımlı klasör .generated/sahneler, kimlik S-<BÖLÜM>-<tohum>).
  dunya/uretim/sahne_uret.py --dunya <sahne.json> [--cikti <dünya.sdf>]
        Var olan geçerli sahne dosyasından dünya dosyasını yeniden üretir (aynı sahne aynı baytları verir).
Yalnız standart kitaplık kullanılır. Çıkış: 0 başarılı, 1 üretim ya da doğrulama hatası, 2 kullanım hatası.
"""
import argparse
import bisect
import json
import math
import os
import random
import re
import sys

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "kosu", "yardimci"))
import sozlesme_dogrula as SD  # noqa: E402  (kurallar ve geometri doğrulayıcıyla ortak kullanılır)

NESNE_Z_M = 0.035           # modellerin taban yüksekliği: kaldırım üstüyle aynı, zemin katmanlarının üstünde
KATMAN_Z = {"zemin": 0.01, "toprak": 0.014, "leke": 0.018, "yol": 0.025, "kavsak": 0.028, "kaldirim": 0.035}   # yassı katmanların üst yüzeyi (z, m), katmanlar derinlik çözünürlüğüne göre aralıklı
KALDIRIM_PARCA_M = 10.0     # kaldırım görsel parçası en çok bu uzunlukta, doku gerilmesin diye
DENEME = 20000              # yerleşim denemesi üst sınırı, aşılırsa açık hata verilir


class SigmadiHatasi(RuntimeError):
    pass


def ikili(s, tur=float):
    a, b = s.split()
    return tur(a), tur(b)


def r2(v, n=2):
    v = round(v, n)
    return 0.0 if v == 0 else v


def aci(v):
    """Açıyı [0, 360) aralığına indirip 0,1 dereceye yuvarlar. Yuvarlama 360.0 verirse (359,95 ≤ v mod 360 < 360) 0.0
    döner."""
    a = r2(v % 360, 1)
    return 0.0 if a >= 360 else a


class Ayar:
    def __init__(self, c, ham):
        f = float
        self.yol_ana, self.yol_ara = f(ham["SAHNE_YOL_ANA_GENISLIK_M"]), f(ham["SAHNE_YOL_ARA_GENISLIK_M"])
        self.yol_aralik = ikili(ham["SAHNE_YOL_ARALIK_M"])
        self.kaldirim = f(ham["SAHNE_KALDIRIM_M"])
        self.karo = f(ham["SAHNE_ZEMIN_KARO_M"])
        self.parsel_g = f(ham["SAHNE_PARSEL_M"])
        self.parsel_d = ikili(ham["SAHNE_PARSEL_DERINLIK_M"])
        self.bos_arsa = f(ham["SAHNE_BOS_ARSA_OLASILIK"])
        self.kesim_kaldir, self.cikmaz = f(ham["SAHNE_YOL_KESIM_KALDIR_OLASILIK"]), f(ham["SAHNE_CIKMAZ_OLASILIK"])
        self.cikmaz_uzanti = ikili(ham["SAHNE_CIKMAZ_UZANTI_M"])
        self.ev_olasilik, self.buyuk_olasilik = f(ham["SAHNE_EV_OLASILIK"]), f(ham["SAHNE_BUYUK_YAPI_OLASILIK"])
        self.arac = ikili(ham["SAHNE_ARAC"], int)
        self.bariyer_maks = int(ham["SAHNE_BARIYER_MAKS"])
        self.moloz_parca = ikili(ham["SAHNE_MOLOZ_PARCA"], int)
        self.halka = ikili(ham["SAHNE_MOLOZ_HALKA_M"])
        self.moloz_boyut = [tuple(f(v) for v in p.split(":")) for p in ham["SAHNE_MOLOZ_BOYUT_M"].split()]
        self.kiris_maks = int(ham["SAHNE_MOLOZ_KIRIS_MAKS"])
        self.kiris_boy = ikili(ham["SAHNE_KIRIS_BOY_M"])
        self.yol_yigin = ikili(ham["SAHNE_YOL_YIGIN"], int)
        self.diger = {"insan": ikili(ham["SAHNE_DIGER_INSAN"], int), "enkaz": ikili(ham["SAHNE_DIGER_ENKAZ"], int)}
        self.varlik_listesi = os.path.join(KOK, ham["SAHNE_VARLIK_LISTESI"])
        self.sim_world = ham["SIM_WORLD"]


class Uretici:
    def __init__(self, c, bolum, tohum, kimlik):
        self.c = c
        self.sk = SD.SahneKurallari(c)
        self.a = Ayar(c, c.h)
        with open(self.a.varlik_listesi, encoding="utf-8") as f:
            self.liste = json.load(f)
        self.bolum, self.tohum, self.kimlik = bolum, tohum, kimlik
        # Tohum bölüm adıyla birleştirilir: aynı sayı farklı bölümde farklı yerleşim verir, böylece bölümler arasında
        # yerleşim ayrık kalır
        self.r = random.Random(f"{bolum}:{tohum}")
        self.yari = (c.genislik / 2, c.yukseklik / 2)
        self.kapsam = math.ceil((max(self.yari) + self.sk.gorus_payi) / self.a.karo) * self.a.karo
        self.hedefler = []        # (kimlik, sınıf, x, y, yön, varyant, çokgen, yükseklik)
        self.yapilar = []         # (tür, kimlik, çokgen, yükseklik)  bina/araç/bariyer
        self.moloz = []

    # Yardımcılar
    def model_geo(self, ad):
        g = self.liste["modeller"][ad]["geometri"]
        return g["taban_m"], g["yukseklik_m"]

    def hedef_geo(self, varyant):
        return self.model_geo(self.liste["varyantlar"][varyant])

    def kalkis_bos(self, P, yaricap=None):
        r = self.sk.kalkis_r if yaricap is None else yaricap
        return all(SD.nokta_cokgen_uzaklik(p, P) >= r for p in self.sk.kalkis)

    def yolda_mi(self, x, y, pay=0.0):
        for r in self.yollar:
            v, u = (x, y) if r["eksen"] == "x" else (y, x)
            if abs(v - r["konum_m"]) < r["genislik_m"] / 2 + pay and r["bas_m"] - pay <= u <= r["bit_m"] + pay:
                return r
        return None

    # Düzen
    def isik_zemin(self):
        z = self.liste["zemin_varyantlari"]
        self.isik = {"gunes_azimut_derece": aci(self.r.uniform(0, 360)),
                     "gunes_yukseklik_derece": r2(self.r.uniform(self.c.gunes_min, self.c.gunes_maks), 1)}
        self.zemin_varyanti = self.r.choice(sorted(z))
        self.zemin_yon = self.r.choice([0, 90, 180, 270])
        self.toprak_oran = z[self.zemin_varyanti]["toprak_oran"]

    def yollari_kur(self):
        """Eksen başına tohumla aralıklı hatlardan bir ızgara kurar.
        Düzensizlik olasılıkları sıfırdan büyükse ara sokakların bazı iç kesimleri kaldırılır (iki komşu blok birleşir)
        ve bazı ara sokaklar bir kavşaktan sonra kısa bir uzantıyla biter (çıkmaz). Varsayılan olasılıklar 0'dır,
        ızgara düzenlidir. Her değişiklikten sonra yol ağı bağlı kalmalıdır, kalmıyorsa değişiklik geri alınır.
        Olasılık 0 iken de rastgele çekilişler yapılır, böylece aynı tohumda çekiliş sırası değişmez."""
        K = self.kapsam
        self.hatlar = {"x": [], "y": []}
        for eksen in ("x", "y"):
            p = -K + self.r.uniform(10, 30)
            while p < K - 10:
                w = self.a.yol_ana if self.r.random() < 0.4 else self.a.yol_ara
                self.hatlar[eksen].append((r2(p, 1), w))
                p += self.r.uniform(*self.a.yol_aralik)
        kes, uzanti = {}, {}
        for eksen, diger in (("x", "y"), ("y", "x")):
            nok = [-K] + [q for q, _ in self.hatlar[diger]] + [K]
            for i in range(len(self.hatlar[eksen])):
                kes[(eksen, i)] = [[nok[k], nok[k + 1], True] for k in range(len(nok) - 1)]
        # Hücre birleşimi (bloklar): x hattı i, x hücresi i ile i+1'i ayırır, kesim k y hücresi k'dedir
        nx, ny = len(self.hatlar["x"]) + 1, len(self.hatlar["y"]) + 1
        self._ata = {(i, j): (i, j) for i in range(nx) for j in range(ny)}

        def kesimler():
            out = []
            for (eksen, i), L in sorted(kes.items()):
                konum, w = self.hatlar[eksen][i]
                ar = [(a, b) for a, b, var in L if var] + ([uzanti[(eksen, i)]] if (eksen, i) in uzanti else [])
                ar.sort()
                birlesik = []
                for a, b in ar:
                    if birlesik and a <= birlesik[-1][1] + 1e-9:
                        birlesik[-1][1] = max(birlesik[-1][1], b)
                    else:
                        birlesik.append([a, b])
                out += [{"eksen": eksen, "konum_m": konum, "genislik_m": w, "bas_m": r2(a, 1), "bit_m": r2(b, 1)} for a, b in birlesik]
            return out

        def bagli():
            return len(SD.yol_bilesenleri(kesimler())) == 1
        ara_hatlar = [(e, i) for e in ("x", "y") for i, (_, w) in enumerate(self.hatlar[e]) if w == self.a.yol_ara]
        kaldirilan = []
        for e, i in ara_hatlar:                         # (1) iç kesim kaldırma, iki komşu blok birleşir
            L = kes[(e, i)]
            for k in range(1, len(L) - 1):
                if self.r.random() < self.a.kesim_kaldir:
                    L[k][2] = False
                    if bagli():
                        kaldirilan.append((e, i, k))
                    else:
                        L[k][2] = True
        for e, i in ara_hatlar:                         # (2) çıkmaz: bir kavşaktan sonra kısa bir uzantıyla biter
            if self.r.random() >= self.a.cikmaz:
                continue
            L = kes[(e, i)]
            if len(L) < 3:
                continue
            c = self.r.randint(1, len(L) - 1)           # kavşak noktası L[c][0] olur
            yon = self.r.choice([-1, 1])
            diger = "y" if e == "x" else "x"
            q = L[c][0]
            if yon == 1:
                bos, bitis = L[c][1] - q, L[c][1]
            else:
                bos, bitis = q - L[c - 1][0], L[c - 1][0]
            w_karsi = dict(self.hatlar[diger]).get(bitis, 0.0)
            u = self.r.uniform(*self.a.cikmaz_uzanti)
            if u > bos - (w_karsi / 2 + self.a.kaldirim + 6):
                continue
            eski = [k_[2] for k_ in L]
            araliklar = range(c, len(L)) if yon == 1 else range(0, c)
            for k in araliklar:
                L[k][2] = False
            uzanti[(e, i)] = (q, q + u) if yon == 1 else (q - u, q)
            if bagli():
                kaldirilan += [(e, i, k) for k in araliklar if eski[k]]
            else:
                for k, v in enumerate(eski):
                    L[k][2] = v
                del uzanti[(e, i)]
        for e, i, k in kaldirilan:                      # Bloklar: kaldırılan kesimin iki yanındaki hücreler birleşir
            a, b = ((i, k), (i + 1, k)) if e == "x" else ((k, i), (k, i + 1))
            self._ata[self._kok(a)] = self._kok(b)
        self.yollar = kesimler()
        self.kesim_kaldirilan = len(kaldirilan)
        self.cikmaz_sayisi = len(uzanti)

    def _kok(self, h):
        while self._ata[h] != h:
            self._ata[h] = self._ata[self._ata[h]]
            h = self._ata[h]
        return h

    def blok(self, x, y):
        ix = bisect.bisect([q for q, _ in self.hatlar["x"]], x)
        iy = bisect.bisect([q for q, _ in self.hatlar["y"]], y)
        return self._kok((ix, iy))

    def parselleri_kur(self):
        """Parselleri yol cephelerinde (kaldırım arkasında) dizer. Derinlik blok başına tohumla seçilir, bazı bloklar
        büyük boş arsa kalır. Yola ya da başka parsele binen parsel konmaz (köşelerde ilk gelen kalır)."""
        K, kal, pg = self.kapsam, self.a.kaldirim, self.a.parsel_g
        kokler = sorted({self._kok(h) for h in self._ata})
        self.blok_derinlik = {k: r2(self.r.uniform(*self.a.parsel_d), 1) for k in kokler}
        self.blok_bos = {k: self.r.random() < self.a.bos_arsa for k in kokler}
        yol_kutu = []
        for r in self.yollar:
            yari = r["genislik_m"] / 2 + kal + 0.5
            a0, a1 = r["bas_m"] - kal - 0.5, r["bit_m"] + kal + 0.5
            yol_kutu.append((r["konum_m"] - yari, a0, r["konum_m"] + yari, a1) if r["eksen"] == "x" else (a0, r["konum_m"] - yari, a1, r["konum_m"] + yari))
        cepheler = [(si, s) for si in range(len(self.yollar)) for s in (-1, 1)]
        self.r.shuffle(cepheler)
        self.parseller, kutular = [], []
        for si, s in cepheler:
            r = self.yollar[si]
            on = r["konum_m"] + s * (r["genislik_m"] / 2 + kal + 1)
            for a, b in kaldirim_araliklari(r, self.yollar, kal, s, uzat=False):
                n = int((b - a) // pg)
                a0 = a + (b - a - n * pg) / 2
                for i in range(n):
                    u = a0 + (i + 0.5) * pg
                    kok = self.blok(*((on + s, u) if r["eksen"] == "x" else (u, on + s)))
                    if self.blok_bos[kok]:
                        continue
                    d = self.blok_derinlik[kok]
                    m = on + s * d / 2
                    x, y = (m, u) if r["eksen"] == "x" else (u, m)
                    yon = 90 if r["eksen"] == "x" else 0
                    kutu = (x - d / 2, y - pg / 2, x + d / 2, y + pg / 2) if yon == 90 else (x - pg / 2, y - d / 2, x + pg / 2, y + d / 2)
                    if kutu[0] < -K or kutu[2] > K or kutu[1] < -K or kutu[3] > K:
                        continue
                    if any(kutu[0] < q[2] and q[0] < kutu[2] and kutu[1] < q[3] and q[1] < kutu[3] for q in yol_kutu + kutular):
                        continue
                    kutular.append(kutu)
                    self.parseller.append({"blok": kok, "sira": (si, s), "u": u, "x": x, "y": y, "yon": yon, "d": d,
                                           "P": SD.dikdortgen(x, y, yon, pg, d), "dolu": False})

    def alanda(self, x, y):
        p = self.c.kenar_payi
        return (self.c.x_aralik[0] + p <= x <= self.c.x_aralik[1] - p) and (self.c.y_aralik[0] + p <= y <= self.c.y_aralik[1] - p)

    def varyantlar(self, sinif, n):
        tum = self.c.varyant[sinif]
        ozel = self.c.test_ozel[sinif]
        izinli = [v for v in tum if self.bolum == "test" or v not in ozel]
        liste = [self.r.choice(izinli) for _ in range(n)]
        if self.bolum == "test":           # her test sahnesinde her sınıfın yalnız-test varyantı en az bir kez kullanılır
            for i, v in enumerate(ozel):
                if v not in liste and i < n:
                    liste[i] = v
            self.r.shuffle(liste)
        return liste

    def hedef_uygun(self, x, y, P, h, sinif):
        esik = self.c.mesafe_test if self.bolum == "test" else self.c.mesafe_diger
        for t in self.hedefler:
            dd = math.hypot(x - t[2], y - t[3])
            if dd < esik:
                return False
            if sinif == "enkaz" and t[1] == "enkaz" and dd < self.sk.enkaz_mesafe:
                return False
            if sinif == "insan" and t[1] == "enkaz" and dd < self.sk.halka_dis:
                return False
            if sinif == "enkaz" and t[1] == "insan" and dd < self.sk.halka_dis:
                return False
            m = SD.cokgen_uzaklik(P, t[6])
            if m < self.sk.k * h + self.sk.ortme_payi or m < self.sk.k * t[7] + self.sk.ortme_payi:
                return False
        return self.kalkis_bos(P)

    def hedef_ekle(self, sinif, x, y, yon, varyant):
        (gx, gy), h = self.hedef_geo(varyant)
        P = SD.dikdortgen(x, y, yon, gx, gy)
        self.hedefler.append((None, sinif, x, y, yon, varyant, P, h))

    def hedefleri_yerlestir(self):
        if self.bolum == "test":
            n = {"insan": self.c.test_sayi["insan"], "enkaz": self.c.test_sayi["enkaz"]}
        else:
            n = {s: self.r.randint(*self.a.diger[s]) for s in ("insan", "enkaz")}
            if n["insan"] + n["enkaz"] > self.c.diger_maks:
                raise SigmadiHatasi(f"hedef sayısı {n} SAHNE_DIGER_HEDEF_MAKS ({self.c.diger_maks}) üstünde")
        # Enkaz parsellere yerleşir (çökmüş yapı), yönelim tohumla seçilir
        aday = [p for p in self.parseller if self.alanda(p["x"], p["y"])]
        self.r.shuffle(aday)
        for v in self.varyantlar("enkaz", n["enkaz"]):
            (gx, gy), h = self.hedef_geo(v)
            for _ in range(len(aday)):
                if not aday:
                    break
                p = aday.pop()
                x, y = r2(p["x"] + self.r.uniform(-1, 1)), r2(p["y"] + self.r.uniform(-1, 1))
                yon = aci(self.r.uniform(0, 360))
                P = SD.dikdortgen(x, y, yon, gx, gy)
                if self.alanda(x, y) and self.hedef_uygun(x, y, P, h, "enkaz"):
                    self.hedef_ekle("enkaz", x, y, yon, v)
                    p["dolu"] = True
                    break
        if sum(1 for t in self.hedefler if t[1] == "enkaz") != n["enkaz"]:
            raise SigmadiHatasi(f"{n['enkaz']} enkaz hedefi parsellere yerleştirilemedi ({sum(1 for t in self.hedefler if t[1] == 'enkaz')} yerleşti)")
        # İnsan bahçe, boş parsel, kaldırım ya da yola yerleşir, enkaz parsellerinin dışında kalır
        dolu = [p["P"] for p in self.parseller if p["dolu"]]
        for v in self.varyantlar("insan", n["insan"]):
            (gx, gy), h = self.hedef_geo(v)
            for _ in range(DENEME):
                x = r2(self.r.uniform(self.c.x_aralik[0] + self.c.kenar_payi, self.c.x_aralik[1] - self.c.kenar_payi))
                y = r2(self.r.uniform(self.c.y_aralik[0] + self.c.kenar_payi, self.c.y_aralik[1] - self.c.kenar_payi))
                if self.yolda_mi(x, y) and self.r.random() < 0.5:
                    continue
                yon = aci(self.r.uniform(0, 360))
                P = SD.dikdortgen(x, y, yon, gx, gy)
                if any(SD.cokgen_uzaklik(P, Q) == 0 for Q in dolu):
                    continue
                if self.hedef_uygun(x, y, P, h, "insan"):
                    self.hedef_ekle("insan", x, y, yon, v)
                    break
            else:
                raise SigmadiHatasi(f"insan hedefi {DENEME} denemede yerleştirilemedi ({sum(1 for t in self.hedefler if t[1] == 'insan')}/{n['insan']})")

    def yapi_uygun(self, P, h):
        if not self.kalkis_bos(P):
            return False
        for t in self.hedefler:
            if SD.cokgen_uzaklik(P, t[6]) < self.sk.k * h + self.sk.ortme_payi:
                return False
        return True

    def binalari_yerlestir(self):
        self.binalar = []
        M = self.liste["modeller"]
        buyukler = sorted(a for a, m in M.items() if m["rol"] == "buyuk_bina")
        evler = sorted(a for a, m in M.items() if m["rol"] == "bina")
        sayac = [0]

        def ekle(model, x, y, yon):
            (gx, gy), h = self.model_geo(model)
            sayac[0] += 1
            self.binalar.append({"kimlik": f"B{sayac[0]:03d}", "model": model, "x": r2(x), "y": r2(y), "yonelim_derece": yon, "olcek": M[model]["olcek"],
                                 "taban_m": [gx, gy], "yukseklik_m": h})
            self.yapilar.append(("bina", f"B{sayac[0]:03d}", SD.dikdortgen(r2(x), r2(y), yon, gx, gy), h))
        # Büyük yapılar: blok başına en çok bir, cephe derinliğine sığacak yönelimde, aynı cephedeki ardışık boş
        # parsellerde
        for kok in sorted({p["blok"] for p in self.parseller}):
            if self.r.random() >= self.a.buyuk_olasilik:
                continue
            model = self.r.choice(buyukler)
            (gx, gy), h = self.model_geo(model)
            siralar = sorted({p["sira"] for p in self.parseller if p["blok"] == kok})
            sira = self.r.choice(siralar)
            ps = sorted((p for p in self.parseller if p["blok"] == kok and p["sira"] == sira), key=lambda p: p["u"])
            if h > self.sk.bina_h_maks:
                continue
            d = ps[0]["d"]
            if gy <= d:                                  # boyu cephe boyunca
                ek, gen = self.r.choice([0, 180]), gx
            elif gx <= d:
                ek, gen = self.r.choice([90, 270]), gy
            else:
                continue
            yon = (ps[0]["yon"] + ek) % 360
            k = math.ceil(gen / self.a.parsel_g)
            for s in range(len(ps) - k + 1):
                grup = ps[s:s + k]
                # Parseller ardışık ve bitişik olmalı (aralarında yol ya da kesik yok)
                if any(p["dolu"] for p in grup) or any(abs(b_["u"] - a_["u"] - self.a.parsel_g) > 0.01 for a_, b_ in zip(grup, grup[1:])):
                    continue
                x, y = sum(p["x"] for p in grup) / k, sum(p["y"] for p in grup) / k
                if self.yapi_uygun(SD.dikdortgen(r2(x), r2(y), yon, gx, gy), h):
                    ekle(model, x, y, yon)
                    for p in grup:
                        p["dolu"] = True
                    break
        # Evler: kalan parsellerde olasılıkla, boyu cephe boyunca. Örtme kuralını bozan ev konmaz, parsel boş kalır.
        for p in self.parseller:
            if p["dolu"] or self.r.random() >= self.a.ev_olasilik:
                continue
            model = self.r.choice(evler)
            (gx, gy), h = self.model_geo(model)
            yon = (p["yon"] + self.r.choice([0, 180])) % 360
            if gx > self.a.parsel_g - 1 or gy > p["d"] - 1 or h > self.sk.bina_h_maks:
                continue
            if self.yapi_uygun(SD.dikdortgen(r2(p["x"]), r2(p["y"]), yon, gx, gy), h):
                ekle(model, p["x"], p["y"], yon)
                p["dolu"] = True
        # Toprak lekeleri: boş parsellerin bir kısmı, parsel sınırına oturan dikdörtgen
        self.zemin_lekeleri = []
        for p in self.parseller:
            if not p["dolu"] and self.r.random() < self.toprak_oran:
                self.zemin_lekeleri.append({"x": r2(p["x"]), "y": r2(p["y"]), "yonelim_derece": p["yon"], "boyut_m": [self.a.parsel_g, p["d"]]})

    def yol_noktasi(self, r, kenar=8.0):
        """Yol kesimi r üzerinde, kavşak ve kesim uçları dışında bir boyuna konum seçer (olmazsa None)."""
        if r["bit_m"] - r["bas_m"] < 2 * kenar:
            return None
        t = self.r.uniform(r["bas_m"] + kenar, r["bit_m"] - kenar)
        for q in self.yollar:
            if q["eksen"] != r["eksen"] and SD.yollar_dokunur(q, r) and abs(t - q["konum_m"]) < q["genislik_m"] / 2 + 4:
                return None
        return t

    def araclari_yerlestir(self):
        self.araclar, self.bariyerler = [], []
        modeller = sorted(a for a, m in self.liste["modeller"].items() if m["rol"] == "arac")
        n = self.r.randint(*self.a.arac)
        for _ in range(DENEME):
            if len(self.araclar) >= n:
                break
            r = self.r.choice(self.yollar)
            t = self.yol_noktasi(r)
            if t is None:
                continue
            w = r["genislik_m"]
            yan = self.r.choice([-1, 1]) * ((w / 2 - 1.4) if self.r.random() < 0.6 else w / 4)
            x, y = (r["konum_m"] + yan, t) if r["eksen"] == "x" else (t, r["konum_m"] + yan)
            yon = (90 if r["eksen"] == "x" else 0) + self.r.choice([0, 180]) + self.r.uniform(-3, 3)
            yon = aci(yon)
            model = self.r.choice(modeller)
            (gx, gy), h = self.model_geo(model)
            x, y = r2(x), r2(y)
            P = SD.dikdortgen(x, y, yon, gx, gy)
            if not self.yapi_uygun(P, h) or any(SD.cokgen_uzaklik(P, Q) < 1.0 for tur, _, Q, _ in self.yapilar if tur == "arac"):
                continue
            k = f"A{len(self.araclar) + 1:02d}"
            self.araclar.append({"kimlik": k, "model": model, "x": x, "y": y, "yonelim_derece": yon, "taban_m": [gx, gy], "yukseklik_m": h})
            self.yapilar.append(("arac", k, P, h))
        if len(self.araclar) < n:
            raise SigmadiHatasi(f"{n} araç yollara yerleştirilemedi ({len(self.araclar)})")
        model = sorted(a for a, m in self.liste["modeller"].items() if m["rol"] == "bariyer")[0]
        (gx, gy), h = self.model_geo(model)
        nb = self.r.randint(0, self.a.bariyer_maks)
        for _ in range(DENEME):
            if len(self.bariyerler) >= nb:
                break
            r = self.r.choice(self.yollar)
            t = self.yol_noktasi(r, 10.0)
            if t is None:
                continue
            yan = self.r.uniform(-2, 2)
            x, y = (r["konum_m"] + yan, t) if r["eksen"] == "x" else (t, r["konum_m"] + yan)
            yon = aci((90 if r["eksen"] == "x" else 0) + self.r.uniform(-35, 35))
            x, y = r2(x), r2(y)
            P = SD.dikdortgen(x, y, yon, gx, gy)
            if not self.yapi_uygun(P, h) or any(SD.cokgen_uzaklik(P, Q) < 1.0 for _, _, Q, _ in self.yapilar):
                continue
            k = f"J{len(self.bariyerler) + 1:02d}"
            self.bariyerler.append({"kimlik": k, "model": model, "x": x, "y": y, "yonelim_derece": yon, "taban_m": [gx, gy], "yukseklik_m": h})
            self.yapilar.append(("bariyer", k, P, h))
        if len(self.bariyerler) < nb:
            raise SigmadiHatasi(f"{nb} bariyer yerleştirilemedi")

    def moloz_ekle(self, tur, x, y, z, boyut, rpy, doku):
        k = f"M{len(self.moloz) + 1:03d}"
        self.moloz.append({"kimlik": k, "tur": tur, "x": r2(x), "y": r2(y), "z": r2(z, 3), "boyut_m": [r2(v, 3) for v in boyut],
                           "rpy_derece": [r2(v, 1) for v in rpy], "doku": doku})

    def parca_uygun(self, x, y, sx, sy, yaw, yapi_icinde_olmasin=True):
        x, y = r2(x), r2(y)
        if any(t[1] == "insan" and math.hypot(x - t[2], y - t[3]) < self.sk.insan_moloz for t in self.hedefler):
            return False
        P = SD.dikdortgen(x, y, r2(yaw, 1), r2(sx), r2(sy))
        if not self.kalkis_bos(P):
            return False
        if yapi_icinde_olmasin and any(SD.cokgen_uzaklik(P, Q) < 0.3 for tur, _, Q, _ in self.yapilar if tur == "bina"):
            return False
        return True

    def molozu_yerlestir(self):
        d = self.liste["dokular"]
        bx, by, bz = self.a.moloz_boyut
        for t in [t for t in self.hedefler if t[1] == "enkaz"]:
            cx, cy = t[2], t[3]
            # Düzensiz kenarlı çakıl ve moloz lekesi: birbirine binen, döndürülmüş küçük yassı parçalar (köşeli tek
            # dikdörtgen değil)
            for q in range(self.r.randint(5, 8)):
                a, rr = self.r.uniform(0, 2 * math.pi), self.r.uniform(0, 4.5)
                x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
                sx, sy, yaw = self.r.uniform(3, 6), self.r.uniform(2, 4.5), self.r.uniform(0, 180)
                if self.kalkis_bos(SD.dikdortgen(r2(x), r2(y), r2(yaw, 1), r2(sx), r2(sy))):
                    self.moloz_ekle("leke", x, y, KATMAN_Z["leke"] - 0.004 + 0.0005 * q, (sx, sy, 0.002), (0, 0, yaw), d["leke"])
            n = self.r.randint(*self.a.moloz_parca)
            konan = 0
            for _ in range(n * 20):
                if konan >= n:
                    break
                a, rr = self.r.uniform(0, 2 * math.pi), self.r.uniform(*self.a.halka)
                x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
                sx, sy, sz = self.r.uniform(*bx), self.r.uniform(*by), self.r.uniform(*bz)
                yaw = self.r.uniform(0, 180)
                if not self.parca_uygun(x, y, sx, sy, yaw):
                    continue
                self.moloz_ekle("parca", x, y, NESNE_Z_M + sz * 0.3, (sx, sy, sz), (self.r.uniform(-20, 20), self.r.uniform(-20, 20), yaw), self.r.choice(d["moloz"]))
                konan += 1
            if konan < n:
                raise SigmadiHatasi(f"enkaz çevresine {n} moloz parçası yerleştirilemedi ({konan})")
            for _ in range(self.r.randint(0, self.a.kiris_maks)):
                for _ in range(200):
                    a, rr = self.r.uniform(0, 2 * math.pi), self.r.uniform(self.a.halka[0], (self.a.halka[0] + self.a.halka[1]) / 2)
                    x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
                    L, yaw = self.r.uniform(*self.a.kiris_boy), self.r.uniform(0, 180)
                    if self.parca_uygun(x, y, L, 0.25, yaw):
                        self.moloz_ekle("kiris", x, y, NESNE_Z_M + 0.09, (L, 0.25, 0.18), (0, self.r.uniform(-8, 8), yaw), d["kiris"])
                        break
        # Yollara düşmüş küçük yığınlar
        for _ in range(self.r.randint(*self.a.yol_yigin)):
            for _ in range(200):
                r = self.r.choice(self.yollar)
                t = self.yol_noktasi(r)
                if t is None:
                    continue
                o = self.r.uniform(-r["genislik_m"] / 3, r["genislik_m"] / 3)
                x0, y0 = (r["konum_m"] + o, t) if r["eksen"] == "x" else (t, r["konum_m"] + o)
                if not self.parca_uygun(x0, y0, 3.5, 3.5, 0) or any(SD.nokta_cokgen_uzaklik((x0, y0), Q) < 2.5 for tur, _, Q, _ in self.yapilar if tur != "bina"):
                    continue
                for _ in range(self.r.randint(2, 5)):
                    sx, sy, sz = self.r.uniform(bx[0] * 0.8, bx[1] * 0.8), self.r.uniform(by[0], by[1] * 0.8), self.r.uniform(bz[0], bz[1] * 0.8)
                    x, y = x0 + self.r.uniform(-1.5, 1.5), y0 + self.r.uniform(-1.5, 1.5)
                    yaw = self.r.uniform(0, 180)
                    if self.parca_uygun(x, y, sx, sy, yaw):
                        self.moloz_ekle("parca", x, y, NESNE_Z_M + sz * 0.33, (sx, sy, sz), (self.r.uniform(-17, 17), self.r.uniform(-17, 17), yaw), self.r.choice(d["moloz"]))
                break

    def uret(self):
        self.isik_zemin()
        self.yollari_kur()
        self.parselleri_kur()
        self.hedefleri_yerlestir()
        self.binalari_yerlestir()
        self.araclari_yerlestir()
        self.molozu_yerlestir()
        hedefler = []
        for i, t in enumerate(sorted(self.hedefler, key=lambda t: (t[1] != "insan", t[3], t[2]))):
            hedefler.append({"kimlik": f"H{i + 1:02d}", "sinif": t[1], "x": t[2], "y": t[3], "yonelim_derece": t[4], "gorunum_varyanti": t[5]})
        return {
            "surum": SD.SURUM, "tur": "sahne", "sahne_kimligi": self.kimlik, "bolum": self.bolum, "tohum": self.tohum,
            "alan": {"cerceve": "yerel_ENU", "merkez_m": [self.c.merkez[0], self.c.merkez[1]], "genislik_m": self.c.genislik, "yukseklik_m": self.c.yukseklik},
            "isik": self.isik,
            "zemin": {"gorunum_varyanti": self.zemin_varyanti},
            "hedefler": hedefler,
            "arka_plan": {"kapsam_m": self.kapsam, "zemin_karo_m": self.a.karo, "zemin_yonelim_derece": self.zemin_yon, "zemin_lekeleri": self.zemin_lekeleri,
                          "kaldirim_m": self.a.kaldirim, "yollar": self.yollar, "binalar": self.binalar, "araclar": self.araclar,
                          "bariyerler": self.bariyerler, "moloz": self.moloz},
        }


# Dünya dosyası (sahne dosyasından belirlenimci olarak üretilir)
def _f(v, n=4):
    s = f"{v:.{n}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def doku_uri(ad):
    return f"model://sahne_dokulari/{ad}/{ad}_1K-JPG_Color.jpg"


def malzeme(doku, parlaklik=1.0, puruz=0.95):
    p = _f(parlaklik, 3)
    return (f"<material><diffuse>{p} {p} {p} 1</diffuse><specular>0.03 0.03 0.03 1</specular><pbr><metal><albedo_map>{doku_uri(doku)}</albedo_map>"
            f"<roughness>{_f(puruz, 2)}</roughness><metalness>0</metalness></metal></pbr></material>")


def kutu(ad, x, y, z, sx, sy, sz, mat, r=0.0, p=0.0, yw=0.0):
    return (f'        <visual name="{ad}"><pose>{_f(x)} {_f(y)} {_f(z)} {_f(r, 5)} {_f(p, 5)} {_f(yw, 5)}</pose>'
            f"<geometry><box><size>{_f(sx)} {_f(sy)} {_f(sz)}</size></box></geometry>{mat}</visual>")


def kaldirim_araliklari(r, yollar, kal, s, uzat=True):
    """Yol kesimi r'nin s (−1/+1) yanındaki kaldırımın boyuna aralıklarını döndürür: [(a, b)].
    Kesim, o yana uzanan dik bir yolla değdiği yerde [q − w_q/2 − kal, q + w_q/2 + kal] kadar kesilir (kavşakta kesik).
    Kesim ucunda dik yol varsa ve o yana uzanmıyorsa (L köşesinin dış yanı) kaldırım köşeyi döner. x-yolu w_q/2 + kal,
    y-yolu w_q/2 uzatılır, böylece üst üste binmez. Ucunda dik yol yoksa ve uç alan kapsamının sınırı değilse uç
    çıkmazdır (kapak: cikmaz_uclari). `uzat=False` ise köşe uzatması yapılmaz (parsel cepheleri için)."""
    e = SD.YOL_TEMAS_M
    yan = r["konum_m"] + s * r["genislik_m"] / 2
    dikler = [q for q in yollar if q["eksen"] != r["eksen"] and SD.yollar_dokunur(q, r)]
    a0, a1 = r["bas_m"], r["bit_m"]
    for uc, yon in ((r["bas_m"], -1), (r["bit_m"], 1)):
        uctaki = [q for q in dikler if abs(q["konum_m"] - uc) < q["genislik_m"] / 2 + e]
        if uctaki:
            q = uctaki[0]
            o_yana = q["bit_m"] > yan + e if s > 0 else q["bas_m"] < yan - e
            if not o_yana and uzat:
                ek = q["genislik_m"] / 2 + (kal if r["eksen"] == "x" else 0.0)
                if yon < 0:
                    a0 = q["konum_m"] - ek
                else:
                    a1 = q["konum_m"] + ek
    kesler = []
    for q in dikler:
        o_yana = q["bit_m"] > yan + e if s > 0 else q["bas_m"] < yan - e
        if o_yana:
            kesler.append((q["konum_m"] - q["genislik_m"] / 2 - kal, q["konum_m"] + q["genislik_m"] / 2 + kal))
    out, bas = [], a0
    for k0, k1 in sorted(kesler):
        if k0 > bas:
            out.append((bas, min(k0, a1)))
        bas = max(bas, k1)
    if bas < a1:
        out.append((bas, a1))
    return [(x, y) for x, y in out if y - x > 0.05]


def cikmaz_uclari(r, yollar, kapsam):
    """Kesim r'nin çıkmaz uçlarını döndürür: dik yola değmeyen ve alan kapsamının sınırında olmayan uçlar, [(uç,
    yön)]."""
    e = SD.YOL_TEMAS_M
    dikler = [q for q in yollar if q["eksen"] != r["eksen"] and SD.yollar_dokunur(q, r)]
    out = []
    for uc, yon in ((r["bas_m"], -1), (r["bit_m"], 1)):
        if abs(abs(uc) - kapsam) < e:
            continue
        if not any(abs(q["konum_m"] - uc) < q["genislik_m"] / 2 + e for q in dikler):
            out.append((uc, yon))
    return out


def px4_dunyasi(sim_world):
    yol = os.path.join(KOK, "third_party", "PX4-Autopilot", "Tools", "simulation", "gz", "worlds", f"{sim_world}.sdf")
    with open(yol, encoding="utf-8-sig") as f:
        return f.read()


def dunya_uret(sahne, c):
    """Sahne dosyasından dünya SDF metnini üretir. Aynı sahne, aynı varlık listesi ve aynı PX4 dünyası aynı baytları
    verir."""
    a = Ayar(c, c.h)
    with open(a.varlik_listesi, encoding="utf-8") as f:
        liste = json.load(f)
    ap = sahne["arka_plan"]
    d = liste["dokular"]
    zv = liste["zemin_varyantlari"][sahne["zemin"]["gorunum_varyanti"]]
    k, karo = ap["kapsam_m"], ap["zemin_karo_m"]
    n = int(round(2 * k / karo))
    zy = math.radians(ap["zemin_yonelim_derece"])
    v = []
    # Zemin karoları (tek doku, tek yön, birleşim sürekli) ve parsel sınırına oturan toprak lekeleri
    for i in range(n):
        for j in range(n):
            v.append(kutu(f"z_{i}_{j}", -k + (i + 0.5) * karo, -k + (j + 0.5) * karo, KATMAN_Z["zemin"] / 2, karo, karo, KATMAN_Z["zemin"], malzeme(zv["ana"]), yw=zy))
    for i, z in enumerate(ap["zemin_lekeleri"]):
        v.append(kutu(f"t_{i}", z["x"], z["y"], KATMAN_Z["toprak"] - 0.001, *z["boyut_m"], 0.002, malzeme(zv["ara"]), yw=math.radians(z["yonelim_derece"])))
    # Çakıl ve moloz lekeleri (yassı)
    for m in ap["moloz"]:
        if m["tur"] == "leke":
            v.append(kutu(f"l_{m['kimlik']}", m["x"], m["y"], m["z"], *m["boyut_m"], malzeme(m["doku"]), yw=math.radians(m["rpy_derece"][2])))
    # Yollar: karolar (boyu = genişlik, kesimin son karosu kesim ucunda biter). x-yolu sabit x'te kuzey-güney
    # uzandığı için karo 90° döndürülür.
    kal = ap["kaldirim_m"]
    yollar = ap["yollar"]
    en_genis = max(x["genislik_m"] for x in yollar)
    for ri, r in enumerate(yollar):
        w = r["genislik_m"]
        doku = d["yol_ana"] if w == en_genis else d["yol_ara"]
        L = r["bit_m"] - r["bas_m"]
        for t in range(int(math.ceil(L / w - 1e-9))):
            u0 = r["bas_m"] + t * w
            boy = min(w, r["bit_m"] - u0)
            u = u0 + boy / 2
            x, y = (r["konum_m"], u) if r["eksen"] == "x" else (u, r["konum_m"])
            v.append(kutu(f"y_{ri}_{t}", x, y, KATMAN_Z["yol"] - 0.005, boy, w, 0.01, malzeme(doku, 1.0, 0.8), yw=(math.pi / 2 if r["eksen"] == "x" else 0.0)))
    # Kavşaklar: değen her x/y kesim çiftinde düz asfalt (T ve L kavşakları dahil)
    kavsak = set()
    for a_ in (r for r in yollar if r["eksen"] == "x"):
        for b_ in (r for r in yollar if r["eksen"] == "y"):
            if SD.yollar_dokunur(a_, b_) and (a_["konum_m"], b_["konum_m"]) not in kavsak:
                kavsak.add((a_["konum_m"], b_["konum_m"]))
                v.append(kutu(f"k_{_f(a_['konum_m'], 1)}_{_f(b_['konum_m'], 1)}", a_["konum_m"], b_["konum_m"], KATMAN_Z["kavsak"] - 0.005, a_["genislik_m"], b_["genislik_m"], 0.01,
                              malzeme(d["kavsak"], d["kavsak_parlaklik"], 0.85)))
    # Kaldırımlar: iki yanda, kavşakta kesik, L köşesinde döner. Çıkmaz uçta yolun ucunu kapatan bir kapak vardır.
    # Parçalar en çok KALDIRIM_PARCA_M uzunluğundadır.
    for ri, r in enumerate(yollar):
        for s in (-1, 1):
            off = r["konum_m"] + s * (r["genislik_m"] / 2 + kal / 2)
            for ai, (a0, a1) in enumerate(kaldirim_araliklari(r, yollar, kal, s)):
                parca = max(1, int(math.ceil((a1 - a0) / KALDIRIM_PARCA_M)))
                L = (a1 - a0) / parca
                for q in range(parca):
                    u = a0 + (q + 0.5) * L
                    x, y, sx, sy = (off, u, kal, L) if r["eksen"] == "x" else (u, off, L, kal)
                    v.append(kutu(f"c_{ri}_{s}_{ai}_{q}", x, y, KATMAN_Z["kaldirim"] - 0.005, sx, sy, 0.01, malzeme(d["kaldirim"], 1.0, 0.9)))
        for ui, (uc, yon) in enumerate(cikmaz_uclari(r, yollar, k)):
            u = uc + yon * kal / 2
            gen = r["genislik_m"] + 2 * kal
            x, y, sx, sy = (r["konum_m"], u, gen, kal) if r["eksen"] == "x" else (u, r["konum_m"], kal, gen)
            v.append(kutu(f"c_{ri}_uc{ui}", x, y, KATMAN_Z["kaldirim"] - 0.005, sx, sy, 0.01, malzeme(d["kaldirim"], 1.0, 0.9)))
    mv = []
    for m in ap["moloz"]:
        if m["tur"] != "leke":
            rr, pp, yy = (math.radians(x) for x in m["rpy_derece"])
            mv.append(kutu(f"m_{m['kimlik']}", m["x"], m["y"], m["z"], *m["boyut_m"], malzeme(m["doku"], 1.0, 0.9), rr, pp, yy))
    # Modeller: binalar, araçlar, bariyerler, hedefler (hedef model adı hedef kimliğidir)
    inc = []

    def ekle(ad, model, x, y, yon):
        inc.append(f"    <include>\n      <uri>model://sahne_{model}</uri>\n      <name>{ad}</name>\n"
                   f"      <pose>{_f(x)} {_f(y)} {_f(NESNE_Z_M)} 0 0 {_f(math.radians(yon), 6)}</pose>\n    </include>")
    for b in ap["binalar"] + ap["araclar"] + ap["bariyerler"]:
        ekle(b["kimlik"], b["model"], b["x"], b["y"], b["yonelim_derece"])
    for t in sahne["hedefler"]:
        ekle(t["kimlik"], liste["varyantlar"][t["gorunum_varyanti"]], t["x"], t["y"], t["yonelim_derece"])
    az, el = math.radians(sahne["isik"]["gunes_azimut_derece"]), math.radians(sahne["isik"]["gunes_yukseklik_derece"])
    yon = (-math.cos(el) * math.cos(az), -math.cos(el) * math.sin(az), -math.sin(el))
    temel = px4_dunyasi(a.sim_world)
    isik_eski = re.search(r"\n\s*<light name=\"sunUTC\".*?</light>", temel, re.S)
    if not isik_eski or "<plugin" in temel:
        raise ValueError("PX4 varsayılan dünyası beklenen biçimde değil (sunUTC ışığı yok ya da <plugin> var)")
    isik = (f'\n    <light name="sunUTC" type="directional">\n      <pose>0 0 500 0 0 0</pose>\n      <cast_shadows>true</cast_shadows>\n      <intensity>1</intensity>\n'
            f'      <direction>{_f(yon[0], 6)} {_f(yon[1], 6)} {_f(yon[2], 6)}</direction>\n      <diffuse>0.904 0.904 0.904 1</diffuse>\n'
            f'      <specular>0.271 0.271 0.271 1</specular>\n    </light>')
    govde = temel[:isik_eski.start()] + isik + temel[isik_eski.end():]
    ic = (f'    <model name="sahne_zemin">\n      <static>true</static>\n      <link name="link">\n' + "\n".join(v) + "\n      </link>\n    </model>\n"
          f'    <model name="sahne_moloz">\n      <static>true</static>\n      <link name="link">\n' + "\n".join(mv) + "\n      </link>\n    </model>\n"
          + "\n".join(inc) + "\n")
    i = govde.rindex("</world>")
    govde = govde[:i] + ic + "  " + govde[i:]
    bas = govde.index("<sdf")
    yorum = (f"<!-- Otomatik üretildi (dunya/uretim/sahne_uret.py): sahne {sahne['sahne_kimligi']} (bölüm {sahne['bolum']}, tohum {sahne['tohum']}); "
             f"kaynak: PX4 {a.sim_world}.sdf + sahne dosyası. Elle düzenlemeyin. -->\n")
    return govde[:bas] + yorum + govde[bas:]


def yaz(yol, metin):
    os.makedirs(os.path.dirname(os.path.abspath(yol)), exist_ok=True)
    gecici = yol + ".part"
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(metin)
    os.replace(gecici, yol)


def _icinde_nesne_listesi(v):
    if isinstance(v, list):
        return any(isinstance(x, dict) for x in v)
    if isinstance(v, dict):
        return any(_icinde_nesne_listesi(x) for x in v.values())
    return False


def json_bicim(v, girinti=0):
    """Okunur ve kısa JSON üretir. Nesne listelerinde her öğe tek satırda, içinde nesne listesi olmayan nesne de tek
    satırdadır. Çıktı belirlenimcidir."""
    sp = " " * girinti
    if isinstance(v, dict) and _icinde_nesne_listesi(v):
        return "{\n" + ",\n".join(f'{sp} {json.dumps(k, ensure_ascii=False)}: {json_bicim(x, girinti + 1)}' for k, x in v.items()) + f"\n{sp}}}"
    if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
        return "[\n" + ",\n".join(f"{sp}  {json.dumps(x, ensure_ascii=False)}" for x in v) + f"\n{sp}]"
    return json.dumps(v, ensure_ascii=False)


def sahne_metni(sahne):
    return json_bicim(sahne) + "\n"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bolum")
    ap.add_argument("--tohum", type=int)
    ap.add_argument("--kimlik")
    ap.add_argument("--cikti")
    ap.add_argument("--dunya", metavar="SAHNE_JSON")
    ap.add_argument("--yapilandirma", default=os.path.join(KOK, "yapilandirma", "deney.env"))
    ns = ap.parse_args(argv)
    try:
        c = SD.Yapilandirma(SD.yapilandirma_yukle(ns.yapilandirma))
    except (OSError, ValueError) as e:
        print(f"(-) Yapılandırma okunamadı: {e}", file=sys.stderr)
        return 2
    if ns.dunya:
        try:
            sahne = SD.json_oku(ns.dunya)
        except (OSError, ValueError) as e:
            print(f"(-) Sahne dosyası okunamadı: {e}", file=sys.stderr)
            return 2
        hatalar = SD.dogrula_sahne(c, sahne)
        if hatalar:
            for h in hatalar:
                print(f"(-) {h}", file=sys.stderr)
            return 1
        cikti = ns.cikti or os.path.splitext(ns.dunya)[0] + ".sdf"
        yaz(cikti, dunya_uret(sahne, c))
        print(f"(+) Dünya dosyası: {cikti}")
        return 0
    if ns.bolum not in c.bolumler or ns.tohum is None or ns.tohum < 0:
        print(f"(-) --bolum {c.bolumler} ve --tohum (≥ 0) gerekli", file=sys.stderr)
        return 2
    kimlik = ns.kimlik or f"S-{ns.bolum.upper()}-{ns.tohum}"
    if not SD.KIMLIK_RE.match(kimlik):
        print("(-) --kimlik: 1-64 karakter, yalnız harf/rakam/_/-", file=sys.stderr)
        return 2
    try:
        sahne = Uretici(c, ns.bolum, ns.tohum, kimlik).uret()
    except SigmadiHatasi as e:
        print(f"(-) Yerleşim sığmadı (tohum {ns.tohum}, bölüm {ns.bolum}): {e}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"(-) Sahne üretilemedi: {e}", file=sys.stderr)
        return 1
    hatalar = SD.dogrula_sahne(c, sahne)
    if hatalar:
        for h in hatalar:
            print(f"(-) {h}", file=sys.stderr)
        print(f"(-) Üretilen sahne doğrulayıcıdan geçmedi ({len(hatalar)} hata); yazılmadı", file=sys.stderr)
        return 1
    klasor = ns.cikti or os.path.join(KOK, ".generated", "sahneler")
    yaz(os.path.join(klasor, f"{kimlik}.json"), sahne_metni(sahne))
    yaz(os.path.join(klasor, f"{kimlik}.sdf"), dunya_uret(sahne, c))
    ap_ = sahne["arka_plan"]
    say = {s: sum(1 for t in sahne["hedefler"] if t["sinif"] == s) for s in c.siniflar}
    print(f"(+) {kimlik}: hedef {say}, bina {len(ap_['binalar'])}, araç {len(ap_['araclar'])}, bariyer {len(ap_['bariyerler'])}, "
          f"moloz {sum(1 for m in ap_['moloz'] if m['tur'] != 'leke')} parça + {sum(1 for m in ap_['moloz'] if m['tur'] == 'leke')} leke, yol {len(ap_['yollar'])} "
          f"→ {os.path.join(klasor, kimlik)}.json/.sdf")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
