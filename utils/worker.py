import base64
import json
import threading
import time

from utils import cdp
from utils.config import proxy_server

TURNSTILE_STUB = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit" async defer></script>
</head><body style="margin:0;background:#fff"><div id="cf"></div></body></html>"""

RECAPTCHA_V2 = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://www.google.com/recaptcha/api.js" async defer></script>
</head><body style="margin:0;background:#fff">
<div class="g-recaptcha" id="rc" data-sitekey="%s" data-size="%s" data-callback="__ok"></div>
<script>window.__t='';function __ok(t){window.__t=t}</script></body></html>"""

RECAPTCHA_V3 = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://www.google.com/recaptcha/api.js?render=%s"></script>
</head><body style="margin:0;background:#fff">
<script>
window.__t='';window.__e='';
(function poll(){
  if(!window.grecaptcha||!window.grecaptcha.ready){return setTimeout(poll,50)}
  window.grecaptcha.ready(function(){
    window.grecaptcha.execute('%s',{action:'%s'}).then(function(t){window.__t=t})
      .catch(function(e){window.__e=String(e)});
  });
})();
</script></body></html>"""

HCAPTCHA = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://js.hcaptcha.com/1/api.js" async defer></script>
</head><body style="margin:0;background:#fff">
<div class="h-captcha" data-sitekey="%s" data-callback="__ok"></div>
<script>window.__t='';function __ok(t){window.__t=t}</script></body></html>"""

COOKIE_KEYS = {
    "cloudflare": ("cf_clearance",),
    "datadome": ("datadome",),
    "perimeterx": ("_px3", "_px2", "_px"),
    "akamai": ("_abck", "ak_bmsc", "bm_sz"),
    "awswaf": ("aws-waf-token",),
}


def origin(url):
    p = (url or "").split("/")
    return p[0] + "//" + p[2] if len(p) > 2 else ""


