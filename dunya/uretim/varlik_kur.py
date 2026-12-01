#!/usr/bin/env python3
"""Sahne varlıklarını (3B modeller, dokular) kurar, doku türevlerini üretir ve doğrular.

Nasıl çalışır:
  1. Varlık listesindeki her arşiv indirilir (yoksa), SHA-256'sı doğrulanır ve açılır.
  2. Sahne modelleri kaynak modelden üretilir: ölçeklenir, insanlar sırt üstü yatırılır, sınır kutusunun merkezi
     model köküne, alt yüzü z = 0'a taşınır.
  3. Doku türevleri (ton, doygunluk ve parlaklık değişimi) belirlenimci biçimde üretilir ve SHA-256'ları listeyle
     karşılaştırılır.
  Lisans kuralı: yalnız CC0 ya da CC-BY varlıklar kullanılır. CC-BY'de atıf metni zorunludur.
  Hedef modelleri (rol `insan`, `enkaz`) model.sdf içinde Gazebo Label sistemiyle sınıf etiketi taşır
  (değerler `ETIKET_LABEL_DEGERLERI`, yapilandirma/deney.env). Sınır kutusu ve bölütleme kameraları bu etiketi okur,
  RGB kamera okumaz. Etiket model dosyasındadır, sahne dünya dosyası `<plugin>` içermez.
  Arka plan modelleri (bina, araç, bariyer) etiketsizdir.

Kullanım:
  dunya/uretim/varlik_kur.py kur [--dry-run]   Listedeki varlıkları indirir, doğrular, açar. Sahne modellerini ve doku
                                               türevlerini üretir. Tekrar çalıştırılabilir, doğrulanmış olan
                                               yeniden indirilmez.
  dunya/uretim/varlik_kur.py kontrol           Ağa çıkmadan doğrular: arşiv SHA-256'ları, açılmış klasörler, türev
                                               dosyaların SHA-256'ları, sahne modeli dosyalarının listeden yeniden
                                               üretilenle aynı olması, ağdan hesaplanan geometrinin listedekiyle
                                               aynı olması, lisans kuralı, varyant eşlemesinin yapilandirma/deney.env
                                               ile tutarlılığı.
  dunya/uretim/varlik_kur.py geometri [--yaz]  Sahne modellerinin taban, yükseklik ve merkez kaydırmasını ağlardan
                                               hesaplar ve yazdırır. --yaz listeye işler (yalnız model ya da ölçek
                                               değişince, ardından `kontrol` çalıştırılır).

Liste: `SAHNE_VARLIK_LISTESI` (yapilandirma/deney.env). Kurulum kökü: `SAHNE_VARLIK_KOK` (.generated altında, depoya
girmez):
  indir/      arşivler
  modeller/   GZ_SIM_RESOURCE_PATH'e eklenen kök: açılmış Fuel modelleri (<klasor>/), dokular (sahne_dokulari/<ad>/) ve
              sahne modelleri (sahne_<model adı>/). Dünya dosyaları sahne modellerini `model://` ile kullanır.
Doku türevleri için PIL gerekir (sistem paketi python3-pil). Geri kalanı standart kitaplıktır.
Çıkış: 0 başarılı, 1 hata, 2 kullanım hatası.
"""
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DENEY_ENV = os.path.join(KOK, "yapilandirma", "deney.env")
LISANSLAR = {"CC0-1.0", "CC-BY-4.0"}
ROLLER = {"insan", "enkaz", "bina", "buyuk_bina", "arac", "bariyer"}
DOKU_MODELI = "sahne_dokulari"
MODEL_ONEKI = "sahne_"
GEOMETRI_TOLERANS_M = 0.005
ISARET = ".varlik_sha256"          # açılmış klasörde kaynak arşivin SHA-256'sı durur, tekrar çalıştırmada açma atlanır


def bilgi(m):
    print(f"(i) {m}", flush=True)


def basarili(m):
    print(f"(+) {m}", flush=True)


def hata(m):
    print(f"(-) {m}", flush=True)


def uyari(m):
    print(f"(!) {m}", flush=True)


# Yapılandırma ve liste
def env_oku(yol=DENEY_ENV):
    veri = {}
    with open(yol, encoding="utf-8") as f:
        for ln in f:
            m = re.match(r'^([A-Z][A-Z0-9_]*)=(?:"([^"]*)"|(\S*))', ln.strip())
            if m:
                veri[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return veri


def yollar(env=None):
    env = env if env is not None else env_oku()
    liste = os.path.join(KOK, env["SAHNE_VARLIK_LISTESI"])
    kok = os.path.join(KOK, env["SAHNE_VARLIK_KOK"])
    return liste, kok, os.path.join(kok, "indir"), os.path.join(kok, "modeller")


def liste_oku(env=None):
    with open(yollar(env)[0], encoding="utf-8") as f:
        return json.load(f)


def varlik_bul(liste, kimlik):
    for v in liste["varliklar"]:
        if v["kimlik"] == kimlik:
            return v
    raise KeyError(f"listede olmayan varlık: {kimlik}")


def sahne_model_adi(ad):
    """Sahne modelinin kurulum klasörü (= dünya dosyasındaki model:// adı)."""
    return MODEL_ONEKI + ad


def doku_uri(ad):
    """ambientCG dokusunun renk (albedo) haritası: model://sahne_dokulari/<ad>/<ad>_1K-JPG_Color.jpg."""
    return f"model://{DOKU_MODELI}/{ad}/{ad}_1K-JPG_Color.jpg"


# Küçük doğrusal cebir (standart kitaplık, 3×3 dönüş ve öteleme)
def rpy_R(r, p, y):
    """SDF poz kuralı: R = Rz(y)·Ry(p)·Rx(r)."""
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr]]


