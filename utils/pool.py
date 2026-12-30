import itertools
import queue
import threading
import time
import uuid

from utils import cdp, sysinfo
from utils.config import SID
from utils.worker import Worker

QUEUED = "queued"
PROCESS = "process"
SUCCESS = "success"
ERROR = "error"
TIMEOUT = "timeout"
CANCELLED = "cancelled"

TERMINAL = (SUCCESS, ERROR, TIMEOUT, CANCELLED)


class Task:
    __slots__ = ("id", "opts", "state", "created", "started", "ended",
                 "value", "tries", "worker", "_lock")

    def __init__(self, opts):
        self.id = uuid.uuid4().hex[:16]
        self.opts = opts
        self.state = QUEUED
        self.created = time.time()
        self.started = 0.0
        self.ended = 0.0
        self.value = None
        self.tries = 0
        self.worker = None
        self._lock = threading.Lock()

    def view(self):
        with self._lock:
            d = {
                "task_id": self.id,
                "status": self.state,
                "type": self.opts.get("type") or "turnstile",
                "queued_for": round(self.started or time.time(), 2) - self.created
                if self.state == QUEUED else None,
            }
            if self.started:
                d["elapsed"] = round((self.ended or time.time()) - self.started, 2)
            if self.value is not None:
                d["value"] = self.value
            if self.state == QUEUED:
                d.pop("elapsed", None)
            return {k: v for k, v in d.items() if v is not None}


