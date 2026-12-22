from __future__ import annotations

import threading
import uuid

import pytest

from app_support import bell, headset_worn, win32
from app_support.headset_worn import is_worn, worn_mark
from app_support.his_mark import HisMark

HIS_DESKTOP = "WinSta0\\Default"
A_HIDDEN_DESKTOP = "WinSta0\\ExampleHiddenDesktop"


@pytest.fixture(autouse=True)
def _a_bell_of_the_tests_own(tmp_path, monkeypatch):
    monkeypatch.setattr(headset_worn, "HEADSET_WORN", f"Local\\app-support-test-{uuid.uuid4().hex}")
    monkeypatch.setattr(headset_worn, "PUT_ON_OR_TAKEN_OFF", tmp_path / "changed")


def _mark(desktop: str = HIS_DESKTOP) -> HisMark:
    return worn_mark(desktop=lambda: desktop)


def test_the_headset_reads_worn_from_being_put_on_until_it_is_taken_off():
    mark = _mark()

    before = is_worn()
    mark.say(True)
    on = is_worn()
    mark.say(False)

    assert (before, on, is_worn()) == (False, True, False)


def test_a_headset_program_on_a_hidden_desktop_is_worn_by_nobody():
    _mark(A_HIDDEN_DESKTOP).say(True)

    assert is_worn() is False


def test_putting_it_on_and_taking_it_off_are_each_heard():
    heard = threading.Event()
    listening = headset_worn.whenever_it_changes(heard.set)
    mark = _mark()
    try:
        for worn in (True, False):
            mark.say(worn)
            heard.wait()
            heard.clear()
    finally:
        listening.close()


def test_saying_the_same_again_at_every_frame_rings_nothing():
    mark = _mark()
    mark.say(True)
    listening = bell.ListeningBell(headset_worn.PUT_ON_OR_TAKEN_OFF,
                                   listeners=headset_worn.TEST_RUNS_LISTENING_AT_ONCE)
    try:
        mark.say(True)

        assert not listening.wait(0)
    finally:
        listening.close()
        mark.say(False)


def test_a_mark_let_go_when_the_headset_program_closes_leaves_it_not_worn():
    with _mark() as mark:
        mark.say(True)

    assert is_worn() is False


def _processors_for_test_runs(*, worn: bool) -> int:
    return headset_worn.processors_for_test_runs(
        is_worn=lambda: worn, processors=lambda: win32.Processors(mine=0x000F, every=0xFFFF))


def test_test_runs_have_the_last_quarter_of_the_processors_while_the_headset_is_worn_and_all_of_them_otherwise():
    assert (_processors_for_test_runs(worn=True), _processors_for_test_runs(worn=False)) == (0xF000, 0xFFFF)


def test_a_run_leaves_the_headset_all_but_the_last_quarter_of_the_processors_and_never_none_for_itself():
    assert [headset_worn.spared_for_test_runs(every) for every in (0xFFFF, 0xFF, 0b11, 0b1)] \
        == [0xF000, 0xC0, 0b10, 0b1]