def R_rpy(R):
    p = math.asin(max(-1.0, min(1.0, -R[2][0])))
    if abs(math.cos(p)) > 1e-9:
        r = math.atan2(R[2][1], R[2][2])
        y = math.atan2(R[1][0], R[0][0])
    else:
        r = math.atan2(-R[1][2], R[1][1])
        y = 0.0
    return r, p, y


def matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def uygula(R, t, P):
    return [(R[0][0] * x + R[0][1] * y + R[0][2] * z + t[0], R[1][0] * x + R[1][1] * y + R[1][2] * z + t[1],
             R[2][0] * x + R[2][1] * y + R[2][2] * z + t[2]) for x, y, z in P]


def poz_oku(metin):
    v = [float(x) for x in (metin or "0 0 0 0 0 0").split()]
    return v + [0.0] * (6 - len(v))


# Ağ (mesh) noktaları: COLLADA (düğüm dönüşümleri, unit, up_axis) ve OBJ
def _ns(t):
    return t.split("}")[-1]


def _dugum_matrisi(node):
    R = [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
    t = [0.0, 0.0, 0.0]

    def birlestir(R2, t2):
        nonlocal R, t
        t = [t[i] + sum(R[i][k] * t2[k] for k in range(3)) for i in range(3)]
        R = matmul(R, R2)
    for c in node:
        ad = _ns(c.tag)
        v = [float(x) for x in (c.text or "").split()]
        if ad == "matrix" and len(v) == 16:
            birlestir([[v[0], v[1], v[2]], [v[4], v[5], v[6]], [v[8], v[9], v[10]]], [v[3], v[7], v[11]])
        elif ad == "translate" and len(v) == 3:
            birlestir([[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]], v)
        elif ad == "scale" and len(v) == 3:
            birlestir([[v[0], 0, 0], [0, v[1], 0], [0, 0, v[2]]], [0.0, 0.0, 0.0])
        elif ad == "rotate" and len(v) == 4:
            x, y, z, a = v
            n = math.sqrt(x * x + y * y + z * z) or 1.0
            x, y, z, a = x / n, y / n, z / n, math.radians(a)
            c_, s_, C = math.cos(a), math.sin(a), 1 - math.cos(a)
            birlestir([[c_ + x * x * C, x * y * C - z * s_, x * z * C + y * s_],
                       [y * x * C + z * s_, c_ + y * y * C, y * z * C - x * s_],
                       [z * x * C - y * s_, z * y * C + x * s_, c_ + z * z * C]], [0.0, 0.0, 0.0])
    return R, t


def dae_noktalari(yol):
    kok = ET.parse(yol).getroot()
    geo = {}
    for g in kok.iter():
        if _ns(g.tag) != "geometry":
            continue
        diziler = {}
        for kaynak in g.iter():
            if _ns(kaynak.tag) == "source":
                for x in kaynak:
                    if _ns(x.tag) == "float_array" and x.text:
                        diziler[kaynak.get("id")] = [float(s) for s in x.text.split()]
        konum = None
        for v in g.iter():
            if _ns(v.tag) == "vertices":
                for i in v:
                    if i.get("semantic") == "POSITION":
                        konum = diziler.get(i.get("source", "#")[1:])
        if konum:
            geo[g.get("id")] = [tuple(konum[i:i + 3]) for i in range(0, len(konum) - 2, 3)]
    birim, yukari = 1.0, "Z_UP"
    for e in kok.iter():
        if _ns(e.tag) == "unit":
            birim = float(e.get("meter", 1))
        elif _ns(e.tag) == "up_axis" and e.text:
            yukari = e.text.strip()
    P = []

    def gez(node, R, t):
        R2, t2 = _dugum_matrisi(node)
        t = [t[i] + sum(R[i][k] * t2[k] for k in range(3)) for i in range(3)]
        R = matmul(R, R2)
        for c in node:
            ad = _ns(c.tag)
            if ad == "instance_geometry":
                g = geo.get(c.get("url", "#")[1:])
                if g:
                    P.extend(uygula(R, t, g))
            elif ad == "node":
                gez(c, R, t)
    for vs in kok.iter():
        if _ns(vs.tag) == "visual_scene":
            for n in vs:
                if _ns(n.tag) == "node":
                    gez(n, [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]], [0.0, 0.0, 0.0])
    if not P:                       # düğüme bağlanmamış (örneğin iskeletli) ağ: ham konumlar kullanılır
        for g in geo.values():
            P.extend(g)
    P = [(x * birim, y * birim, z * birim) for x, y, z in P]
    if yukari == "Y_UP":
        P = [(x, -z, y) for x, y, z in P]
    elif yukari == "X_UP":
        P = [(y, z, x) for x, y, z in P]
    return P


def obj_noktalari(yol):
    P = []
    with open(yol, errors="ignore") as f:
        for ln in f:
            if ln.startswith("v "):
                a = ln.split()
                P.append((float(a[1]), float(a[2]), float(a[3])))
    return P


# Sahne modelleri: kaynak görselden ölçeklenmiş, (insanlarda) sırt üstü yatırılmış ve sınır kutusu merkezine taşınmış
# model
def _uri_coz(uri, klasor):
    """Kaynak model.sdf'deki adresi kurulu klasöre çevirir: model://<herhangi>/x ve göreli x adresleri
    model://<klasor>/x olur."""
    uri = uri.strip()
    m = re.match(r"^model://[^/]+/(.*)$", uri)
    if m:
        return f"model://{klasor}/{m.group(1)}"
    if "://" in uri or uri.startswith("/"):
        raise ValueError(f"desteklenmeyen adres: {uri}")
    return f"model://{klasor}/{uri}"


