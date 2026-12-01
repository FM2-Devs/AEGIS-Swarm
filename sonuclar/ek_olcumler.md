# Ek ölçüler

Bu not, 30 test sahnesi × 2 mod = 60 koşunun (29 Kasım 2026) ek ölçülerini özetler: gerçek zaman faktörü, kare sayısı, rota sapması, konum hatası, yanlış pozitifler, kaçırılan hedef, COMPLETE iletisinin bayt sayısı ve hazırlık süresi. Not yalnız ölçer ve gösterir. Karar üretmez. Karar tablosu [`tablolar/istatistik/karar.md`](tablolar/istatistik/karar.md) dosyasındadır.

Koşu ve sahne düzeyindeki tablolar [`tablolar/ek_olcumler/`](tablolar/ek_olcumler/) altındadır. Üreten betik: [`analiz/inceleme/ek_olcum_inceleme.py`](../analiz/inceleme/ek_olcum_inceleme.py).

> Bu bir simülasyon deneyidir. Sonuçlar gerçek uçuş ya da gömülü donanım için doğrulanmış değildir.

## 1. Gerçek zaman faktörü (RTF)

60 koşunun hepsinde RTF 1,00. Simülasyon, tarama süresince gerçek zamanla aynı hızda ilerledi. İki mod arasında fark yok. Tablo: [`kosu_ozet.md`](tablolar/ek_olcumler/kosu_ozet.md).

## 2. Kare sayısı

Görev karelerinin hepsi sonuç üretti. İki modda da sonuç oranı 1,00, kare alınamadı oranı 0,00. İşlem hatası ve geç gelen kare yok. Beklenen kare sayısı koşu başına 1.146–1.151 (ortalama uçta 1.148,2, merkezi 1.148,4).

Aynı sahnenin iki modu arasında beklenen kare sayısı 11 sahnede aynı, 19 sahnede en çok 3 kare farklı. Farkın yönü sabit değil: 8 sahnede uçta, 11 sahnede merkezi mod fazla. En büyük fark, koşunun kare sayısının yaklaşık %0,26'sıdır. İki modda tarama aynı rotada ve aynı hızda yapılır. Farkın nedeni incelenmedi. Sahne sahne döküm: [`kare_farki.md`](tablolar/ek_olcumler/kare_farki.md).

## 3. Rota sapması

Her görev karesinde İHA'nın yatay konumunun kendi planlı rota çizgisine en kısa uzaklığı ve 30 m irtifadan sapması ölçüldü. Konum, PX4'ün kendi poz tahminidir. Dış bir gerçek konum kaynağı değildir. Pozu eksik görev karesi yok. İki modun rota izlemesi birbirine yakın.

| | Uçta | Merkezi |
|---|---|---|
| Araç başına görev karesi (ortalama) | 382,7 | 382,8 |
| Yatay sapma, ortanca | 0,36 m | 0,36 m |
| Yatay sapma, p95 | 0,86 m | 0,87 m |
| Yatay sapma, en büyük | 1,32 m | 1,50 m |
| İrtifa sapması, en büyük | 0,15 m | 0,15 m |

Ortanca ve p95, koşu × İHA değerlerinin ortalamasıdır (mod başına 90 satır). Tablolar: [`rota_ozet.md`](tablolar/ek_olcumler/rota_ozet.md), [`rota.md`](tablolar/ek_olcumler/rota.md).

## 4. Konum hatası

Doğru eşleşen raporların (TP) hedef merkezine yatay uzaklığı ölçüldü. Eşleşme eşiği 5 m olduğundan değerler en çok 5 m olabilir.

| | Uçta | Merkezi |
|---|---|---|
| Koşu ortalamalarının ortalaması | 0,80 m | 0,84 m |
| Koşu ortancalarının ortalaması | 0,73 m | 0,75 m |
| Koşu içi en büyük değer | 2,62 m | 4,86 m |

Merkezi moddaki 4,86 m tek bir koşuya aittir (S-TEST-0006). Öteki koşularda en büyük değer 3,02 m'dir. Uçta koşu içi en büyük değer 1,29–2,62 m arasındadır. Koşu düzeyi değerler: [`kosu.md`](tablolar/ek_olcumler/kosu.md).

## 5. Yanlış pozitifler

Yanlış pozitiflerin (FP) çoğu, gerçek bir hedefin fazladan raporudur. Büyük bir enkaz hedefi (çökmüş yapı, yaklaşık 8–9 m) birden çok ayrı tespit üretir. 2,5 m'lik birleştirme aralığı bunları tek raporda toplamaz, 5 m'lik eşleşme ise yalnız birini doğru sayar. Düşük precision (kesinlik) değeri (yaklaşık 0,38) büyük ölçüde bundan kaynaklanır ve iki modda benzerdir. Birleştirme aralığı ve eşleşme eşiği deneyden önce sabitlendi, sonuçlara bakılarak değiştirilmedi.

