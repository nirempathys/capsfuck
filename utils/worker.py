import base64
import json
import threading
import time

from utils import cdp
from utils.config import proxy_server


class Worker:
    def __init__(self, idx, port):
        self.idx = idx
        self.port = port
        self.c = None
        self.lock = threading.Lock()
        self.ready = False
        self.sitekey = None
        self.url = None
        self.proxy = None

    def connect(self):
        if self.c:
            try:
                self.c.shutdown()
            except Exception:
                pass
        self.c = cdp.Cdp(port=self.port, timeout=12).open(tries=3)
        self.c.call("Emulation.setDeviceMetricsOverride",
                    {"width": 400, "height": 720, "deviceScaleFactor": 2.0, "mobile": True}, 6)
        self.ready = True
        self.sitekey = None
        self.url = None
        return True

    def apply_proxy(self):
        p = proxy_server()
        if not p:
            return None
        if self.proxy == p["url"]:
            return p
        try:
            self.c.call("Network.enable", {}, 5)
            self.c.call("Network.setExtraHTTPHeaders", {"headers": {}}, 5)
            self.c.call("Network.setProxy", {"proxyServer": "%s:%d" % (p["host"], p["port"])}, 6)
            self.proxy = p["url"]
        except Exception:
            self.proxy = None
        return p

    def prep(self, url, sitekey, timeout=25):
        c = self.c
        if self.url == url and self.sitekey == sitekey and self._live():
            return True
        self.url = url
        self.sitekey = sitekey
        self.apply_proxy()
        if not c.goto(url, timeout):
            return False
        injected = False
        end = time.time() + 12
        while time.time() < end:
            try:
                if c.eval("typeof window.turnstile", 2) == "object":
                    return True
                if not injected:
                    c.eval("(()=>{if(window.__cf)return;window.__cf=1;"
                           "const s=document.createElement('script');"
                           "s.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';"
                           "document.head.appendChild(s)})()", 4)
                    injected = True
            except Exception:
                pass
            time.sleep(0.1)
        return False

    def _live(self):
        try:
            return self.c is not None and self.c.eval("1+1", 2) == 2
        except Exception:
            return False

    def solve(self, url, sitekey, action=None, cdata=None, timeout=25):
        with self.lock:
            for _ in range(2):
                try:
                    if not self.prep(url, sitekey):
                        self.connect()
                        continue
                    tok = self._once(sitekey, action, cdata, timeout)
                    if tok:
                        return tok
                except Exception:
                    try:
                        self.connect()
                    except Exception:
                        pass
            return None

    def _once(self, sitekey, action, cdata, timeout):
        c = self.c
        opts = {"sitekey": sitekey}
        if action:
            opts["action"] = action
        if cdata:
            opts["cdata"] = cdata
        c.eval("window.__t='';window.__e='';"
               "(()=>{const o=%s;o.callback=t=>{window.__t=t};"
               "o['error-callback']=e=>{window.__e=String(e);return true};"
               "if(window.__w){try{window.turnstile.reset(window.__w);window.__o=o;return}catch(e){}}"
               "let d=document.getElementById('cf');"
               "if(!d){d=document.createElement('div');d.id='cf';"
               "d.style.cssText='position:fixed;top:0;left:0;z-index:2147483647';"
               "document.body.appendChild(d)}"
               "window.__o=o;window.__w=window.turnstile.render('#cf',o)})()"
               % json.dumps(opts), 6)
        end = time.time() + timeout
        clicked = 0
        while time.time() < end:
            t = c.eval("window.__t||''", 3)
            if t:
                return t
            if c.eval("window.__e||''", 3):
                return None
            if clicked < 2 and c.eval("document.querySelectorAll('iframe').length", 3):
                b = c.eval("(()=>{const f=document.querySelector('iframe');if(!f)return null;"
                           "const r=f.getBoundingClientRect();"
                           "return JSON.stringify({x:r.x+r.width/2,y:r.y+r.height/2})})()", 3)
                if b and b.startswith('{"x":'):
                    p = json.loads(b)
                    if p["x"] > 0:
                        c.click(p["x"], p["y"])
                        clicked += 1
            time.sleep(0.05)
        return None

    def clear(self):
        try:
            self.c.eval("window.__t='';window.__e='';", 2)
        except Exception:
            pass

    def close(self):
        try:
            self.c.shutdown()
        except Exception:
            pass
