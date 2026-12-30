from typing import Optional

from fastapi import Body, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from utils import sysinfo
from utils.config import SID, PROXY
from utils.logger import logger

TYPES = ("turnstile", "recaptcha", "hcaptcha", "cloudflare", "datadome",
         "perimeterx", "akamai", "awswaf")

EXAMPLES = {
    "turnstile": {"type": "turnstile", "sitekey": "0x4AAAAAAA...",
                  "url": "https://target.com"},
    "recaptcha_v2": {"type": "recaptcha", "version": "v2", "sitekey": "6Lf...",
                     "url": "https://target.com/form"},
    "recaptcha_v3": {"type": "recaptcha", "version": "v3", "sitekey": "6Lc...",
                     "url": "https://target.com", "action": "login"},
    "hcaptcha": {"type": "hcaptcha", "sitekey": "10000000-ffff-ffff-ffff-000000000001",
                 "url": "https://target.com"},
    "cloudflare": {"type": "cloudflare", "url": "https://protected.example.com"},
}


class SolveRequest(BaseModel):
    type: str = Field("turnstile", description=" ".join(TYPES))
    sitekey: Optional[str] = Field(None, description="Sitekey for token types.")
    url: Optional[str] = Field(None, description="Target page.")
    action: Optional[str] = Field(None, description="Widget action.")
    cdata: Optional[str] = Field(None, description="Turnstile cdata.")
    version: Optional[str] = Field(None, description="reCAPTCHA: v2 | v3 | invisible.")
    enterprise: Optional[bool] = Field(False, description="reCAPTCHA enterprise.js.")
    timeout: Optional[int] = Field(0, description="Seconds. 0 uses config.")
    sid: Optional[str] = Field(None, description="Override instance SID.")
    proxy: Optional[str] = Field(None, description="scheme://user:pass@host:port")


