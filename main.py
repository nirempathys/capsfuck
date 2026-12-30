import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse

from utils.config import (HOST, PORT, WORKERS, CLEANUP_INTERVAL, TASK_TIMEOUT,
                          LOGS_DIR, SID)
from utils.logger import logger
from utils.pool import Pool
from utils.routes import register_routes
from utils.stats import Stats


class Capsfuck:
    def __init__(self):
        self.pool = None
        self.stats = None
        self.app = FastAPI(title="capsfuck", lifespan=self.life)
        register_routes(self.app, self)

    @asynccontextmanager
    async def life(self, app):
        if not SID:
            logger.warning("sid kosong. jalankan: capsfuck setup")
        self.stats = Stats(str(LOGS_DIR / "capsfuck.db"))
        self.pool = Pool(WORKERS or None, logger.info, TASK_TIMEOUT, self.stats)
        n = await asyncio.to_thread(self.pool.boot)
        logger.success("%d workers online" % n)
        task = asyncio.create_task(self.reap())
        try:
            yield
        finally:
            task.cancel()
            self.pool.close()
            logger.info("stopped")

    async def reap(self):
        while True:
            await asyncio.sleep(CLEANUP_INTERVAL)
            self.pool.gc()


_app = Capsfuck()

_base = __import__("pathlib").Path(__file__).resolve().parent


@_app.app.get("/docs.html", include_in_schema=False)
async def docs_page():
    return FileResponse(str(_base / "docs.html"), media_type="text/html")


app = _app.app

if __name__ == "__main__":
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False)
