# Dosya biçimleri

Bu belge, deneyin ürettiği ve okuduğu dosyaların kısa özetidir. Her JSON dosyasının `surum` (şimdilik 1) ve `tur` alanı vardır. Doğrulayıcı dosya türünü `tur` alanından anlar. Ayrıntılı alan ve aralık denetimleri doğrulayıcının kodundadır.

## Doğrulama

```bash
python3 -I kosu/yardimci/sozlesme_dogrula.py <dosya.json>
python3 -I kosu/yardimci/sozlesme_dogrula.py <hedefler.json> --sahne <sahne.json>
python3 -I kosu/yardimci/sozlesme_dogrula.py --hedef-listesi-uret <sahne.json>
python3 -I kosu/yardimci/sozlesme_dogrula.py --kare-asamalari <kosu_klasoru>
```

Çıkış kodu: 0 geçerli, 1 geçersiz (alan yoluyla hata listesi), 2 kullanım ya da okuma hatası. Eşikler ve aralıklar `yapilandirma/deney.env` dosyasından okunur (`--yapilandirma` ile başka dosya verilebilir). `.jsonl` uzantılı dosyalar satır başına bir JSON nesnesidir.

## Sahne (`sahne.json`)

Bir sahnenin tek kaynağıdır. Konum: `dunya/dunyalar/<bolum>/<sahne_kimligi>/sahne.json`. Bölümler `egitim`, `dogrulama`, `test`. Koordinatlar yerel ENU çerçevesinde metredir (x doğu, y kuzey).

| Alan | Anlamı |
|---|---|
| `sahne_kimligi`, `bolum`, `tohum` | Kimlik (ör. `S-TEST-0001`), bölüm ve üretim tohumu |
| `alan` | `cerceve`, `merkez_m`, `genislik_m`, `yukseklik_m` (300 m × 300 m) |
| `isik` | `gunes_azimut_derece`, `gunes_yukseklik_derece` |
| `zemin` | `gorunum_varyanti` (`zemin_a`, `zemin_b`, `zemin_c`) |
| `hedefler` | Her hedef: `kimlik`, `sinif` (`insan`, `enkaz`), `x`, `y`, `yonelim_derece`, `gorunum_varyanti` |
| `arka_plan` | `kapsam_m`, `zemin_karo_m`, `zemin_yonelim_derece`, `zemin_lekeleri`, `kaldirim_m`, `yollar`, `binalar`, `araclar`, `bariyerler`, `moloz` |

```json
{"surum": 1, "tur": "sahne", "sahne_kimligi": "S-TEST-0001", "bolum": "test", "tohum": 43000001,
 "alan": {"cerceve": "yerel_ENU", "merkez_m": [0.0, 0.0], "genislik_m": 300.0, "yukseklik_m": 300.0},
 "isik": {"gunes_azimut_derece": 256.1, "gunes_yukseklik_derece": 40.1},
 "zemin": {"gorunum_varyanti": "zemin_c"},
 "hedefler": [{"kimlik": "H01", "sinif": "insan", "x": 135.5, "y": -132.29, "yonelim_derece": 311.7, "gorunum_varyanti": "insan_test"}]}
```

Görünüm varyantı, `yapilandirma/sahne_varliklari.json` dosyasında bir modele eşlenir. Bu dosya aynı zamanda her varlığın kaynağını, lisansını, boyutunu ve SHA-256 değerini listeler. Her sınıfın bir varyantı (`insan_test`, `enkaz_test`) yalnız test sahnelerinde kullanılır.

## Dünya (`dunya.sdf`)

Gazebo dünya dosyasıdır. Konum: sahne dosyasının yanında, `dunya/dunyalar/<bolum>/<sahne_kimligi>/dunya.sdf`. `dunya/uretim/sahne_uret.py` sahne dosyasından üretir, elle düzenlenmez. Dosyanın başındaki açıklama satırı sahneyi, bölümü ve tohumu belirtir.

```xml
<sdf version="1.9">
  <world name="default">
    <physics type="ode">
      <max_step_size>0.004</max_step_size>
      <real_time_update_rate>250</real_time_update_rate>
```

## Hedef listesi (`hedefler.json`)

Sahnedeki hedeflerin gerçek (yer gerçeği) konumlarıdır. Tespit eşleştirmesi bu listeyle yapılır. Konum: sahne dosyasının yanında. Sahne dosyasından `--hedef-listesi-uret` ile üretilir. `--sahne` ile doğrulanırken listenin sahnedeki hedeflerle birebir aynı olması denetlenir.

