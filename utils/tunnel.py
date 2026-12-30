import json
import os
import platform
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config.json")
BIN = os.path.expanduser("~/.capsfuck/bin/cloudflared")
API = "https://abc-tunnel.us/api/tunnel/register"


def log(msg):
    print("[tunnel] %s" % msg, flush=True)


def cfg():
    with open(CFG) as f:
        return json.load(f)


def arch():
    m = platform.machine().lower()
    return {"aarch64": "arm64", "arm64": "arm64", "armv8l": "arm64",
            "armv7l": "arm", "arm": "arm", "x86_64": "amd64", "amd64": "amd64",
            "i686": "386", "i386": "386"}.get(m, "amd64")


def ensure_bin():
    if os.path.exists(BIN) and os.access(BIN, os.X_OK):
        return BIN
    os.makedirs(os.path.dirname(BIN), exist_ok=True)
    url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-%s" % arch()
    log("download cloudflared (%s)" % arch())
    urllib.request.urlretrieve(url, BIN)
    os.chmod(BIN, 0o755)
    return BIN


def env():
    e = dict(os.environ)
    e.setdefault("HOME", os.path.expanduser("~"))
    bundle = os.path.join(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"),
                          "etc", "tls", "cert.pem")
    if os.path.exists(bundle):
        e["SSL_CERT_FILE"] = bundle
    return e


def spawn(port):
    return subprocess.Popen(
        [BIN, "tunnel", "--url", "http://127.0.0.1:%d" % port,
         "--no-autoupdate", "--retries", "99"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        env=env())


def wait_url(p, timeout=45):
    end = time.time() + timeout
    pat = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
    while time.time() < end:
        line = p.stdout.readline()
        if not line:
            if p.poll() is not None:
                return None
            continue
        m = pat.search(line)
        if m:
            return m.group(0)
    return None


def register(sid, url, port):
    body = json.dumps({"shortId": sid, "tunnelUrl": url, "port": port}).encode()
    req = urllib.request.Request(API, data=body, headers={
        "content-type": "application/json",
        "user-agent": "capsfuck/1.0",
        "accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def main():
    c = cfg()
    sid = (c.get("sid") or "").lower().lstrip("r")
    if not sid:
        log("sid kosong")
        return 1
    port = c.get("port", 5032)
    ensure_bin()
    backoff = 1
    while True:
        log("start %s -> :%d" % (sid, port))
        p = spawn(port)
        url = wait_url(p)
        if not url:
            log("tak dapat url, ulang")
            try:
                p.kill()
            except Exception:
                pass
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)
            continue
        backoff = 1
        try:
            register(sid, url, port)
            log("%s -> https://r%s.abc-tunnel.us" % (url, sid))
        except Exception as e:
            log("register gagal: %s" % str(e)[:70])
        try:
            p.wait()
        except KeyboardInterrupt:
            p.kill()
            return 0
        log("putus, respawn")
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
