"""日志模块：带轮转，输出到文件+控制台"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from logging.handlers import RotatingFileHandler

_LOG_DIR = Path.home() / "bili-game-monitor" / "logs"
_LOGGER_NAME = "bili_monitor"
_logger: logging.Logger | None = None


def get_logger(level: int = logging.INFO) -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger

    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        for h in list(logger.handlers):
            logger.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_h = RotatingFileHandler(
        _LOG_DIR / "monitor.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_h.setFormatter(fmt)
    logger.addHandler(file_h)

    stream_h = logging.StreamHandler()
    stream_h.setFormatter(fmt)
    logger.addHandler(stream_h)

    _logger = logger
    return logger


def set_verbose(verbose: bool = False) -> None:
    get_logger(logging.DEBUG if verbose else logging.INFO)
