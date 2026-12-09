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
    running: Callable[[], list[processes.Process]] = processes.running
    started: Callable[[int], float] = processes.started
    end_tree: Callable[[int], list[int]] = processes.kill_process_tree
    me: int = field(default_factory=os.getpid)


@dataclass(frozen=True)
class _Holder:
    pid: int
    started: float


class OneCopy:
    def __init__(self, mutex: str, *, claim: Callable[[str], int | None] = win32.try_acquire_mutex,
                 board: Board | None = None, machine: Machine | None = None) -> None:
        self._mutex = mutex
        self._claim = claim
        self._board = board or NamedMemory(mutex)
        self._machine = machine or Machine()

    def claim(self) -> int | None:
        handle = self._claim(self._mutex)
        if handle is not None:
            me = self._machine.me
            self._board.write(json.dumps({"pid": me, "started": self._machine.started(me)}).encode())
        return handle

    def end_the_other(self) -> None:
        holder = self._the_holder()
        among = {process.pid: process for process in self._machine.running()}
        it = among.get(holder.pid) if holder else None
        if it is None or it.pid == self._machine.me or it.started != holder.started:
            return
        self._machine.end_tree(it.pid)

    def _the_holder(self) -> _Holder | None:
        try:
            said = json.loads(self._board.read())
            return _Holder(pid=int(said["pid"]), started=float(said["started"]))
        except (ValueError, KeyError, TypeError):
            return None
