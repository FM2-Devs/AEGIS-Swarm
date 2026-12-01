"""Yer istasyonu görev koordinatörü: `/gcs/mission_coordinator` düğümü. İzleme, komut arayüzü ve kare sonucu alıcısıyla
tek süreçtir.

Kullanım: `python -m swarm_gcs.gorev_koordinatoru --arac N [--zaman-asimi-sn S]` (`kurulum/ortam.sh` ortamı yüklü
olmalı).
`kosu/kosu.sh baslat --yer-istasyonu` bu komutu başlatır.

Akış:
  1. `yapilandirma/bolge_rota.json` okunur. Her İHA'ya kendi `Mission` iletisi (ortak mission_id ile) ortak konudan
     yayımlanır. İHA bunu yerel dosyayla karşılaştırır, rotayı yükler ve hazır olunca BARIYER_BEKLE bildirir.
  2. N İHA BARIYER_BEKLE bildirir ve kare sonucu konusunda N yayımcıyla eşleşme olur. Sonra `ScanStart` yayımlanır (t0).
  3. N `ScanFinished` gelir ve sonuç defteri tamamlanır (her İHA'nın [n_ilk, n_son] aralığındaki her kare numarası için
     dört durumdan biriyle tam bir sonuç).
  4. Nihai hedef birleştirme yapılır (`hedef_birlestirme.py`, iki modda aynı fonksiyon). Rapor `nihai_rapor.json`
     dosyasına, olay `birlestirme_tamam` olarak görev kaydına yazılır. Birleştirme hata verirse COMPLETE yayımlanmaz,
     çıkış kodu 1 olur.
  5. `Complete` yayımlanır (t1). Birleştirme süresi t1'e dahildir.
  6. N İHA TAMAMLANDI bildirir ve koordinatör 0 koduyla çıkar.
Kare numaralandırmanın yedek yolu açık hatayla reddedilir.

Ortak zaman aşımı H (`ZAMAN_ASIMI_H_SN`): t0'ın (ScanStart yayımı) monotonik anından sayılır. Aynı adlı ortam değişkeni
yapılandırmayı yalnız o çağrı için geçersiz kılar (deneme amaçlı). Eksik, boş ya da pozitif olmayan değer çıkış kodu 2
verir. Ana döngü t0'dan sonra her yinelemede ve COMPLETE yayımından hemen önce `t − t0 > H` denetler. Aşılmışsa COMPLETE
yayımlanmaz, `zaman_asimi` olayı (`neden: h_asimi`) yazılır ve çıkış kodu 1 olur. `ayrinti` alanı H'yi, evreyi (`dongu`
ya da `t1_ani`), t0 ve aşım anını, geçen süreyi, bekleyen İHA'ları ve sonuç defteri sayılarını içerir. T = H aşım
değildir. t0 yoksa H sayılmaz. Üst süre (`GCS_UST_SN` ya da `--zaman-asimi-sn`) H değildir. Ana döngünün başından
sayılan bekleme sınırıdır ve t0 öncesi hazırlığı da içerir. Aşılırsa COMPLETE yayımlanmaz ve çıkış kodu 1 olur.
Başlangıçta üst süre H'den büyük değilse ya da t0 anında üst süreye kalan süre H'den küçükse uyarı yazılır, koşu sürer.
Komut gönderilmez, komut arayüzü yalnız elle kullanım içindir.

Kayıtlar (koşu klasöründe):
  - `kayit/yer_istasyonu_gorev.jsonl`: görev olayları (`gorev_olay`).
  - `kayit/yer_istasyonu_kare.jsonl`: sonucun yer istasyonunda kullanılabilir olduğu anlar (`kullanilabilir`).
  - `kayit/yer_istasyonu_durum.jsonl`: izleme (durum değişimleri, `IZLEME_OZET_SN` özetleri, bayat uyarıları).
  - `kayit/yer_istasyonu_komut.jsonl`: komut ve onaylar.
  - `kayit/sayac_kaydi.json`: sınırlayıcı okumaları (t0, t1, COMPLETE sonrası ya da son), bkz. `sinirlayici_sayac.py`.
  - `kayit/yer_istasyonu_durum_ham.jsonl`: her durum iletisinin alım anı.
  - `yer_istasyonu.log`: metin günlüğü.
Deneme anahtarı (varsayılan kapalı): ortam değişkeni `GOREV_ENJEKSIYON=sapma=<araç>` o İHA'nın Mission'ının ilk
noktasını 1 m kaydırır. İHA yerel dosyayla uyuşmazlık görür ve rotayı yüklemez.

Merkezi mod (`MIMARI_MODU=merkezi`, `kosu.sh --mimari merkezi`): kare sonuçları DDS'ten gelmez. Yer istasyonu İHA başına
TCP görüntü kanalını dinler (`merkezi_alici.py`) ve İHA başına bir çıkarım işçisi (alt süreç) çalıştırır. İşçi, uçta
moddaki `IsciIstemcisi` sınıfıyla aynıdır ve aynı model, `INF_*` ayarları ve İHA-CPU eşlemesini kullanır. Sonuçlar aynı
sonuç defterine ve `kullanilabilir` kaydına teslim edilir (`KareIsleyici` → `SonucAlici.sonuc_ver`). Bariyer şunları
bekler: N İHA BARIYER_BEKLE, N kanal bağlı (kaynak adresi doğrulanmış) ve N işçi hazır.

Erken İHA çıkışı: COMPLETE yayımlanmadan önce bir İHA süreci çıkarsa (çıkış kodu ne olursa olsun, t0'dan önce ya da
sonra) koşu gecikmeden biter. COMPLETE yayımlanmaz, `hata` olayı (`neden: arac_erken_cikti`) ve günlük satırı yazılır,
çıkış kodu 1 olur. Algılama süreç çıkışına dayanır. `kosu/kosu.sh` her İHA sürecini sarmalar ve süreç çıkınca koşu
klasörüne `arac_<k>.cikis` yazar. DDS durum iletisinin bayatlamasına dayanılmaz, çünkü doygun hatta gecikme yanlış alarm
üretir. COMPLETE'ten sonraki olağan çıkış bu kurala girmez.

Çıkış kodları: 0 tamam, 1 zaman aşımı ya da hata (COMPLETE yayımlanmadı), 2 kullanım ya da yapılandırma hatası (ör.
dinleme portu geçici port aralığında). """
import json
import os
import signal
import sys
import threading
import time