| Alan | Anlamı |
|---|---|
| `sahne_kimligi`, `bolum` | Sahne dosyasıyla aynı |
| `hedefler` | Her hedef: `kimlik`, `sinif`, `x`, `y` |

```json
{"surum": 1, "tur": "hedef_listesi", "sahne_kimligi": "S-TEST-0001", "bolum": "test",
 "hedefler": [{"kimlik": "H01", "sinif": "insan", "x": 135.5, "y": -132.29}]}
```

## Bölge ve rota (`bolge_rota.json`)

Alanın İHA'lara bölünmesini ve her İHA'nın tarama rotasını verir. Konum: `yapilandirma/bolge_rota.json`. `dunya/uretim/rota_uret.py` ile `deney.env` değerlerinden üretilir.

| Alan | Anlamı |
|---|---|
| `alan` | Sahne dosyasındaki alanla aynı |
| `irtifa_m`, `hiz_ms` | Uçuş irtifası (30 m) ve hızı (5 m/s) |
| `serit` | `hfov_derece`, `iz_genisligi_m`, `ortusme_min_m` |
| `bolgeler` | Her İHA'ya bir dikdörtgen: `bolge_kimligi`, `arac_kimligi`, `x_min`, `x_max`, `y_min`, `y_max` |
| `rotalar` | Her İHA için `arac_kimligi` ve `noktalar` (`[x, y]` çiftleri) |

```json
{"surum": 1, "tur": "bolge_rota", "irtifa_m": 30, "hiz_ms": 5,
 "serit": {"hfov_derece": 65.0, "iz_genisligi_m": 38.224, "ortusme_min_m": 2},
 "bolgeler": [{"bolge_kimligi": "B1", "arac_kimligi": 1, "x_min": -150, "x_max": -50, "y_min": -150, "y_max": 150}],
 "rotalar": [{"arac_kimligi": 1, "noktalar": [[-130.89, -135.67], [-130.89, 135.67], [-100.0, 135.67]]}]}
```

## Kamera kalibrasyonu (`kamera_kalibrasyon.json`)

Konum: `yapilandirma/kamera_kalibrasyon.json`. Alanlar: `kalibrasyon_kimligi`, `kamera_kimligi`, `cozunurluk` (640 × 480), `hfov_derece` (65), `ic_parametreler` (`fx`, `fy`, `cx`, `cy`), `bozulma`, `arac_kamera` (çerçeve adları, `R`, `t_m`).

## Sahne listesi (`sahne_listesi.json`)

Deneydeki bütün sahnelerin dizinidir (100 sahne). Konum: `yapilandirma/sahne_listesi.json`. Her sahnenin sahne, dünya ve hedef listesi dosyalarının SHA-256 değerini tutar. Böylece bir sahnenin sonradan değişmesi fark edilir.

| Alan | Anlamı |
|---|---|
| `alan` | Ortak alan tanımı |
| `uretici_sha256`, `dogrulayici_sha256`, `yapilandirma_sha256`, `varlik_listesi_sha256` | Listeyi üreten betiğin, doğrulayıcının, yapılandırmanın ve varlık listesinin özetleri |
| `sahneler` | Her sahne: `kimlik`, `bolum`, `tohum`, `sahne_sha256`, `dunya_sha256`, `hedef_listesi_sha256`, `insan`, `enkaz` (hedef sayıları) |

```json
{"kimlik": "S-EGITIM-0001", "bolum": "egitim", "tohum": 41000001, "sahne_sha256": "d5bb51d6...", "insan": 15, "enkaz": 9}
```

## Koşu klasörü ve kayıtlar

Her koşu `.generated/kosular/<kosu_kimligi>/` klasörüne yazılır (ör. `kosu_20261129_220546`). Bu klasör depoya girmez. Önemli dosyalar:

| Dosya | İçerik |
|---|---|
| `kosu.json` | Koşu üst verisi (`tur`: `kosu_ustveri`) |
| `kosu_olcum.json` | Koşunun ölçümleri (`tur`: `kosu_olcum`) |
| `nihai_rapor.json` | Koşu sonu raporu (`tur`: `nihai_rapor`) |
| `kayit/` | Koşu sırasındaki kayıtlar, çoğu `.jsonl` |
| `*.log`, `*.out`, `*.cikis` | Süreç çıktıları ve çıkış kodları |

