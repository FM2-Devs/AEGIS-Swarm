# Tek tespit (kare sonucundaki tespit listesinin öğesi): sınıf, güven puanı, görüntü kutusu, tahmini konum ve "aday"
# durumu.

uint8 CLASS_HUMAN=0         # insan (sıra, MODEL_SINIFLAR ayarındaki "insan enkaz" sırasıyla aynıdır)
uint8 CLASS_DEBRIS=1        # enkaz yığını

uint8 class_id              # CLASS_HUMAN | CLASS_DEBRIS
float32 confidence          # güven puanı [0, 1] (çıkarım güven eşiği 0,25 üstü)

# Görüntü kutusu: piksel koordinatı, orijin sol üst köşe, x sağa y aşağı (xyxy biçimi)
float32 box_x_min
float32 box_y_min
float32 box_x_max
float32 box_y_max

# Tahmini konum: kutu merkezinden çıkan ışının düz zeminle kesişimi, yerel ENU (m). Geçerli kesişim ya da geçerli poz
# yoksa konumsuzdur (has_position = false). Konumsuz tespit konumsal birleştirmeye alınmaz.
bool has_position
float64 east
float64 north

# "Aday" durumu. Aday, sağlık ya da canlılık onayı değildir. Hedef birleştirmede bir birleştirme adayı olduğunu
# gösterir.
bool candidate