from swarm_vehicle import gorev as _gorev
from swarm_vehicle import rota
from swarm_vehicle.port_denetimi import PortAraligiHatasi

from .gorev_kayit import GorevKaydi
from . import hedef_birlestirme as hb
from .gorev_mantik import FAZ_BITTI, FAZ_HATA, FAZ_HAZIR_BEKLE, FAZ_TARAMA, H_ANAHTARI, Koordinasyon, arac_cikislari, baslatma_hatasi_olayi, ust_sure_uyarisi, zaman_asimi_h_oku
from .izleme import DurumIzleyici
from .sinirlayici_sayac import SayacKaydi

CIKIS_PAYI_SN = 1.0   # kanal hatasında aynı İHA'nın süreç çıkışını (arac_<k>.cikis) beklemek için en çok bu kadar sn (hata nedeni doğru yazılsın)


class Gunluk:
    """`yer_istasyonu.log`: satır = ISO saat, monotonik ns, olay, anahtar=değer (İHA günlüğüyle aynı biçim)."""

    def __init__(self, yol):
        self.yol = yol

    def __call__(self, olay, **kv):
        satir = f"{time.strftime('%Y-%m-%dT%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d} {time.monotonic_ns()} {olay}" + "".join(f" {k}={v}" for k, v in kv.items())
        if self.yol:
            with open(self.yol, "a", encoding="utf-8") as f:
                f.write(satir + "\n")


