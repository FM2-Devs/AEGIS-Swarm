# Tarama bitişi: her İHA rotasının son noktasına ulaşınca paylaşır ve WAIT durumuna geçer. Kare numaralandırma: ızgara
# yolunda n = 2 * t_sim olur, bildirimde n_ilk ve n_son taşınır. Yedek yolda (damgalar doğrulanmazsa) alıcı numarası k
# kullanılır, bildirimde t_s, t_b ve k_son taşınır. Her yolda yalnız ilgili alanlar anlamlıdır, kullanılmayan alanlar
# 0'dır.

uint8 NUMBERING_UNKNOWN=0   # varsayılan: ayarlanmamış (geçerli değildir)
uint8 NUMBERING_GRID=1      # ızgara yolu: n = 2 * t_sim
uint8 NUMBERING_FALLBACK=2  # yedek yol: alıcının kesintisiz numarası k

string mission_id           # ortak görev kimliği
uint8 vehicle_id            # bildirimi yapan İHA (1, 2, 3)
uint8 numbering_mode        # NUMBERING_GRID | NUMBERING_FALLBACK

# Izgara yolu
int64 n_first               # n_ilk = ceil(2 * t_s): ilk görev karesi numarası
int64 n_last                # n_son = floor(2 * t_b): son görev karesi numarası

# Yedek yol
builtin_interfaces/Time t_s # tarama başlatma mesajının alındığı simülasyon saati
builtin_interfaces/Time t_b # tarama bitişinin simülasyon zamanı
int64 k_last                # k_son: son alıcı numarası
