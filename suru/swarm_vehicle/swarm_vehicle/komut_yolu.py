"""Komut yolu iskeleti: yer istasyonundan gelen komutları İHA tarafında denetler. Saf mantıktır, ROS'a bağlı değildir.

Komutlar İHA kimliği, sıra numarası ve onay durumu taşır. Komut türleri tanımlı değildir.
Bu yüzden yol uçtan uca kurulur ama yeni bir komut türü uydurulmaz ve PX4'e hiçbir şey yazılmaz.
Denetimi geçen komut da `ACK_REJECTED` ile yanıtlanır (neden: komut türü tanımlı değil).

Denetim sırası:
  1. Komut başka bir İHA'ya aitse reddedilir.
  2. Sıra numarası bu İHA'da görülen en büyük sıra numarasından büyük değilse (tekrar ya da geriye gitme) reddedilir.
  3. Aksi halde komut türü tanımsız olduğu için reddedilir.
"""
ACK_PENDING, ACK_ACCEPTED, ACK_REJECTED = 1, 2, 3

NEDEN_YANLIS_ARAC = "yanlis_arac"
NEDEN_TEKRAR_SIRA = "tekrar_ya_da_geriye_sira"
NEDEN_TUR_TANIMSIZ = "komut_turu_tanimli_degil"


def denetle(arac_kimligi, vehicle_id, sequence, son_sira):
    """(ack_state, neden, yeni_son_sira) döndürür. Kabul edilebilecek bir komut türü olmadığından ack_state her zaman
    ACK_REJECTED'dır."""
    if int(vehicle_id) != int(arac_kimligi):
        return ACK_REJECTED, NEDEN_YANLIS_ARAC, son_sira
    if son_sira is not None and int(sequence) <= son_sira:
        return ACK_REJECTED, NEDEN_TEKRAR_SIRA, son_sira
    return ACK_REJECTED, NEDEN_TUR_TANIMSIZ, int(sequence)