def kaynak_gorseller(modeller_dir, v):
    """Kaynak modelin görsellerini döndürür: [(poz [6], ağ adresi (model://), ölçek [3], pbr malzeme öğesi ya da
    None)]."""
    sdf = ET.parse(os.path.join(modeller_dir, v["klasor"], "model.sdf")).getroot()
    out = []
    for vis in sdf.iter("visual"):
        mesh = vis.find("geometry/mesh")
        if mesh is None:
            continue
        olc = [float(x) for x in (mesh.findtext("scale") or "1 1 1").split()]
        if len(olc) == 1:
            olc *= 3
        pbr = vis.find("material/pbr")
        out.append((poz_oku(vis.findtext("pose")), _uri_coz(mesh.findtext("uri"), v["klasor"]), olc, pbr))
    if not out:
        raise ValueError(f"{v['klasor']}: model.sdf içinde ağ görseli yok")
    return out


def _ag_yolu(modeller_dir, uri):
    m = re.match(r"^model://([^/]+)/(.*)$", uri)
    return os.path.join(modeller_dir, m.group(1), m.group(2))


def _govde_donusu(tanim):
    """Sahne modeli gövde dönüşü (kaynak görsel pozundan sonra uygulanır). İnsanlarda önce kendi düşey ekseninde on_yaw,
    sonra sırt üstü yatırma (roll −90°) uygulanır."""
    on = rpy_R(0.0, 0.0, math.radians(tanim.get("on_yaw_derece", 0)))
    if tanim.get("yatik"):
        return matmul(rpy_R(-math.pi / 2, 0.0, 0.0), on)
    return on


def model_noktalari(modeller_dir, liste, tanim, olcek):
    """Gövde dönüşü uygulanmış, merkezlenmemiş noktalar (sahne modeli çerçevesinde, ölçek dahil)."""
    v = varlik_bul(liste, tanim["varlik"])
    G = _govde_donusu(tanim)
    P = []
    for poz, uri, olc, _ in kaynak_gorseller(modeller_dir, v):
        yol = _ag_yolu(modeller_dir, uri)
        Q = dae_noktalari(yol) if yol.lower().endswith(".dae") else obj_noktalari(yol)
        Q = [(x * olc[0] * olcek, y * olc[1] * olcek, z * olc[2] * olcek) for x, y, z in Q]
        Rv = rpy_R(*poz[3:])
        Q = uygula(Rv, [c * olcek for c in poz[:3]], Q)
        P.extend(uygula(G, [0.0, 0.0, 0.0], Q))
    return P


def model_geometri(modeller_dir, liste, tanim, olcek=None):
    """{taban_m: [x boyu, y boyu], yukseklik_m, ofset_m: [x, y, z]} döndürür.
    Ofset, sınır kutusunun yatay merkezini model köküne, alt yüzünü z = 0'a taşır."""
    olcek = tanim["olcek"] if olcek is None else olcek
    P = model_noktalari(modeller_dir, liste, tanim, olcek)
    xs, ys, zs = [p[0] for p in P], [p[1] for p in P], [p[2] for p in P]
    return {"taban_m": [round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)], "yukseklik_m": round(max(zs) - min(zs), 3),
            "ofset_m": [round(-(max(xs) + min(xs)) / 2, 4), round(-(max(ys) + min(ys)) / 2, 4), round(-min(zs), 4)]}


def _f(x):
    s = f"{x:.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def etiket_degerleri(env=None):
    """`ETIKET_LABEL_DEGERLERI` ("sınıf:değer …") değerini {sınıf: değer} sözlüğüne çevirir.
    Sınıflar MODEL_SINIFLAR ile aynı küme olmalı, değerler 1–255 arasında ve tekil olmalıdır (0 bölütleme kamerasında
    arka plandır). Hatalıysa ValueError verir."""
    env = env if env is not None else env_oku()
    out = {}
    for parca in env.get("ETIKET_LABEL_DEGERLERI", "").split():
        sinif, _, deger = parca.partition(":")
        if not sinif or not re.fullmatch(r"[0-9]+", deger) or sinif in out:
            raise ValueError(f"ETIKET_LABEL_DEGERLERI: geçersiz öğe {parca!r} (biçim sınıf:değer, sınıf bir kez)")
        out[sinif] = int(deger)
    if set(out) != set(env.get("MODEL_SINIFLAR", "").split()):
        raise ValueError(f"ETIKET_LABEL_DEGERLERI sınıfları MODEL_SINIFLAR ile aynı olmalı (bulunan: {sorted(out)})")
    if not all(1 <= v <= 255 for v in out.values()) or len(set(out.values())) != len(out):
        raise ValueError("ETIKET_LABEL_DEGERLERI: değerler 1–255 arasında ve tekil olmalı (0 arka plan)")
    return out


def etiket_satiri(rol, degerler=None):
    """Hedef rolü için Label sistemi öğesini (model düzeyinde) döndürür. Arka plan rolleri için None döner."""
    degerler = degerler if degerler is not None else etiket_degerleri()
    if rol not in degerler:
        return None
    return f'    <plugin filename="gz-sim-label-system" name="gz::sim::systems::Label"><label>{degerler[rol]}</label></plugin>'