def ana(argv):
    n_arac, ust_sn = 0, None
    a = list(argv)
    while a:
        k = a.pop(0)
        if k == "--arac" and a:
            n_arac = int(a.pop(0))
        elif k == "--zaman-asimi-sn" and a:
            ust_sn = float(a.pop(0))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    ham = rota.deney_env_oku()
    tum = [int(x) for x in ham["UAV_SYS_IDS"].split()]
    if not 1 <= n_arac <= len(tum):
        print(__doc__, file=sys.stderr)
        return 2
    kimlikler = tum[:n_arac]
    if not os.environ.get("FASTRTPS_DEFAULT_PROFILES_FILE"):
        print("(-) FASTRTPS_DEFAULT_PROFILES_FILE tanımsız: kurulum/ortam.sh ile ortamı kurun", file=sys.stderr)
        return 2
    os.environ["SWARM_BIND_ADDR"] = ham["GCS_ADDR"]
    ust_sn = ust_sn if ust_sn is not None else float(os.environ.get("GCS_UST_SN") or ham["GCS_UST_SN"])      # ortam değişkeni yapılandırmayı yalnız o çağrı için geçersiz kılar (deneme amaçlı)
    try:
        h_sn, h_kaynak = zaman_asimi_h_oku(os.environ, ham)          # ortak zaman aşımı H (t0'dan), ortam değişkeni yalnız o çağrı için geçersiz kılar (deneme amaçlı)
    except ValueError as e:
        print(f"(-) KOORDINATOR yapılandırma hatası: {e}", file=sys.stderr, flush=True)
        return 2

    mimari = os.environ.get("MIMARI_MODU", "ucta")
    if mimari not in ham["KOSU_MIMARILER"].split():
        print(f"(-) MIMARI_MODU={mimari!r}: {ham['KOSU_MIMARILER'].split()} değerlerinden biri olmalı", file=sys.stderr)
        return 2
    merkezi = mimari == "merkezi"

    import rclpy
    from geometry_msgs.msg import Point
    from rclpy.node import Node
    from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
    from swarm_msgs.msg import Complete, Mission, ScanFinished, ScanStart, VehicleState

    from .komut_arayuzu import KomutArayuzu
    from .sonuc_alici import SonucAlici

    klasor = rota.aktif_kosu_klasoru()
    yol = (lambda ad: os.path.join(klasor, ad)) if klasor else (lambda ad: None)
    log = Gunluk(yol("yer_istasyonu.log"))
    gorev = GorevKaydi(yol(os.path.join("kayit", "yer_istasyonu_gorev.jsonl")))
    durum_yol = yol(os.path.join("kayit", "yer_istasyonu_durum.jsonl"))
    ham_yol = yol(os.path.join("kayit", "yer_istasyonu_durum_ham.jsonl"))     # her VehicleState iletisi: alım anı (mono), yer istasyonu sim saati ve iletideki sim damgası

    kosu_ust = {}                                   # kosu.json: nihai raporun üst alanları (kosu_kimligi, sahne_kimligi). Yoksa ya da okunamazsa boş kalır
    if klasor:
        try:
            with open(os.path.join(klasor, "kosu.json"), encoding="utf-8") as f:
                kosu_ust = json.load(f)
        except (OSError, ValueError):
            kosu_ust = {}
    sim = {"ns": None}
    try:
        from gz.msgs10.clock_pb2 import Clock
        from gz.transport13 import Node as GzNode
        gz = GzNode()
        if not gz.subscribe(Clock, f"/world/{ham['SIM_WORLD']}/clock", lambda m: sim.__setitem__("ns", m.sim.sec * 10 ** 9 + m.sim.nsec)):
            log("gz_saat_yok", neden="abonelik kurulamadı; kayıtlarda sim_ns null olur")
    except Exception as e:  # noqa: BLE001
        log("gz_saat_yok", neden=repr(e))

    if os.environ.get("KONUM_TEST_SAHTE"):
        log("test_anahtari_acik", seviye="(!)", anahtar="KONUM_TEST_SAHTE", uyari="TEST ANAHTARI ACIK: sahte tespit eklenir; bu koşunun tespit sayıları gerçek değildir")
    mission_id = f"G_{time.strftime('%Y%m%d_%H%M%S')}"
    sayac = SayacKaydi(kosu_ust.get("kosu_kimligi") or (os.path.basename(klasor) if klasor else None), mimari, log)    # sınırlayıcı okumaları (iki modda aynı yol)

    def sayac_yaz():
        try:
            sayac.yaz(klasor)
        except Exception as e:  # noqa: BLE001 — ölçüm kaydı hatası koşuyu bozmaz, günlüğe ölçüm hatası olarak yazılır
            log("sayac_kaydi_yazilmadi", seviye="(-)", neden=f"{type(e).__name__}:_{e}".replace(" ", "_"))
    kor = Koordinasyon(kimlikler, mission_id, h_sn=h_sn)
    izle = DurumIzleyici(kimlikler, ham["IZLEME_BAYAT_SN"], ham["IZLEME_OZET_SN"])
    rclpy.init()
    dugum = Node("mission_coordinator", namespace="/gcs")
    alici = SonucAlici(dugum, ham, kimlikler, yol(os.path.join("kayit", "yer_istasyonu_kare.jsonl")), log, dds_sonuc=not merkezi, mission_id=mission_id)
    kanal, isciler, isci_hazir, yazicilar = None, {}, {}, []
    if merkezi:
        from swarm_vehicle.cikarim_istemci import IsciIstemcisi
        from swarm_vehicle.kare_isleyici import KareIsleyici
        from swarm_vehicle.konum_hesap import KonumHesaplayici
        from swarm_vehicle.poz_tamponu import SatirYazici

        from .merkezi_alici import MerkeziAlici
        islemciler = {}
        for sira, k in enumerate(kimlikler, 1):
            ist = IsciIstemcisi(ham, sira, k, klasor, log)
            isciler[k] = ist
            islemciler[k] = KareIsleyici(ham, k, ist, yol(os.path.join("kayit", f"kare_sonuc_{k}.jsonl")), log,
                                         lambda kayit, _a=alici: _a.sonuc_ver(kayit["arac_kimligi"], kayit["n"], kayit["durum"], kayit["sim_damga_ns"], kayit["tespitler"]),
                                         konum_hesaplayici=KonumHesaplayici.yapilandirmadan(ham, k))
        sha_yazicilar = {}
        if os.environ.get("MERKEZI_SHA") == "1" and klasor:                   # yalnız deneme için: alınan görüntü baytlarının SHA-256'sı
            sha_yazicilar = {k: SatirYazici(os.path.join(klasor, "kayit", f"merkezi_sha_alim_{k}.jsonl"), log) for k in kimlikler}
            yazicilar += list(sha_yazicilar.values())
        isleme_yazicilar = {k: SatirYazici(os.path.join(klasor, "kayit", f"isleme_kuyrugu_{k}.jsonl"), log) for k in kimlikler} if klasor else {}
        yazicilar += list(isleme_yazicilar.values())
        kanal = MerkeziAlici(ham, kimlikler, log, islemciler, olay_yaz=alici.olay_ekle, sha_yaz=(lambda a, d: sha_yazicilar[a].ver(d)) if sha_yazicilar else None,
                             enjeksiyon_metni=os.environ.get("MERKEZI_ENJEKSIYON", ""), kalibrasyon_kimligi=rota.kalibrasyon_kimligi_oku(), defter_tamam=alici.defter.arac_tamam,
                             isleme_yaz=(lambda a, d: isleme_yazicilar[a].ver(d)) if isleme_yazicilar else None, kosu_klasoru=klasor)
        try:
            kanal.baslat()      # önce port denetimi (geçici aralıktaki dinleme portu hata verir), sonra dinleme. GPU çıkarım işçileri bundan sonra başlar
        except (PortAraligiHatasi, OSError) as e:
            kod_erken = 2 if isinstance(e, PortAraligiHatasi) else 1
            log("merkezi_baslatma_hatasi", neden=str(e).replace(" ", "_"))
            _o = baslatma_hatasi_olayi(e)
            gorev.yaz(_o.pop("olay"), sim_ns=sim["ns"], **_o)
            print(f"(-) KOORDINATOR hata: merkezi mod dinleme başlatılamadı: {e}", file=sys.stderr, flush=True)
            kanal.kapat()
            for y in yazicilar:
                y.kapat()
            alici.kapat()
            dugum.destroy_node()
            rclpy.shutdown()
            return kod_erken
        for k, ist in isciler.items():
            ist.baslat()                                   # model yükleme ve ısınma bariyerden önce, İHA'larla paralel sürer

            def _hazir(_k=k, _i=ist):
                bilgi = _i.hazir_bekle()
                isci_hazir[_k] = bilgi is not None
                log("merkezi_isci_hazir" if bilgi is not None else "merkezi_isci_hazir_degil", arac=_k, **({"cpu": ",".join(map(str, bilgi["cpu"])), "yukleme_s": bilgi["yukleme_s"], "isinma_s": bilgi["isinma_s"]} if bilgi else {"neden": str(_i.kalici_hata).replace(" ", "_")}))
            threading.Thread(target=_hazir, name=f"isci_hazir_{k}", daemon=True).start()
    komut = KomutArayuzu(dugum, ham, kimlikler, yol(os.path.join("kayit", "yer_istasyonu_komut.jsonl")))
    _ = komut        # komut arayüzü hazır (abone ve yayımcılar açık), koşu akışında komut gönderilmez

    def kontrol(derinlik):
        return QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=derinlik, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    qos_durum = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE)
    pub_mission = dugum.create_publisher(Mission, ham["KONU_GOREV"], kontrol(10))
    pub_start = dugum.create_publisher(ScanStart, ham["KONU_TARAMA_BASLAT"], kontrol(1))
    pub_complete = dugum.create_publisher(Complete, ham["KONU_COMPLETE"], kontrol(1))

    def yaz_olaylar(olaylar):
        for o in olaylar:
            o = dict(o)
            ad = o.pop("olay")
            gorev.yaz(ad, sim_ns=sim["ns"], **o)
            log("gorev_" + ad, **o)

    def durum_yaz(olaylar):
        for o in olaylar:
            d = {"mono_ns": time.monotonic_ns(), "sim_ns": sim["ns"], **o}
            if durum_yol:
                with open(durum_yol, "a", encoding="utf-8") as f:
                    f.write(json.dumps(d, ensure_ascii=False) + "\n")
            if o["olay"] != "ozet":
                print(f"IZLEME {DurumIzleyici.satir(o)}", flush=True)

    def durum_geldi(m):
        mono = time.monotonic_ns()
        if ham_yol:
            with open(ham_yol, "a", encoding="utf-8") as f:
                f.write(json.dumps({"mono_ns": mono, "sim_ns": sim["ns"], "arac": int(m.vehicle_id), "durum": int(m.state), "yayim_sim_ns": m.sim_stamp.sec * 10 ** 9 + m.sim_stamp.nanosec,
                                    "ilerleme": [int(m.mission_item_current), int(m.mission_item_total)], "son_kare": int(m.last_frame_number)}) + "\n")
        yaz_olaylar(kor.durum_geldi(m.vehicle_id, m.state, mono))
        durum_yaz(izle.durum_geldi(m.vehicle_id, m.state, (m.mission_item_current, m.mission_item_total), m.last_frame_number, mono))

    def bitis_geldi(m):
        mono = time.monotonic_ns()
        olaylar = kor.bitis_geldi(m.vehicle_id, m.mission_id, m.numbering_mode == ScanFinished.NUMBERING_GRID, m.n_first, m.n_last, mono)
        for o in olaylar:
            if o["olay"] == "tarama_bitisi":
                o["t_s_ns"] = o["t_b_ns"] = None       # ızgara yolunda ScanFinished t_s/t_b taşımaz (alanlar 0). Zamanlar İHA günlüğünde (tarama_bitis_yayimlandi)
        yaz_olaylar(olaylar)
    durum_abone = dugum.create_subscription(VehicleState, ham["KONU_DURUM"], durum_geldi, qos_durum)
    durum_yayimci = {"sayi": None}
    dugum.create_subscription(ScanFinished, ham["KONU_TARAMA_BITIS"], bitis_geldi, kontrol(10))

    # --- görev ataması ---
    yerel = os.path.join(rota.KOK, "yapilandirma", "bolge_rota.json")
    br = _gorev.bolge_rota_oku(yerel)
    sapma = None
    enj = os.environ.get("GOREV_ENJEKSIYON", "").strip()
    if enj:
        anahtar, _, deger = enj.partition("=")
        if anahtar != "sapma":
            print(f"(-) GOREV_ENJEKSIYON: bilinmeyen anahtar '{anahtar}'", file=sys.stderr)
            return 2
        sapma = int(deger)
    log("basladi", mimari=mimari, mission_id=mission_id, arac=n_arac, rota_sha256=_gorev.dosya_sha256(yerel)[:16], enjeksiyon=enj or "kapali", ust_sn=ust_sn, h_sn=f"{h_sn:g}", h_kaynak=h_kaynak)
    if h_kaynak == "ortam":
        log("h_ortamdan", seviye="(!)", anahtar=H_ANAHTARI, h_sn=f"{h_sn:g}", uyari="ortam_degiskeni_yapilandirmayi_gecersiz_kildi_(yalniz_test)")
        print(f"(!) KOORDINATOR {H_ANAHTARI}={h_sn:g} ortam değişkeninden (yapılandırma değeri {ham.get(H_ANAHTARI)!r} bu çağrıda kullanılmıyor; yalnız test)", file=sys.stderr, flush=True)
    uyari = ust_sure_uyarisi(ust_sn, h_sn)
    if uyari:
        log("ust_sure_h_uyarisi", seviye="(!)", ust_sn=f"{ust_sn:g}", h_sn=f"{h_sn:g}")
        print(f"(!) KOORDINATOR {uyari}", file=sys.stderr, flush=True)
    for k in kimlikler:
        d = _gorev.mission_sozlugu(br, k, mission_id)
        ek = {}
        if sapma == k:
            d = _gorev.enjeksiyon_sapma(d)
            ek["ayrinti"] = "test enjeksiyonu: ilk nokta 1 m kaydırıldı"
        pub_mission.publish(_gorev.mesaj_doldur(Mission, Point, d))
        yaz_olaylar([{"olay": "gorev_atandi", "arac_kimligi": k, "mission_id": mission_id, **ek}])
    print(f"KOORDINATOR hazir mission_id={mission_id} arac={n_arac}", flush=True)

    # --- ana döngü ---
    kod = 1
    kanal_hata_bildirildi = False
    kanal_hata_ilk = None
    dur = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: dur.set())
    signal.signal(signal.SIGINT, lambda *_: dur.set())
    sinir = time.monotonic() + ust_sn

    def h_asimi_yaz(mono_ns, evre):
        """t0'dan sayılan H aşıldı: `zaman_asimi` (`neden: h_asimi`) görev olayını ve günlük satırını yazar. COMPLETE
        yayımlanmaz, faz `hata` olur ve döngü çıkar (çıkış 1)."""
        o = kor.h_asimi(mono_ns, evre, alici.defter.sayilar())
        o.pop("olay")
        gorev.yaz("zaman_asimi", sim_ns=sim["ns"], **o)
        log("h_asimi", seviye="(-)", evre=evre, h_sn=f"{h_sn:g}", gecen_s=f"{(int(mono_ns) - kor.t0[0]) / 1e9:.3f}", t0_mono_ns=kor.t0[0], asim_mono_ns=int(mono_ns))
    try:
        while rclpy.ok() and not dur.is_set():
            rclpy.spin_once(dugum, timeout_sec=0.05)
            if klasor and kor.faz in (FAZ_HAZIR_BEKLE, FAZ_TARAMA):       # COMPLETE'ten önce bir İHA süreci çıktı mı (süreç çıkışına bakılır). Kanal hatasından önce denetlenir, çünkü ölen İHA'nın kanalı da kapanır
                for a, cikis in sorted(arac_cikislari(klasor, kimlikler).items()):
                    olaylar = kor.arac_cikti(a, cikis)
                    if olaylar:
                        yaz_olaylar(olaylar)
                        log("arac_erken_cikti", arac=a, cikis_kodu=cikis, evre="t0_oncesi" if kor.t0 is None else "t0_sonrasi")
                        break
            if merkezi:
                hazir_sayi = sum(1 for k in kimlikler if kanal.bagli_mi(k) and isci_hazir.get(k))     # bariyer: kanal bağlı (kaynak adresi doğrulanmış) ve işçi hazır
                yaz_olaylar(kor.eslesme_guncelle(hazir_sayi))
                hatalar = kanal.hata_var()
                if hatalar and not kanal_hata_bildirildi and kor.faz not in (FAZ_BITTI, FAZ_HATA):
                    kanal_hata_ilk = kanal_hata_ilk or time.monotonic()
                    if klasor and time.monotonic() - kanal_hata_ilk < CIKIS_PAYI_SN and not arac_cikislari(klasor, kimlikler):
                        continue                                 # ölen İHA'nın kanalı süreç çıkış dosyasından birkaç ms önce kapanır, hatanın nedeni süreç çıkışı olabilir. Kısa süre beklenir
                    kanal_hata_bildirildi = True                 # bağlantı koparsa yeniden bağlanma yoktur: hata verilir, COMPLETE yayımlanmaz
                    a0 = sorted(hatalar)[0]
                    kor.faz, kor.hata_nedeni = FAZ_HATA, f"görüntü kanalı hatası (araç {a0}): {hatalar[a0]}"
                    yaz_olaylar([{"olay": "hata", "neden": "kanal_hatasi", "arac_kimligi": a0, "ayrinti": hatalar[a0]}])
            else:
                yaz_olaylar(kor.eslesme_guncelle(alici.eslesen_yayinci()))
            n_dy = durum_abone.get_publisher_count()
            if n_dy != durum_yayimci["sayi"]:
                durum_yayimci["sayi"] = n_dy
                log("durum_eslesme_degisti", yayimci=n_dy)
            kor.sonuclar_guncelle(alici.defter.hepsi_tamam())
            durum_yaz(izle.kontrol(time.monotonic_ns()))
            simdi_ns = time.monotonic_ns()
            if kor.h_asildi(simdi_ns):                  # t0'dan sonra her yinelemede denetlenir, H dolduysa koşu beklemeden biter (COMPLETE yok)
                h_asimi_yaz(simdi_ns, "dongu")
            eylem = kor.sonraki()
            if eylem == "scan_start":
                sayac.oku("t0")                          # t0 sayacı ScanStart yayımından hemen önce okunur (ScanStart baytları D'ye girer)
                t0_mono = time.monotonic_ns()
                msg = ScanStart()
                msg.mission_id = mission_id
                pub_start.publish(msg)
                kor.scan_start_yapildi(t0_mono, sim["ns"])
                gorev.yaz("t0", sim_ns=sim["ns"], mono_ns=t0_mono, mission_id=mission_id)
                log("t0", mission_id=mission_id)
                sayac.yayimlandi("t0", t0_mono)
                print(f"KOORDINATOR t0 mission_id={mission_id} sim_ns={sim['ns']}", flush=True)
                kalan = sinir - time.monotonic()           # üst süreye kalan = GCS_UST_SN − t0 öncesi hazırlık. H'ye yer kalıyor mu?
                uyari = ust_sure_uyarisi(ust_sn, h_sn, kalan_sn=kalan)
                if uyari:
                    log("ust_sure_h_uyarisi", seviye="(!)", evre="t0", kalan_s=f"{kalan:.1f}", h_sn=f"{h_sn:g}")
                    print(f"(!) KOORDINATOR {uyari}", file=sys.stderr, flush=True)
            elif eylem == "birlestir":
                yaz_olaylar([{"olay": "son_sonuc"}])
                b0 = time.monotonic_ns()
                try:
                    raporlar, n_girdi, n_konumsuz = hb.birlestir_ve_yaz(alici.defter.kabul_edilenler(), float(ham["BIRLESTIRME_ARALIK_M"]), os.path.join(klasor, "nihai_rapor.json") if klasor else None,
                                                                       kosu_ust.get("kosu_kimligi") or (os.path.basename(klasor) if klasor else None), kosu_ust.get("sahne_kimligi"), mimari)
                except Exception as e:  # noqa: BLE001 — her birleştirme hatası hata olarak bildirilir (COMPLETE yok), sessizce atlanmaz
                    yaz_olaylar(kor.birlestirme_hatasi(f"{type(e).__name__}: {e}"))
                    log("birlestirme_hatasi", seviye="(-)", hata=f"{type(e).__name__}:_{e}".replace(" ", "_"))
                else:
                    sure_ms = (time.monotonic_ns() - b0) / 1e6
                    yaz_olaylar([{"olay": "birlestirme_tamam", "rapor_sayisi": len(raporlar), "konumsuz_rapor_sayisi": n_konumsuz, "girdi_tespit_sayisi": n_girdi, "sure_ms": round(sure_ms, 3)}])
                    kor.birlestirme_bitti()
                    print(f"KOORDINATOR birlestirme rapor={len(raporlar)} konumsuz={n_konumsuz} girdi={n_girdi} sure_ms={sure_ms:.2f}", flush=True)
            elif eylem == "complete":
                sayac.oku("t1")                          # t1 sayacı COMPLETE gönderilmeden okunur, COMPLETE baytları D'ye girmez
                t1_mono = time.monotonic_ns()
                if not kor.complete_izinli(t1_mono):      # t1 anında T = t1 − t0 > H ise COMPLETE yayımlanmaz. Sayaç kaydı COMPLETE'siz biçime düşer
                    sayac.iptal("t1")
                    h_asimi_yaz(t1_mono, "t1_ani")        # faz hata olur, aşağıdaki denetim döngüden çıkar (çıkış 1)
                else:
                    msg = Complete()
                    msg.mission_id = mission_id
                    pub_complete.publish(msg)
                    kor.complete_yapildi(t1_mono, sim["ns"])
                    son_bitis = max(b[2] for b in kor.bitis.values())
                    gorev.yaz("t1", sim_ns=sim["ns"], mono_ns=t1_mono, mission_id=mission_id, t1_eksi_son_bitis_ns=t1_mono - son_bitis)
                    log("t1", mission_id=mission_id)
                    sayac.yayimlandi("t1", t1_mono)
                    print(f"KOORDINATOR t1 mission_id={mission_id} sim_ns={sim['ns']}", flush=True)
            elif eylem == "kapat":
                sayac.oku("complete_sonrasi")            # bütün İHA'lar TAMAMLANDI: COMPLETE ulaştı. complete_bayt = bu okuma − t1
                sayac_yaz()
                kor.kapatildi()
                for _ in range(10):                       # son durum iletileri (TAMAMLANDI) işlensin
                    rclpy.spin_once(dugum, timeout_sec=0.05)
                durum_yaz(izle.kontrol(time.monotonic_ns(), yalniz_ozet=True))
                print("KOORDINATOR bitti", flush=True)
                kod = 0
                break
            if kor.faz == FAZ_HATA:
                print(f"(-) KOORDINATOR hata: {kor.hata_nedeni}", file=sys.stderr, flush=True)
                break
            if time.monotonic() > sinir:
                neden = kor.zaman_asimi()
                gorev.yaz("zaman_asimi", sim_ns=sim["ns"], neden=neden or "ust_sure", ayrinti=json.dumps({str(a): v for a, v in alici.defter.sayilar().items()}, ensure_ascii=False))
                print(f"(-) KOORDINATOR zaman aşımı: {neden}", file=sys.stderr, flush=True)
                break
    finally:
        if kor.t0 is not None and not sayac.yazildi:     # COMPLETE yayımlanmadan bitiş (zaman aşımı, hata, sinyal) ya da TAMAMLANDI gelmeden: son okumayla kayıt yazılır
            if "t1" not in sayac.okumalar and "t1" not in sayac.hatalar:
                sayac.oku("son")
            sayac_yaz()
        if kanal is not None:
            kanal.kapat()
            from swarm_vehicle.goruntu_kanali import rss_zirve_mib
            log("merkezi_ozet", rss_zirve_mib=rss_zirve_mib(), **{f"arac{a}": json.dumps(o, ensure_ascii=False).replace(" ", "") for a, o in kanal.ozet().items()})
            for k, isl in islemciler.items():
                log("konum_ozeti", arac=k, **isl.konum_ozeti())
            for k, ist in isciler.items():
                ist.kapat()
        for y in yazicilar:
            y.kapat()
        alici.kapat()
        dugum.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        if dur.is_set() and kod != 0:
            log("sinyal_ile_kapandi")
            kod = 143
    return kod


def main():
    kod = ana(sys.argv[1:])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(kod)      # gz-transport Node yıkımı kapanışta çekirdek dökümü üretmesin (koordinator_deneme.py ile aynı gerekçe)


if __name__ == "__main__":
    main()
