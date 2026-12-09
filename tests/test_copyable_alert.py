from __future__ import annotations

import struct
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from app_support import copied, copyable_alert
from app_support.threading_utils import wait_until
from app_support.work_on_this import WorkOnThis

pytestmark = pytest.mark.timeout(120)


def test_the_window_comes_up_with_its_message_copy_and_ok_though_started_hidden(desktop_of_its_own):
    desktop = desktop_of_its_own
    pid = desktop.start(copyable_alert.COMMAND, hidden=True, environment=copyable_alert.environment(
        "Example App", "The scene file could not be read."))

    shown = desktop.window_titled("Example App")
    desktop.press("Example App", "OK")

    assert "The scene file could not be read." in shown
    assert {"OK", copyable_alert.COPY} <= set(shown)
    assert desktop.ended_within(pid, 30)


def _an_icon(tmp_path: Path) -> Path:
    side = 16
    pixels = bytes([0x40, 0x80, 0xC0, 0xFF]) * side * side
    and_mask = bytes(side * 4)
    image = struct.pack("<LllHHLLllLL", 40, side, side * 2, 1, 32, 0, len(pixels) + len(and_mask), 0, 0, 0, 0)
    image += pixels + and_mask
    path = tmp_path / "example.ico"
    path.write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHLL", side, side, 0, 0, 1, 32, len(image), 22)
                     + image)
    return path


def test_the_window_told_how_to_work_on_it_offers_work_on_this_which_opens_the_link_and_closes(
        desktop_of_its_own, tmp_path):
    opened = tmp_path / "opened.txt"
    opener = tmp_path / "open.cmd"
    opener.write_text(f'@echo opened> "{opened}"\r\n', encoding="ascii")
    desktop = desktop_of_its_own
    told = copyable_alert.environment("Example App", "The scene file could not be read.")
    pid = desktop.start(copyable_alert.COMMAND, hidden=True, environment={
        **told, copyable_alert.WORK_ON_THIS_LINK: str(opener)})

    shown = desktop.window_titled("Example App")
    desktop.press("Example App", copyable_alert.WORK_ON_THIS)

    assert {"OK", copyable_alert.COPY, copyable_alert.WORK_ON_THIS} <= set(shown)
    assert desktop.ended_within(pid, 30)
    wait_until(opened.exists)


def test_the_window_fills_in_the_title_it_was_told_where_its_link_leaves_it_to(desktop_of_its_own, tmp_path):
    opened = tmp_path / "opened.txt"
    (tmp_path / "opener.cmd").write_text(f'@echo opened> "{opened}"\r\n', encoding="ascii")
    desktop = desktop_of_its_own
    told = copyable_alert.environment("opener", "The scene file could not be read.")
    desktop.start(copyable_alert.COMMAND, hidden=True, environment={
        **told, copyable_alert.WORK_ON_THIS_LINK: str(tmp_path / f"{copyable_alert.TITLE_MARK}.cmd")})

    desktop.window_titled("opener")
    desktop.press("opener", copyable_alert.WORK_ON_THIS)

    wait_until(opened.exists)


def test_a_link_the_window_fills_in_is_the_one_work_on_this_gives_once_filled_in():
    template = copyable_alert.link_filled_in_by_the_window("Example App")

    filled = (template.replace(copyable_alert.TITLE_MARK, "Title").replace(copyable_alert.MESSAGE_MARK, "Body")
              .replace(copyable_alert.FOLDER_MARK, quote(str(Path("C:/example")), safe="")))

    assert filled == WorkOnThis("Example App", Path("C:/example")).link("Title", "Body")


def test_the_window_not_told_how_to_work_on_it_offers_no_work_on_this(desktop_of_its_own):
    desktop = desktop_of_its_own
    pid = desktop.start(copyable_alert.COMMAND, hidden=True, environment=copyable_alert.environment(
        "Example App", "The scene file could not be read."))

    shown = desktop.window_titled("Example App")
    desktop.press("Example App", "OK")

    assert copyable_alert.WORK_ON_THIS not in shown
    assert desktop.ended_within(pid, 30)


