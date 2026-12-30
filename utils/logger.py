import os
import sys

from loguru import logger

from utils.config import LOGS_DIR, LOG_LEVEL, LOG_ROTATION, LOG_RETENTION

LOGS_DIR.mkdir(parents=True, exist_ok=True)

logger.remove()
logger.add(
    sys.stderr,
    level=LOG_LEVEL,
    format="\x1b[2m{time:HH:mm:ss}\x1b[0m \x1b[36m{level: <7}\x1b[0m {message}",
)
logger.add(
    str(LOGS_DIR / "capsfuck.log"),
    level=LOG_LEVEL,
    rotation=LOG_ROTATION,
    retention=LOG_RETENTION,
    compression="zip",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}",
)
