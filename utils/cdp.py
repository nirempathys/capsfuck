import json
import os
import socket
import struct
import time

MANIFEST = "/sdcard/Download/capsfuck.relay"
DEFAULT_PORT = 20271


class CdpError(Exception):
    pass


def probe_ports(base=DEFAULT_PORT, limit=20):
    """Ports that actually accept a TCP connection right now."""
    import socket as _s
    out = []
    for i in range(limit):
        p = base + i * 2
        sk = _s.socket()
        sk.settimeout(0.4)
        try:
            if sk.connect_ex(("127.0.0.1", p)) == 0:
                out.append(p)
        finally:
            sk.close()
    return out


def workers():
    try:
        with open(MANIFEST) as f:
            d = dict(l.split("=", 1) for l in f.read().splitlines() if "=" in l)
        n = int(d.get("workers", 0))
        if n:
            return [int(d["worker%d" % i]) for i in range(n) if "worker%d" % i in d]
        return [int(d.get("port", DEFAULT_PORT))]
    except Exception:
        return [DEFAULT_PORT]


class Cdp:
    def __init__(self, host="127.0.0.1", port=None, timeout=20, target=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.want = target
        self.sock = None
        self.sid = None
        self.mid = 0
        self.events = []
        self.hooks = {}
        self.target_id = None

    def open(self, tries=2):
        last = None
        for _ in range(tries):
            try:
                self._handshake()
                if self._warm():
                    return self
                raise CdpError("warm failed")
            except Exception as e:
                last = e
                self.shutdown()
                time.sleep(0.2)
        raise CdpError("open: %s" % last)

    def _handshake(self):
        s = socket.socket()
        s.settimeout(self.timeout)
        s.connect((self.host, self.port or DEFAULT_PORT))
        s.sendall(
            b"GET /devtools/browser HTTP/1.1\r\nHost: localhost\r\n"
            b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            b"Sec-WebSocket-Version: 13\r\n\r\n")
        buf = b""
        while b"\r\n\r\n" not in buf:
            d = s.recv(4096)
            if not d:
                raise CdpError("closed")
            buf += d
        if b"101" not in buf.split(b"\r\n", 1)[0]:
            raise CdpError("ws upgrade failed")
        self.sock = s
        tid = self.want
        infos = self.raw("Target.getTargets")["result"]["targetInfos"]
        pages = [t for t in infos if t.get("type") == "page"]
        if not pages:
            raise CdpError("no page")
        if not tid:
            free = [t for t in pages if not t.get("attached")]
            tid = (free or pages)[0]["targetId"]
        # Collapse leaked tabs: WebView may spawn extra targets over time and
        # each one holds a renderer, which starves RAM.
        for extra in pages:
            if extra["targetId"] == tid:
                continue
            try:
                self.raw("Target.closeTarget", {"targetId": extra["targetId"]}, 4)
            except Exception:
                pass
        # A crashed client leaves the page marked attached forever: CDP will not
        # let anyone evaluate in it again. Opening a fresh tab is the only
        # reliable recovery, so probe first and replace a stuck page.
        if not self._can_use(tid):
            fresh = self._new_tab()
            if fresh:
                try:
                    self.raw("Target.closeTarget", {"targetId": tid}, 4)
                except Exception:
                    pass
                tid = fresh
        self.target_id = tid
        self.raw("Target.attachToTarget", {"targetId": tid, "flatten": True})
        end = time.time() + self.timeout
        while self.sid is None:
            j = self._next(end)
            if j is None:
                raise CdpError("attach timeout")
            if j.get("method") == "Target.attachedToTarget":
                self.sid = j["params"]["sessionId"]
            else:
                self.dispatch(j)

    def _can_use(self, tid):
        try:
            self._send({"id": 87000 + self.mid, "method": "Target.attachToTarget",
                        "params": {"targetId": tid, "flatten": True}})
            self.mid += 1
            end = time.time() + 4
            sid = None
            while time.time() < end:
                j = self._next(end)
                if j is None:
                    break
                if j.get("method") == "Target.attachedToTarget":
                    sid = j["params"]["sessionId"]
                    break
            if not sid:
                return False
            self._send({"id": 87100 + self.mid, "method": "Target.detachFromTarget",
                        "params": {"sessionId": sid}})
            self.mid += 1
            return True
        except Exception:
            return False

    def _new_tab(self):
        try:
            r = self.raw("Target.createTarget", {"url": "about:blank"}, 8)
            return r.get("result", {}).get("targetId")
        except Exception:
            return None

    def detachAll(self, tid):
        for _ in range(3):
            try:
                infos = self.raw("Target.getTargets")["result"]["targetInfos"]
            except Exception:
                return
            page = [t for t in infos if t.get("targetId") == tid]
            if not page or not page[0].get("attached"):
                return
            try:
                self._send({"id": 88000 + self.mid, "method": "Target.detachFromTarget",
                            "params": {"targetId": tid}})
                self.mid += 1
                end = time.time() + 1.5
                while time.time() < end:
                    j = self._next(end)
                    if j is None:
                        break
            except Exception:
                return
            time.sleep(0.1)

    def _warm(self):
        for _ in range(10):
            try:
                self.mid += 1
                mid = self.mid
                self._send({"id": mid, "method": "Runtime.evaluate", "sessionId": self.sid,
                            "params": {"expression": "1", "returnByValue": True}})
                end = time.time() + 3
                while True:
                    j = self._next(end)
                    if j is None:
                        break
                    if j.get("id") == mid:
                        return True
                    self.dispatch(j)
            except Exception:
                pass
            time.sleep(0.1)
        return False

    def _frame(self, payload):
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x81, 0x80 | n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x81, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x81, 0x80 | 127, n)
        mask = os.urandom(4)
        return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))

    def _send(self, msg):
        if not self.sock:
            raise CdpError("closed")
        self.sock.sendall(self._frame(json.dumps(msg).encode()))

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            d = self.sock.recv(n - len(buf))
            if not d:
                return None
            buf += d
        return buf

    def _next(self, deadline):
        while True:
            left = deadline - time.time()
            if left <= 0:
                return None
            self.sock.settimeout(min(1.0, max(0.05, left)))
            try:
                h = self._recv(2)
            except (socket.timeout, TimeoutError):
                continue
            if h is None:
                return None
            op = h[0] & 0x0F
            n = h[1] & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._recv(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._recv(8))[0]
            mk = self._recv(4) if h[1] & 0x80 else None
            data = self._recv(n) if n else b""
            if data is None:
                return None
            if mk:
                data = bytes(b ^ mk[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                return None
            if op == 0x1:
                try:
                    return json.loads(data)
                except Exception:
                    continue

    def dispatch(self, j):
        h = self.hooks.get(j.get("method"))
        if h:
            try:
                h(j.get("params", {}))
            except Exception:
                pass
        self.events.append(j)
        if len(self.events) > 300:
            del self.events[:150]

    def raw(self, method, params=None, timeout=None):
        self.mid += 1
        mid = self.mid
        msg = {"id": mid, "method": method, "params": params or {}}
        if self.sid:
            msg["sessionId"] = self.sid
        self._send(msg)
        end = time.time() + (timeout or self.timeout)
        while True:
            j = self._next(end)
            if j is None:
                raise CdpError("timeout " + method)
            if j.get("id") == mid:
                if "error" in j:
                    raise CdpError("%s: %s" % (method, j["error"].get("message")))
                return j
            if j.get("method") == "Target.attachedToTarget" and not self.sid:
                self.sid = j["params"]["sessionId"]
            else:
                self.dispatch(j)

    def post(self, method, params=None, timeout=None):
        self.mid += 1
        msg = {"id": self.mid, "method": method, "params": params or {}}
        if self.sid:
            msg["sessionId"] = self.sid
        self._send(msg)

    def call(self, method, params=None, timeout=None):
        return self.raw(method, params, timeout).get("result", {})

    def eval(self, expr, timeout=None):
        r = self.call("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True, "awaitPromise": True},
                      timeout or 8)
        res = r.get("result", {})
        if "value" in res:
            return res["value"]
        if res.get("subtype") == "error":
            raise CdpError("js " + str(res.get("description"))[:80])
        return res.get("description")

    def goto(self, url, wait=20):
        try:
            self.call("Page.navigate", {"url": url}, 12)
        except Exception:
            pass
        end = time.time() + wait
        while time.time() < end:
            try:
                if self.eval("document.readyState", 2) == "complete":
                    href = self.eval("location.href", 2) or ""
                    if url[:20] in href:
                        return True
            except Exception:
                pass
            time.sleep(0.12)
        return False

    def get_cookies(self):
        try:
            r = self.call("Network.getCookies", {}, 6)
            return r.get("cookies", [])
        except Exception:
            return []

    def click(self, x, y):
        self.call("Input.dispatchMouseEvent",
                  {"type": "mouseMoved", "x": x, "y": y, "button": "none"}, 4)
        time.sleep(0.12)
        self.call("Input.dispatchMouseEvent",
                  {"type": "mousePressed", "x": x, "y": y, "button": "left",
                   "buttons": 1, "clickCount": 1}, 4)
        time.sleep(0.09)
        self.call("Input.dispatchMouseEvent",
                  {"type": "mouseReleased", "x": x, "y": y, "button": "left",
                   "buttons": 0, "clickCount": 1}, 4)

    def shutdown(self):
        try:
            if self.sock and self.sid:
                self._send({"id": 99000 + (self.mid % 500), "method": "Target.detachFromTarget",
                            "params": {"sessionId": self.sid}})
                end = time.time() + 1.5
                while time.time() < end:
                    j = self._next(end)
                    if j is None:
                        break
                    if j.get("id") == 99000 + (self.mid % 500):
                        break
        except Exception:
            pass
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.sock = None
        self.sid = None


def ensure(port=None, target=None):
    return Cdp(port=port, target=target).open()
