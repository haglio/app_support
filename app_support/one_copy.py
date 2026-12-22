from __future__ import annotations

import hashlib
import json
import mmap
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from app_support import processes, win32

ANOTHER_COPY_RUNS = 3
_BOARD_SIZE = 256
_HELD_FOR_AS_LONG_AS_THIS_PROCESS_RUNS: list[mmap.mmap] = []


class Board(Protocol):
    def write(self, said: bytes) -> None: ...

    def read(self) -> bytes: ...


class NamedMemory:
    def __init__(self, mutex: str) -> None:
        self._name = f"Local\\Haglio.Holder.{hashlib.md5(mutex.encode()).hexdigest()}"

    def write(self, said: bytes) -> None:
        memory = mmap.mmap(-1, _BOARD_SIZE, tagname=self._name)
        memory[:] = said.ljust(_BOARD_SIZE, b"\0")
        _HELD_FOR_AS_LONG_AS_THIS_PROCESS_RUNS.append(memory)

    def read(self) -> bytes:
        memory = mmap.mmap(-1, _BOARD_SIZE, tagname=self._name)
        try:
            return memory[:].rstrip(b"\0")
        finally:
            memory.close()


@dataclass(frozen=True)
class Machine:
    started: Callable[[int], int | None] = win32.process_started
    end_tree: Callable[[int], list[int]] = processes.kill_process_tree
    me: int = field(default_factory=os.getpid)


@dataclass(frozen=True)
class _Holder:
    pid: int
    started: int


class OneCopy:
    def __init__(self, mutex: str, *, claim: Callable[[str], int | None] = win32.try_acquire_mutex,
                 board: Board | None = None, machine: Machine | None = None) -> None:
        self._mutex = mutex
        self._claim = claim
        self._board = board or NamedMemory(mutex)
        self._machine = machine or Machine()

    def claim(self) -> int | None:
        handle = self._claim(self._mutex) or self._claim_after_one_that_ended()
        if handle is not None:
            me = self._machine.me
            self._board.write(json.dumps({"pid": me, "started": self._machine.started(me)}).encode())
        return handle

    def end_the_other(self) -> None:
        holder = self._the_holder()
        if holder is not None and holder.pid != self._machine.me and self._is_running(holder):
            self._machine.end_tree(holder.pid)

    def the_holder_has_ended(self) -> bool:
        return self._a_holder_that_ended() is not None

    def held_by_a_running_copy(self, *, is_held: Callable[[str], bool] = win32.is_mutex_held) -> bool:
        return is_held(self._mutex) and not self.the_holder_has_ended()

    def _claim_after_one_that_ended(self) -> int | None:
        holder = self._a_holder_that_ended()
        if holder is None:
            return None
        handle = win32.share_mutex(self._mutex)
        if handle is not None and self._claim(f"{self._mutex}.after.{holder.pid}.{holder.started}") is None:
            win32.release_mutex(handle)
            return None
        return handle

    def _a_holder_that_ended(self) -> _Holder | None:
        holder = self._the_holder()
        return None if holder is None or self._is_running(holder) else holder

    def _is_running(self, holder: _Holder) -> bool:
        return self._machine.started(holder.pid) == holder.started

    def _the_holder(self) -> _Holder | None:
        try:
            said = json.loads(self._board.read())
            return _Holder(pid=int(said["pid"]), started=int(said["started"]))
        except (ValueError, KeyError, TypeError):
            return None
