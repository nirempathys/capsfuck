import json
import os
import random
import re
import string
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG = BASE_DIR / "config.json"

DEFAULTS = {
    "sid": "",
    "proxy": "",
    "proxy_scheme": "http",
    "workers": 16,
    "width": 400,
    "height": 720,
    "host": "127.0.0.1",
    "port": 5032,
    "task_timeout": 45,
    "max_queue": 64,
    "retries": 1,
    "max_concurrent": 4,
    "cleanup_interval": 5,
    "log_level": "INFO",
    "log_rotation": "10 MB",
    "log_retention": "7 days",
}


def _load():
    data = dict(DEFAULTS)
    try:
        with open(CONFIG) as f:
            data.update(json.load(f))
    except Exception:
        pass
    return data


_c = _load()

SID = str(_c.get("sid") or "")
PROXY = str(_c.get("proxy") or "")
PROXY_SCHEME = str(_c.get("proxy_scheme") or "http")
WORKERS = int(_c.get("workers") or 0)
AUTO_WORKERS = bool(_c.get("auto_workers", True))
WIDTH = int(_c.get("width") or 400)
HEIGHT = int(_c.get("height") or 720)
HOST = _c.get("host") or "127.0.0.1"
PORT = int(_c.get("port") or 5032)
TASK_TIMEOUT = int(_c.get("task_timeout") or 45)
MAX_QUEUE = int(_c.get("max_queue") or 64)
RETRIES = int(_c.get("retries") or 1)
MAX_CONCURRENT = int(_c.get("max_concurrent") or 4)
CLEANUP_INTERVAL = int(_c.get("cleanup_interval") or 5)
LOG_LEVEL = _c.get("log_level") or "INFO"
LOG_ROTATION = _c.get("log_rotation") or "10 MB"
LOG_RETENTION = _c.get("log_retention") or "7 days"
LOGS_DIR = BASE_DIR / "logs"

_RE = re.compile(r"^(?:(?P<scheme>[a-z0-9]+)://)?(?:(?P<user>[^:@/]+):(?P<pw>[^@/]+)@)?(?P<host>[^:@/]+):(?P<port>\d+)$")


def proxy_for_sid(sid=None):
    raw = PROXY.strip()
    if not raw:
        return ""
    sid = sid if sid is not None else SID
    if "{sid}" in raw:
        return raw.replace("{sid}", sid)
    if "rotate" in raw.lower() or "?" in raw:
        return raw
    if sid:
        head, sep, tail = raw.rpartition(":")
        if sep:
            try:
                port = int(tail)
                return "%s%d" % (head + sep, port + (sum(sid.encode()) % 9000) + 1000)
            except ValueError:
                return raw
    return raw


def proxy_server(raw=None):
    raw = raw if raw is not None else proxy_for_sid()
    m = _RE.match(raw)
    if not m:
        return None
    scheme = m.group("scheme") or PROXY_SCHEME
    return {
        "scheme": scheme,
        "host": m.group("host"),
        "port": int(m.group("port")),
        "user": m.group("user"),
        "password": m.group("pw"),
        "url": "%s://%s%s:%s" % (scheme, ("%s:%s@" % (m.group("user"), m.group("pw")))
                                 if m.group("user") else "", m.group("host"), m.group("port")),
    }


def random_sid(prefix="capsfuck", n=3):
    tail = "".join(random.choice(string.ascii_lowercase) for _ in range(n))
    return "%s%s" % (prefix, tail)
