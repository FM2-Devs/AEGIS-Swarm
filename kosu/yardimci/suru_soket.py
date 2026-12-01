#!/usr/bin/env python3
"""Sürü adresli (SWARM_NET) soket süzgeci: `ss -tuanpH` satırlarını ayrıştırır, sürü ağına ait adresleri tanır.
Yalnız okur, yalnız standart kitaplığı kullanır."""
import ipaddress
import re

_SATIR = re.compile(r'^([A-Z][A-Z0-9_]*)="([^"]*)"')
_PID = re.compile(r"pid=(\d+)")


def env_oku(yol):
    """KEY=\"değer\" satırlarını okuyup sözlük döndürür (deney.env biçimi)."""
    d = {}
    with open(yol, encoding="utf-8") as f:
        for s in f:
            m = _SATIR.match(s.strip())
            if m:
                d[m.group(1)] = m.group(2)
    return d


def adres_ayir(metin):
    """ss adres alanını (adres, port) çiftine çevirir.
    Örnek biçimler: '[::1]:46680', '127.0.0.53%lo:53', '0.0.0.0:10317', '*:68'."""
    a, _, p = metin.rpartition(":")
    a = a.strip("[]").split("%", 1)[0]
    if a == "*":
        a = "0.0.0.0"
    # IPv4 eşlemeli IPv6 adresi (::ffff:127.0.0.1, ikili yığın soketi) IPv4 olarak sınıflanır.
    try:
        m = ipaddress.ip_address(a)
        if m.version == 6 and m.ipv4_mapped is not None:
            a = str(m.ipv4_mapped)
    except ValueError:
        pass
    try:
        port = int(p)
    except ValueError:
        port = None
    return a, port


def ss_ayristir(satirlar):
    """ss -tuanpH satırlarını [{proto, durum, yerel, yport, uzak, uport, pidler, ham}] listesine çevirir."""
    out = []
    for s in satirlar:
        p = s.split()
        if len(p) < 6 or p[0] not in ("tcp", "udp"):
            continue
        ya, yp = adres_ayir(p[4])
        ua, up = adres_ayir(p[5])
        out.append({"proto": p[0], "durum": p[1], "yerel": ya, "yport": yp, "uzak": ua, "uport": up,
                    "pidler": sorted({int(x) for x in _PID.findall(" ".join(p[6:]))}), "ham": s.strip()})
    return out


class Ag:
    """SWARM_NET ağını tutar ve bir adresin sürü ağında olup olmadığını söyler."""

    def __init__(self, ham):
        self.ag = ipaddress.ip_network(ham["SWARM_NET"])

    def suru_mu(self, a):
        try:
            return ipaddress.ip_address(a) in self.ag
        except ValueError:
            return False
