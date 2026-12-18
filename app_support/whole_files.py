from __future__ import annotations

import errno
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from app_support.file_channel import retried_while_held

_PASSED_OVER_BY_PCLOUDS_SYNC = ".part"
_IN_USE_TRIES = 10
_IN_USE_WAIT_SECONDS = 0.2


# Windows refuses to move or delete a file a player still has open, and a player told to let go of one closes it a moment later, on a thread of its own.
def retry_while_in_use[T](action: Callable[[], T]) -> T:
    return retried_while_held(action, attempts=_IN_USE_TRIES, delay_s=_IN_USE_WAIT_SECONDS)


def take_its_place(new: Path, old: Path) -> None:
    try:
        dated = old.stat().st_mtime
    except FileNotFoundError:
        dated = None
    move_a_whole_file(new, old)
    if dated is not None:
        date_as_made(old, dated + 1)


def move_a_whole_file(whole: Path, final: Path) -> None:
    try:
        whole.replace(final)
    except OSError as refused:
        if refused.errno != errno.EXDEV:
            raise
        _copy_then_rename(whole, final)
        whole.unlink()


def _copy_then_rename(whole: Path, final: Path) -> None:
    arriving = final.parent / f"{whole.name}{_PASSED_OVER_BY_PCLOUDS_SYNC}"
    try:
        shutil.copyfile(whole, arriving)
        arriving.replace(final)
    finally:
        arriving.unlink(missing_ok=True)


def date_as_made(video: Path, made: float) -> None:
    os.utime(video, (time.time(), made))
