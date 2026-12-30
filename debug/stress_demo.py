import json
import sys
import time
import urllib.error
import urllib.request

B = "http://127.0.0.1:5032"

CASES = {
    "recaptcha_anchor": {
        "type": "recaptcha", "version": "v2",
        "url": "https://www.google.com/recaptcha/api2/demo",
        "sitekey": "6Le-wvkSAAAAAPBMRTvw0Q4Muexq9bi0DJwx_mJ-",
    },
    "recaptcha_v3_demo": {
        "type": "recaptcha", "version": "v3",
        "url": "https://recaptcha-demo.appspot.com/recaptcha-v3-request-scores.php",
        "sitekey": "6Lcv8KYUAAAAAKGHzHKNvSeZ8WK2gX_Vd4vYzM5y",
        "action": "examples/v3scores",
    },
    "hcaptcha_demo": {
        "type": "hcaptcha",
        "url": "https://accounts.hcaptcha.com/demo",
        "sitekey": "10000000-ffff-ffff-ffff-000000000001",
    },
    "turnstile_test": {
        "type": "turnstile",
        "url": "https://example.com",
        "sitekey": "1x00000000000000000000AA",
    },
}


def post(p):
    req = urllib.request.Request(B + "/solve", data=json.dumps(p).encode(),
                                headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def res(tid, dl=90):
    t0 = time.time()
    while time.time() - t0 < dl:
        try:
            with urllib.request.urlopen("%s/result?id=%s" % (B, tid), timeout=20) as r:
                d = json.loads(r.read())
                if d.get("status") != "process":
                    return d, round(time.time() - t0, 1)
        except urllib.error.HTTPError as e:
            return json.loads(e.read()), round(time.time() - t0, 1)
        time.sleep(0.1)
    return {"status": "timeout"}, dl


def health():
    with urllib.request.urlopen(B + "/health", timeout=10) as r:
        return json.loads(r.read())


def main():
    which = sys.argv[1:] or list(CASES)
    print("health:", json.dumps(health().get("ram")), "workers", health().get("workers"))
    for name in which:
        payload = CASES[name]
        st, d = post(payload)
        if st != 202:
            print("%-20s submit %s %s" % (name, st, d))
            continue
        r, el = res(d["task_id"])
        tok = (r or {}).get("value") or ""
        print("%-20s %-8s %6.1fs len=%-4d %s"
              % (name, (r or {}).get("status"), el, len(tok), tok[:34]))
        if name == "recaptcha_v3_demo" and tok:
            print("  v3 token looks like:", tok[:2], "len", len(tok))


if __name__ == "__main__":
    main()