class Pool:
    def __init__(self, size=None, log=None, timeout=25, stats=None,
                 max_queue=64, retries=1, max_concurrent=0):
        self.size = size
        self.log = log or (lambda: None)
        self.timeout = timeout
        self.stats = stats
        self.max_queue = max(1, max_queue)
        self.retries = retries
        self.max_concurrent = max(0, max_concurrent)
        self._slots = threading.Semaphore(max_concurrent) if max_concurrent else None

        self.tasks = {}
        self.lock = threading.Lock()
        self.free = queue.Queue()
        self.pending = queue.Queue(maxsize=self.max_queue)
        self.workers = []
        self.stop = threading.Event()
        self.running = 0
        self._ids = itertools.count()
        self._logged = set()
        self._boot_lock = threading.Lock()

    # ---------- lifecycle ----------

    def boot(self):
        ports = cdp.probe_ports() or cdp.workers()
        want = self.size or sysinfo.worker_cap()
        self.log("pool: %d slots of %d reported ports (avail %d MB)"
                 % (min(want, len(ports)), len(ports), sysinfo.mem()["avail"]))
        for i, p in enumerate(ports[:want]):
            if self.stop.is_set():
                break
            self._add(i, p)
        threading.Thread(target=self._health, daemon=True).start()
        threading.Thread(target=self._pump, daemon=True).start()
        threading.Thread(target=self._reaper, daemon=True).start()
        if not self.workers:
            self.log("pool: no worker yet, bootstrap continues in background")
        return len(self.workers)

    def _add(self, idx, port):
        w = Worker(idx, port)
        try:
            w.connect()
        except Exception as e:
            self.log("pool: worker %d on %d down (%s)" % (idx, port, str(e)[:40]))
            return None
        self.workers.append(w)
        self.free.put(w)
        self.log("pool: worker %d on %d ready" % (idx, port))
        return w

    def _health(self):
        while not self.stop.is_set():
            self.stop.wait(10)
            if self.stop.is_set():
                return
            alive = {w.port for w in self.workers}
            want = self.size or sysinfo.worker_cap()
            try:
                ports = cdp.workers()
            except Exception:
                ports = []
            for i, p in enumerate(ports[:want]):
                if p in alive:
                    continue
                with self._boot_lock:
                    if any(w.port == p for w in self.workers):
                        continue
                    if self._add(i, p):
                        alive.add(p)
            for w in list(self.workers):
                if w.dead:
                    self._retire(w)
            p = sysinfo.pressure()
            if p >= 0.4:
                self.sweep(p)

    def _reaper(self):
        while not self.stop.is_set():
            self.stop.wait(1)
            now = time.time()
            with self.lock:
                stuck = [t for t in self.tasks.values()
                         if t.state == PROCESS
                         and t.started
                         and now - t.started > t.opts["timeout"] + 15]
            for t in stuck:
                with t._lock:
                    if t.state != PROCESS:
                        continue
                    t.state = TIMEOUT
                    t.value = "watchdog_timeout"
                    t.ended = now
                self.log("pool: watchdog timeout %s" % t.id)
                if t.worker is not None:
                    self._retire(t.worker, force=True)
                self._record(t)

    # ---------- worker bookkeeping ----------

    def _retire(self, w, force=False):
        if w in self.workers:
            self.workers.remove(w)
        w.dead = True
        try:
            w.close()
        except Exception:
            pass
        self.log("pool: retired worker %d%s" % (w.idx, " (forced)" if force else ""))

    def _acquire(self):
        while not self.stop.is_set():
            try:
                w = self.free.get(timeout=1.0)
            except queue.Empty:
                continue
            if w.dead or not w.ready:
                continue
            return w
        return None

    def _release(self, w):
        if not w.dead:
            self.free.put(w)

    # ---------- submission ----------

    def available(self):
        return not self.stop.is_set()

    def full(self):
        return self.pending.full()

    def submit(self, opts):
        opts = dict(opts)
        opts["timeout"] = int(opts.get("timeout") or 0) or self.timeout
        opts["sid"] = opts.get("sid") or SID
        t = Task(opts)
        with self.lock:
            self.tasks[t.id] = t
        try:
            self.pending.put_nowait(t)
        except queue.Full:
            with self.lock:
                self.tasks.pop(t.id, None)
            raise OverflowError("queue full")
        return t.id

    def get(self, tid):
        with self.lock:
            t = self.tasks.get(tid)
        return t.view() if t else None

    def pop(self, tid):
        with self.lock:
            t = self.tasks.pop(tid, None)
        return t.view() if t else None

    def cancel(self, tid):
        with self.lock:
            t = self.tasks.get(tid)
        if not t:
            return False
        with t._lock:
            if t.state in TERMINAL:
                return False
            if t.state == QUEUED:
                t.state = CANCELLED
                t.value = "cancelled"
                t.ended = time.time()
                self._record(t)
                return True
        t.opts["_cancel"] = True
        return True

    # ---------- execution ----------

    def _pump(self):
        while not self.stop.is_set():
            try:
                t = self.pending.get(timeout=1.0)
            except queue.Empty:
                continue
            if self._slots is not None:
                # Hold here until a solve slot frees up: oversubscribing the
                # renderers makes turnstile emit no token at all.
                while not self.stop.is_set():
                    if self._slots.acquire(timeout=0.5):
                        break
                if self.stop.is_set():
                    continue
            with t._lock:
                if t.state != QUEUED:
                    if self._slots is not None:
                        self._slots.release()
                    continue
                t.state = PROCESS
                t.started = time.time()
            self.running += 1
            threading.Thread(target=self._run, args=(t,), daemon=True).start()

    def _run(self, t):
        try:
            self._attempt(t)
        finally:
            self.running -= 1
            if self._slots is not None:
                self._slots.release()
            self._record(t)

    def _attempt(self, t):
        o = t.opts
        last = "fail"
        while t.tries <= self.retries:
            if o.get("_cancel") or self.stop.is_set():
                with t._lock:
                    t.state = CANCELLED
                    t.value = "cancelled"
                    t.ended = time.time()
                return
            w = self._acquire()
            if w is None:
                with t._lock:
                    t.state = ERROR
                    t.value = "no_worker"
                    t.ended = time.time()
                return
            t.tries += 1
            t.worker = w
            try:
                tok = w.solve(o.get("url"), o.get("sitekey"),
                              o.get("type") or "turnstile",
                              o.get("action"), o.get("cdata"),
                              o["timeout"], o.get("version"),
                              o.get("enterprise"), o.get("proxy"))
            except Exception as e:
                last = str(e)[:100] or "exception"
                w.dead = True
            else:
                t.worker = None
                self._release(w)
                if tok:
                    with t._lock:
                        t.state = SUCCESS
                        t.value = tok
                        t.ended = time.time()
                    return
                if w.dead:
                    last = "worker_died"
                else:
                    with t._lock:
                        t.state = ERROR
                        t.value = "no_token"
                        t.ended = time.time()
                    return
                continue
            self._retire(w)
            self.log("pool: task %s retry after %s" % (t.id, last))
        with t._lock:
            t.state = ERROR
            t.value = last
            t.ended = time.time()

    # ---------- accounting ----------

    def _record(self, t):
        with self.lock:
            if t.id in self._logged:
                return
            if t.state not in TERMINAL:
                return
            self._logged.add(t.id)
        if not self.stats:
            return
        try:
            self.stats.log(t.opts.get("sid") or "",
                           "%s %s" % (t.opts.get("type"), t.opts.get("url")),
                           t.opts.get("sitekey") or "",
                           t.state,
                           round((t.ended or time.time()) - (t.started or t.created), 2))
        except Exception:
            pass

    def snapshot(self):
        with self.lock:
            tasks = list(self.tasks.values())
        states = {}
        for t in tasks:
            states[t.state] = states.get(t.state, 0) + 1
        return {
            "workers": len(self.workers),
            "idle": self.free.qsize(),
            "running": self.running,
            "queued": states.get(QUEUED, 0),
            "states": states,
            "capacity": {
                "workers": len(self.workers),
                "max_concurrent": self.max_concurrent or len(self.workers),
                "queue_max": self.max_queue,
                "timeout": self.timeout,
            },
        }

    # ---------- housekeeping ----------

    def sweep(self, pressure):
        done = 0
        batch = max(2, int(len(self.workers) * pressure))
        for _ in range(batch):
            try:
                w = self.free.get_nowait()
            except queue.Empty:
                break
            try:
                w.reset()
            except Exception:
                pass
            self.free.put(w)
            done += 1
        if done:
            self.log("pool: ram sweep reset %d idle (pressure %.2f)" % (done, pressure))

    def rebalance(self):
        p = sysinfo.pressure()
        if p < 0.5:
            return 0
        target = max(1, min(self.size or 99, sysinfo.worker_cap()))
        idle = self.free.qsize()
        drop = idle - target
        if drop <= 0:
            return 0
        dropped = 0
        for _ in range(drop):
            try:
                w = self.free.get_nowait()
            except queue.Empty:
                break
            self._retire(w)
            dropped += 1
        self.log("pool: rebalance dropped %d (pressure %.2f)" % (dropped, p))
        return dropped

    def gc(self, max_age=180):
        now = time.time()
        with self.lock:
            dead = [k for k, t in self.tasks.items()
                    if t.state in TERMINAL and now - (t.ended or now) > max_age]
            for k in dead:
                self.tasks.pop(k, None)
            stale = [k for k, t in self.tasks.items()
                     if t.state == QUEUED and now - t.created > max_age]
            for k in stale:
                self.tasks.pop(k, None)
        return len(dead) + len(stale)

    def close(self):
        self.stop.set()
        for w in self.workers:
            try:
                w.close()
            except Exception:
                pass
        self.workers = []
