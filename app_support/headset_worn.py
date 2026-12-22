from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app_support import win32
from app_support.bell import ListeningBell
from app_support.his_mark import HisMark

HEADSET_WORN = "Local\\Haglio.HeadsetWorn"
PUT_ON_OR_TAKEN_OFF = Path("Haglio.HeadsetWorn.changed")
TEST_RUNS_LISTENING_AT_ONCE = 16


def is_worn() -> bool:
    return win32.is_mutex_held(HEADSET_WORN)


def whenever_it_changes(then: Callable[[], None]) -> ListeningBell:
    return ListeningBell(PUT_ON_OR_TAKEN_OFF, on_ring=then, listeners=TEST_RUNS_LISTENING_AT_ONCE)


def worn_mark(**his) -> HisMark:
    return HisMark(HEADSET_WORN, PUT_ON_OR_TAKEN_OFF, listeners=TEST_RUNS_LISTENING_AT_ONCE, **his)