def model_sdf(modeller_dir, liste, ad, tanim, olcek=None, geometri=None, model_adi=None, etiket=True):
    """Sahne modelinin model.sdf metnini üretir (belirlenimci). Görsel pozu = gövde dönüşü · kaynak poz (ölçekli).
    Model kökü, sınır kutusunun merkezidir (taban z = 0).
    `olcek` ve `geometri` verilirse listedekilerin yerine kullanılır (ölçüm sahnesi için).
    `etiket`: hedef modellerine Label sistemi öğesi yazılır (False ise etiketsiz model üretilir)."""
    olcek = tanim["olcek"] if olcek is None else olcek
    geo = geometri if geometri is not None else tanim["geometri"]
    v = varlik_bul(liste, tanim["varlik"])
    klasor = sahne_model_adi(ad) if kopya_mi(tanim) else v["klasor"]
    G = _govde_donusu(tanim)
    ofs = geo["ofset_m"]
    satir = ['<?xml version="1.0"?>', f'<!-- Otomatik üretildi (dunya/uretim/varlik_kur.py): {ad}; kaynak {v["ad"]} (sürüm {v["surum"]}, {v["lisans"]}). -->',
             '<sdf version="1.9">', f'  <model name="{model_adi or sahne_model_adi(ad)}">', "    <static>true</static>"]
    if etiket and etiket_satiri(tanim.get("rol")):
        satir.append(etiket_satiri(tanim["rol"]))
    satir.append('    <link name="link">')
    for i, (poz, uri, olc, pbr) in enumerate(kaynak_gorseller(modeller_dir, v)):
        if kopya_mi(tanim):
            uri = re.sub(r"^model://[^/]+/", f"model://{klasor}/", uri)
        R = matmul(G, rpy_R(*poz[3:]))
        t = uygula(G, [0.0, 0.0, 0.0], [tuple(c * olcek for c in poz[:3])])[0]
        t = [t[0] + ofs[0], t[1] + ofs[1], t[2] + ofs[2]]
        r, p, y = R_rpy(R)
        satir.append(f'      <visual name="v{i}">')
        satir.append(f"        <pose>{_f(t[0])} {_f(t[1])} {_f(t[2])} {_f(r)} {_f(p)} {_f(y)}</pose>")
        satir.append(f"        <geometry><mesh><uri>{uri}</uri><scale>{_f(olc[0] * olcek)} {_f(olc[1] * olcek)} {_f(olc[2] * olcek)}</scale></mesh></geometry>")
        if tanim.get("pbr_albedo"):
            satir.append(f"        <material><diffuse>1 1 1 1</diffuse><specular>0.1 0.1 0.1 1</specular><pbr><metal>"
                         f"<albedo_map>model://{v['klasor']}/{tanim['pbr_albedo']}</albedo_map><roughness>0.9</roughness><metalness>0</metalness></metal></pbr></material>")
        elif pbr is not None:
            parca = []
            for k in ("albedo_map", "normal_map", "roughness_map", "metalness_map"):
                e = pbr.find(f"metal/{k}")
                if e is not None and e.text:
                    parca.append(f"<{k}>{_uri_coz(e.text, klasor)}</{k}>")
            satir.append(f"        <material><diffuse>1 1 1 1</diffuse><specular>1 1 1 1</specular><pbr><metal>{''.join(parca)}</metal></pbr></material>")
        satir.append("      </visual>")
    satir += ["    </link>", "  </model>", "</sdf>"]
    return "\n".join(satir) + "\n"


def model_config(ad, tanim, v):
    return (f'<?xml version="1.0"?>\n<model>\n  <name>{sahne_model_adi(ad)}</name>\n  <version>1.0</version>\n  <sdf version="1.9">model.sdf</sdf>\n'
            f"  <description>Otomatik üretildi (dunya/uretim/varlik_kur.py): {v['ad']} (Gazebo Fuel, sürüm {v['surum']}, {v['lisans']}); ölçek ×{tanim['olcek']}.</description>\n</model>\n")


# Doku türevleri (belirlenimci: aynı girdi aynı baytları üretir)
def doku_donustur(veri, islem, uzanti):
    from PIL import Image
    img = Image.open(io.BytesIO(veri))
    alfa = img.getchannel("A") if img.mode in ("RGBA", "LA") else None
    rgb = img.convert("RGB")
    ton = islem.get("ton_kaydir_derece", 0) / 360.0
    doy, par = islem.get("doygunluk_carpan", 1.0), islem.get("parlaklik_carpan", 1.0)
    # HSV kanallarında tam sayı aritmetiği kullanılır (PIL HSV, 0-255), böylece çıktı belirlenimci kalır
    h, s, v = rgb.convert("HSV").split()
    kay = int(round(ton * 256)) % 256
    h = h.point(lambda x: (x + kay) % 256)
    s = s.point(lambda x: max(0, min(255, int(round(x * doy)))))
    v = v.point(lambda x: max(0, min(255, int(round(x * par)))))
    out = Image.merge("HSV", (h, s, v)).convert("RGB")
    if alfa is not None:
        out.putalpha(alfa)
    b = io.BytesIO()
    if uzanti == ".png":
        out.save(b, format="PNG", optimize=False, compress_level=9)
    else:
        out.save(b, format="JPEG", quality=95, subsampling=0, optimize=False)
    return b.getvalue()


