from __future__ import annotations

import os
import subprocess
import sys
import uuid

import pytest

from app_support import processes, win32
from app_support.one_copy import NamedMemory, OneCopy

MUTEX = "Global\\Example.Copy.0123456789ab"


def _process(pid: int, *, ppid: int = 1, started: int = 100) -> processes.Process:
    return processes.Process(pid=pid, ppid=ppid, started=started, name="example.exe", exe="", cmdline="")


class FakeMachine:
    def __init__(self, *running: processes.Process, me: int = 7) -> None:
        self.processes = {process.pid: process for process in running}
        self.me = me
        self.ended: list[int] = []

    def started(self, pid: int) -> int | None:
        found = self.processes.get(pid)
        return found and found.started

    def end_tree(self, pid: int) -> list[int]:
        self.ended.append(pid)
        self.processes.pop(pid, None)
        return []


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
    holder = FakeMachine(_process(7, started=100), me=7)
    _copy(board, holder, FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7, started=100), _process(8, started=200), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == [7]


def test_a_copy_that_could_not_claim_leaves_the_holders_record_alone(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    _copy(board, FakeMachine(_process(7), _process(8, started=200), me=8), FakeMutexes(held=True)).claim()
    newcomer = FakeMachine(_process(7), _process(9, started=300), me=9)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == [7]


def test_a_process_that_was_given_the_holders_number_after_it_ended_is_left_running(board):
    _copy(board, FakeMachine(_process(7, started=100), me=7), FakeMutexes()).claim()
    newcomer = FakeMachine(_process(7, started=150), _process(8, started=200), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == []


def test_a_copy_never_ends_the_process_it_runs_in(board):
    _copy(board, FakeMachine(_process(7), me=7), FakeMutexes()).claim()
    same_process = FakeMachine(_process(7), me=7)

    _copy(board, same_process, FakeMutexes(held=True)).end_the_other()

    assert same_process.ended == []


def test_with_no_holder_recorded_nothing_is_ended(board):
    newcomer = FakeMachine(_process(7), _process(8, started=200), me=8)

    _copy(board, newcomer, FakeMutexes(held=True)).end_the_other()

    assert newcomer.ended == []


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


def test_the_holder_has_ended_once_its_process_is_gone_or_its_pid_is_another_programs(board):
    _copy(board, FakeMachine(_process(7, started=100), me=7), FakeMutexes()).claim()

    def has_ended(*running) -> bool:
        return _copy(board, FakeMachine(*running, me=8), FakeMutexes(held=True)).the_holder_has_ended()

    assert not has_ended(_process(7, started=100))
    assert has_ended()
    assert has_ended(_process(7, started=555))


def test_a_name_is_held_by_a_running_copy_only_while_windows_holds_it_for_one_that_still_runs(board):
    _copy(board, FakeMachine(_process(7, started=100), me=7), FakeMutexes()).claim()

    def running_copy(*running, held=True) -> bool:
        copy = _copy(board, FakeMachine(*running, me=8), FakeMutexes(held=True))
        return copy.held_by_a_running_copy(is_held=lambda name: held)

    assert running_copy(_process(7, started=100))
    assert not running_copy()
    assert not running_copy(_process(7, started=100), held=False)


def test_a_holder_nobody_wrote_down_is_not_known_to_have_ended(board):
    assert not _copy(board, FakeMachine(me=8), FakeMutexes(held=True)).the_holder_has_ended()


@pytest.mark.skipif(sys.platform != "win32", reason="the copies are held by Windows' named mutexes")
def test_a_name_windows_still_holds_for_a_copy_that_has_ended_goes_to_one_newcomer_alone():
    name = f"Local\\Example.Copy.{uuid.uuid4().hex}"
    holder = subprocess.Popen([sys._base_executable, "-c", _HOLD_THE_COPY, name],
                              stdout=subprocess.PIPE, text=True,
                              env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    try:
        assert holder.stdout.readline().strip() == "True"
        still_held_after_it_ends = win32.share_mutex(name)
        NamedMemory(name).write(NamedMemory(name).read())
        assert OneCopy(name).claim() is None
    finally:
        holder.kill()
        holder.wait()

    claimed = OneCopy(name).claim()
    win32.release_mutex(still_held_after_it_ends)

    assert claimed is not None
    assert OneCopy(name).claim() is None
    win32.release_mutex(claimed)
    assert not win32.is_mutex_held(name)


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