def register_routes(app, server):
    def pool():
        return server.pool

    def submit(req: dict):
        p = pool()
        if p is None or not p.available():
            return JSONResponse({"status": "error", "value": "pool not ready"}, 503)
        t = (req.get("type") or "turnstile").lower()
        if t not in TYPES:
            return JSONResponse({"status": "error",
                                 "value": "unknown type, see /solve docs"}, 400)
        if t in ("cloudflare", "datadome", "perimeterx", "akamai", "awswaf"):
            if not req.get("url"):
                return JSONResponse({"status": "error", "value": "url required"}, 400)
        elif not req.get("sitekey"):
            return JSONResponse({"status": "error", "value": "sitekey required"}, 400)
        try:
            tid = p.submit(req)
        except OverflowError:
            snap = p.snapshot()
            return JSONResponse({"status": "error", "value": "queue full",
                                 "queued": snap["queued"],
                                 "queue_max": snap["capacity"]["queue_max"]}, 429)
        snap = p.snapshot()
        logger.info("%s %s (queue %d)" % (t, tid, snap["queued"]))
        return JSONResponse({"task_id": tid, "status": "accepted", "type": t,
                             "workers": snap["workers"], "queued": snap["queued"],
                             "queue_max": snap["capacity"]["queue_max"]}, 202)

    @app.post("/solve")
    async def solve(req: SolveRequest = Body(..., openapi_examples=EXAMPLES)):
        return submit(req.dict())

    @app.get("/turnstile")
    async def turnstile(url: str = Query(...), sitekey: str = Query(...),
                        action: str = Query(None), cdata: str = Query(None),
                        timeout: int = Query(0), sid: str = Query(None),
                        proxy: str = Query(None)):
        return submit({"type": "turnstile", "url": url, "sitekey": sitekey,
                       "action": action, "cdata": cdata, "timeout": timeout,
                       "sid": sid, "proxy": proxy})

    @app.get("/recaptchav2")
    async def recaptchav2(url: str = Query(...), sitekey: str = Query(...),
                          timeout: int = Query(0), sid: str = Query(None),
                          proxy: str = Query(None)):
        return submit({"type": "recaptcha", "version": "v2", "url": url,
                       "sitekey": sitekey, "timeout": timeout, "sid": sid,
                       "proxy": proxy})

    @app.get("/recaptchav2invisible")
    async def recaptchav2invisible(url: str = Query(...), sitekey: str = Query(...),
                                   timeout: int = Query(0), sid: str = Query(None)):
        return submit({"type": "recaptcha", "version": "invisible", "url": url,
                       "sitekey": sitekey, "timeout": timeout, "sid": sid})

    @app.get("/recaptchav2enterprise")
    async def recaptchav2enterprise(url: str = Query(...), sitekey: str = Query(...),
                                    timeout: int = Query(0), sid: str = Query(None)):
        return submit({"type": "recaptcha", "version": "v2", "enterprise": True,
                       "url": url, "sitekey": sitekey, "timeout": timeout, "sid": sid})

    @app.get("/recaptchav3")
    async def recaptchav3(url: str = Query(...), sitekey: str = Query(...),
                          action: str = Query(None), timeout: int = Query(0),
                          sid: str = Query(None)):
        return submit({"type": "recaptcha", "version": "v3", "url": url,
                       "sitekey": sitekey, "action": action, "timeout": timeout,
                       "sid": sid})

    @app.get("/recaptchav3enterprise")
    async def recaptchav3enterprise(url: str = Query(...), sitekey: str = Query(...),
                                    action: str = Query(None), timeout: int = Query(0),
                                    sid: str = Query(None)):
        return submit({"type": "recaptcha", "version": "v3", "enterprise": True,
                       "url": url, "sitekey": sitekey, "action": action,
                       "timeout": timeout, "sid": sid})

    @app.get("/hcaptcha")
    async def hcaptcha(url: str = Query(...), sitekey: str = Query(...),
                       timeout: int = Query(0), sid: str = Query(None),
                       proxy: str = Query(None)):
        return submit({"type": "hcaptcha", "url": url, "sitekey": sitekey,
                       "timeout": timeout, "sid": sid, "proxy": proxy})

    @app.get("/cloudflare")
    async def cloudflare(url: str = Query(...), timeout: int = Query(0),
                         sid: str = Query(None), proxy: str = Query(None)):
        return submit({"type": "cloudflare", "url": url, "timeout": timeout,
                       "sid": sid, "proxy": proxy})

    @app.get("/result")
    async def result(id: str = Query(...)):
        p = pool()
        if p is None:
            return JSONResponse({"status": "error", "value": "not ready"}, 503)
        r = p.get(id)
        if not r:
            return JSONResponse({"status": "error", "value": "not_found"}, 404)
        if r["status"] in ("process", "queued"):
            return JSONResponse(r, 202)
        p.pop(id)
        code = 200 if r["status"] == "success" else (
            408 if r["status"] in ("timeout", "cancelled") else 500)
        return JSONResponse(r, code)

    @app.get("/health")
    async def health():
        p = pool()
        m = sysinfo.mem()
        out = {"status": "ok", "sid": SID, "proxy": bool(PROXY),
               "types": list(TYPES),
               "ram": {"total": m["total"], "avail": m["avail"], "percent": m["percent"]},
               "pressure": sysinfo.pressure()}
        if p:
            out.update(p.snapshot())
        out["stats"] = server.stats.summary() if server.stats else {}
        return out

    @app.post("/cancel")
    async def cancel(id: str = Query(...)):
        p = pool()
        if p is None:
            return JSONResponse({"status": "error", "value": "not ready"}, 503)
        return {"task_id": id, "cancelled": p.cancel(id)}

    @app.get("/queue")
    async def queue_view():
        p = pool()
        return p.snapshot() if p else {}

    @app.get("/stats")
    async def stats():
        return server.stats.summary() if server.stats else {}
