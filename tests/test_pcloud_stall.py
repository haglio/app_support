from __future__ import annotations

import os
import re
import sys
import threading
from collections import Counter

import pytest
from pclouds_list import a_list_whose_changes_stand_at

from app_support.computer_load import ComputerSeconds
from app_support.pcloud import stall
from app_support.pcloud.own_list import GAVE_UP
from app_support.process_activity import Activity

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own counters")


def _activity(*, processor_s: float = 0.0, read: int = 0, written: int = 0, other: int = 0,
              threads: dict[str, int]) -> Activity:
    return Activity(processor_s=processor_s, read=read, written=written, other=other,
                    threads=Counter(threads))


class AClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_a_process_is_watched_for_two_seconds_and_told_by_what_it_used_and_what_its_threads_were_doing():
    clock, looks = AClock(), []

    def look(pid: int) -> Activity:
        looks.append(pid)
        return _activity(processor_s=5.0 + len(looks) / 10, read=len(looks) * 1024, other=len(looks) * 2048,
                         threads={"waiting for UserRequest": 3, "ready": len(looks) % 2})

    told = stall.what_a_process_did(7, look=look, sleep=clock.sleep, clock=clock)

    assert looks == [7] * 11
    assert told == ("in 2.0 s used 1.00 s of processor, read 10 KB, wrote 0 KB, other transfers 20 KB; "
                    "4 threads, over 11 looks 33 waiting for UserRequest, 6 ready")


def test_the_computer_is_told_by_how_busy_its_processors_were_over_the_same_two_seconds():
    naps: list[float] = []
    readings = iter([ComputerSeconds(busy=10.0, all=100.0), ComputerSeconds(busy=34.0, all=132.0)])

    told = stall.how_busy_the_computer_was(read=lambda: next(readings), sleep=naps.append)

    assert (told, naps) == ("75% busy", [stall.WATCH_FOR_S])


def test_pclouds_list_is_told_in_counts_alone(tmp_path):
    database = a_list_whose_changes_stand_at(tmp_path / "data.db", 0, 0, 1, GAVE_UP)

    assert stall.what_is_on_pclouds_list(database) == "4 changes, 1 in progress, 1 given up"


def test_the_free_room_on_a_drive_is_told_in_gigabytes(tmp_path):
    assert re.fullmatch(r"[\d,]+\.\d GB free", stall.room_on(tmp_path))


def test_every_part_is_told_beside_its_name():
    assert stall.told_within(None, {"one": lambda: "calm", "two": lambda: "busy"}) == ["one: calm", "two: busy"]


def test_a_part_that_cannot_be_read_says_so_by_the_kind_of_failure_alone_and_leaves_the_others_told():
    def unreadable() -> str:
        raise PermissionError("C:/a private folder/data.db")

    assert (stall.told_within(None, {"one": unreadable, "two": lambda: "busy"})
            == ["one: could not be read (PermissionError)", "two: busy"])


def test_a_part_that_never_answers_is_left_behind_once_the_time_is_up():
    never = threading.Event()

    assert stall.told_within(0.0, {"one": never.wait}) == ["one: could not be read (no answer in 0.0 s)"]

    never.set()


@windows_only
def test_pcloud_has_a_line_of_its_own_and_the_computer_it_runs_on_another(tmp_path):
    database = a_list_whose_changes_stand_at(tmp_path / "data.db", 0)

    of_pcloud, of_the_computer = stall.what_pcloud_is_doing(
        os.getpid, database=database, within_s=None, sleep=lambda _s: None)

    assert re.fullmatch(r"pCloud: in .* of processor, .* threads, over 11 looks .*", of_pcloud)
    assert re.fullmatch(r"computer: \d+% busy; C: [\d,.]+ GB free; "
                        r"pCloud's list: 1 changes, 0 in progress, 0 given up", of_the_computer)
