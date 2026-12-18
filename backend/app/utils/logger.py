"""Configure the shared application logger."""

import logging
import sys
import time
from threading import Lock

from pydantic import ValidationError

from app.config import get_settings


_logger_lock = Lock()


def get_logger() -> logging.Logger:
    """Return the shared application logger with a single stdout handler."""
    logger = logging.getLogger("app")

    try:
        level = get_settings().log_level
    except ValidationError:
        # Settings may be unavailable during early application startup.
        level = "INFO"

    with _logger_lock:
        logger.setLevel(level)
        logger.propagate = False

        if not logger.handlers:
            formatter = logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
            formatter.converter = time.gmtime

            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(formatter)
            logger.addHandler(handler)

    return logger
