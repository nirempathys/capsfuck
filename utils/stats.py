import sqlite3
import threading
import time

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS tasks ("
    "ts REAL, sid TEXT, url TEXT, sitekey TEXT, status TEXT, elapsed REAL)"
)


class Stats:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        with self.lock:
            c = self._conn()
            c.execute(SCHEMA)
            c.commit()
            c.close()

    def _conn(self):
        return sqlite3.connect(self.path, timeout=5)

    def log(self, sid, url, sitekey, status, elapsed):
        with self.lock:
            c = self._conn()
            c.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?)",
                      (time.time(), sid, url, sitekey, status, elapsed))
            c.commit()
            c.close()

    def summary(self):
        with self.lock:
            c = self._conn()
            row = c.execute(
                "SELECT COUNT(*),"
                " SUM(CASE WHEN status='success' THEN 1 ELSE 0 END),"
                " SUM(CASE WHEN status='success' THEN elapsed ELSE 0 END)"
                " FROM tasks").fetchone()
            per = c.execute(
                "SELECT sid, COUNT(*),"
                " SUM(CASE WHEN status='success' THEN 1 ELSE 0 END)"
                " FROM tasks GROUP BY sid").fetchall()
            last = c.execute(
                "SELECT ts, status FROM tasks ORDER BY ts DESC LIMIT 1").fetchone()
            c.close()
        total, ok, tsum = row[0] or 0, row[1] or 0, row[2] or 0
        return {
            "total": total,
            "solved": ok,
            "failed": total - ok,
            "avg": round(tsum / ok, 2) if ok else 0,
            "rate": round(100.0 * ok / total, 1) if total else 0,
            "last": round(time.time() - last[0], 1) if last else None,
            "per_sid": [{"sid": s, "total": t, "solved": o} for s, t, o in per if s],
        }
