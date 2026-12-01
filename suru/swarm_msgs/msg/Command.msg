# Komut: yer istasyonundan İHA'nın komut konusuna ve px4_adapter'a iletilir. Komut İHA kimliği, sıra numarası ve onay
# durumu taşır. Komut türü ve parametresi tanımlı değildir, bu mesajda bu alanlar yoktur.

uint8 ACK_UNKNOWN=0         # varsayılan: ayarlanmamış (geçerli değildir)
uint8 ACK_PENDING=1         # gönderildi, onay bekleniyor
uint8 ACK_ACCEPTED=2        # kabul edildi
uint8 ACK_REJECTED=3        # reddedildi

uint8 vehicle_id            # komutun gideceği İHA (1, 2, 3)
uint32 sequence             # komut sıra numarası
uint8 ack_state             # onay durumu: ACK_*
