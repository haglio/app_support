from __future__ import annotations

import pytest

from app_support import computer_load
from app_support.computer_load import ComputerSeconds, read_computer_seconds


def test_a_stretchs_busy_share_is_the_busy_part_of_all_the_processors_time_in_it():
    before, after = ComputerSeconds(busy=100.0, all=400.0), ComputerSeconds(busy=130.0, all=440.0)

    assert after.busy_share_since(before) == 0.75


def test_a_stretch_with_no_time_on_the_computers_clocks_reads_as_not_busy():
    at_once = ComputerSeconds(busy=5.0, all=9.0)

    assert at_once.busy_share_since(at_once) == 0.0


def test_the_computers_clocks_never_run_backwards_and_busy_is_part_of_all():
    first, second = read_computer_seconds(), read_computer_seconds()

    assert second.all >= first.all
    assert 0 <= second.busy <= second.all


def _fills(**fields):
    def fake(ref):
        for name, value in fields.items():
            setattr(ref._obj, name, value)
        return 1
    return fake


def test_the_memory_status_is_windows_own_answer_in_bytes(monkeypatch):
    monkeypatch.setattr(computer_load.ctypes.windll.kernel32, "GlobalMemoryStatusEx",
                        _fills(ullAvailPhys=6 * 1024**3, ullAvailPageFile=5, ullTotalPageFile=9))

    status = computer_load.memory_status()

    assert (status.physical_free, status.commit_free, status.commit_limit) == (6 * 1024**3, 5, 9)


def test_a_memory_status_windows_refused_raises_rather_than_reading_as_none_free(monkeypatch):
    monkeypatch.setattr(computer_load.ctypes.windll.kernel32, "GlobalMemoryStatusEx",
                        lambda ref: 0)

    with pytest.raises(OSError, match="GlobalMemoryStatusEx failed"):
        computer_load.memory_status()
