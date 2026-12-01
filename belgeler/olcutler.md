# Ölçütler

Bu belge, deneyde iki mimarinin (uçta ve merkezi) hangi ölçütlerle, nasıl ölçülüp karşılaştırıldığını tanımlar. Sonuç sayıları burada yoktur. Bunlar [`sonuclar/sonuc_raporu.md`](../sonuclar/sonuc_raporu.md) dosyasındadır. Bütün ayarlar [`yapilandirma/deney.env`](../yapilandirma/deney.env) dosyasından okunur ve deney boyunca sabittir. Değerler veri toplanmadan önce kilitlendi, sonuçlara bakılarak değiştirilmedi.

## Ölçüm penceresi

Her koşu, yer istasyonunun iki yayım anı arasında ölçülür. Anlar monotonik saatle (`CLOCK_MONOTONIC`) kaydedilir.

- **t0:** tarama başlatma iletisinin (`/swarm/scan_start`) yayımlandığı an. Kalkış ve ilk rota noktasına gidiş t0'dan önce biter.
- **t1:** COMPLETE iletisinin yayımlandığı an. Üç koşul sağlanınca yayımlanır: her İHA tarama bitişini bildirmiştir, her İHA'nın beklenen her karesi için bir sonuç (tespit var, tespit yok, kare alınamadı ya da işlem hatası) vardır ve nihai hedef birleştirmesi bitmiştir.

Kayıtlar: `kayit/yer_istasyonu_gorev.jsonl` (t0, t1), `kayit/sayac_kaydi.json` (sınırlayıcı bayt sayacı), `kayit/gazebo_damga.jsonl` (kare üretim anları), `kayit/yer_istasyonu_kare.jsonl` (kare sonuçlarının yer istasyonunda kullanılabilir olduğu anlar). Koşu bitince [`kosu/yardimci/kosu_olcum.py`](../kosu/yardimci/kosu_olcum.py) bu kayıtlardan koşu başına `kosu_olcum.json` özetini yazar. İki mod aynı işlevi kullanır.

## Ölçütler

| Ölçüt | Tanım | Birim | Nasıl ölçülür | İyi yön |
|---|---|---|---|---|
| **D**, toplam ağ veri yükü | t0–t1 arasında ortak ağdan geçen bayt | MB (10⁶ bayt) | Sınırlayıcının gönderilmiş bayt sayacı t0'dan hemen önce ve t1'den hemen önce okunur, fark alınır | küçük |
| **B**, ortalama ağ trafik hızı | B = 8 × D / T | Mbit/s | D ve T'den hesaplanır | küçük |
| **T**, toplam görev süresi | T = t1 − t0 | s | t0 ve t1 yayım anlarının monotonik farkı | küçük |
| **L**, uçtan uca tepki süresi | L = t_kullanılabilir − t_üretim, kare başına | s | Koşu başına ortanca ve 95. yüzdelik | küçük |
| **R**, hedef tespit oranı | R = 100 × TP / N | % | Nihai hedef raporu gerçek hedef listesiyle eşleştirilir | büyük |

Açıklamalar:

- **D** ölçülen ağın bütün trafiğini içerir: görüntüler ya da kare sonuçları, durum ve görev iletileri, DDS keşif duyuruları. COMPLETE iletisinin baytları D'ye girmez. t1 sayaç okuması COMPLETE'ten önce yapılır ve COMPLETE baytı ayrı bir ek ölçü olarak yazılır.
- **L** için üretim anı, karenin Gazebo'da üretildiği andır. Kullanılabilir an, uçta modda kare sonucunun yer istasyonuna ulaştığı, merkezi modda yer istasyonundaki çıkarım sonucunun kabul edildiği andır. İki an İHA ve kare numarasıyla eşlenir. L'ye yalnız "tespit var" ve "tespit yok" kareleri girer. Kare alınamadı ve işlem hatası L'ye girmez, gecikmeleri sıfır yazılmaz. Yüzdelikler doğrusal ara değerle hesaplanır (numpy varsayılanı).
- **R** görev (koşu) düzeyindedir: N, sahnedeki gerçek hedef sayısıdır (15 insan + 15 enkaz, N = 30). R ayrıca sınıf başına (insan, enkaz) verilir.

## Precision (kesinlik), yanlış pozitif ve ek ölçüler