| FP sınıfı | Uçta | Merkezi |
|---|---|---|
| Aynı sınıftan bir hedefin 5 m içinde (fazladan rapor) | 1.191 (%82) | 1.220 (%81) |
| Yalnız öteki sınıftan bir hedefin 5 m içinde | 0 | 0 |
| Her hedefe 5 m'den uzak; aynı sınıftan en yakın hedef 5–10 m | 65 | 95 |
| Her hedefe 5 m'den uzak; 10–15 m | 6 | 6 |
| Her hedefe 5 m'den uzak; 15 m'den fazla | 195 | 186 |
| Konumsuz rapor | 0 | 0 |
| Toplam | 1.457 | 1.507 |

- **Hedef başına rapor:** 450 enkaz hedefinin hiçbirinde tek rapor yok, çoğunda 3–4 rapor var. 450 insan hedefinin uçta 428'inde, merkezi modda 423'ünde tek rapor var. Tablo: [`aday.md`](tablolar/ek_olcumler/aday.md).
- **İki hedefin tek rapora birleşmesi:** test sahnelerinde en yakın iki hedef arası 10,14–19,99 m, yani birleştirme aralığının en az 4 katı. Böyle bir birleşmenin izi görülmedi. Tablo: [`hedef_arasi.md`](tablolar/ek_olcumler/hedef_arasi.md).
- **Sınır:** sınıflamada yalnız hedef merkezleri kullanıldı. Arka plan nesneleri (bina, yol, moloz) hesaba katılmadı. Büyük bir enkazın merkezinden 5 m'den fazla uzaktaki kısmına düşen fazladan raporlar "uzak" sınıflarına girer. Bu yüzden fazladan rapor payı bir alt sınırdır.

Tablo: [`fp_sinif.md`](tablolar/ek_olcumler/fp_sinif.md). Precision değerleri: [`tablolar/tespit/eslestirme_ozet.md`](tablolar/tespit/eslestirme_ozet.md).

## 6. Kaçırılan hedef

60 koşuda yalnız bir hedef kaçırıldı: S-TEST-0025'te H08 (insan, ENU 55,37; 31,02), iki modda da. Hedefe en yakın insan raporu uçta 24,01 m, merkezi modda 51,59 m uzakta. Yani bu bir konum hatası değil, hedefin hiç tespit edilmemesidir. Hedef, İHA 3'ün şerit eksenine 13,74 m uzakta, kamera izinin kenar bölgesindedir (izin yarı genişliği 19,11 m). Hedef bölge sınırına (x = 50 m) yakındır ve İHA 2'nin izi bu noktaya ulaşmaz (24,48 m). Neden tespit edilmediği incelenmedi. Tablo: [`fn.md`](tablolar/ek_olcumler/fn.md).

## 7. COMPLETE iletisinin bayt sayısı

İHA'ların görev sonunda gönderdiği COMPLETE iletisinin bayt sayısı ayrı bir ek ölçüdür. Veri yükü, trafik hızı, görev süresi ve tepki süresi hesabına girmez. Olağan değer merkezi modda 12.522, uçta 13.968 bayttır. Altı koşuda farklı çıktı:

| Sahne | Mod | Bayt | COMPLETE sonrası paket | Bekleyen talep |
|---|---|---|---|---|
| S-TEST-0014 | merkezi | 12.390 | 67 | 0 |
| S-TEST-0018 | merkezi | 10.958 | 55 | 8 |
| S-TEST-0020 | merkezi | 12.390 | 67 | 0 |
| S-TEST-0023 | uçta | 55.408 | 152 | 0 |
| S-TEST-0026 | uçta | 55.408 | 152 | 0 |
| S-TEST-0029 | merkezi | 12.390 | 67 | 0 |

Sapan değerler birkaç sabit değerde toplanır. S-TEST-0018'de okuma anında ağ sınırlayıcısında 8 paket bekliyordu. Ötekilerin nedeni bilinmiyor. Bu koşularda öteki ölçüler olağan aralıkta ve sayaçlar tutarlı. Koşular dışlanmadı, değerler düzeltilmedi.

## 8. Hazırlık süresi

İlk görev atamasından tarama başlangıcına kadar geçen süre (kalkış ve ilk noktaya gidiş) uçta ortalama 68,7 s (67,8–72,8), merkezi modda 69,1 s (66,9–78,4). Bu süre görev süresine dahil değildir.

## Özet

- RTF, kare akışı, rota izleme ve konum hatası iki modda birbirine yakın. Ek ölçüler, karar tablosundaki farkların bu ölçülerdeki bir bozulmadan kaynaklandığına işaret etmiyor.
- Düşük precision'ın ana kaynağı, büyük enkaz hedeflerinin fazladan raporlarıdır. Bu durum iki modda benzer.

**Açık kalanlar** (ölçüldü, nedeni incelenmedi):

- COMPLETE iletisi bayt sayısındaki sapmalar
- Merkezi moddaki 4,86 m'lik konum hatası (S-TEST-0006)
- S-TEST-0025'teki H08'in tespit edilmemesi
- İki mod arasındaki küçük kare sayısı farkı
