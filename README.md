# AEGIS

**Autonomous Edge-AI Grid-Independent Intelligent Swarm**: haberleşme altyapısından bağımsız çalışan, uçta yapay zekâ destekli İHA sürüsünün simülasyon deneyi.

Afet bölgesinde ağ altyapısı yoktur. Sürü, görüntüleri yer istasyonuna taşımak yerine her İHA'da işlerse ne kazanılır? Bu depo, soruyu yanıtlayan deneyin yazılımını, verisini ve sonuçlarını içerir.

> Bu bir **simülasyon deneyidir**. Gerçek uçuş ya da gömülü donanım doğrulaması yoktur. Bulgular operasyonel yeterlilik anlamına gelmez.

## Deney

Üç İHA'lık bir sürü, 300 m × 300 m'lik bir yıkık şehir alanını tarar ve insan ile enkaz hedeflerini arar. İki mimari aynı sahne, rota, model ve çıkarım ayarlarıyla karşılaştırılır:

- **Uçta:** her İHA görüntüyü kendi üzerinde işler, yer istasyonuna yalnız sonuçları gönderir.
- **Merkezi:** İHA'lar ham görüntüyü yer istasyonuna gönderir, çıkarım orada yapılır.

Ortak ağ 25 Mbit/s ile sınırlıdır. 30 test sahnesi × 2 mod = 60 koşu yapıldı. Sahne ortalamaları:

| Ölçüt | Uçta | Merkezi |
|---|---|---|
| Toplam ağ veri yükü | 16,51 MB | 1.088,28 MB |
| Ortalama ağ trafik hızı | 0,69 Mbit/s | 24,98 Mbit/s |
| Toplam görev süresi | 191,80 s | 348,53 s |
| Uçtan uca tepki süresi (ortanca) | 0,024 s | 79,10 s |
| Hedef tespit oranı | %99,89 | %99,89 |

Precision (kesinlik) iki modda da düşüktür (≈ 0,38). Yanlış pozitiflerin çoğu büyük enkaz hedeflerinin fazladan raporlarıdır. Ayrıntı, güven aralıkları ve sınırlar: [`sonuclar/sonuc_raporu.md`](sonuclar/sonuc_raporu.md).

## Ortam ve model

| | |
|---|---|
| Makine | AMD Ryzen 9 7950X, 32 GB RAM, NVIDIA RTX 5070 (12 GB) |
| Yazılım | Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic, PX4 SITL v1.16.0 |
| Model | YOLO26L, iki sınıf (insan, enkaz) |
| Eğitim verisi | Yalnız Gazebo görüntüleri: 70 sahnede 8.400 kare (yarısı hedef merkezli, yarısı tarama ızgarası), 3.859 insan ve 3.087 enkaz kutusu |
| Eğitim | 50 epoch, 42. epoch seçildi (doğrulama sahnelerinde iki sınıf ortalama AP50 0,994) |
| Çıkarım | FP32, batch 1, giriş 640, güven eşiği 0,25 |

## Veri ve ağırlıklar

Eğitim veri kümesi, eğitilmiş model ağırlığı ve 60 koşunun kayıtları büyük olduğu için depoya girmez (`.gitignore`). Bunlar [Releases](https://github.com/FM2-Devs/AEGIS-Swarm/releases) sayfasında hafif paket olarak sunulur.

| Dosya | İçerik |
|---|---|
| `aegis-model-b_plani_secilen.pt` | Eğitilmiş YOLO26L ağırlığı (42. epoch) |
| `aegis-veri-egitim_veri.tar.zst.00`, `.01` | Eğitim ve doğrulama veri kümesi: 8.400 Gazebo görüntüsü ve etiketleri (iki parçalı tek arşiv) |
| `aegis-kosular-60-hafif.tar.zst` | 60 koşunun kayıtları ve sonuç dosyaları |
| `aegis-egitim-kayitlari.tar.zst` | Eğitim grafikleri, sonuç tablosu, epoch seçimi ve özet listeleri |
| `SHA256SUMS.txt` | Bütün dosyaların SHA-256 özetleri |

Dosyaları indirdikten sonra `sha256sum -c SHA256SUMS.txt` ile doğrulayın. Ağırlığın özeti [`model/ozetler/model-veri-sha256.txt`](model/ozetler/model-veri-sha256.txt) listesiyle aynıdır. Veri kümesi `.generated/veri/` altına açılır (`egitim_veri/` klasörü).

Ağırlık, Ultralytics YOLO26L'den türetilmiştir ve AGPL-3.0 kapsamındadır. Veri kümesindeki modellerin atıfları [`KAYNAKLAR.md`](KAYNAKLAR.md) dosyasındadır. Veri kümesi `model/veri/veri_uret.sh` ile yeniden üretilebilir. Koşular yeniden üretilemez, yalnız kayıtları ve sonuçları incelenebilir ([`sonuclar/`](sonuclar/)).

## Kurulum ve çalıştırma

Yalnız Ubuntu 24.04 (İngilizce) desteklenir. Kurulum betiği sudo şifresi ister, normal kullanıcıyla çalıştırın:

```bash
kurulum/kur.sh --dry-run     # ne yapacağını gösterir
kurulum/kur.sh               # kurar
kurulum/dogrula.sh           # kurulumu doğrular
```

Sürümler [`kurulum/surumler/versions.env`](kurulum/surumler/versions.env) dosyasındadır. Bir sahne iki modda koşulur:

```bash
source kurulum/ortam.sh
kosu/kosu.sh baslat --arac 3 --yer-istasyonu var --mimari ucta --sahne S-TEST-0001
kosu/kosu.sh bekle
kosu/kosu.sh durdur
```

60 koşunun tamamı için `kosu/kosu_otomasyon.sh planla` ve `calistir` kullanılır.

## Klasörler

| Klasör | İçerik |
|---|---|
| `suru/` | ROS 2 paketleri: İHA düğümü, yer istasyonu, iletiler |
| `dunya/` | Sahne üretimi, varlıklar, 100 sahne (30'u test sahnesi, kalanı `dunya/uretim/sahne_uret.py` betiğiyle oluşturulur) |
| `model/` | Eğitim verisi üretimi ve model eğitimi |
| `kosu/` | Koşu başlatma, otomasyon, ölçüm |
| `analiz/` | Değerlendirme ve istatistik |
| `sonuclar/` | Sonuç raporu, ek ölçüler, tablolar |
| `belgeler/` | Mimari, ölçütlerin tanımı, dosya biçimleri |
| `kurulum/` | Kurulum, doğrulama, sürüm kilitleri |
| `yapilandirma/` | Deney ayarları ve sahne listesi |

## Ekip

[mikaildeger](https://github.com/mikaildeger), [miracbozacioglu](https://github.com/miracbozacioglu), [omerfarukguner](https://github.com/omerfarukguner)

## Lisans

[GNU AGPL-3.0](LICENSE). Kaynaklar ve üçüncü taraf yazılımlar: [`KAYNAKLAR.md`](KAYNAKLAR.md).
