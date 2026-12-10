"""Central logging configuration (rotating file + console)."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from third_eye.config import get_settings

_CONFIGURED = False


def configure_logging(level: int = logging.INFO) -> None:
    """Configure the root `third_eye` logger once per process."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    settings = get_settings()
    logger = logging.getLogger("third_eye")
    logger.setLevel(level)
    formatter = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")

    file_handler = RotatingFileHandler(
        settings.logs_dir / "third_eye.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)
    logger.propagate = False
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a child logger such as `third_eye.auth`."""
    return logging.getLogger(f"third_eye.{name}")
