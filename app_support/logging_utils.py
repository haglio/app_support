from __future__ import annotations

import contextlib
import faulthandler
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

_A_LINE_IN_A_LOG_FILE = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class _SharedWithOtherPrograms(logging.handlers.RotatingFileHandler):
    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        self.let_go()

    def let_go(self) -> None:
        if self.stream is not None:
            self.stream.close()
            self.stream = None

    def doRollover(self) -> None:
        with contextlib.suppress(PermissionError):
            super().doRollover()


def kept_in_a_file(log_file: Path) -> logging.handlers.RotatingFileHandler:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    kept = _SharedWithOtherPrograms(log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    kept.let_go()
    kept.setFormatter(logging.Formatter(_A_LINE_IN_A_LOG_FILE))
    return kept


def configure_logging(name: str, log_file: Path, *, console: bool = False) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    while logger.handlers:
        handler = logger.handlers.pop()
        handler.close()

    logger.addHandler(kept_in_a_file(log_file))

    if console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(logging.Formatter(_A_LINE_IN_A_LOG_FILE))
        logger.addHandler(console_handler)

    return logger


def install_exception_logging(logger: logging.Logger) -> None:
    def _log(where: str, exc_type, exc, tb) -> None:
        if exc_type is KeyboardInterrupt:
            return
        logger.critical("Unhandled exception in %s", where, exc_info=(exc_type, exc, tb))

    def _sys_excepthook(exc_type, exc, tb):
        _log("sys.excepthook", exc_type, exc, tb)

    def _thread_excepthook(args):
        thread_name = getattr(args.thread, "name", "unknown")
        _log(f"thread:{thread_name}", args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = _sys_excepthook
    threading.excepthook = _thread_excepthook


def enable_faulthandler(log_file: Path):
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fp = log_file.open("a", encoding="utf-8", buffering=1)
    faulthandler.enable(fp, all_threads=True)
    return fp
