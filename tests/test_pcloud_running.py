from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from app_support.pcloud import running
from app_support.pcloud.running import Pcloud, bring_up_pcloud, look_in_a_child
from app_support.testing import link_the_vr_videos_to_pcloud


class FakePcloud:
    def __init__(self, *, installed: bool = True, running: bool = True) -> None:
        self._installed = installed
        self.running_now = running
        self.what_happened: list[str] = []

    def installed(self) -> bool:
        return self._installed

    def running(self) -> bool:
        return self.running_now

    def start(self) -> None:
        self.what_happened.append("start")
        self.running_now = True

    def what_it_is_doing(self) -> list[str]:
        self.what_happened.append("looked at")
        return ["pCloud: 100% made up", "computer: calm"]

    def restart(self) -> None:
        self.what_happened.append("restart")


ON_THE_DRIVE = Path("P:/library/videos")
A_RUNNING_PCLOUD = running.processes.Process(pid=7, ppid=1, started=0.0, name="pCloud.exe", exe="", cmdline="")


def test_folders_that_answer_leave_pcloud_alone():
    pcloud = FakePcloud()
    said: list[str] = []

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=lambda folders, budget_s: True,
                           on_starting=lambda: said.append("starting"), log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder)

    assert pcloud.what_happened == []
    assert said == []


def looks_answering(*answers: bool | None):
    left = list(answers)

    def look(folders, budget_s):
        return left.pop(0) if len(left) > 1 else left[0]
    return look


def test_a_stopped_pcloud_is_started_and_waited_for_until_its_drive_answers():
    pcloud = FakePcloud(running=False)
    said: list[str] = []
    naps: list[float] = []

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(False, False, False, True),
                           on_starting=lambda: said.append("starting"), log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=naps.append)

    assert pcloud.what_happened == ["start"]
    assert said == ["starting"]
    assert len(naps) == 1


def test_a_pcloud_still_coming_up_is_waited_for_without_starting_a_second_one():
    pcloud = FakePcloud(running=True)
    said: list[str] = []

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(False, False, True),
                           on_starting=lambda: said.append("starting"), log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=lambda s: None)

    assert pcloud.what_happened == []
    assert said == ["starting"]


def test_a_drive_that_does_not_answer_in_time_has_pcloud_restarted():
    pcloud = FakePcloud(running=True)
    said: list[str] = []

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(None, False, True),
                           on_starting=lambda: said.append("starting"), log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=lambda s: None)

    assert pcloud.what_happened == ["looked at", "restart"]
    assert said == ["starting"]


def test_a_folder_missing_from_a_drive_that_answers_is_left_for_the_app_to_report():
    pcloud = FakePcloud(running=True)
    said: list[str] = []
    looked_at: list[list[Path]] = []

    def look(folders, budget_s):
        looked_at.append(list(folders))
        return folders == [Path("P:/")]

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=look,
                           on_starting=lambda: said.append("starting"), log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=lambda s: None)

    assert pcloud.what_happened == []
    assert said == []


def test_a_cancel_ends_the_wait():
    pcloud = FakePcloud(running=False)

    assert not bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(False),
                               on_starting=lambda: None, log=print,
                               canceled=lambda: True, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=lambda s: None)


def test_a_computer_without_pcloud_is_left_for_the_app_to_report():
    pcloud = FakePcloud(installed=False, running=False)

    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(False),
                           on_starting=lambda: None, log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder, sleep=lambda s: None)

    assert pcloud.what_happened == []


def test_folders_off_the_pcloud_drive_are_never_looked_at():
    def look(folders, budget_s):
        raise AssertionError("looked")

    assert bring_up_pcloud([Path("C:/elsewhere")], app=FakePcloud(), look=look,
                           on_starting=lambda: None, log=print,
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder)


def test_a_folder_linked_into_the_drive_from_inside_a_library_folder_is_looked_at_as_well(tmp_path):
    link_the_vr_videos_to_pcloud(tmp_path)
    library_videos = tmp_path / "items/originals/videos"
    pcloud = FakePcloud(running=True)
    looked_at: list[list[Path]] = []

    def look(folders, budget_s):
        looked_at.append(list(folders))
        return None if len(looked_at) == 1 else True

    assert bring_up_pcloud([library_videos], app=pcloud, look=look, on_starting=lambda: None, log=print,
                           canceled=lambda: False, drives=[tmp_path / "pcloud"], sleep=lambda s: None)

    assert looked_at[0] == [library_videos / "VR"]
    assert pcloud.what_happened == ["looked at", "restart"]


def _what_a_restart_logs(pcloud: FakePcloud) -> list[str]:
    logged: list[str] = []
    assert bring_up_pcloud([ON_THE_DRIVE], app=pcloud, look=looks_answering(None, True),
                           on_starting=lambda: None, log=lambda text, *values: logged.append(text % values),
                           canceled=lambda: False, drives=[Path("P:/")], leads_to=lambda folder, stop_at: folder,
                           sleep=lambda s: None)
    return logged


def test_what_a_pcloud_that_does_not_answer_was_doing_is_logged_before_it_is_restarted():
    assert _what_a_restart_logs(FakePcloud())[1:3] == [
        "Before the restart: pCloud: 100% made up", "Before the restart: computer: calm"]