`kosu.json` ana alanları:

| Alan | Anlamı |
|---|---|
| `kosu_kimligi`, `baslangic`, `bitis` | Kimlik ve duvar saati ile monotonik zaman |
| `depo` | `commit`, `calisma_agaci_temiz` |
| `yapilandirma_sha256`, `ortam_kilidi_sha256`, `rota_sha256`, `kaynak_sha256` | Koşuyu belirleyen girdilerin özetleri |
| `arac_sayisi`, `arac_kimlikleri`, `mimari_modu` | İHA'lar ve mimari (`ucta`, `merkezi`) |
| `sahne_kimligi`, `dunya`, `model` | Koşulan sahne, Gazebo dünya adı ve İHA modeli |
| `surecler`, `bitis_durumu` | Başlatılan süreçler ve koşunun nasıl bittiği |

`kosu_olcum.json` alanları: `mod`, `tamamlandi`, `t_s` (görev süresi), `d_mb` (ağ veri yükü), `b_mbit_s` (ortalama ağ hızı), `kare_sayilari`, `sonuc_orani`, `ek_ciktilar`.

`kayit/` içindeki başlıca dosyalar (İHA başına `_1`, `_2`, `_3` ekiyle): `kare_poz` (kare başına poz), `kare_sonuc` (çıkarım sonucu), `telemetri`, `arac_durum`, `isci_kaynak` (çıkarım işçisinin kaynak kullanımı), `gonderim_kuyrugu`, `isleme_kuyrugu`. Yer istasyonunun kayıtları `yer_istasyonu_*.jsonl`, ağ sayacı `sayac_kaydi.json`, işlemci eşlemesi `cpu_esleme.json` dosyasındadır.

```json
{"surum": 1, "tur": "kare_poz", "arac_kimligi": 1, "n": 187, "kare_ns": 93500000000, "gecerli": true,
 "aralik_ms": 32.0, "bekleme_ms": 15.42, "konum_ned_m": [-135.91, -130.33, -29.93]}
```

Bir koşu klasörünü doğrulamak için `kosu.json` dosyasını ya da `--kare-asamalari <kosu_klasoru>` seçeneğini kullanın.

## Yapılandırma anahtarları (`yapilandirma/deney.env`)

Deney ayarlarının tek kaynağıdır. `ANAHTAR="değer"` satırlarından oluşur ve bash ile `source` komutuyla okunabilir. Portlar, kimlikler ve ayarlar betiklere ve koda sabit yazılmaz, buradan okunur. Doğrulayıcı da eşiklerini buradan alır.

| Anahtar | Değer | Anlamı |
|---|---|---|
| `LINK_RATE_MBIT` | 25 | Ortak ağ kapasitesi (Mbit/s) |
| `LINK_QUEUE_BYTES` | 4194304 | Sınırlayıcı kuyruk sınırı (bayt) |
| `UAV_SYS_IDS`, `UAV_NAMESPACES`, `UAV_START_POSES` | `1 2 3`, `uav_1 uav_2 uav_3`, `0,0,0 3,0,0 6,0,0` | İHA kimlikleri, ROS 2 ad alanları, başlangıç konumları |
| `CAM_WIDTH`, `CAM_HEIGHT`, `CAM_RATE_HZ`, `CAM_HFOV_DEG` | 640, 480, 2, 65 | Kamera çözünürlüğü, kare hızı, yatay görüş açısı |
| `INF_CONF`, `INF_NMS`, `INF_MAX_DET`, `INF_IMGSZ`, `INF_BATCH`, `INF_PRECISION` | 0.25, False, 300, 640, 1, fp32 | Çıkarım ayarları |
| `ALAN_GENISLIK_M`, `ALAN_YUKSEKLIK_M`, `ALAN_BOLGE_SAYISI` | 300, 300, 3 | Tarama alanı ve bölge sayısı |
| `ROTA_IRTIFA_M`, `ROTA_HIZ_MS`, `ROTA_ORTUSME_MIN_M` | 30, 5, 2 | Rota irtifası, hızı ve en az şerit örtüşmesi |
| `SAHNE_BOLUMLER` | `egitim dogrulama test` | Sahne bölümleri |
| `KOSU_MIMARILER` | `ucta merkezi` | Karşılaştırılan mimariler |

Sürümler ayrıca `kurulum/surumler/versions.env` dosyasındadır.