def kopya_mi(tanim):
    """Sahne modeli kaynak klasörün kopyasını mı kullanır? Doku türevi ya da `ag_dokulari` varsa evet.
    Ağ dosyası dokulara yalnız dosya adıyla başvurur ve Gazebo bunları ağ klasöründe arar. Bu yüzden dokular
    kopyada meshes/ altına da konur."""
    return bool(tanim.get("doku_turevi") or tanim.get("ag_dokulari"))


def turev_klasoru_uret(modeller_dir, liste, ad, tanim, dry):
    """Kopya sahne modelini (sahne_<ad>/) üretir: kaynak klasörün kopyasıdır. `ag_dokulari` varsa materials/textures/*
    dosyaları meshes/ altına da kopyalanır. Doku türevi varsa ilgili dokular dönüştürülür.
    Döndürür: {göreli yol: sha256} (yalnız dönüştürülen dokular)."""
    v = varlik_bul(liste, tanim["varlik"])
    td = liste["doku_turevleri"][tanim["doku_turevi"]] if tanim.get("doku_turevi") else None
    kaynak = os.path.join(modeller_dir, v["klasor"])
    hedef = os.path.join(modeller_dir, sahne_model_adi(ad))
    if dry:
        bilgi(f"[dry-run] {sahne_model_adi(ad)}: {v['klasor']} kopyalanır" + (f", {len(td['dosyalar'])} doku dönüştürülür ({td['islem']})" if td else "")
              + (", dokular meshes/ altına" if tanim.get("ag_dokulari") else ""))
        return {}
    if os.path.isdir(hedef):
        shutil.rmtree(hedef)
    shutil.copytree(kaynak, hedef, ignore=shutil.ignore_patterns(ISARET, "model.sdf", "model.config", "thumbnails", "model-1_*.sdf"))
    dd = os.path.join(hedef, "materials", "textures")
    for kimlik, dosyalar in sorted(tanim.get("ek_dokular", {}).items()):      # paketinde eksik olan doku başka bir paketten alınır
        ek = varlik_bul(liste, kimlik)
        for rel in dosyalar:
            os.makedirs(dd, exist_ok=True)
            shutil.copyfile(os.path.join(modeller_dir, ek["klasor"], rel), os.path.join(dd, os.path.basename(rel)))
    if tanim.get("ag_dokulari"):
        for f in sorted(os.listdir(dd)):
            shutil.copyfile(os.path.join(dd, f), os.path.join(hedef, "meshes", f))
        for f in sorted(os.listdir(os.path.join(hedef, "meshes"))):           # OBJ malzeme dosyasında doku adresleri yalnız dosya adına indirgenir
            if f.lower().endswith(".mtl"):
                yol = os.path.join(hedef, "meshes", f)
                with open(yol, encoding="utf-8", errors="surrogateescape") as g:
                    metin = g.read()
                metin = re.sub(r"(?m)^(\s*map_\w+\s+)\S*/([^/\s]+)\s*$", r"\1\2", metin)
                with open(yol, "w", encoding="utf-8", errors="surrogateescape") as g:
                    g.write(metin)
    sha = {}
    for rel in (td["dosyalar"] if td else []):
        with open(os.path.join(kaynak, rel), "rb") as f:
            veri = doku_donustur(f.read(), td["islem"], os.path.splitext(rel)[1].lower())
        yeni = turev_dosya_adi(rel, tanim["doku_turevi"])
        with open(os.path.join(hedef, yeni), "wb") as f:
            f.write(veri)
        sha[yeni] = hashlib.sha256(veri).hexdigest()
        # Gazebo dokuları dosya adıyla önbelleğe alır. Bu yüzden türev başka adla yazılır ve ağ ile malzeme
        # dosyalarındaki başvurular yeni ada çevrilir.
        for f in sorted(os.listdir(os.path.join(hedef, "meshes"))):
            if f.lower().endswith((".dae", ".mtl")):
                yol = os.path.join(hedef, "meshes", f)
                with open(yol, encoding="utf-8", errors="surrogateescape") as g:
                    metin = g.read()
                with open(yol, "w", encoding="utf-8", errors="surrogateescape") as g:
                    g.write(metin.replace(os.path.basename(rel), os.path.basename(yeni)))
    return sha


def turev_dosya_adi(rel, turev):
    kok_, uz = os.path.splitext(rel)
    return f"{kok_}_{turev}{uz}"


