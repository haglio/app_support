from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from unittest.mock import patch

import pytest
from eventually import eventually
from process_trees import PROMPTLY_S, TO_START_S, ALauncherAndItsChild

from app_support.processes import kill_process_tree


@dataclass
class _Process:
    parent: int
    created: int


class FakeWindows:
    def __init__(self, processes: dict[int, tuple[int, int]]):
        self.running = {pid: _Process(*each) for pid, each in processes.items()}
        self.when_ended: dict[int, callable] = {}
        self.open_handles: set[int] = set()
        self.asked_for: list[int] = []
        self.slow_to_end: set[int] = set()

    def start(self, pid: int, *, parent: int, created: int) -> None:
        self.running[pid] = _Process(parent, created)

    def parents(self) -> list[tuple[int, int]]:
        return [(pid, each.parent) for pid, each in self.running.items()]

    def open(self, pid: int) -> int | None:
        self.asked_for.append(pid)
        if pid not in self.running:
            return None
        self.open_handles.add(pid)
        return pid

    def created(self, handle: int) -> int:
        return self.running[handle].created

    def terminate(self, handle: int) -> None:
        if handle in self.slow_to_end:
            return
        if self.running.pop(handle, None) is not None:
            self.when_ended.pop(handle, lambda: None)()

    def wait(self, handle: int, _within_s: float) -> bool:
        return handle not in self.running

    def close(self, handle: int) -> None:
        self.open_handles.discard(handle)


def test_what_a_process_starts_while_it_is_being_ended_is_ended_too():
    windows = FakeWindows({10: (1, 100), 11: (10, 101)})

    def the_interpreter_starts_a_decoder_as_its_launcher_goes():
        windows.start(12, parent=11, created=102)
        windows.terminate(11)

    windows.when_ended[10] = the_interpreter_starts_a_decoder_as_its_launcher_goes

    kill_process_tree(10, windows=windows)

    assert windows.running == {}


def test_a_process_listed_under_a_pid_from_before_that_pid_was_handed_on_is_spared():
    windows = FakeWindows({10: (1, 100), 30: (10, 50)})

    kill_process_tree(10, windows=windows)

    assert list(windows.running) == [30]


def test_every_handle_it_opens_is_closed():
    windows = FakeWindows({10: (1, 100), 11: (10, 101), 30: (10, 50)})

    kill_process_tree(10, windows=windows)

    assert windows.open_handles == set()


def test_it_names_what_was_still_running_when_it_stopped_waiting():
    windows = FakeWindows({10: (1, 100), 11: (10, 101), 12: (10, 102)})
    windows.slow_to_end.add(11)

    assert kill_process_tree(10, windows=windows) == [11]


def test_a_tree_that_ended_in_time_leaves_nothing_named():
    windows = FakeWindows({10: (1, 100), 11: (10, 101)})

    assert kill_process_tree(10, windows=windows) == []


def test_the_zero_pid_of_a_child_that_was_never_launched_is_left_alone():
    windows = FakeWindows({})

    kill_process_tree(0, windows=windows)

    assert windows.asked_for == []


def test_ending_a_tree_starts_no_program_that_would_open_a_console_window():
    windows = FakeWindows({10: (1, 100), 11: (10, 101)})

    with patch("subprocess.Popen", side_effect=AssertionError(
            "a program started from a session under pythonw.exe gets a console window on screen")):
        kill_process_tree(10, windows=windows)

    assert windows.running == {}


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 processes")
def test_a_real_process_and_everything_it_started_end():
    launcher = ALauncherAndItsChild()
    started = subprocess.Popen(launcher.command, env={**os.environ, **launcher.env},
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        assert eventually(launcher.has_started_its_child, within_s=TO_START_S)

        kill_process_tree(started.pid)

        assert eventually(lambda: not launcher.left_running(), within_s=PROMPTLY_S)
    finally:
        if started.poll() is None:
            started.kill()
            started.wait()
