import threading
import time
import uuid

from utils import cdp
from utils.config import SID
from utils.worker import Worker


class Pool:
    def __init__(self, size=None, log=None, timeout=25, stats=None):
        self.size = size
        self.log = log or (lambda m: None)
        self.timeout = timeout
        self.stats = stats
        self.results = {}
        self.lock = threading.Lock()
        self.free = None
        self.workers = []
        self.stop = threading.Event()

    def boot(self):
        import queue
        self.free = queue.Queue()
        ports = cdp.workers()
        if self.size:
            ports = ports[: self.size]
        for i, p in enumerate(ports):
            w = Worker(i, p)
            try:
                w.connect()
                self.workers.append(w)
                self.free.put(w)
                self.log("worker %d port %d" % (i, p))
            except Exception as e:
                self.log("worker %d fail: %s" % (i, str(e)[:50]))
        if not self.workers:
            raise RuntimeError("no worker connected")
        threading.Thread(target=self._health, daemon=True).start()
        return len(self.workers)

    def _health(self):
        while not self.stop.is_set():
            time.sleep(15)
            for w in list(self.workers):
                if not w.ready or not w.c:
                    try:
                        w.connect()
                        self.log("worker %d revived" % w.idx)
                    except Exception:
                        pass

    def available(self):
        return self.free is not None

    def submit(self, opts):
        tid = uuid.uuid4().hex[:16]
        opts = dict(opts)
        opts["timeout"] = int(opts.get("timeout") or 0) or self.timeout
        opts["sid"] = opts.get("sid") or SID
        with self.lock:
            self.results[tid] = {"status": "process", "start": time.time()}
        threading.Thread(target=self._work, args=(tid, opts), daemon=True).start()
        return tid

    def get(self, tid):
        with self.lock:
            r = self.results.get(tid)
            return dict(r) if r else None

    def pop(self, tid):
        with self.lock:
            return self.results.pop(tid, None)

    def _work(self, tid, opts):
        w = self.free.get()
        t0 = time.time()
        st, val = "error", "fail"
        try:
            tok = w.solve(opts.get("url"), opts.get("sitekey"),
                          opts.get("type") or "turnstile",
                          opts.get("action"), opts.get("cdata"),
                          opts.get("timeout"), opts.get("version"),
                          opts.get("enterprise"), opts.get("proxy"))
            if tok:
                st, val = "success", tok
        except Exception as e:
            val = str(e)[:100]
        finally:
            try:
                w.clear()
            except Exception:
                pass
            self.free.put(w)
        el = round(time.time() - t0, 2)
        with self.lock:
            self.results[tid] = {"status": st, "value": val, "elapsed": el}
        if self.stats:
            try:
                self.stats.log(opts.get("sid") or "",
                               "%s %s" % (opts.get("type"), opts.get("url")),
                               opts.get("sitekey") or "", st, el)
            except Exception:
                pass

    def gc(self, max_age=120):
        now = time.time()
        with self.lock:
            for k in list(self.results):
                if now - self.results[k].get("start", now) > max_age:
                    self.results.pop(k, None)

    def close(self):
        self.stop.set()
        for w in self.workers:
            w.close()