# İndirme ve açma
def sha256_dosya(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for p in iter(lambda: f.read(1 << 20), b""):
            h.update(p)
    return h.hexdigest()


def indir(v, indir_dir, dry):
    hedef = os.path.join(indir_dir, v["dosya"])
    if os.path.isfile(hedef) and sha256_dosya(hedef) == v["sha256"]:
        return hedef, False
    if dry:
        bilgi(f"[dry-run] indirilecek: {v['url']} → {os.path.relpath(hedef, KOK)} ({v['boyut_bayt']} bayt)")
        return hedef, True
    os.makedirs(indir_dir, exist_ok=True)
    fd, gecici = tempfile.mkstemp(dir=indir_dir, suffix=".part")
    try:
        istek = urllib.request.Request(v["url"], headers={"User-Agent": "sahne-varlik-kurulumu"})
        with urllib.request.urlopen(istek, timeout=120) as r, os.fdopen(fd, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        bulunan = sha256_dosya(gecici)
        if bulunan != v["sha256"]:
            raise ValueError(f"SHA-256 uyuşmuyor: beklenen {v['sha256']}, bulunan {bulunan} (kaynak değişmiş olabilir; liste bilinçli güncellenmeden kullanılmaz)")
        os.replace(gecici, hedef)
    finally:
        if os.path.exists(gecici):
            os.remove(gecici)
    return hedef, True


def ac_klasoru(v, modeller_dir):
    return os.path.join(modeller_dir, DOKU_MODELI, v["klasor"]) if v["tur"] == "doku" else os.path.join(modeller_dir, v["klasor"])


def ac(v, zip_yolu, modeller_dir, dry):
    hedef = ac_klasoru(v, modeller_dir)
    isaret = os.path.join(hedef, ISARET)
    if os.path.isfile(isaret) and open(isaret).read().strip() == v["sha256"]:
        return False
    if dry:
        bilgi(f"[dry-run] açılacak: {os.path.relpath(hedef, KOK)}")
        return True
    if os.path.isdir(hedef):
        shutil.rmtree(hedef)
    os.makedirs(hedef)
    with zipfile.ZipFile(zip_yolu) as z:
        for ad in z.namelist():
            yol = os.path.normpath(os.path.join(hedef, ad))
            if not yol.startswith(hedef + os.sep) and yol != hedef:
                raise ValueError(f"arşivde güvensiz yol: {ad}")
        z.extractall(hedef)
    with open(isaret, "w") as f:
        f.write(v["sha256"] + "\n")
    return True


# Liste denetimleri (ağsız, dosyasız)
def liste_denetle(liste, env):
    """Lisans kuralını, kimlikleri, model, varyant ve doku başvurularını ve deney.env varyant adlarıyla tutarlılığı
    denetler. Döndürür: hata listesi."""
    hatalar = []
    kimlikler = set()
    for v in liste["varliklar"]:
        for k in ("kimlik", "tur", "kaynak", "ad", "surum", "url", "sayfa", "lisans", "lisans_url", "atif", "indirme_tarihi", "dosya", "boyut_bayt", "sha256", "klasor"):
            if k not in v:
                hatalar.append(f"{v.get('kimlik', '?')}: '{k}' alanı eksik")
        if v.get("kimlik") in kimlikler:
            hatalar.append(f"{v['kimlik']}: yinelenen kimlik")
        kimlikler.add(v.get("kimlik"))
        if v.get("lisans") not in LISANSLAR:
            hatalar.append(f"{v.get('kimlik')}: lisans {v.get('lisans')!r} izinli değil (yalnız {sorted(LISANSLAR)})")
        if str(v.get("lisans", "")).startswith("CC-BY") and not v.get("atif"):
            hatalar.append(f"{v.get('kimlik')}: CC-BY varlıkta atıf metni zorunlu")
        if not re.fullmatch(r"[0-9a-f]{64}", str(v.get("sha256", ""))):
            hatalar.append(f"{v.get('kimlik')}: sha256 64 karakterlik küçük harf onaltılık olmalı")
        if v.get("tur") == "model" and f"/{v.get('surum')}/" not in str(v.get("url")):
            hatalar.append(f"{v.get('kimlik')}: Fuel adresi sürüm sabit olmalı (…/<sürüm>/…zip)")
    for ad, t in liste["modeller"].items():
        if t.get("rol") not in ROLLER:
            hatalar.append(f"modeller.{ad}: rol {t.get('rol')!r} geçersiz")
        if t.get("varlik") not in kimlikler:
            hatalar.append(f"modeller.{ad}: listede olmayan varlık {t.get('varlik')!r}")
        for ek in t.get("ek_dokular", {}):
            if ek not in kimlikler:
                hatalar.append(f"modeller.{ad}.ek_dokular: listede olmayan varlık {ek!r}")
        if t.get("doku_turevi") and t["doku_turevi"] not in liste["doku_turevleri"]:
            hatalar.append(f"modeller.{ad}: tanımsız doku türevi {t['doku_turevi']!r}")
        g = t.get("geometri")
        if not (isinstance(g, dict) and {"taban_m", "yukseklik_m", "ofset_m"} <= set(g)):
            hatalar.append(f"modeller.{ad}: geometri eksik (varlik_kur.py geometri --yaz)")
    dokular = {v["klasor"] for v in liste["varliklar"] if v["tur"] == "doku"}
    d = liste["dokular"]
    for k in ("yol_ana", "yol_ara", "kavsak", "kaldirim", "kiris", "leke"):
        if d.get(k) not in dokular:
            hatalar.append(f"dokular.{k}: listede olmayan doku {d.get(k)!r}")
    for x in d.get("moloz", []):
        if x not in dokular:
            hatalar.append(f"dokular.moloz: listede olmayan doku {x!r}")
    for ad, z in liste["zemin_varyantlari"].items():
        for k in ("ana", "ara"):
            if z.get(k) not in dokular:
                hatalar.append(f"zemin_varyantlari.{ad}.{k}: listede olmayan doku {z.get(k)!r}")
    if sorted(liste["zemin_varyantlari"]) != sorted(env["SAHNE_ZEMIN_VARYANTLARI"].split()):
        hatalar.append("zemin_varyantlari anahtarları SAHNE_ZEMIN_VARYANTLARI ile aynı olmalı")
    for sinif, anahtar in (("insan", "SAHNE_INSAN_VARYANTLARI"), ("enkaz", "SAHNE_ENKAZ_VARYANTLARI")):
        for vad in env[anahtar].split():
            m = liste["varyantlar"].get(vad)
            if m is None:
                hatalar.append(f"varyantlar: {anahtar} içindeki {vad!r} eşlenmemiş")
            elif liste["modeller"].get(m, {}).get("rol") != sinif:
                hatalar.append(f"varyantlar.{vad}: {m!r} '{sinif}' rolünde bir model olmalı")
    tum = set(env["SAHNE_INSAN_VARYANTLARI"].split()) | set(env["SAHNE_ENKAZ_VARYANTLARI"].split())
    for vad in liste["varyantlar"]:
        if vad not in tum:
            hatalar.append(f"varyantlar.{vad}: deney.env varyant listelerinde yok")
    # Yalnız-test varyantlarının modeli eğitimde kullanılan bir varyantla aynı olamaz, çünkü görünüm aynı olurdu
    for anahtar in ("SAHNE_TEST_OZEL_INSAN", "SAHNE_TEST_OZEL_ENKAZ"):
        for vad in env[anahtar].split():
            m = liste["varyantlar"].get(vad)
            digerleri = [liste["varyantlar"][x] for x in liste["varyantlar"] if x != vad and x not in env[anahtar].split()]
            if m in digerleri:
                hatalar.append(f"varyantlar.{vad}: yalnız test varyantı, eğitimde kullanılan bir varyantla aynı modele ({m}) eşlenemez")
            elif m is not None and not liste["modeller"].get(m, {}).get("doku_turevi"):
                hatalar.append(f"varyantlar.{vad}: yalnız test varyantı bir doku türevi olmalı")
    return hatalar


# Komutlar
def sahne_modelleri_yaz(liste, modeller_dir, dry):
    """Bütün sahne modellerini ve doku türevlerini üretir. Döndürür: {doku türevi: {göreli yol: sha256}}."""
    turev_sha = {}
    for ad, t in sorted(liste["modeller"].items()):
        v = varlik_bul(liste, t["varlik"])
        d = os.path.join(modeller_dir, sahne_model_adi(ad))
        if kopya_mi(t):
            sha = turev_klasoru_uret(modeller_dir, liste, ad, t, dry)
            if t.get("doku_turevi"):
                turev_sha[t["doku_turevi"]] = sha
        if dry:
            bilgi(f"[dry-run] sahne modeli yazılacak: {os.path.relpath(d, KOK)}/model.sdf")
            continue
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "model.sdf"), "w", encoding="utf-8") as f:
            f.write(model_sdf(modeller_dir, liste, ad, t))
        with open(os.path.join(d, "model.config"), "w", encoding="utf-8") as f:
            f.write(model_config(ad, t, v))
    return turev_sha


