from __future__ import annotations

from windows_never_shown import _a_window_never_shown

from app_support.testing import StandInWindows
from app_support.win32 import DesktopEventWatch, Win32Windows, watch_the_foreground
from app_support.window_family import (
    WindowFamily,
    bring_forward_with,
    keep_out_of_alt_tab,
    let_back_into_alt_tab,
    others_among,
    say_what_became,
)

DASHBOARD, MAIN, PORTRAIT, BROWSER, STRANGER = 10, 20, 30, 40, 99
WS_EX_APPWINDOW = 0x00040000


def _family(*hwnds, entry=DASHBOARD, may_bring_back=None):
    if may_bring_back is None:
        return WindowFamily(everyone=lambda: hwnds, entry=lambda: entry)
    return WindowFamily(everyone=lambda: hwnds, entry=lambda: entry, may_bring_back=may_bring_back)


def test_every_window_but_the_entry_leaves_alt_tab():
    windows = StandInWindows()
    keep_out_of_alt_tab(_family(DASHBOARD, MAIN, PORTRAIT, 0), windows)
    assert windows.out_of_alt_tab == {MAIN, PORTRAIT}


def test_a_window_already_out_of_alt_tab_is_left_alone():
    windows = StandInWindows(out_of_alt_tab={MAIN})
    keep_out_of_alt_tab(_family(DASHBOARD, MAIN), windows)
    assert windows.done == []


def test_an_entry_kept_out_of_alt_tab_is_let_back_in():
    windows = StandInWindows(out_of_alt_tab={DASHBOARD})
    keep_out_of_alt_tab(_family(DASHBOARD, MAIN), windows)
    assert windows.out_of_alt_tab == {MAIN}


def test_letting_the_family_go_puts_every_window_back_into_alt_tab():
    windows = StandInWindows(out_of_alt_tab={MAIN, BROWSER})
    let_back_into_alt_tab(_family(DASHBOARD, MAIN, BROWSER), windows)
    assert windows.out_of_alt_tab == set()


def test_picking_a_window_stacks_the_others_under_it_in_turn():
    windows = StandInWindows()
    assert bring_forward_with(_family(DASHBOARD, MAIN, PORTRAIT), windows, DASHBOARD)
    assert windows.stacking() == [("under", MAIN, DASHBOARD), ("under", PORTRAIT, MAIN)]


def test_the_others_keep_the_order_they_were_stacked_in():
    windows = StandInWindows(stacked=[PORTRAIT, MAIN, DASHBOARD])
    bring_forward_with(_family(DASHBOARD, MAIN, PORTRAIT), windows, DASHBOARD)
    assert windows.stacking() == [("under", PORTRAIT, DASHBOARD), ("under", MAIN, PORTRAIT)]


def test_a_child_window_of_a_window_counts_as_that_window():
    windows = StandInWindows(children={55: MAIN})
    assert bring_forward_with(_family(DASHBOARD, MAIN), windows, 55)
    assert windows.stacking() == [("under", DASHBOARD, MAIN)]


def test_a_window_outside_the_family_moves_nothing():
    windows = StandInWindows()
    assert not bring_forward_with(_family(DASHBOARD, MAIN), windows, STRANGER)
    assert windows.done == []


def test_a_hidden_window_stays_where_it_is():
    windows = StandInWindows(hidden={PORTRAIT})
    bring_forward_with(_family(DASHBOARD, MAIN, PORTRAIT), windows, DASHBOARD)
    assert windows.stacking() == [("under", MAIN, DASHBOARD)]


def test_a_minimized_window_comes_back_before_it_is_stacked():
    windows = StandInWindows(minimized={MAIN})
    bring_forward_with(_family(DASHBOARD, MAIN), windows, DASHBOARD)
    assert windows.done[-2:] == [("restore", MAIN), ("under", MAIN, DASHBOARD)]


def test_a_window_the_app_minimized_itself_stays_minimized():
    windows = StandInWindows(minimized={MAIN})
    bring_forward_with(_family(DASHBOARD, MAIN, may_bring_back=lambda hwnd: hwnd != MAIN),
                       windows, DASHBOARD)
    assert ("restore", MAIN) not in windows.done
    assert windows.stacking() == []


def test_a_window_on_top_is_never_stacked_under_one_that_is_not():
    windows = StandInWindows(on_top={MAIN})
    bring_forward_with(_family(DASHBOARD, MAIN, BROWSER), windows, DASHBOARD)
    assert windows.stacking() == [("under", BROWSER, DASHBOARD)]


def test_a_window_not_on_top_rises_over_other_programs_when_an_on_top_one_is_picked():
    windows = StandInWindows(on_top={DASHBOARD})
    bring_forward_with(_family(DASHBOARD, MAIN, BROWSER), windows, DASHBOARD)
    assert windows.stacking() == [("raise", MAIN), ("raise", BROWSER)]


