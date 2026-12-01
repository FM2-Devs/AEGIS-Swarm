# Mimari

Bu belge AEGIS'in bileşenlerini, iki çalışma modunu, bir koşunun akışını ve ağ ölçümünün sınırlarını anlatır.
Sistem yalnız simülasyondadır. Gerçek uçuş ya da gömülü donanım doğrulaması yoktur.

## 1. Genel görünüm

Her şey tek bilgisayarda ve tek ağ ad alanında çalışır. İki tür bağlantı vardır.

- **İç bağlantılar** `127.0.0.1` üzerindedir ve ölçülmez.
- **Sürü ağı** loopback üzerinde `10.10.0.0/24` bloğudur. Sürü ağının bütün trafiği tek bir ortak kapasite sınırlayıcıdan geçer ve ölçülür.

```
 Tek bilgisayar (Ubuntu 24.04, tek ağ ad alanı)

  Gazebo Harmonic (başsız)          PX4 SITL x3
  fizik, 3 kamera, afet sahnesi     MAV_SYS_ID 1–3
        |                                 |
        | gz-transport                    | MAVLink/UDP, mavsdk_server, gRPC
        v                                 v
  +--------------------- İHA süreci /uav_N (her İHA için bir ROS 2 düğümü) ---+
  |  kamera alıcısı -> çıkarım işçisi (yalnız uçta mod)                       |
  |  px4_adapter (PX4'e komut yazan tek modül)                                |
  |  durum makinesi (2 Hz durum, WAIT yönetimi)                               |
  +----------------------------------+----------------------------------------+
                                     | DDS (UDPv4), merkezi modda ek TCP görüntü
                                     v
                  [ Ortak kapasite sınırlayıcı: 25 Mbit/s, 10.10.0.0/24 ]
                                     |
                                     v
  +--------------------- Yer istasyonu süreci /gcs -------------------------+
  |  görev koordinatörü (bariyer, t0, COMPLETE, t1)                         |
  |  hedef birleştirme, izleme ve komut arayüzü                             |
  |  3 çıkarım işçisi (yalnız merkezi mod)                                  |
  +-------------------------------------------------------------------------+
```

Yazılım üç ROS 2 paketine ayrılır.

| Paket | İçerik |
|---|---|
| `suru/swarm_msgs` | Yalnız ileti tanımları |
| `suru/swarm_vehicle` | İHA süreci |
| `suru/swarm_gcs` | Yer istasyonu süreci |

Notlar:

- İHA içi modüller ile çıkarım alt süreçleri arasında DDS kullanılmaz. Bu iletişim IP kullanmayan yerel kanaldan geçer.
- Kamera alıcısı Gazebo görüntü konusuna gz-transport ile doğrudan abone olur. Ölçülen ağda ek DDS katılımcısı oluşmaz.
- Yer istasyonunun komutları tek yoldan gider: İHA komut konusu, `px4_adapter`, MAVSDK-Python, MAVLink, PX4.
- Telemetri ters yoldan 2 Hz ile DDS'e çıkar.

## 2. Uçta ve merkezi mod

İki mod arasında yalnız üç şey değişir: ağdan geçen veri, çıkarımın yapıldığı yer ve kare sonucunun oluştuğu yer.
Sahne, rota, tohumlar, kamera, model ağırlıkları ve çıkarım ayarları aynıdır. Çıkarım iki modda da aynı GPU'da yapılır
(FP32, batch 1, `nms=False`, güven eşiği 0,25). Kamera 640 × 480 RGB8 görüntüyü 2 kare/s verir.

**Uçta mod.** Görüntü ağa çıkmaz. Yalnız kare sonuçları, durum ve görev iletileri gider.

```
 kamera -> kamera alıcısı -> çıkarım işçisi -> İHA süreci ==DDS==> yer istasyonu
 (yerel)      (yerel kanal, alt süreç)        kare sonucu, durum, görev
```

**Merkezi mod.** Sıkıştırılmamış görüntü, İHA başına bir TCP kanalıyla yer istasyonuna gider. Çıkarım orada yapılır.

```
 kamera -> kamera alıcısı ==TCP görüntü==> yer istasyonu -> çıkarım işçisi -> hedef birleştirme
 İHA süreci ==DDS: durum, görev==> yer istasyonu
```

Merkezi modda üç kameranın nominal ham yükü `3 × 640 × 480 × 3 × 2 × 8 = 44,2368 Mbit/s`'tir.
Bu, 25 Mbit/s'lik sınırın üzerindedir ve kuyruk oluşur. Uygulama kuyrukları disk destekli tutulur. Taşma olduğunda kareler sessizce atılmaz.

## 3. İHA görev durumları

Üç İHA aynı durum makinesini izler.

```
 HAZIR -> BARIYER_BEKLE -> TARAMA -> WAIT -> TAMAMLANDI
```

| Geçiş | Neden |
|---|---|
| HAZIR -> BARIYER_BEKLE | İHA başlangıç konumunda hazır olduğunu bildirir |
| BARIYER_BEKLE -> TARAMA | Tarama başlatma iletisi gelir (t0) |
| TARAMA -> WAIT | Rotanın son noktasına ulaşılır, tarama bitiş bildirimi gider |
| WAIT -> TAMAMLANDI | Ortak COMPLETE iletisi gelir |

Tarama başlatma iletisi gelmeden tarama başlamaz. WAIT durumundan yalnız ortak COMPLETE ile çıkılır.
HAZIR durumunda rota, PX4'e 30 m sabit irtifalı bir görev olarak yüklenmiştir.
Dinamik yeniden bölgeleme ve kayıp İHA'nın görevini devralma kapsam dışıdır.

## 4. Bir koşunun akışı