def komut_kur(dry):
    env = env_oku()
    liste_yolu, kok, indir_dir, modeller_dir = yollar(env)
    liste = liste_oku(env)
    hl = liste_denetle(liste, env)
    geometri_eksik = [h for h in hl if "geometri eksik" in h]
    for h in hl:
        hata(f"Liste: {h}")
    if len(hl) > len(geometri_eksik):
        return 1
    if not hl:
        basarili(f"Liste geçerli: {len(liste['varliklar'])} varlık, {len(liste['modeller'])} sahne modeli, {len(liste['varyantlar'])} varyant")
    n_ind = n_ac = 0
    for v in liste["varliklar"]:
        try:
            z, yeni = indir(v, indir_dir, dry)
        except (OSError, ValueError) as e:
            hata(f"{v['kimlik']}: indirilemedi ya da doğrulanamadı ({v['url']}): {e}")
            return 1
        n_ind += yeni
        if dry and yeni:
            continue
        try:
            n_ac += ac(v, z, modeller_dir, dry)
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            hata(f"{v['kimlik']}: açılamadı: {e}")
            return 1
    basarili(f"Arşivler: {len(liste['varliklar'])} varlık SHA-256 doğrulandı ({n_ind} yeni indirme, {n_ac} yeni açma)" if not dry
             else f"[dry-run] {n_ind} indirme gerekir")
    if dry:
        sahne_modelleri_yaz(liste, modeller_dir, True)
        bilgi("[dry-run] Hiçbir dosya yazılmadı")
        return 0
    if geometri_eksik:
        hata("Sahne modelleri üretilmedi: listede geometri eksik (`python3 dunya/uretim/varlik_kur.py geometri --yaz`, sonra yeniden `kur`)")
        return 1
    turev = sahne_modelleri_yaz(liste, modeller_dir, False)
    ok = True
    for ad, sha in sorted(turev.items()):
        beklenen = liste["doku_turevleri"][ad].get("sha256", {})
        if sha != beklenen:
            hata(f"Doku türevi {ad}: SHA-256 listedekiyle aynı değil (beklenen {beklenen}, üretilen {sha})")
            ok = False
    if not ok:
        return 1
    basarili(f"Sahne modelleri ve {len(turev)} doku türevi üretildi; kök: {os.path.relpath(modeller_dir, KOK)} (GZ_SIM_RESOURCE_PATH)")
    return komut_kontrol()