def test_the_window_is_told_the_link_that_works_on_what_it_says():
    work_on_this = WorkOnThis("Example App", Path("C:/made up/example"))

    told = copyable_alert.environment("Example App", "Nothing to do.", work_on_this=work_on_this, inherited={})

    assert told[copyable_alert.WORK_ON_THIS_LINK] == work_on_this.link("Example App", "Nothing to do.")


def test_showing_tells_the_window_how_to_work_on_it():
    work_on_this = WorkOnThis("Example App", Path("C:/made up/example"))
    told = []

    copyable_alert.show("Example App", "Nothing to do.", work_on_this=work_on_this,
                        run=lambda command, env, **_how: told.append(env) or subprocess.CompletedProcess(command, 0))

    assert told[0][copyable_alert.WORK_ON_THIS_LINK] == work_on_this.link("Example App", "Nothing to do.")


def test_the_window_given_its_apps_icon_comes_up_wearing_it(desktop_of_its_own, tmp_path):
    desktop = desktop_of_its_own
    pid = desktop.start(copyable_alert.COMMAND, hidden=True, environment=copyable_alert.environment(
        "Example App", "The scene file could not be read.", app_icon=_an_icon(tmp_path)))

    desktop.window_titled("Example App")
    worn = desktop.wears_an_icon("Example App")
    desktop.press("Example App", "OK")

    assert worn
    assert desktop.ended_within(pid, 30)


def test_the_window_without_its_apps_icon_wears_none(desktop_of_its_own):
    desktop = desktop_of_its_own
    pid = desktop.start(copyable_alert.COMMAND, hidden=True, environment=copyable_alert.environment(
        "Example App", "The scene file could not be read."))

    desktop.window_titled("Example App")
    worn = desktop.wears_an_icon("Example App")
    desktop.press("Example App", "OK")

    assert not worn
    assert desktop.ended_within(pid, 30)


def test_the_window_is_told_its_title_and_message_through_its_environment():
    told = copyable_alert.environment("Example App", "Nothing to do.", inherited={"PATH": "C:/example"})

    assert told == {"PATH": "C:/example", copyable_alert.TITLE: "Example App",
                    copyable_alert.MESSAGE: "Nothing to do."}


def test_showing_says_whether_the_window_came_up():
    def ran(code):
        return lambda command, **_how: subprocess.CompletedProcess(command, code)

    assert copyable_alert.show("Example App", "Nothing to do.", run=ran(0)) is True
    assert copyable_alert.show("Example App", "Nothing to do.", run=ran(1)) is False


def test_a_machine_without_powershell_is_told_the_window_did_not_come_up():
    def missing(_command, **_how):
        raise FileNotFoundError

    assert copyable_alert.show("Example App", "Nothing to do.", run=missing) is False


def test_what_is_copied_is_the_title_a_blank_line_and_the_message():
    assert copyable_alert.said("Example App", "Nothing to do.") == "Example App\n\nNothing to do."


def test_a_window_given_its_apps_icon_is_told_the_icon_and_a_taskbar_identity_of_its_own(tmp_path):
    icon = tmp_path / "example.ico"

    told = copyable_alert.environment("Example App", "Nothing to do.", app_icon=icon,
                                      inherited={})

    assert told[copyable_alert.APP_ICON] == str(icon)
    assert told[copyable_alert.APP_ID] == copyable_alert.taskbar_identity(str(icon))


def test_a_taskbar_identity_is_the_same_for_one_app_and_differs_between_apps():
    assert copyable_alert.taskbar_identity("Example App") == copyable_alert.taskbar_identity("Example App")
    assert copyable_alert.taskbar_identity("Example App") != copyable_alert.taskbar_identity("Other App")
    assert len(copyable_alert.taskbar_identity("Example App" * 50)) <= 128


def test_a_press_on_copy_turns_it_into_the_check_mark_every_copy_button_shows_for_about_a_second():
    pressed = copyable_alert.SCRIPT.split("$copy.Add_Click(", 1)[1].split("})", 1)[0]
    back = copyable_alert.SCRIPT.split("$back.Interval = ", 1)[1].splitlines()[0]

    assert f"$copy.Text = '{copied.CHECK_MARK}'" in pressed
    assert (copied.CHECK_MARK, back) == ("\N{CHECK MARK}", str(copied.CHECK_MARK_SHOWN_MS))
    assert 800 <= copied.CHECK_MARK_SHOWN_MS <= 1200