Akış tek İHA için anlatılır, diğer ikisi aynısını izler. Merkezi modda çıkarım işçisi yer istasyonu sürecinin alt sürecidir.

1. Her İHA hazır bildirimini yer istasyonuna gönderir.
2. Üç İHA hazır olunca koordinatör bariyeri açar ve t0 anında tarama başlatma iletisini yayımlar.
3. Tarama sürerken her kare için bir kare sonucu üretilir (kare numarası `n = 2 × t_sim`) ve yer istasyonuna gider. Tespit yoksa bunu bildiren boş sonuç gider. Alıcıya ulaşmayan kare için "kare alınamadı" kaydı yazılır.
4. İHA rotanın son noktasına ulaşınca `n_ilk` ve `n_son` değerleriyle tarama bitiş bildirimini gönderir ve WAIT durumuna geçer.
5. Koordinatör bitiş koşullarını doğrular ve t1 anını kaydeder.
6. Ortak COMPLETE iletisi yayımlanır, İHA'lar TAMAMLANDI durumuna geçer.

Ortak COMPLETE için üç koşul gerekir:

1. Bütün tarama bitiş bildirimleri alınmıştır.
2. Bildirilen aralıktaki her kare numarası için bir kare sonucu ya da "kare alınamadı" kaydı yer istasyonundadır.
3. Nihai hedef birleştirme tamamlanmıştır.

COMPLETE iletisinin gönderimi t1'den sonra olur ve veri yüküne girmez.
Koşullar zaman aşımı H (1.140 s) içinde sağlanmazsa koşu "tamamlanamadı" olarak kaydedilir.

## 5. Ölçüm anları

Ölçüm penceresi `t0` (tarama başlatma iletisi) ile `t1` (bitiş koşulları doğrulanıp ortak COMPLETE yayımlanan an) arasındadır.
Toplam görev süresi `T = t1 - t0` değeridir. Ağ veri yükü `D` bu pencerede sınırlayıcıdan geçen bayttır.
Ölçütlerin tanımı ve hesabı [`olcutler.md`](olcutler.md) dosyasındadır.

## 6. Ölçülen ağa girenler ve girmeyenler

| Trafik | Ölçülen ağ (D) |
|---|---|
| İHA-yer istasyonu ve İHA'lar arası DDS iletileri (durum, görev, kare sonucu, "kare alınamadı", komut) | dahil |
| Merkezi mod görüntü kanalı (İHA başına TCP), TCP onayları ve yeniden iletimler | dahil |
| DDS keşif ve denetim paketleri, tarama başlatma ve bitiş iletileri | dahil |
| Ortak COMPLETE iletisi ve İHA'lara ulaşması | dışı (t1'den sonra) |
| Gazebo-PX4 SITL, Gazebo kamerası ve kamera alıcısı (gz-transport) | dışı (`127.0.0.1`) |
| PX4 ve mavsdk_server (MAVLink/UDP), MAVSDK-Python ve mavsdk_server (gRPC) | dışı (`127.0.0.1`) |
| İHA süreci ve çıkarım alt süreci, yer istasyonu ve çıkarım alt süreçleri (IP'siz yerel kanal) | dışı |
| Yer istasyonunun Gazebo damga kaydını yerel dosyadan okuması (yedek yol) | dışı |

## 7. Kimlikler, portlar ve ağ

| İHA | PX4 `MAV_SYS_ID` | MAVSDK UDP | Yerel gRPC | ROS 2 ad alanı | Ağ adresi |
|---|---|---|---|---|---|
| İHA 1 | 1 | 14540 | 20051 | `/uav_1` | 10.10.0.1 |
| İHA 2 | 2 | 14541 | 20052 | `/uav_2` | 10.10.0.2 |
| İHA 3 | 3 | 14542 | 20053 | `/uav_3` | 10.10.0.3 |
| Yer istasyonu | - | - | - | `/gcs` | 10.10.0.10 |

Kimlikler, portlar ve adresler [`yapilandirma/deney.env`](../yapilandirma/deney.env) dosyasında tanımlıdır.
Bütün başlatma betikleri değerleri oradan okur. Süreçler aynı ağ ad alanında çalıştığı için her İHA'nın portları farklıdır.
Beklenen sistem kimliği doğrulanmadan PX4'e komut verilmez.
gRPC portları (20051–20053) Linux'un geçici port aralığının (32768–60999) dışında seçilmiştir.
Aralıktaki sabit bir port başka sürecin giden bağlantısına kaynak port olarak atanırsa dinleme başlayamaz.

**Ağ emülasyonu.**

- Loopback üzerinde `10.10.0.0/24` bloğu ve tek ortak `tc` (htb) sınıfı vardır.
- Hız 25 Mbit/s'dir (`LINK_RATE_MBIT`), deney boyunca sabittir.
- Kuyruk bayt sınırlı tek FIFO'dur: 4 MiB (`LINK_QUEUE_BYTES`). Dolu kuyruk yaklaşık 1,3 s'de boşalır.
- Sabit ek gecikme ve kasıtlı paket kaybı yoktur.

**DDS.** Tek bir Fast DDS profili kullanılır ([`yapilandirma/fastdds_profil.xml`](../yapilandirma/fastdds_profil.xml)).
Yalnız UDPv4 açıktır. Paylaşımlı bellek, data-sharing ve intraprocess teslim kapalıdır. Keşif sabit tek yayın listesiyle yapılır.
RMW katmanı `rmw_fastrtps_cpp`'dir.
Fast DDS'in varsayılan çoklu yayın keşif duyurusu profille kapatılamaz.
Bu yüzden sınırlayıcıya alınır ve ölçülen trafiğe girer.
