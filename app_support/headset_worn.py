from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app_support import processes, win32
from app_support.bell import ListeningBell, ring
from app_support.live_session import this_process_desktop

HEADSET_WORN = "Local\\Haglio.HeadsetWorn"
PUT_ON_OR_TAKEN_OFF = Path("Haglio.HeadsetWorn.changed")
TEST_RUNS_LISTENING_AT_ONCE = 16


def is_worn() -> bool:
    return win32.is_mutex_held(HEADSET_WORN)


def whenever_it_changes(then: Callable[[], None]) -> ListeningBell:
    return ListeningBell(PUT_ON_OR_TAKEN_OFF, on_ring=then, listeners=TEST_RUNS_LISTENING_AT_ONCE)


class HeadsetWornMark:
    def __init__(self, *, desktop: Callable[[], str | None] = this_process_desktop) -> None:
        self._his = processes.whose(desktop()) == processes.HIS
        self._worn = False
        self._held: int | None = None

    def say(self, worn: bool) -> None:
        if worn == self._worn or not self._his:
            return
        self._worn = worn
        if worn:
            self._held = win32.share_mutex(HEADSET_WORN)
        elif self._held:
            win32.release_mutex(self._held)
        ring(PUT_ON_OR_TAKEN_OFF, listeners=TEST_RUNS_LISTENING_AT_ONCE)

    def __enter__(self) -> HeadsetWornMark:
        return self

    def __exit__(self, *raised: object) -> None:
        self.say(False)
