# Tarama başlatma: yer istasyonundaki görev koordinatörü (/gcs/mission_coordinator) üç İHA'nın hazır bildirimini
# (VehicleState.STATE_BARIYER_BEKLE) aldıktan sonra başlangıç bariyerini açar ve bu mesajı yayımlar. Yayımlama anı
# t0'dır. İHA bu mesajı almadan taramaya başlamaz. Mesajı aldığı andaki simülasyon saatini t_s olarak kendisi kaydeder
# (n_ilk = ceil(2 * t_s)). Bu mesajda t_s taşınmaz.

string mission_id           # ortak görev kimliği
