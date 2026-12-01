"""Görev olay kaydı yazıcısı: koşu olaylarını `kayit/yer_istasyonu_gorev.jsonl` dosyasına (`tur: "gorev_olay"`) satır
satır yazar.

Olay adı ve alan adları yazmadan önce denetlenir. `mono_ns` kendi kilidi altında üretilir ve geriye gitmez.
`sim_ns` bilinmiyorsa null yazılır. Dosya yolu verilmezse kayıt yalnız bellekte tutulur, bu hata sayılmaz.
"""
import json
import threading
import time

OLAYLAR = ("gorev_atandi", "hazir", "eslesme", "t0", "tarama_bitisi", "son_sonuc", "t1", "tamamlandi", "zaman_asimi", "birlestirme_tamam", "yok_sayildi", "hata")
IZINLI = ("arac_kimligi", "mission_id", "n_ilk", "n_son", "t_s_ns", "t_b_ns", "yayimci", "t1_eksi_son_bitis_ns", "rapor_sayisi", "konumsuz_rapor_sayisi", "girdi_tespit_sayisi", "sure_ms", "neden", "ayrinti")


class GorevKaydi:
    def __init__(self, yol):
        self.yol, self._k, self._son_mono = yol, threading.Lock(), 0
        self.satirlar = []                       # bellekteki kopya

    def yaz(self, olay, sim_ns=None, mono_ns=None, **kv):
        if olay not in OLAYLAR:
            raise ValueError(f"bilinmeyen görev olayı: {olay!r}")
        for k in kv:
            if k not in IZINLI:
                raise ValueError(f"görev olayında izinsiz alan: {k!r}")
        with self._k:
            mono = int(mono_ns) if mono_ns is not None else time.monotonic_ns()
            mono = max(mono, self._son_mono)     # kayıt sırası zamanla birlikte artar
            self._son_mono = mono
            d = {"surum": 1, "tur": "gorev_olay", "olay": olay, "mono_ns": mono, "sim_ns": None if sim_ns is None else int(sim_ns), **kv}
            self.satirlar.append(d)
            if self.yol:
                with open(self.yol, "a", encoding="utf-8") as f:
                    f.write(json.dumps(d, ensure_ascii=False) + "\n")
        return d