def test_a_window_on_top_is_left_over_an_on_top_one_that_is_picked():
    windows = StandInWindows(on_top={DASHBOARD, MAIN}, stacked=[MAIN, DASHBOARD])
    what_became = bring_forward_with(_family(DASHBOARD, MAIN), windows, DASHBOARD)
    assert windows.stacking() == []
    assert dict(what_became) == {MAIN: "already in front"}


def test_bringing_them_forward_says_what_became_of_each_window():
    windows = StandInWindows(minimized={MAIN, PORTRAIT}, hidden={BROWSER})
    family = _family(DASHBOARD, MAIN, PORTRAIT, BROWSER, may_bring_back=lambda hwnd: hwnd != PORTRAIT)
    assert dict(bring_forward_with(family, windows, DASHBOARD)) == {
        MAIN: "brought back and brought forward", PORTRAIT: "left minimized",
        BROWSER: "left hidden"}


def test_another_programs_window_between_the_familys_windows_is_counted():
    windows = StandInWindows(stacked=[STRANGER, DASHBOARD, 77, MAIN, 78, PORTRAIT, 79])
    assert others_among(_family(DASHBOARD, MAIN, PORTRAIT), windows) == 2


def test_nothing_sits_among_a_family_stacked_together():
    windows = StandInWindows(stacked=[STRANGER, DASHBOARD, MAIN, PORTRAIT, 79])
    assert others_among(_family(DASHBOARD, MAIN, PORTRAIT), windows) == 0


def test_a_hidden_or_minimized_window_between_them_is_not_counted():
    windows = StandInWindows(stacked=[DASHBOARD, 77, 78, MAIN], hidden={77}, minimized={78})
    assert others_among(_family(DASHBOARD, MAIN), windows) == 0


def test_picking_a_window_puts_the_others_back_out_of_alt_tab():
    windows = StandInWindows()
    bring_forward_with(_family(DASHBOARD, BROWSER), windows, DASHBOARD)
    assert windows.out_of_alt_tab == {BROWSER}


class TestOnRealWindows:
    def test_a_window_kept_out_of_alt_tab_says_so(self):
        hwnd, destroy = _a_window_never_shown(ex_style=WS_EX_APPWINDOW)
        try:
            windows = Win32Windows()
            assert not windows.kept_out_of_alt_tab(hwnd)
            windows.keep_out_of_alt_tab(hwnd)
            assert windows.kept_out_of_alt_tab(hwnd)
            windows.let_back_into_alt_tab(hwnd)
            assert not windows.kept_out_of_alt_tab(hwnd)
        finally:
            destroy()

    def test_what_a_window_never_shown_reads_as(self):
        hwnd, destroy = _a_window_never_shown(ex_style=WS_EX_APPWINDOW)
        other, destroy_other = _a_window_never_shown(ex_style=WS_EX_APPWINDOW)
        try:
            windows = Win32Windows()
            assert windows.root_of(hwnd) == hwnd
            assert not windows.is_shown(hwnd)
            assert not windows.is_minimized(hwnd)
            assert not windows.is_on_top(hwnd)
            assert windows.top_to_bottom([]) == []
            windows.stack_under(other, hwnd)
            assert windows.top_to_bottom([hwnd, other]) == [hwnd, other]
            windows.raise_over_every_window_not_on_top(other)
            assert not windows.is_on_top(other)
        finally:
            destroy()
            destroy_other()

    def test_a_window_never_shown_is_not_in_the_stack_of_shown_windows(self):
        hwnd, destroy = _a_window_never_shown(ex_style=WS_EX_APPWINDOW)
        try:
            assert hwnd not in Win32Windows().shown_top_to_bottom()
        finally:
            destroy()

    def test_a_window_another_owns_reads_as_the_window_that_owns_it(self):
        owner, destroy_owner = _a_window_never_shown(ex_style=WS_EX_APPWINDOW)
        owned, destroy_owned = _a_window_never_shown(owner=owner)
        try:
            assert Win32Windows().root_of(owned) == owner
        finally:
            destroy_owned()
            destroy_owner()


def test_the_foreground_watch_starts_and_stops():
    watch = watch_the_foreground(lambda _hwnd: None)
    watch.start()
    watch.stop()
    watch.stop()


def test_a_failing_handler_does_not_end_the_watch(caplog):
    def fail(_event, _hwnd, _object):
        raise RuntimeError("example")

    watch = DesktopEventWatch([], fail)
    watch._heard(None, 3, 7, 0, 0, 0, 0)
    assert "handler failed" in caplog.text


def test_what_became_of_each_window_is_said_by_name_in_turn():
    names = {MAIN: "the Main Funestra", BROWSER: "the browser"}
    assert say_what_became([(MAIN, "brought forward"), (BROWSER, "left hidden")], names.get) == (
        "the Main Funestra was brought forward; the browser was left hidden")
