from __future__ import annotations

import os
import subprocess
import sys
import uuid

import pytest

from app_support import processes, win32
from app_support.one_copy import ENDING_TAKES_AT_MOST_S, NamedMemory, OneCopy

MUTEX = "Global\\Example.Copy.0123456789ab"


def _process(pid: int, *, ppid: int = 1, started: float = 100.0) -> processes.Process:
    return processes.Process(pid=pid, ppid=ppid, started=started, name="example.exe", exe="", cmdline="")


class FakeMachine:
    def __init__(self, *running: processes.Process, me: int = 7) -> None:
        self.processes = {process.pid: process for process in running}
        self.me = me
        self.ended: list[int] = []
        self.stuck: set[int] = set()
        self.waited: list[tuple[int, float]] = []

    def running(self) -> list[processes.Process]:
        return list(self.processes.values())

    def started(self, pid: int) -> float:
        return self.processes[pid].started

    def end(self, pid: int) -> bool:
        self.ended.append(pid)
        if pid not in self.stuck:
            self.processes.pop(pid, None)
        return True

    def wait_for_end(self, pid: int, within_s: float) -> bool:
        self.waited.append((pid, within_s))
        return pid not in self.processes


class FakeMutexes:
    def __init__(self, *, held: bool = False) -> None:
        self.held = held

    def claim(self, name: str) -> int | None:
        if self.held:
            return None
        self.held = True
        return 99


class FakeBoard:
    def __init__(self) -> None:
        self.said = b""

    def write(self, said: bytes) -> None:
        self.said = said

    def read(self) -> bytes:
        return self.said


@pytest.fixture
def board() -> FakeBoard:
    return FakeBoard()


def _copy(board: FakeBoard, machine: FakeMachine, mutexes: FakeMutexes) -> OneCopy:
    return OneCopy(MUTEX, claim=mutexes.claim, board=board, machine=machine)


def test_the_copy_that_claims_is_the_one_another_copy_ends(board):
    holder = FakeMachine(_process(7, started=100.0), me=7)
    _copy(board, holder, FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7, started=100.0), _process(8, started=200.0), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == [7]


def test_a_copy_that_could_not_claim_leaves_the_holders_record_alone(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    _copy(board, FakeMachine(_process(8, started=200.0), me=8), FakeMutexes(held=True)).claim()
    newcomer = FakeMachine(_process(7), _process(9, started=300.0), me=9)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == [7]


def test_ending_the_other_copy_ends_everything_it_started(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7), _process(70, ppid=7, started=110.0),
                           _process(700, ppid=70, started=120.0), _process(5, started=50.0),
                           _process(8, started=200.0), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == [7, 70, 700]


def test_a_process_that_was_given_the_holders_number_after_it_ended_is_left_running(board):
    _copy(board, FakeMachine(_process(7, started=100.0), me=7), FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7, started=150.0), _process(8, started=200.0), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == []


def test_a_copy_never_ends_the_process_it_runs_in(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    same_process = FakeMachine(_process(7), me=7)

    _copy(board, same_process, FakeMutexes(held=True)).end_the_other()

    assert (same_process.ended, same_process.waited) == ([], [])


def test_with_no_holder_recorded_nothing_is_ended(board):
    newcomer = FakeMachine(_process(7), _process(8, started=200.0), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == []


def test_a_copy_that_will_not_end_is_waited_for_only_so_long(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7), _process(8, started=200.0), me=8)
    newcomer.stuck.add(7)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.waited == [(7, ENDING_TAKES_AT_MOST_S)]


_HOLD_THE_COPY = """
import sys, time
from app_support.one_copy import OneCopy
handle = OneCopy(sys.argv[1]).claim()
print(handle is not None, flush=True)
time.sleep(120)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="the copies are held by Windows' named mutexes")
def test_a_real_copy_holding_the_name_is_ended_and_the_name_can_then_be_claimed():
    name = f"Local\\Example.Copy.{uuid.uuid4().hex}"
    holder = subprocess.Popen([sys._base_executable, "-c", _HOLD_THE_COPY, name],
                              stdout=subprocess.PIPE, text=True,
                              env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    try:
        assert holder.stdout.readline().strip() == "True"
        newcomer = OneCopy(name)
        assert newcomer.claim() is None

        newcomer.end_the_other()
        claimed = newcomer.claim()

        assert holder.wait() != 0
        assert claimed is not None
        win32.release_mutex(claimed)
    finally:
        holder.kill()


@pytest.mark.skipif(sys.platform != "win32", reason="the holder is written where Windows' named memory keeps it")
def test_the_holder_is_said_only_for_as_long_as_the_copy_that_said_it_runs():
    name = f"Local\\Example.Copy.{uuid.uuid4().hex}"
    child = subprocess.run([sys._base_executable, "-c", _SAY_AND_LEAVE, name], check=True,
                           env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})

    assert child.returncode == 0
    assert NamedMemory(name).read() == b""


def test_the_holder_said_in_named_memory_is_read_back_by_another_reader():
    name = f"Local\\Example.Copy.{uuid.uuid4().hex}"
    NamedMemory(name).write(b'{"pid": 7, "started": 100.0}')

    assert NamedMemory(name).read() == b'{"pid": 7, "started": 100.0}'


_SAY_AND_LEAVE = """
import sys
from app_support.one_copy import NamedMemory
NamedMemory(sys.argv[1]).write(b'{"pid": 7, "started": 100.0}')
"""
