"""Central logging configuration for the application and Uvicorn."""

import logging
from logging.config import dictConfig
from time import gmtime


class UTCFormatter(logging.Formatter):
    """Format timestamps in UTC independently of the host timezone."""

    converter = staticmethod(gmtime)


def configure_logging(log_level: str) -> None:
    """Write log records to stdout with UTC timestamps and logger names."""
    dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "()": UTCFormatter,
                "format": "timestamp=%(asctime)sZ level=%(levelname)s "
                "logger=%(name)s message=%(message)s",
                "datefmt": "%Y-%m-%dT%H:%M:%S",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "standard",
                "stream": "ext://sys.stdout",
            },
        },
        "root": {"handlers": ["console"], "level": log_level},
        "loggers": {
            "uvicorn": {"handlers": [], "level": "NOTSET", "propagate": True},
            "uvicorn.error": {"handlers": [], "level": "NOTSET", "propagate": True},
            "uvicorn.access": {"handlers": [], "level": "NOTSET", "propagate": True},
        },
    })
