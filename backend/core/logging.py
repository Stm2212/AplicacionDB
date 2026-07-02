import json
import logging
import os
import sys
from typing import Any

from loguru import logger as loguru_logger

from backend.core.config import settings


class InterceptHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = loguru_logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        loguru_logger.opt(depth=6, exception=record.exc_info).log(level, record.getMessage())


def setup_logging() -> None:
    loguru_logger.remove()

    level = settings.LOG_LEVEL.upper()
    in_container = os.getenv("IN_DOCKER", "").lower() in ("1", "true", "yes")

    if settings.LOG_FORMAT == "json":

        def serialize(record):
            subset = {
                "timestamp": record["time"].isoformat(),
                "level": record["level"].name,
                "module": record["name"],
                "function": record["function"],
                "line": record["line"],
                "message": record["message"],
            }
            if record.get("exception"):
                subset["exception"] = str(record["exception"])
            return json.dumps(subset)

        loguru_logger.add(
            sys.stdout,
            format=serialize,
            level=level,
            colorize=False,
        )
    else:
        loguru_logger.add(
            sys.stdout,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> "
                "| <level>{level: <8}</level> "
                "| <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> "
                "- <level>{message}</level>"
            ),
            level=level,
            colorize=True,
        )

    if not in_container:
        log_dir = "logs"
        os.makedirs(log_dir, exist_ok=True)
        if settings.LOG_FORMAT == "json":
            loguru_logger.add(
                os.path.join(log_dir, "app.json"),
                format=serialize,
                level=level,
                retention="30 days",
                compression="gz",
            )
        else:
            loguru_logger.add(
                os.path.join(log_dir, "app.log"),
                format=(
                    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | "
                    "{name}:{function}:{line} - {message}"
                ),
                level=level,
                retention="30 days",
            )

    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)
    for log_name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        logging.getLogger(log_name).handlers = [InterceptHandler()]


def get_logger(name: str) -> Any:
    return loguru_logger.bind(name=name)
