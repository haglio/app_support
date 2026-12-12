from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path

from .bell import ListeningBell, Wakeup
from .file_channel import publish_whole
from .processes import is_running

DEFAULT_INTERVAL_SECONDS = 900.0

_MARKER_DIR = ("app_support", "peer-watch")

log = logging.getLogger(__name__)


def _the_one_spelling_of_the_marker(key: str, environ: Mapping[str, str]) -> Path:
    base = environ.get("LOCALAPPDATA") or Path.home()
    return Path(base).joinpath(*_MARKER_DIR) / f"{key}.txt"


def _running_as_file(key: str, environ: Mapping[str, str]) -> Path:
    marker = _the_one_spelling_of_the_marker(key, environ)
    return marker.with_name(f"{key}-runs-as.txt")


def _runs_as(key: str, environ: Mapping[str, str]) -> int | None:
    try:
        return int(_running_as_file(key, environ).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def stand_down(key: str, *, environ: Mapping[str, str] = os.environ) -> None:
    marker = _the_one_spelling_of_the_marker(key, environ)
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} closed on purpose; peers leave "
            "it down until it is started again\n",
            encoding="utf-8",
        )
    except OSError:
        log.exception("Could not write the stand-down marker %s", marker)


def clear_stand_down(key: str, *, environ: Mapping[str, str] = os.environ, pid: int | None = None) -> None:
    marker = _the_one_spelling_of_the_marker(key, environ)
    try:
        marker.unlink(missing_ok=True)
    except OSError:
        log.exception("Could not clear the stand-down marker %s", marker)
    _say_it_runs(_running_as_file(key, environ), os.getpid() if pid is None else pid)


def _say_it_runs(runs_as: Path, pid: int) -> None:
    try:
        runs_as.parent.mkdir(parents=True, exist_ok=True)
        publish_whole(runs_as, str(pid))
    except OSError:
        log.exception("Could not say in %s which process runs", runs_as)


def is_stood_down(key: str, *, environ: Mapping[str, str] = os.environ) -> bool:
    try:
        return _the_one_spelling_of_the_marker(key, environ).exists()
    except OSError:
        return False


@dataclass(frozen=True)
class Surroundings:
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    now: Callable[[], float] = time.monotonic
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)


_THIS_COMPUTER = Surroundings()


class _Found(Enum):
    UP = auto()
    STOOD_DOWN = auto()
    GONE = auto()


class PeerWatch:
    def __init__(
        self,
        *,
        peer_key: str,
        is_up: Callable[[], bool],
        launch: Callable[[], None],
        logger: logging.Logger | None = None,
        surroundings: Surroundings = _THIS_COMPUTER,
    ):
        self._peer_key = peer_key
        self._is_up = is_up
        self._launch = launch
        self._interval = surroundings.interval_seconds
        self._now = surroundings.now
        self._log = logger or log
        self._environ = surroundings.environ
        self._checked_at: float | None = None
        self._bell: ListeningBell | None = None
        self._woken: Wakeup | None = None
        self._watching: threading.Thread | None = None
        self._closing = False

    def start(self) -> None:
        self._woken = Wakeup()
        self._bell = ListeningBell(_running_as_file(self._peer_key, self._environ), on_ring=self._woken.ring)
        self._watching = threading.Thread(target=self._watch, daemon=True, name=f"watching {self._peer_key}")
        self._watching.start()

    def close(self) -> None:
        if self._watching is None:
            return
        self._closing = True
        self._woken.ring()
        self._bell.ring_here()
        self._watching.join()
        self._bell.close()
        self._woken.close()
        self._watching = None

    def _watch(self) -> None:
        while not self._closing:
            self._bell.wait(0)
            if self._closing:
                return
            found = self._start_it_if_it_is_gone()
            if found is _Found.STOOD_DOWN:
                self._bell.wait(None)
            elif found is _Found.GONE or self._it_ended():
                self._bell.wait(self._interval)

    def _it_ended(self) -> bool:
        pid = _runs_as(self._peer_key, self._environ)
        if pid is not None and not is_running(pid):
            return True
        return self._woken.wait_for_a_ring_or_the_end_of(pid)

    def _is_due(self) -> bool:
        return self._checked_at is None or self._now() - self._checked_at >= self._interval

    def tick(self) -> None:
        if not self._is_due():
            return
        self._checked_at = self._now()
        self._start_it_if_it_is_gone()

    def _start_it_if_it_is_gone(self) -> _Found:
        try:
            if self._is_up():
                return _Found.UP
            if is_stood_down(self._peer_key, environ=self._environ):
                self._log.debug("%s is down but stood down; leaving it", self._peer_key)
                return _Found.STOOD_DOWN
            self._log.info("%s is not running; starting it", self._peer_key)
            self._launch()
        except Exception:
            self._log.exception("Peer watch for %s failed", self._peer_key)
        return _Found.GONE
