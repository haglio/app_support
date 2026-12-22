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


def spared_for_test_runs(every: int) -> int:
    kept = max(1, every.bit_count() // 4)
    return every >> (every.bit_length() - kept) << (every.bit_length() - kept)


def processors_for_test_runs(*, is_worn: Callable[[], bool] = is_worn,
                             processors: Callable[[], win32.Processors] = win32.processors_of_this_process) -> int:
    every = processors().every
    return spared_for_test_runs(every) if is_worn() else every
