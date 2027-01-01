from __future__ import annotations

import contextlib
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto
from functools import partial as later
from pathlib import Path

from app_support import ffmpeg_progress, mp4_index, topaz
from app_support.subprocess_utils import (
    A_CHILD_NO_KILL_ENDS_IS_LEFT_AFTER_S,
    ending_together,
    hidden_subprocess_kwargs,
)
from app_support.whole_files import retry_while_in_use, take_its_place

LINES_OF_WHAT_FFMPEG_SAID = 12
SECONDS_BETWEEN_ASKING_WHETHER_TO_STOP = 1.0


class Outcome(Enum):
    MADE = auto()
    FAILED = auto()
    STOPPED = auto()
    OUT_OF_TIME = auto()


@dataclass(frozen=True)
class Encoded:
    outcome: Outcome
    ffmpeg_said: str = ""


def encode(original: Path, partial: Path, out: Path, settings: topaz.Settings, *,
           timeout: float | None = None, should_stop: Callable[[], bool] | None = None,
           progress: Callable[[float], None] | None = None,
           popen: Callable[..., subprocess.Popen] = subprocess.Popen,
           clock: Callable[[], float] = time.monotonic) -> Encoded:
    said, told = (partial.with_name(f"{partial.name}.{stream}") for stream in ("stderr", "stdout"))
    command = topaz.command(original, partial, settings)
    if progress is not None:
        command[1:1] = ffmpeg_progress.TOLD_ON_STDOUT
        should_stop = _passing_on(told, progress, should_stop)
    try:
        with open(os.devnull if progress is None else told, "wb") as telling, open(said, "wb") as saying:
            child = popen(command, env=topaz.environment(),
                          stdin=subprocess.DEVNULL, stdout=telling, stderr=saying,
                          **hidden_subprocess_kwargs(creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS))
            ended = _waited_for(child, timeout, should_stop, clock)
        if isinstance(ended, Outcome):
            return Encoded(ended)
        if ended != 0:
            return Encoded(Outcome.FAILED, _last_lines_of(said))
        return _put_in_place(partial, out)
    finally:
        partial.unlink(missing_ok=True)
        said.unlink(missing_ok=True)
        told.unlink(missing_ok=True)


def _passing_on(told: Path, progress: Callable[[float], None],
                should_stop: Callable[[], bool] | None) -> Callable[[], bool]:
    def asked() -> bool:
        seconds = ffmpeg_progress.seconds_written(told)
        if seconds is not None:
            progress(seconds)
        return should_stop is not None and should_stop()
    return asked


def _waited_for(child: subprocess.Popen, timeout: float | None,
                should_stop: Callable[[], bool] | None, clock: Callable[[], float]) -> Outcome | int:
    with ending_together(child) as end_all:
        if should_stop is None:
            try:
                return child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                return _ended(child, end_all, Outcome.OUT_OF_TIME)
        deadline = None if timeout is None else clock() + timeout
        while not should_stop():
            left = None if deadline is None else deadline - clock()
            if left is not None and left <= 0:
                return _ended(child, end_all, Outcome.OUT_OF_TIME)
            with contextlib.suppress(subprocess.TimeoutExpired):
                return child.wait(timeout=SECONDS_BETWEEN_ASKING_WHETHER_TO_STOP if left is None
                                  else min(left, SECONDS_BETWEEN_ASKING_WHETHER_TO_STOP))
        return _ended(child, end_all, Outcome.STOPPED)


def _ended(child: subprocess.Popen, end_all: Callable[[], None], outcome: Outcome) -> Outcome:
    end_all()
    with contextlib.suppress(subprocess.TimeoutExpired):
        child.wait(timeout=A_CHILD_NO_KILL_ENDS_IS_LEFT_AFTER_S)
    return outcome


def _last_lines_of(said: Path) -> str:
    lines = said.read_bytes().decode("utf-8", errors="replace").replace("\r", "\n").splitlines()
    return "\n".join([line for line in lines if line.strip()][-LINES_OF_WHAT_FFMPEG_SAID:])


def _put_in_place(partial: Path, out: Path) -> Encoded:
    if not (partial.exists() and partial.stat().st_size > 0):
        return Encoded(Outcome.FAILED, "the encode wrote nothing")
    mp4_index.put_the_index_in_front(partial)
    try:
        retry_while_in_use(later(take_its_place, partial, out))
    except OSError as refused:
        return Encoded(Outcome.FAILED, f"it could not be put in place: {refused.strerror or refused}")
    return Encoded(Outcome.MADE)