class Worker:
    def __init__(self, idx, port):
        self.idx = idx
        self.port = port
        self.c = None
        self.lock = threading.Lock()
        self.ready = False
        self.kind = None
        self.sitekey = None
        self.url = None
        self.proxy = None
        self.active = 0
        self.dead = False

    def busy(self):
        return self.active > 0

    def reset(self):
        """Free the page and drop the renderer to shrink RSS."""
        c = self.c
        if c is None:
            return
        try:
            c.goto("about:blank", 6)
        except Exception:
            pass
        try:
            c.call("HeapProfiler.collectGarbage", {}, 4)
        except Exception:
            pass
        try:
            c.call("Memory.simulatePressureNotification",
                   {"level": "critical"}, 3)
        except Exception:
            pass
        self.kind = None
        self.sitekey = None
        self.url = None

    def connect(self):
        if self.c:
            try:
                self.c.shutdown()
            except Exception:
                pass
        self.c = cdp.Cdp(port=self.port, timeout=8).open(tries=2)
        self.c.call("Emulation.setDeviceMetricsOverride",
                    {"width": 400, "height": 720, "deviceScaleFactor": 2.0, "mobile": True}, 6)
        self.ready = True
        self.kind = None
        self.sitekey = None
        return True

    def apply_proxy(self, proxy=None):
        raw = proxy if proxy else None
        p = proxy_server(raw) if raw else proxy_server()
        if not p:
            return None
        if self.proxy == p["url"]:
            return p
        try:
            self.c.call("Network.enable", {}, 5)
            self.c.call("Network.setProxy",
                        {"proxyServer": "%s:%d" % (p["host"], p["port"])}, 6)
            self.proxy = p["url"]
        except Exception:
            self.proxy = None
        return p

    def solve(self, url, sitekey, kind="turnstile", action=None, cdata=None,
              timeout=25, version=None, enterprise=False, proxy=None):
        with self.lock:
            self.active += 1
            real = self._kind(kind, version, enterprise)
            try:
                return self._solve_inner(url, sitekey, real, action, cdata,
                                         timeout, proxy)
            finally:
                self.active -= 1

    def _solve_inner(self, url, sitekey, real, action, cdata, timeout, proxy):
        if True:
            for _ in range(2):
                try:
                    self.apply_proxy(proxy)
                    if real.startswith("cookie:"):
                        tok = self._cookie(url, real.split(":", 1)[1], timeout)
                    elif not self._prep(url, sitekey, real, action):
                        self.connect()
                        continue
                    elif real == "turnstile":
                        tok = self._turnstile(sitekey, action, cdata, timeout)
                    elif real == "hcaptcha":
                        tok = self._hcaptcha(timeout)
                    elif real.startswith("recaptcha_v3"):
                        tok = self._recaptcha_v3(sitekey, action, timeout)
                    else:
                        tok = self._recaptcha_v2(timeout, real.endswith("invisible"))
                    if tok:
                        return tok
                except Exception:
                    try:
                        self.connect()
                    except Exception:
                        pass
            return None

    @staticmethod
    def _kind(kind, version, enterprise):
        k = (kind or "turnstile").lower()
        if k in ("recaptcha", "grecaptcha"):
            k = "recaptcha_" + (version or "v2").lower()
        if enterprise and k.startswith("recaptcha_"):
            k += "_enterprise"
        if k == "recaptcha_invisible":
            k = "recaptcha_v2_invisible"
        return k

    def _prep(self, url, sitekey, real, action):
        if (self.kind == real and self.sitekey == sitekey
                and self.url == url and self._live()):
            return True
        self.kind = real
        self.sitekey = sitekey
        self.url = url
        return self._load(url, real, sitekey, action)

    def _load(self, url, real, sitekey, action):
        c = self.c
        if real == "turnstile":
            # Serving the real page costs 5+ MB of DOM and starves the renderer,
            # so turnstile never appears. Intercept the navigation and return a
            # minimal document at the same origin instead: the widget still sees
            # its own domain, which is all it validates.
            target = origin(url)
            if not target:
                return False
            self._serve(TURNSTILE_STUB, target)
            if not c.goto(url, 20):
                self._unserve()
                return False
            end = time.time() + 10
            while time.time() < end:
                try:
                    if c.eval("typeof window.turnstile", 2) == "object":
                        return True
                except Exception:
                    pass
                time.sleep(0.08)
            self._unserve()
            return False
        if real.startswith("recaptcha_v3"):
            html = RECAPTCHA_V3 % (sitekey, sitekey, action or "verify")
            probe = "window.grecaptcha"
        elif real == "hcaptcha":
            html = HCAPTCHA % sitekey
            probe = "window.hcaptcha"
        else:
            size = "invisible" if real.endswith("invisible") else "normal"
            html = RECAPTCHA_V2 % (sitekey, size)
            probe = "window.grecaptcha"
        target = origin(url)
        if not target:
            return False
        self._serve(html, target)
        if not c.goto(url, 20):
            self._unserve()
            return False
        end = time.time() + 12
        while time.time() < end:
            try:
                if c.eval("typeof %s" % probe, 2) != "undefined":
                    return True
            except Exception:
                pass
            time.sleep(0.1)
        self._unserve()
        return False

    def _serve(self, html, target):
        body = base64.b64encode(html.encode()).decode()
        c = self.c

        def hook(p):
            rid = (p or {}).get("requestId")
            if not rid:
                return
            u = ((p.get("request") or {}).get("url") or "").rstrip("/")
            try:
                if u == target.rstrip("/"):
                    c.post("Fetch.fulfillRequest", {
                        "requestId": rid, "responseCode": 200,
                        "responseHeaders": [{"name": "Content-Type",
                                             "value": "text/html; charset=utf-8"}],
                        "body": body})
                else:
                    c.post("Fetch.continueRequest", {"requestId": rid})
            except Exception:
                pass

        c.hooks["Fetch.requestPaused"] = hook
        try:
            c.call("Fetch.enable", {"patterns": [{"urlPattern": target + "*",
                                                 "requestStage": "Request"}]}, 8)
        except Exception:
            pass

    def _unserve(self):
        try:
            self.c.call("Fetch.disable", {}, 5)
        except Exception:
            pass
        self.c.hooks.pop("Fetch.requestPaused", None)

    def _live(self):
        try:
            return self.c is not None and self.c.eval("1+1", 2) == 2
        except Exception:
            return False

    def _wait(self, expr, timeout):
        end = time.time() + timeout
        while time.time() < end:
            try:
                v = self.c.eval(expr, 3)
                if v:
                    return v
            except Exception:
                pass
            time.sleep(0.05)
        return None

    def _cookie(self, url, kind, timeout):
        c = self.c
        if self.url != url:
            if not c.goto(url, timeout):
                return None
            self.url = url
        keys = COOKIE_KEYS.get(kind, ())
        end = time.time() + timeout
        while time.time() < end:
            try:
                cookies = c.get_cookies()
            except Exception:
                cookies = []
            hit = {ck.get("name"): ck.get("value") for ck in cookies
                   if ck.get("name") in keys}
            if hit:
                return json.dumps(hit)
            time.sleep(0.4)
        return None

    def _click_checkbox(self):
        """Click the real checkbox: 28px from the frame's left edge, vertically
        centred inside the 78px anchor row."""
        try:
            box = self.c.eval(
                "(()=>{for(const f of document.querySelectorAll('iframe')){"
                "const r=f.getBoundingClientRect();"
                "if(r.width>100&&r.width<400&&r.height>40&&r.height<120&&r.y>=0)"
                "{return JSON.stringify({x:r.x,y:r.y,w:r.width,h:r.height})}}"
                "return null})()", 4)
        except Exception:
            return False
        if not box or not box.startswith('{"x"'):
            return False
        p = json.loads(box)
        self.c.click(p["x"] + 28, p["y"] + p["h"] / 2)
        return True

    def _click(self, selector, dx=30, dy=None):
        try:
            box = self.c.eval(
                "(()=>{const f=document.querySelector(%s);"
                "if(!f)return null;const r=f.getBoundingClientRect();"
                "if(r.width<20||r.y<0)return null;"
                "return JSON.stringify({x:r.x,y:r.y,w:r.width,h:r.height})})()"
                % json.dumps(selector), 3)
        except Exception:
            return
        if box and box.startswith('{"x":'):
            p = json.loads(box)
            x = p["x"] + dx
            y = p["y"] + (p["h"] / 2 if dy is None else dy)
            self.c.click(x, y)

    def _recaptcha_v2(self, timeout, invisible=False):
        tok = self._wait("window.__t||''", 6)
        if tok:
            return tok
        if not invisible:
            if not self._click_checkbox():
                self._click("iframe[title*='reCAPTCHA']", 28)
        tok = self._wait("window.__t||''", timeout)
        if tok:
            return tok
        try:
            self.c.eval("try{window.grecaptcha.execute()}catch(e){}", 3)
        except Exception:
            pass
        return self._wait("window.__t||''", 10)

    def _recaptcha_v3(self, sitekey, action, timeout):
        tok = self._wait("window.__t||''", timeout)
        if tok:
            return tok
        try:
            self.c.eval(
                "(()=>{if(!window.grecaptcha)return;window.grecaptcha.ready(function(){"
                "window.grecaptcha.execute(%s,{action:%s}).then(function(t){window.__t=t})"
                "})})()" % (json.dumps(sitekey), json.dumps(action or "verify")), 4)
        except Exception:
            pass
        return self._wait("window.__t||''", timeout)

    def _hcaptcha(self, timeout):
        tok = self._wait("window.__t||''", 6)
        if tok:
            return tok
        if not self._click_checkbox():
            self._click("iframe[title*='hCaptcha'], iframe[src*='hcaptcha']", 30)
        tok = self._wait("window.__t||''", timeout)
        if tok:
            return tok
        try:
            self.c.eval("try{window.hcaptcha.execute()}catch(e){}", 3)
        except Exception:
            pass
        return self._wait("window.__t||''", 10)

    def _turnstile(self, sitekey, action, cdata, timeout):
        c = self.c
        if c.eval("typeof window.turnstile", 2) != "object":
            return None
        opts = {"sitekey": sitekey}
        if action:
            opts["action"] = action
        if cdata:
            opts["cdata"] = cdata
        c.eval("window.__t='';window.__e='';"
               "(()=>{const o=%s;o.callback=t=>{window.__t=t};"
               "o['error-callback']=e=>{window.__e=String(e);return true};"
               "if(window.__w){try{window.turnstile.reset(window.__w);return}catch(e){}}"
               "let d=document.getElementById('cf');"
               "if(!d){d=document.createElement('div');d.id='cf';"
               "d.style.cssText='position:fixed;top:0;left:0;z-index:2147483647';"
               "document.body.appendChild(d)}"
               "window.__w=window.turnstile.render('#cf',o)})()" % json.dumps(opts), 6)
        end = time.time() + timeout
        clicked = 0
        while time.time() < end:
            t = c.eval("window.__t||''", 3)
            if t:
                return t
            if c.eval("window.__e||''", 3):
                return None
            if clicked < 2 and c.eval("document.querySelectorAll('iframe').length", 3):
                if not self._click_checkbox():
                    self._click("iframe", 30)
                clicked += 1
            time.sleep(0.05)
        return None

    def clear(self):
        try:
            self.c.eval("window.__t='';window.__e='';", 2)
        except Exception:
            pass
        self.kind = None
        self.sitekey = None
        self.url = None

    def close(self):
        try:
            self.c.shutdown()
        except Exception:
            pass
