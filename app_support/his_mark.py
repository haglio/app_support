from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from app_support import processes, win32
from app_support.bell import LISTENERS_PER_PATH, ring


def _this_process_desktop() -> str | None:
    return processes.desktop_of(os.getpid())


class HisMark:
    def __init__(self, name: str, changed: Path, *, listeners: int = LISTENERS_PER_PATH,
                 desktop: Callable[[], str | None] = _this_process_desktop,
                 share: Callable[[str], int | None] = win32.share_mutex,
                 release: Callable[[int], None] = win32.release_mutex) -> None:
        self._name, self._changed, self._listeners = name, changed, listeners
        self._share, self._release = share, release
        self._his = processes.whose(desktop()) == processes.HIS
        self._held: int | None = None

    def say(self, up: bool) -> None:
        if up == bool(self._held) or not self._his:
            return
        if up:
            self._held = self._share(self._name)
            if not self._held:
                return
        else:
            self._release(self._held)
            self._held = None
        ring(self._changed, listeners=self._listeners)

    def __enter__(self) -> HisMark:
        return self

    def __exit__(self, *raised: object) -> None:
        self.say(False)