- **TP:** bir nihai raporla eşleşen gerçek hedef sayısı. **FP:** hiçbir gerçek hedefle eşleşmeyen nihai rapor sayısı. Aynı hedefin fazladan raporları ve konumsuz raporlar FP'dir. **FN:** eşleşmeyen gerçek hedef sayısı.
- **Precision** = TP / (TP + FP), koşu düzeyinde. TP + FP = 0 ise tanımsızdır, sıfır yazılmaz.
- Precision ve FP için karar kuralı yoktur. Bu değerler karar tablosunun yanında verilir.
- **Ek ölçüler** (karar kuralına girmez, `kosu_olcum.json` ve [`analiz/inceleme/ek_olcum_inceleme.py`](../analiz/inceleme/ek_olcum_inceleme.py)):
  - RTF: t0–t1 penceresinde simülasyon saati farkının monotonik saat farkına oranı.
  - Kare sayıları: beklenen kare (her İHA'nın tarama aralığındaki kare numaraları), tespit var, tespit yok, kare alınamadı, işlem hatası, geç gelen kare.
  - Hazırlık süresi: ilk görev atamasından t0'a kadar geçen süre.
  - Konum hatası: eşleşen raporun gerçek hedefe yatay uzaklığı.
  - Rota sapması: geçerli pozlu her görev karesinde İHA'nın planlı rotaya yatay uzaklığı ve irtifa sapması.
  - COMPLETE baytı ve çıkarım işçisi başına GPU kaynak kaydı.

## Hedef birleştirme ve eşleştirme

**Birleştirme** (yer istasyonunda, t1'den önce; [`suru/swarm_gcs/swarm_gcs/hedef_birlestirme.py`](../suru/swarm_gcs/swarm_gcs/hedef_birlestirme.py)). Kare kare gelen tespitler simülasyon damgası, İHA ve kare numarası sırasıyla işlenir. Aynı sınıftan bir tespit, bir adayın ilk konumuna yatayda en çok `BIRLESTIRME_ARALIK_M` = 2,5 m uzaktaysa o adaya eklenir, değilse yeni aday açılır. Birden çok aday uygunsa en yakını seçilir. Adayın nihai konumu, en yüksek güvenli tespitinin konumudur. Konumsuz tespit ayrı bir rapor olur. İki mod aynı işlevi kullanır.

**Eşleştirme** (değerlendirmede; [`analiz/degerlendirme/eslestirme.py`](../analiz/degerlendirme/eslestirme.py)). Bir nihai rapor ile bir gerçek hedef, yalnız sınıfları aynıysa ve yatay uzaklıkları en çok `DEGERLENDIRME_ESLESME_ESIK_M` = 5 m ise eşleşebilir (sınır dahil). Sınıf başına Macar algoritmasıyla bire bir atama yapılır. Önce eşleşme sayısı en yüksek tutulur, eşitlikte toplam uzaklık en aza indirilir. Her hedef en çok bir raporla, her rapor en çok bir hedefle eşleşir. Gerçek hedef kimliği atamada kullanılmaz.

## Karşılaştırma ve güven aralığı

Aynı sahnenin iki modu **eşleştirilmiş bir çift**tir. Ölçütler önce sahne başına karşılaştırılır:

- D, B, T için yüzde iyileşme: I = 100 × (X(merkezi) − X(uçta)) / X(merkezi).
- L için fark (saniye): ortanca(merkezi) − ortanca(uçta) ve p95(merkezi) − p95(uçta). L için yüzde iyileşme hesaplanmaz.
- R için fark (puan): R(uçta) − R(merkezi).

Pozitif iyileşme ve pozitif L farkı uçta mod lehinedir. Tahmin, sahne başına değerlerin aritmetik ortalamasıdır ([`analiz/degerlendirme/iyilesme_analiz.py`](../analiz/degerlendirme/iyilesme_analiz.py), [`analiz/degerlendirme/eslestirme_analiz.py`](../analiz/degerlendirme/eslestirme_analiz.py)).

**Bootstrap (yeniden örnekleme) %95 güven aralığı** ([`analiz/degerlendirme/bootstrap_ga.py`](../analiz/degerlendirme/bootstrap_ga.py)):

- Yeniden örnekleme birimi **sahnedir**. 30 sahne yerine koyarak çekilir. Bir sahnenin uçta ve merkezi değeri birlikte seçilir, eşleştirme bozulmaz.
- Yeniden örnekleme sayısı `BOOTSTRAP_YENIDEN_ORNEKLEME` = 10.000, tohum `BOOTSTRAP_TOHUM` = 20261114. Her ölçüt aynı tohumla başlayan ayrı bir üreteç kullanır.
- Aralık, bootstrap ortalamalarının 2,5. ve 97,5. yüzdelikleridir (percentile bootstrap).
- Aynı yöntem precision ve FP gibi tablo sütunlarına da uygulanır.

## Karar kuralı

[`analiz/degerlendirme/karar_kurali.py`](../analiz/degerlendirme/karar_kurali.py) kuralı her ölçüte ayrı ayrı uygular. Tek bir ortak başarı kararı ve ortak p-değeri yoktur.

| Ölçüt | Güven aralığı | Karar |
|---|---|---|
| D, B, T, L ortanca, L p95 | tamamen 0'ın üstünde | uçta mod lehine fark gösterildi |
| | 0'ı içeriyor | fark gösterilemedi (eşdeğerlik anlamına gelmez) |
| | tamamen 0'ın altında | merkezi mod lehine fark gösterildi |
| R farkı | alt sınır > e | uçta mod tespitte merkezi moddan belirgin biçimde geride değil |
| | üst sınır < e | uçta mod tespitte merkezi moddan belirgin biçimde geride |
| | ikisi de değil | geride olmadığı gösterilemedi |

R eşiği e, sahne başına 2 hedeflik farktır: e = −100 × `KARAR_R_ESIK_HEDEF` / N = −100 × 2 / 30 ≈ −6,67 puan. Sınıra tam eşit güven aralığı o değeri içerir sayılır. "Geride değil" sonucu operasyonel yeterlilik anlamına gelmez. Mutlak R ayrıca raporlanır.

## Çıkarım ve ağ ayarları

| Ayar | Değer | Anahtar |
|---|---|---|
| Güven eşiği | 0,25 | `INF_CONF` |
| NMS | kapalı (`nms=False`) | `INF_NMS` |
| En çok tespit | 300 | `INF_MAX_DET` |
| Giriş boyutu | 640 piksel | `INF_IMGSZ` |
| Batch | 1 | `INF_BATCH` |
| Sayısal duyarlılık | FP32 | `INF_PRECISION` |
| Ortak ağ kapasitesi | 25 Mbit/s, bütün sürü ağı tek sınırı paylaşır | `LINK_RATE_MBIT` |
| Sınırlayıcı kuyruğu | 4 MiB, FIFO | `LINK_QUEUE_BYTES` |
| Kare hızı | 2 kare/s | `CAM_RATE_HZ` |

İki mod aynı model ağırlığını ve aynı çıkarım ayarlarını kullanır. Tek fark çıkarımın yeridir.

## Zaman aşımı H

H, iki mod için ortak olan toplam görev süresi sınırıdır: `ZAMAN_ASIMI_H_SN` = 1.140 s. H, 60 koşudan önce, nihai yapılandırmayla yapılan pilot koşulara dayanarak hesaplandı:

H = 60 × ⌈2 × max(Tp, Sp + 8 × Dp / C) / 60⌉

- Tp: pilotlarda gözlenen en büyük T (349,162 s).
- Sp: t0'dan son İHA'nın tarama bitişine kadar gözlenen en büyük süre (192,275 s).
- Dp: pilotlarda ölçülen en büyük D (1.090,850 MB). C: ağ kapasitesi (25 Mbit/s).

Baskın kol Sp + 8 × Dp / C = 541,347 s, iki katı 1.082,695 s, dakikaya yukarı yuvarlanınca H = 1.140 s olur. H, yer istasyonunda t0'ın monotonik anından sayılır. T, H'yi aşacaksa COMPLETE yayımlanmaz ve koşu "tamamlanamadı" kaydedilir (T = H aşım değildir). Tamamlanamayan koşu dışlanmaz. Süresi en az H olarak sağdan sansürlü gösterilir, o ana kadarki baytlar kısmi trafik olarak tutulur ([`analiz/degerlendirme/sansurlu_kosu.py`](../analiz/degerlendirme/sansurlu_kosu.py)). Bu koşunun çifti ortalamaya katılmaz. Bir koşu bile tamamlanamazsa kararlar yalnız tamamlanan çiftlerle sınırlı koşullu sonuç olarak verilir.

> Bu bir simülasyon deneyidir. Ölçütler simülasyon ve emüle edilen ağ koşullarında tanımlıdır, operasyonel yeterlilik anlamına gelmez.
