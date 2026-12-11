import logging
from logging.config import dictConfig

from credits_service.bootstrap.settings import AppEnv


def configure_logging(level: str, *, app_env: AppEnv) -> None:
    # Third-party loggers can have their own DEBUG handlers outside the root logger.
    logging.disable(logging.DEBUG if app_env == "prod" else logging.NOTSET)
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
            },
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "level": level,
                    "formatter": "default",
                    "stream": "ext://sys.stdout",
                },
            },
            "root": {"handlers": ["stdout"], "level": level},
        }
    )
