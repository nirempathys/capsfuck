import json, sys, time, urllib.error, urllib.parse, urllib.request
B = "http://127.0.0.1:%s" % (sys.argv[1] if len(sys.argv) > 1 else "5032")
U = "https://example.com"
S = "1x00000000000000000000AA"

def get(u):
    try:
        with urllib.request.urlopen(u, timeout=40) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

def main():
    st, h = get(B + "/health")
    if st != 200 or not h.get("workers"):
        print("fail health", st, h); return 1
    n = h["workers"]; ids = []; t0 = time.time()
    for _ in range(n):
        st, d = get("%s/turnstile?url=%s&sitekey=%s" % (B, urllib.parse.quote(U), S))
        assert st == 202, (st, d)
        ids.append(d["task_id"])
    ok = 0; pend = set(ids)
    while pend and time.time() - t0 < 90:
        for tid in list(pend):
            st, d = get("%s/result?id=%s" % (B, tid))
            if st == 200: ok += 1; pend.discard(tid)
            elif st == 500: pend.discard(tid)
        time.sleep(0.05)
    print("%d workers · %d/%d · %.2fs" % (n, ok, len(ids), time.time() - t0))
    st, s = get(B + "/stats")
    print("stats:", json.dumps(s))
    return 0 if ok == len(ids) else 2

if __name__ == "__main__":
    sys.exit(main())
