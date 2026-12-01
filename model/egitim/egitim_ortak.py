#!/usr/bin/env python3
"""Eğitim betiklerinin ortak parçaları: ekran kartı sorgusu, DataLoader işçi sayısı, gizlilik durumu, süreç izleyicisi
ve doğrulayıcı başlık kaydı.

Eğitim betiği (model/egitim/egitim.py) bu modülü kullanır. Modül yalnız standart kitaplıkla içe aktarılır.
psutil ve ultralytics yalnız ilgili işlev çağrılınca yüklenir.
"""
import os
import subprocess
import sys
import time


def nvsmi(sorgu, uygulama=False):
    """nvidia-smi sorgusu (csv, başlıksız, birimsiz). uygulama=True ise süreç başına sorgulanır
    (--query-compute-apps)."""
    ana = "--query-compute-apps=" if uygulama else "--query-gpu="
    return subprocess.run(["nvidia-smi", ana + sorgu, "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout.strip()


def calisma_isci(maks, kok=None):
    """DataLoader işçi sayısı: üst sınır ile fiziksel çekirdek sayısının küçüğü. Çekirdek sayısı çalışma anında
    .generated/hardware.env dosyasından okunur."""
    kok = kok or os.environ.get("ROOT_DIR", os.getcwd())
    cek = None
    try:
        with open(os.path.join(kok, ".generated", "hardware.env"), encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("HW_CPU_PHYSICAL_CORES="):
                    cek = int(ln.split("=", 1)[1].strip().strip('"'))
    except (OSError, ValueError):
        pass
    return min(maks, cek) if cek else min(maks, os.cpu_count() or 1)


def gizlilik_durumu():
    """Ultralytics'in çevrim dışı durumu: YOLO_OFFLINE, ONLINE, olay gönderimi ve ayar dosyasındaki sync.
    `sorun` True ise eğitim başlamaz."""
    import ultralytics.utils as U
    from ultralytics.utils.events import events
    d = {"yolo_offline": os.environ.get("YOLO_OFFLINE"), "ONLINE": bool(U.ONLINE), "olay_gonderimi_aktif": bool(events.enabled),
         "ultralytics_sync_ayari": bool(U.SETTINGS["sync"])}
    d["sorun"] = d["olay_gonderimi_aktif"] or d["ONLINE"]
    return d


class SurecIzleyici:
    """Ayrı bir izleme süreci (iş parçacığı değil) başlatır. Hedef sürecin nvidia-smi bellek kullanımı ile hedef ve
    çocuklarının loopback dışı ağ bağlantıları yoklanır, örnekler zaman damgalı bir dosyaya yazılır.
    Süreç olması gerekir, çünkü eğitim süreci DataLoader işçilerini fork eder. Aynı süreçte bir iş parçacığı nvidia-smi
    başlatırken fork olursa alt sürecin exec bildirim borusu işçiye miras kalır ve iş parçacığı işçi ölene dek
    (bir epoch boyunca) bekler. İzleme süreci fork etmeyen, tek iş parçacıklı bir süreçtir.

    sifirla() dönem başlangıcını işaretler (o andan sonraki örnekler sayılır). donem_tepe_mib, tepe_mib, uzak, yoklama,
    ornek, ag_yoklama ve son_hata değerleri dosyadan okunur."""

    def __init__(self, aralik_s=0.5, pid=None):
        import tempfile
        self.pid = pid or os.getpid()
        self.aralik_s = aralik_s
        self._klasor = tempfile.mkdtemp(prefix="egitim_izleyici_")
        self._dosya = os.path.join(self._klasor, "ornekler.txt")
        self._t0 = 0.0
        self._surec = None
        self._son = None            # durdur() sonrasında dondurulmuş okuma

    def basla(self):
        with open(os.devnull, "rb") as giris, open(os.path.join(self._klasor, "hata.txt"), "wb") as hata:
            self._surec = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "izle", str(self.pid), self._dosya, str(self.aralik_s)],
                                           stdin=giris, stdout=subprocess.DEVNULL, stderr=hata, close_fds=True)
        return self

    def sifirla(self):
        self._t0 = time.time()

    def durdur(self, bekle_s=3.0):
        import shutil
        if self._surec is not None and self._surec.poll() is None:
            self._surec.terminate()
            try:
                self._surec.wait(bekle_s)
            except subprocess.TimeoutExpired:
                self._surec.kill()
                self._surec.wait()
        self._son = self._oku()
        shutil.rmtree(self._klasor, ignore_errors=True)

    def _oku(self):
        if self._son is not None:
            return self._son
        d = {"ornek": [], "uzak": set(), "yoklama": 0, "ag_yoklama": 0, "son_hata": None}
        try:
            with open(self._dosya, encoding="utf-8") as f:
                for ln in f:
                    p = ln.split(" ", 2)
                    if p[0] == "G" and len(p) == 3:
                        d["yoklama"] += 1
                        if p[2].strip() != "-":
                            d["ornek"].append((float(p[1]), float(p[2])))
                    elif p[0] == "A":
                        d["ag_yoklama"] += 1
                    elif p[0] == "U" and len(p) == 3:
                        d["uzak"].add(p[2].strip())
                    elif p[0] == "H" and len(p) == 3:
                        d["son_hata"] = p[2].strip()
        except OSError:
            pass
        return d

    @property
    def tepe_mib(self):
        return max((m for _, m in self._oku()["ornek"]), default=0.0)

    @property
    def donem_tepe_mib(self):
        return max((m for t, m in self._oku()["ornek"] if t >= self._t0), default=0.0)

    @property
    def uzak(self):
        if self._son is None and not os.path.exists(self._dosya + ".uzak"):    # sık çağrıldığı için dosya okumadan hızlı yol
            return set()
        return self._oku()["uzak"]

    @property
    def yoklama(self):
        return self._oku()["yoklama"]

    @property
    def ornek(self):
        return len(self._oku()["ornek"])

    @property
    def ag_yoklama(self):
        return self._oku()["ag_yoklama"]

    @property
    def son_hata(self):
        return self._oku()["son_hata"]


def _izle(pid, dosya, aralik_s):
    """İzleme süreci döngüsü. Dosyaya şu satırlar yazılır:
    `G <zaman> <MiB|->` nvidia-smi yoklaması (süreç listede yoksa -), `A <zaman>` ağ taraması tamamlandı,
    `U <zaman> <ip:port>` loopback dışı bağlantı (ayrıca <dosya>.uzak oluşturulur), `H <zaman> <hata>` izleme hatası.
    Hedef süreç ölünce ya da SIGTERM alınca döngü çıkar."""
    import signal

    import psutil
    dur = []
    signal.signal(signal.SIGTERM, lambda *_: dur.append(1))
    try:
        hedef = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return 0
    gorulen = set()
    with open(dosya, "a", encoding="utf-8") as f:
        while not dur and hedef.is_running():
            t = time.time()
            try:
                mib = "-"
                for ln in nvsmi("pid,used_memory", uygulama=True).splitlines():
                    p, m = ln.split(",")
                    if int(p) == pid:
                        mib = str(float(m))
                f.write(f"G {t:.3f} {mib}\n")
            except Exception as e:  # izleme hata olsa da sürer
                f.write(f"H {t:.3f} nvidia-smi {type(e).__name__}: {str(e)[:200]}\n")
            try:
                for pr in [hedef] + hedef.children(recursive=True):
                    try:
                        for c in pr.net_connections(kind="inet"):
                            if c.raddr and c.raddr.ip not in ("127.0.0.1", "::1") and c.status not in ("LISTEN",):
                                u = f"{c.raddr.ip}:{c.raddr.port}"
                                if u not in gorulen:
                                    gorulen.add(u)
                                    f.write(f"U {t:.3f} {u}\n")
                                    open(dosya + ".uzak", "w").close()
                    except (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied):   # kısa ömürlü çocuk süreç (örneğin nvidia-smi)
                        pass
                f.write(f"A {t:.3f}\n")
            except Exception as e:  # izleme hata olsa da sürer
                f.write(f"H {t:.3f} ağ {type(e).__name__}: {str(e)[:200]}\n")
            f.flush()
            time.sleep(max(0.0, aralik_s - (time.time() - t)))
    return 0


def _sekil(x):
    if hasattr(x, "shape"):
        return tuple(x.shape)
    if isinstance(x, dict):
        return {k: _sekil(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_sekil(v) for v in x]
    return type(x).__name__


def dogrulayici_kaydi(v, hedef, n_sekil=2):
    """Doğrulayıcının NMS ve başlık durumunu `hedef` sözlüğüne yazar: args.nms, sınıf, end2end, postprocess'e giren ilk
    `n_sekil` çıktının şekli ve o anda doğrulayıcının end2end durumu (uçtan uca başlık: [B, max_det, 6]).
    Yalnız ölçüm sarmalayıcısıdır, Ultralytics kodu değişmez. Doğrulayıcı nesnesi epoch'lar arasında yeniden kullanılır.
    Sarmalayıcı bir kez kurulur, kayıt her çağrıda `v._kayit_hedefi`'ne yazılır."""
    m = getattr(v, "model", None)
    hedef.update({"validator_args_nms": v.args.nms, "validator_end2end": bool(getattr(v, "end2end", False)), "model_end2end": getattr(m, "end2end", None),
                  "sinif": type(v).__name__, "postprocess_girdi_sekilleri": []})
    v._kayit_hedefi = hedef
    v._kayit_n = n_sekil
    if getattr(v, "_kayit_sarili", False):
        return
    orijinal = v.postprocess

    def sar(preds):
        h = v._kayit_hedefi
        if len(h["postprocess_girdi_sekilleri"]) < v._kayit_n:
            h["postprocess_girdi_sekilleri"].append(_sekil(preds))
            h["postprocess_sirasinda_validator_end2end"] = bool(getattr(v, "end2end", False))
        return orijinal(preds)
    v.postprocess = sar
    v._kayit_sarili = True


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "izle":
        sys.exit(_izle(int(sys.argv[2]), sys.argv[3], float(sys.argv[4])))
    print("Kullanım: egitim_ortak.py izle <pid> <örnek dosyası> <aralık_s>  (SurecIzleyici'nin başlattığı izleme süreci)", file=sys.stderr)
    sys.exit(2)
