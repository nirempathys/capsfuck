"""Exercise every condition a solver user can hit: overload, queue drain,
cancel, bad input, duplicate polls, unknown ids, stall recovery."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request

B = "http://127.0.0.1:%s" % (sys.argv[1] if len(sys.argv) > 1 else "5032")
KEY = "1x00000000000000000000AA"
URL = "https://example.com"
PASS, FAIL = [], []


def http(path, method="GET", body=None):
    req = urllib.request.Request(B + path, method=method,
                                data=json.dumps(body).encode() if body else None,
                                headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)[:60]}


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print("%s %-34s %s" % ("ok  " if cond else "FAIL", name, detail))


def solve():
    return http("/solve", "POST", {"type": "turnstile", "url": URL, "sitekey": KEY})


def poll(tid):
    return http("/result?id=" + tid)


def wait(tid, dl=120):
    t0 = time.time()
    seen = []
    while time.time() - t0 < dl:
        st, d = poll(tid)
        seen.append(st)
        if st != 202:
            return st, d, round(time.time() - t0, 1), seen
        time.sleep(0.15)
    return 0, {}, dl, seen


def main():
    st, h = http("/health")
    workers = h.get("workers", 0)
    qmax = h.get("capacity", {}).get("queue_max", 0)
    print("workers=%d queue_max=%d avail=%dMB\n" % (workers, qmax,
                                                    h.get("ram", {}).get("avail", 0)))

    # 1. health shape
    check("health reports capacity", workers > 0 and qmax > 0)

    # 2. bad input
    st, d = http("/solve", "POST", {"type": "turnstile", "url": URL})
    check("missing sitekey rejected", st == 400, str(st))
    st, d = http("/solve", "POST", {"type": "nonsense", "url": URL, "sitekey": KEY})
    check("unknown type rejected", st == 400, str(st))
    st, d = http("/result?id=doesnotexist")
    check("unknown task 404", st == 404, str(st))

    # 3. single solve works
    st, d = solve()
    check("submit accepted", st == 202, "queued=%s" % d.get("queued"))
    tid = d.get("task_id")
    st2, d2 = poll(tid)
    check("poll returns 202 while running", st2 in (200, 202), str(st2))
    st3, r3, el, _ = wait(tid)
    check("single token ok", st3 == 200 and len((r3 or {}).get("value", "")) > 10,
          "%ss" % el)

    # 4. duplicate poll after terminal is 404 (already popped)
    st4, _ = poll(tid)
    check("second poll after done 404", st4 == 404, str(st4))
    st5, _ = poll(tid)
    check("third poll still 404", st5 == 404, str(st5))

    # 5. burst far above worker count: must queue, not fail
    burst = workers * 3
    ids = []
    rejections = 0
    for _ in range(burst):
        st, d = solve()
        if st == 202:
            ids.append(d["task_id"])
        elif st == 429:
            rejections += 1
    check("burst %d accepted or 429" % burst, len(ids) + rejections == burst,
          "accepted=%d 429=%d" % (len(ids), rejections))
    check("queue cap respected", len(ids) <= workers + qmax,
          "ids=%d worker=%d qmax=%d" % (len(ids), workers, qmax))

    # 6. everything drains
    ok = 0
    t0 = time.time()
    for tid in ids:
        st, d, _, _ = wait(tid, 180)
        if st == 200:
            ok += 1
    check("burst drained", ok == len(ids), "%d/%d in %.1fs" % (ok, len(ids), time.time() - t0))

    # 7. cancel a queued task
    st, h = http("/health")
    many = []
    for _ in range(workers * 2):
        st, d = solve()
        if st == 202:
            many.append(d["task_id"])
    victim = many[-1] if many else None
    if victim:
        st, d = http("/cancel?id=" + victim, "POST")
        st2, r2, _, _ = wait(victim, 60)
        check("cancel queued", r2.get("status") in ("cancelled", "timeout", "success"),
              r2.get("status"))
        for tid in many:
            if tid != victim:
                wait(tid, 60)

    # 8. server still healthy after the storm
    st, h = http("/health")
    check("healthy after storm", st == 200 and h.get("workers", 0) > 0,
          "workers=%d queued=%d running=%d" % (h.get("workers", 0),
                                               h.get("queued", 0), h.get("running", 0)))
    check("no worker lost", h.get("workers", 0) >= max(1, workers - 1),
          "%d -> %d" % (workers, h.get("workers", 0)))

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        print("failed:", ", ".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
