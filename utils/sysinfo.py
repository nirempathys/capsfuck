import os


def mem():
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, v = line.partition(":")
                parts = v.split()
                if parts:
                    info[k.strip()] = int(parts[0]) // 1024
    except Exception:
        return {"total": 0, "avail": 0, "used": 0, "percent": 0}
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    used = max(0, total - avail)
    pct = round(100.0 * used / total, 1) if total else 0
    return {"total": total, "avail": avail, "used": used, "percent": pct}


def swap():
    try:
        with open("/proc/meminfo") as f:
            d = {}
            for line in f:
                k, _, v = line.partition(":")
                p = v.split()
                if p:
                    d[k.strip()] = int(p[0]) // 1024
        return {"total": d.get("SwapTotal", 0), "free": d.get("SwapFree", 0)}
    except Exception:
        return {"total": 0, "free": 0}


def worker_cap(min_free_mb=900, per_worker_mb=380, hard_max=20):
    """How many workers this device can afford right now."""
    m = mem()
    avail = m["avail"]
    if per_worker_mb <= 0:
        return hard_max
    fit = int((avail - min_free_mb) // per_worker_mb)
    return max(1, min(hard_max, fit))


def pressure():
    """0.0 idle .. 1.0 critical, from MemAvailable relative to total."""
    m = mem()
    if not m["total"]:
        return 0.0
    avail_pct = 100.0 * m["avail"] / m["total"]
    if avail_pct >= 25:
        return 0.0
    if avail_pct <= 6:
        return 1.0
    return round((25.0 - avail_pct) / 19.0, 2)