def test_a_pcloud_whose_doings_cannot_be_read_at_all_is_restarted_all_the_same():
    class Unreadable(FakePcloud):
        def what_it_is_doing(self) -> list[str]:
            raise RuntimeError("can't start new thread for C:/a private folder")

    pcloud = Unreadable()

    assert "Before the restart: nothing could be read (RuntimeError)" in _what_a_restart_logs(pcloud)
    assert pcloud.what_happened == ["restart"]


def test_a_look_in_a_child_says_whether_every_folder_is_there(tmp_path):
    there = tmp_path / "there"
    there.mkdir()

    assert look_in_a_child([there], 30.0) is True
    assert look_in_a_child([there, tmp_path / "gone"], 30.0) is False


def test_a_look_that_never_answers_says_so():
    assert look_in_a_child([Path(".")], 0.5, look="import time; time.sleep(30)") is None


class Started:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)


def test_pcloud_is_running_while_its_program_is(monkeypatch):
    monkeypatch.setattr(running.processes, "running",
                        lambda: [A_RUNNING_PCLOUD])

    assert Pcloud(Path("nowhere/pCloud.exe")).running()


def test_pcloud_is_started_through_explorer_so_it_runs_as_its_user(tmp_path):
    exe = tmp_path / "pCloud.exe"
    exe.write_bytes(b"")
    started = Started()

    Pcloud(exe, popen=started).start()

    assert started.commands == [["explorer.exe", str(exe)]]


def test_a_restart_ends_the_running_pcloud_before_starting_it_again(monkeypatch, tmp_path):
    ended: list[int] = []
    monkeypatch.setattr(running.processes, "running",
                        lambda: [A_RUNNING_PCLOUD])
    monkeypatch.setattr(running.processes, "terminate", lambda pid: ended.append(pid) or True)
    monkeypatch.setattr(running.processes, "wait_for_end", lambda pid: True)
    started = Started()

    Pcloud(tmp_path / "pCloud.exe", popen=started).restart()

    assert ended == [7]
    assert len(started.commands) == 1


def test_pcloud_is_installed_only_where_its_program_is(tmp_path):
    assert not Pcloud(tmp_path / "pCloud.exe").installed()


def test_work_done_while_pcloud_is_stopped_happens_between_its_end_and_its_start(monkeypatch, tmp_path):
    events: list[str] = []
    monkeypatch.setattr(running.processes, "running", lambda: [A_RUNNING_PCLOUD])
    monkeypatch.setattr(running.processes, "terminate", lambda pid: events.append("ended") or True)
    monkeypatch.setattr(running.processes, "wait_for_end", lambda pid: True)

    with Pcloud(tmp_path / "pCloud.exe", popen=lambda *a, **k: events.append("started")).stopped():
        events.append("work")

    assert events == ["ended", "work", "started"]


def test_a_stopped_pcloud_stays_stopped_until_it_is_started(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(Pcloud, "_pid", lambda self: 7)
    monkeypatch.setattr(running.processes, "terminate", lambda pid: events.append(f"ended {pid}") or True)
    monkeypatch.setattr(running.processes, "wait_for_end", lambda pid: events.append(f"waited for {pid}") or True)

    Pcloud(tmp_path / "pCloud.exe", popen=lambda *a, **k: events.append("started")).stop()

    assert events == ["ended 7", "waited for 7"]


def test_pcloud_that_is_not_running_cannot_be_stopped_for_work(monkeypatch, tmp_path):
    monkeypatch.setattr(running.processes, "running", list)
    started = Started()

    with pytest.raises(RuntimeError, match="not running"), Pcloud(tmp_path / "pCloud.exe", popen=started).stopped():
        pass

    assert started.commands == []


def _asked_about(monkeypatch, *listed) -> Callable[[], int]:
    asked: list[Callable[[], int]] = []
    monkeypatch.setattr(running.processes, "running", lambda: list(listed))
    monkeypatch.setattr(running.stall, "what_pcloud_is_doing", lambda pid_of: asked.append(pid_of) or ["made up"])

    assert Pcloud(Path("nowhere/pCloud.exe")).what_it_is_doing() == ["made up"]
    return asked[0]


def test_what_pcloud_is_doing_is_read_off_its_own_process(monkeypatch):
    assert _asked_about(monkeypatch, A_RUNNING_PCLOUD)() == 7


def test_a_pcloud_that_has_ended_by_the_time_it_is_looked_at_cannot_be_read(monkeypatch):
    with pytest.raises(RuntimeError, match="not running"):
        _asked_about(monkeypatch)()


def test_a_wait_for_the_drive_ends_once_it_answers():
    naps: list[float] = []

    assert running.wait_for_the_drive(canceled=lambda: False, look=looks_answering(False, True),
                                      drives=[Path("P:/")], sleep=naps.append)
    assert len(naps) == 1


def test_pcloud_that_windows_will_not_end_is_neither_waited_for_nor_started_again(monkeypatch, tmp_path):
    events: list[str] = []
    monkeypatch.setattr(running.processes, "running", lambda: [A_RUNNING_PCLOUD])
    monkeypatch.setattr(running.processes, "terminate", lambda pid: False)
    monkeypatch.setattr(running.processes, "wait_for_end", lambda pid: events.append("waited") or True)

    with pytest.raises(RuntimeError, match="could not be stopped"), \
            Pcloud(tmp_path / "pCloud.exe", popen=lambda *a, **k: events.append("started")).stopped():
        events.append("work")

    assert events == []