def komut_kontrol():
    env = env_oku()
    _, kok, indir_dir, modeller_dir = yollar(env)
    liste = liste_oku(env)
    n_hata = 0
    for h in liste_denetle(liste, env):
        hata(f"Liste: {h}")
        n_hata += 1
    for v in liste["varliklar"]:
        z = os.path.join(indir_dir, v["dosya"])
        if not os.path.isfile(z):
            hata(f"{v['kimlik']}: arşiv yok ({os.path.relpath(z, KOK)}); önce `python3 dunya/uretim/varlik_kur.py kur`")
            n_hata += 1
            continue
        if os.path.getsize(z) != v["boyut_bayt"] or sha256_dosya(z) != v["sha256"]:
            hata(f"{v['kimlik']}: arşiv SHA-256/boyut listedekiyle aynı değil")
            n_hata += 1
        isaret = os.path.join(ac_klasoru(v, modeller_dir), ISARET)
        if not (os.path.isfile(isaret) and open(isaret).read().strip() == v["sha256"]):
            hata(f"{v['kimlik']}: açılmış klasör yok ya da başka arşivden")
            n_hata += 1
    if n_hata:
        hata(f"Kontrol: {n_hata} hata")
        return 1
    basarili(f"Arşivler ve açılmış klasörler: {len(liste['varliklar'])}/{len(liste['varliklar'])} SHA-256 ile doğrulandı")
    for ad, td in sorted(liste["doku_turevleri"].items()):
        for model_ad, t in liste["modeller"].items():
            if t.get("doku_turevi") != ad:
                continue
            for rel, sha in td["sha256"].items():
                yol = os.path.join(modeller_dir, sahne_model_adi(model_ad), rel)
                if not os.path.isfile(yol) or sha256_dosya(yol) != sha:
                    hata(f"Doku türevi {ad}: {sahne_model_adi(model_ad)}/{rel} yok ya da SHA-256 farklı")
                    n_hata += 1
            if set(td["sha256"]) != {turev_dosya_adi(r, ad) for r in td["dosyalar"]}:
                hata(f"Doku türevi {ad}: sha256 listesi dosyalarla aynı değil")
                n_hata += 1
    for ad, t in sorted(liste["modeller"].items()):
        if t.get("ag_dokulari"):
            v = varlik_bul(liste, t["varlik"])
            dd = os.path.join(modeller_dir, v["klasor"], "materials", "textures")
            for f in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
                kopya = os.path.join(modeller_dir, sahne_model_adi(ad), "meshes", f)
                if not os.path.isfile(kopya) or sha256_dosya(kopya) != sha256_dosya(os.path.join(dd, f)):
                    hata(f"{ad}: doku kopyası meshes/{f} yok ya da kaynaktan farklı")
                    n_hata += 1
        yol = os.path.join(modeller_dir, sahne_model_adi(ad), "model.sdf")
        try:
            beklenen = model_sdf(modeller_dir, liste, ad, t)
        except (OSError, ValueError, KeyError, ET.ParseError) as e:
            hata(f"{ad}: sahne modeli üretilemedi: {e}")
            n_hata += 1
            continue
        if not os.path.isfile(yol) or open(yol, encoding="utf-8").read() != beklenen:
            hata(f"{ad}: {os.path.relpath(yol, KOK)} yok ya da listeden üretilenle aynı değil (`kur` ile yenileyin)")
            n_hata += 1
        g = model_geometri(modeller_dir, liste, t)
        eski = t.get("geometri", {})
        fark = [abs(a - b) for a, b in zip(g["taban_m"] + [g["yukseklik_m"]] + g["ofset_m"], eski.get("taban_m", []) + [eski.get("yukseklik_m")] + eski.get("ofset_m", []))
                if b is not None]
        if len(fark) != 6 or max(fark) > GEOMETRI_TOLERANS_M:
            hata(f"{ad}: ağdan hesaplanan geometri {g} listedekinden ({eski}) farklı (tolerans {GEOMETRI_TOLERANS_M} m)")
            n_hata += 1
    if n_hata:
        hata(f"Kontrol: {n_hata} hata")
        return 1
    basarili(f"Doku türevleri ({len(liste['doku_turevleri'])}) SHA-256, sahne modelleri ({len(liste['modeller'])}) ve geometrileri listeyle aynı")
    return 0


def komut_geometri(yaz):
    env = env_oku()
    liste_yolu, _, _, modeller_dir = yollar(env)
    liste = liste_oku(env)
    for ad, t in sorted(liste["modeller"].items()):
        g = model_geometri(modeller_dir, liste, t)
        bilgi(f"{ad:34s} ×{t['olcek']}: taban {g['taban_m'][0]:.3f} × {g['taban_m'][1]:.3f} m, yükseklik {g['yukseklik_m']:.3f} m, ofset {g['ofset_m']}")
        t["geometri"] = g
    if yaz:
        with open(liste_yolu, "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False, indent=2)
            f.write("\n")
        basarili(f"Geometri listeye yazıldı: {os.path.relpath(liste_yolu, KOK)}")
    return 0


def komut_turev_sha_yaz():
    """Üretilen doku türevlerinin SHA-256'larını listeye işler. Yalnız türetme tarifi bilinçli olarak değiştirilince
    kullanılır."""
    env = env_oku()
    liste_yolu, _, _, modeller_dir = yollar(env)
    liste = liste_oku(env)
    for ad, t in sorted(liste["modeller"].items()):
        if t.get("doku_turevi"):
            liste["doku_turevleri"][t["doku_turevi"]]["sha256"] = turev_klasoru_uret(modeller_dir, liste, ad, t, False)
    with open(liste_yolu, "w", encoding="utf-8") as f:
        json.dump(liste, f, ensure_ascii=False, indent=2)
        f.write("\n")
    basarili("Doku türevi SHA-256'ları listeye yazıldı")
    return 0


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    kom, ek = argv[0], argv[1:]
    try:
        if kom == "kur" and ek in ([], ["--dry-run"]):
            return komut_kur(ek == ["--dry-run"])
        if kom == "kontrol" and not ek:
            return komut_kontrol()
        if kom == "geometri" and ek in ([], ["--yaz"]):
            return komut_geometri(ek == ["--yaz"])
        if kom == "turev-sha-yaz" and not ek:
            return komut_turev_sha_yaz()
    except (OSError, KeyError, ValueError) as e:
        hata(f"{kom}: {e}")
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
