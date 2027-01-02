import logging
import sys

from core.settings import settings


class ColoredFormatter(logging.Formatter):
    """Colored console formatter for local debug mode."""

    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[35m",
        "RESET": "\033[0m",
    }

    def format(self, record: logging.LogRecord) -> str:
        if record.levelname in self.COLORS:
            record.levelname = f"{self.COLORS[record.levelname]}{record.levelname}{self.COLORS['RESET']}"
        return super().format(record)


def setup_logger(
    name: str = "privaprompt",
    level: int | None = None,
    console_output: bool = True,
) -> logging.Logger:
    """Configure a stdout-only logger (stateless & privacy-first)."""
    if level is None:
        default_level = getattr(logging, settings.log_level.upper(), logging.INFO)
        resolved = logging.DEBUG if settings.debug else default_level
        level = int(resolved)

    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.handlers.clear()

    if console_output:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(level)
        fmt = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        formatter = (
            ColoredFormatter(fmt=fmt, datefmt="%H:%M:%S")
            if settings.debug
            else logging.Formatter(fmt=fmt, datefmt="%H:%M:%S")
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger


def get_logger(name: str = "privaprompt") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        setup_logger(name=name)
    return logger


logger = get_logger()
