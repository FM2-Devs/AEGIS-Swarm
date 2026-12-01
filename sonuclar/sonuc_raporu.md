# Sonuç raporu: uçta ve merkezi görüntü işlemenin karşılaştırılması

> Bu bir **simülasyon deneyidir**. Gerçek uçuş ya da gömülü donanım doğrulaması yoktur. Bulgular operasyonel yeterlilik anlamına gelmez.

## Amaç ve yöntem

Üç İHA'lık bir sürü yıkık şehir sahnelerini tarar ve insan ile enkaz hedeflerini arar. İki mimari karşılaştırıldı. **Uçta** modda her İHA görüntüyü kendi üzerinde işler ve yer istasyonuna yalnız sonuçları gönderir. **Merkezi** modda sıkıştırılmamış ham görüntüler yer istasyonuna gönderilir ve orada işlenir. İki mod aynı sahne, rota, model ve çıkarım ayarlarını kullanır. Ortak yerel ağ 25 Mbit/s ile sınırlıdır. 30 test sahnesi × 2 mod = 60 koşu yapıldı ve hepsi tamamlandı. Karar kuralı ve deney ayarları veri toplanmadan önce sabitlendi, sonuçlara bakılarak değiştirilmedi.

## Sonuçlar

Sahne düzeyinde %95 bootstrap (yeniden örnekleme) güven aralıklarıyla (GA):

| Ölçüt | Uçta | Merkezi | Sahne başına iyileşme / fark, ortalama [%95 GA] | Karar |
|---|---|---|---|---|
| D, toplam ağ veri yükü | 16,51 MB | 1.088,28 MB | %98,48 [98,48; 98,48] | uçta mod lehine fark gösterildi |
| B, ortalama ağ trafik hızı | 0,69 Mbit/s | 24,98 Mbit/s | %97,24 [97,24; 97,25] | uçta mod lehine fark gösterildi |
| T, toplam görev süresi | 191,80 s | 348,53 s | %44,97 [44,95; 44,99] | uçta mod lehine fark gösterildi |
| L, uçtan uca tepki süresi, ortanca | 0,024 s | 79,10 s | 79,07 s [79,04; 79,10] | uçta mod lehine fark gösterildi |
| L, 95. yüzdelik | 0,027 s | 149,59 s | 149,56 s [149,51; 149,62] | uçta mod lehine fark gösterildi |
| R, görev düzeyinde hedef tespit oranı | %99,89 | %99,89 | 0,00 puan [0,00; 0,00] (eşik −6,67) | uçta mod tespitte merkezi moddan belirgin biçimde geride değil |

Uçta ve merkezi sütunları 30 sahnenin ortalamasıdır. İyileşme `100 × (merkezi − uçta) / merkezi` olarak hesaplanır. L için fark, merkezi eksi uçta değeridir (saniye). Pozitif değer uçta mod lehinedir. Ölçütler ayrı ayrı değerlendirilir. **Tek bir ortak başarı kararı yoktur.**

## Bulgular

**Ağ yükü ve hız**
- Merkezi modda hat doygundur. B, 25 Mbit/s sınırına eşittir.
- Uçta mod hat kapasitesinin yaklaşık %3'ünü kullanır.
- Bu azalma, sıkıştırılmamış ham görüntü gönderen merkezi mimariye göredir. Sıkıştırılmış görüntü gönderen bir mimari için geçerli sayılamaz.

**Görev süresi ve tepki süresi**
- Merkezi modda görev süresi, ham görüntülerin hattan geçiş süresine bağlıdır. T, her sahnede bu aktarım süresinden en çok %0,14 farklıdır.
- Merkezi modda kareler atılmaz, kuyrukta bekler. L'nin onlarca saniyeye çıkması bu birikimden kaynaklanır.
- Uçta modda T, planlanan tarama süresine (192 s) eşittir.
- Güven aralıkları çok dardır, çünkü sahneler arası değişkenlik bu simülasyonda çok küçüktür. Bu aralıklar gerçek ortamdaki değişkenliği temsil etmez.

**Tespit ve yanlış pozitifler**
- İki mod 30 sahnenin hepsinde aynı hedefleri buldu. Sahne başına R %96,67 ile %100 arasındadır. İnsanlarda R %99,78, enkazda %100,00'dür.
- 900 hedeften yalnız biri, iki modda da kaçırıldı. Bu insan hedefi bir şeridin kamera izinin kenarındadır.
- "Geride değil" sonucu, uçta modun yeterli olduğu anlamına gelmez.
- Precision (kesinlik) iki modda da düşüktür (≈ 0,38). Görev başına yanlış pozitif sayısı yüksektir: uçta 48,6, merkezi 50,2.
- Yanlış pozitiflerin %82'si (uçta) ve %81'i (merkezi), aynı sınıftan bir hedefin 5 m içindeki fazladan raporlardır. Büyük enkaz hedefleri (çökmüş yapı ≈ 8–9 m) birden çok ayrı tespit üretir ve 2,5 m birleştirme aralığı bunları tek raporda toplamaz. Her enkaz hedefinin 5 m içinde 2 ile 7 arası rapor vardır. İnsan hedeflerinin çoğunda tek rapor vardır. Sınıf karışıklığı görülmedi.

Rota sapması, konum hatası, kare akışı ve sahne düzeyindeki ayrıntılar: [`ek_olcumler.md`](ek_olcumler.md) ve [`tablolar/`](tablolar/).

## Deney düzeni

| Öğe | Değer |
|---|---|
| Simülasyon | PX4 SITL v1.16.0, Gazebo Harmonic, ROS 2 Jazzy. Hepsi aynı bilgisayarda |
| Donanım | AMD Ryzen 9 7950X, 32 GB RAM, NVIDIA RTX 5070 (tek GPU, iki mod paylaşır) |
| Sürü | 3 İHA, 30 m irtifa, 5 m/s; 300 m × 300 m alan üç şeride bölünür |
| Kamera | 2 kare/s, yatay görüş açısı 65° |
| Model | YOLO26L, iki sınıf (insan, enkaz), yalnız Gazebo görüntüleriyle eğitildi |
| Çıkarım | GPU, FP32, batch 1, güven eşiği 0,25; iki modda aynı ağırlık ve ayarlar |
| Ağ | 25 Mbit/s kapasite sınırlayıcı (`tc`), ortak kuyruk |
| Sahneler | 30 test sahnesi, her birinde 15 insan + 15 enkaz hedefi |
| Eşleştirme | Doğru sınıf ve ≤ 5 m yatay konum hatası |
| İstatistik | Sahne düzeyinde %95 bootstrap, 10.000 yeniden örnekleme |

## Sınırlar

- Model yalnız Gazebo görüntüleriyle eğitildi ve sentetik sahnelerde sınandı. Tespit sonuçları gerçek görüntülere genellenemez.
- Ağ yalnız bir kapasite sınırı olarak emüle edildi. Kablosuz ortamdaki paket kaybı, gecikme değişkenliği ve menzil modellenmedi.
- Bütün sistem tek bilgisayarda çalıştı. Üç İHA'nın çıkarımı ve yer istasyonu aynı GPU'yu paylaştı. Bu, gerçek İHA'lardaki ayrık gömülü işlemcileri temsil etmez.
- Sonuçlar bu simülasyona özgüdür. Operasyonel yeterlilik iddiası kurulmaz.

Analiz betikleri: [`analiz/`](../analiz/). Koşu verileri depoda yer almaz.
