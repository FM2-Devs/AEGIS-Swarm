# İHA durumu: her İHA görev durumunu 2 Hz ile ortak durum konusuna yayımlar. Diğer iki İHA ve yer istasyonu alıp
# kaydeder. Zaman: simülasyon zamanı builtin_interfaces/Time olarak taşınır (saniye + nanosaniye).

# Durum makinesi durumları. Adlar ASCII'dir. "Hazır bildirimi": İHA başlangıç konumunda hazır olduğunda BARIYER_BEKLE
# durumuna geçer ve bunu bu mesajla yayımlar (ayrı bir hazır mesajı yoktur). Görev koordinatörü üç İHA'nın BARIYER_BEKLE
# durumunu alınca bariyeri açar ve tarama başlatma mesajını yayımlar.
uint8 STATE_UNKNOWN=0        # varsayılan: ayarlanmamış (geçerli bir durum değildir)
uint8 STATE_HAZIR=1          # kalkıştan önce rota PX4'e görev olarak yüklü, başlangıç konumuna hazırlanıyor
uint8 STATE_BARIYER_BEKLE=2  # başlangıç konumunda hazır olduğunu bildirdi, başlangıç bariyerini (tarama başlatma mesajını) bekliyor
uint8 STATE_TARAMA=3         # tarama başlatma mesajı alındı, px4_adapter görevi başlattı, rota izleniyor
uint8 STATE_WAIT=4           # rota bitti, tarama bitişi bildirildi, yalnız ortak COMPLETE ile çıkılır
uint8 STATE_TAMAMLANDI=5     # ortak COMPLETE alındı

uint8 vehicle_id           # İHA kimliği (1, 2, 3, ad alanı /uav_N ve PX4 MAV_SYS_ID ile aynı)
uint8 state                # yukarıdaki STATE_* değerlerinden biri
builtin_interfaces/Time sim_stamp   # durumun yayımlandığı simülasyon zamanı
uint32 mission_item_current # görev (mission) ilerlemesi: o an hedeflenen görev öğesi
uint32 mission_item_total   # görev öğesi sayısı, son noktaya ulaşınca tarama bitişi bildirilir
int64 last_frame_number     # son işlenen ya da numaralanan görev karesi numarası, yoksa -1 (yedek yolda alıcı numarası k)
