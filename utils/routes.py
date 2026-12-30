from fastapi import Query
from fastapi.responses import JSONResponse

from utils.config import SID, PROXY
from utils.logger import logger


def register_routes(app, server):
    def pool():
        return server.pool

    def submit(url, sitekey, action=None, cdata=None, timeout=0, sid=""):
        p = pool()
        if p is None or not p.available():
            return JSONResponse({"status": "error", "value": "pool not ready"}, 503)
        tid = p.submit(url, sitekey, action, cdata, timeout, sid)
        logger.info("task %s" % tid)
        return JSONResponse({"task_id": tid, "status": "accepted",
                             "workers": len(p.workers)}, 202)

    @app.get("/turnstile")
    async def turnstile(url: str = Query(...), sitekey: str = Query(...),
                        action: str = Query(None), cdata: str = Query(None),
                        timeout: int = Query(0), sid: str = Query(None)):
        return submit(url, sitekey, action, cdata, timeout, sid)

    @app.get("/result")
    async def result(id: str = Query(...)):
        p = pool()
        if p is None:
            return JSONResponse({"status": "error", "value": "not ready"}, 503)
        r = p.get(id)
        if not r:
            return JSONResponse({"status": "error", "value": "not_found"}, 404)
        if r["status"] == "process":
            return JSONResponse(r, 202)
        p.pop(id)
        return JSONResponse(r, 200 if r["status"] == "success" else 500)

    @app.get("/health")
    async def health():
        p = pool()
        return {
            "status": "ok",
            "sid": SID,
            "workers": len(p.workers) if p else 0,
            "proxy": bool(PROXY),
            "stats": server.stats.summary() if server.stats else {},
        }

    @app.get("/stats")
    async def stats():
        return server.stats.summary() if server.stats else {}
