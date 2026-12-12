from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from app_support import integration_runs
from app_support.integration_runs import RunRecord
from app_support.win32 import process_started

JOINED = datetime(2026, 10, 10, 20, 0, 5).astimezone()


def a_run(**changes) -> RunRecord:
    fields = {"checkout": "crown-colors-1a2b3c", "branch": "claude/crown-colors-1a2b3c", "session": "5e55-10n",
              "what": ["-k", "test_crown_integration"], "short": True, "pid": 4242, "process_started": 1234567,
              "joined": JOINED}
    return RunRecord(**{**fields, **changes})


def test_the_runs_are_written_down_in_the_fun_time_checkouts_state_folder(tmp_path: Path):
    assert integration_runs.runs_dir(tmp_path / "fun_time") == tmp_path / "fun_time" / "state" / "integration_runs"


def test_a_run_written_down_reads_back_as_it_was_written(tmp_path: Path):
    finished = a_run(got_the_machine=JOINED + timedelta(minutes=3), seen=JOINED + timedelta(minutes=9),
                     ended=JOINED + timedelta(minutes=9), exit_code=1)

    integration_runs.write_run(tmp_path, finished)

    assert integration_runs.read_runs(tmp_path) == [finished]


def test_a_run_that_joins_gets_the_machine_or_ends_rings_its_folders_bell_and_one_only_seen_again_does_not(
        tmp_path: Path, monkeypatch):
    rung = []
    monkeypatch.setattr(integration_runs, "ring", rung.append)
    rings_at_each_write = []

    for run in (joined := a_run(seen=JOINED),
                seen_again := replace(joined, seen=JOINED + timedelta(seconds=15)),
                going := replace(seen_again, got_the_machine=JOINED + timedelta(minutes=3, microseconds=7)),
                going_on := replace(going, seen=JOINED + timedelta(minutes=4)),
                replace(going_on, ended=JOINED + timedelta(minutes=9), exit_code=0)):
        integration_runs.write_run(tmp_path, run)
        rings_at_each_write.append(list(rung))
        rung.clear()

    assert rings_at_each_write == [[tmp_path], [], [tmp_path], [], [tmp_path]]


def test_a_run_reads_back_from_the_file_it_was_written_to(tmp_path: Path):
    written_to = integration_runs.write_run(tmp_path, a_run())

    assert integration_runs.read_run(written_to) == a_run()


def test_a_run_read_while_its_record_is_being_replaced_reads_as_it_was_written(tmp_path: Path, being_replaced):
    written_to = integration_runs.write_run(tmp_path, a_run())

    with being_replaced(written_to):
        assert integration_runs.read_run(written_to) == a_run()


def test_a_run_written_down_before_runs_said_whose_session_or_process_they_were_reads_without_them(tmp_path: Path):
    (tmp_path / "20261010-200005-4242.json").write_text(
        '{\n "checkout": "crown-colors-1a2b3c",\n "branch": "claude/crown-colors-1a2b3c",\n'
        ' "what": [],\n "short": false,\n "pid": 4242,\n "joined": "2026-10-10T20:00:05-07:00",\n'
        ' "got_the_machine": "2026-10-10T20:03:05-07:00"\n}', encoding="utf-8")

    [run] = integration_runs.read_runs(tmp_path)

    assert (run.session, run.pid, run.process_started, run.seen, run.ended) == ("", 4242, None, None, None)
    assert run.got_the_machine == datetime.fromisoformat("2026-10-10T20:03:05-07:00")


def test_a_run_written_by_a_newer_fun_time_still_reads_with_what_this_copy_knows(tmp_path: Path):
    path = integration_runs.write_run(tmp_path, a_run())
    path.write_text(path.read_text(encoding="utf-8").replace('"pid"', '"something_new": 7,\n "pid"'), encoding="utf-8")

    assert integration_runs.read_runs(tmp_path) == [a_run()]


def test_a_run_is_still_going_while_the_process_that_wrote_it_runs():
    this_process = a_run(pid=os.getpid(), process_started=process_started(os.getpid()))

    assert integration_runs.still_going(this_process)


def test_a_run_that_wrote_down_its_end_is_over_while_its_process_lingers():
    this_process = a_run(pid=os.getpid(), process_started=process_started(os.getpid()), ended=JOINED, exit_code=0)

    assert not integration_runs.still_going(this_process)


def test_a_run_whose_process_has_ended_is_no_longer_going():
    child = subprocess.Popen([sys._base_executable, "-c", "import time; time.sleep(60)"])
    try:
        run = a_run(pid=child.pid, process_started=process_started(child.pid))
    finally:
        child.kill()
        child.wait()

    assert run.process_started is not None
    assert not integration_runs.still_going(run)


def test_a_later_process_given_a_finished_runs_number_is_not_that_run():
    started_later = process_started(os.getpid()) + 1

    assert not integration_runs.still_going(a_run(pid=os.getpid(), process_started=started_later))


def test_a_run_that_never_said_when_its_process_started_is_going_while_a_process_older_than_its_joining_has_its_number():
    joined_now = datetime.now().astimezone().replace(microsecond=0)
    joined_before_this_process = joined_now - timedelta(days=1)

    assert integration_runs.still_going(a_run(pid=os.getpid(), process_started=None, joined=joined_now))
    assert not integration_runs.still_going(a_run(pid=os.getpid(), process_started=None,
                                                  joined=joined_before_this_process))


def test_a_file_in_the_folder_that_is_no_run_is_passed_over(tmp_path: Path):
    integration_runs.write_run(tmp_path, a_run())
    (tmp_path / "20261010-200006-1.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "20261010-200007-2.json").write_text('{"checkout": "half"}', encoding="utf-8")

    assert integration_runs.read_runs(tmp_path) == [a_run()]


def _kind(*what: str, short: bool = True, checkout: str = "crown-colors") -> str:
    return integration_runs.kind_of(a_run(checkout=checkout, what=list(what), short=short))


def test_each_kind_of_run_is_told_from_what_its_record_says():
    test_file = "tests/integration/test_crown_integration.py"

    assert _kind("-x", short=False) == integration_runs.ALL
    assert _kind("-x", "-k", "hud") == integration_runs.NAMED
    assert _kind(integration_runs.CHANGED_FLAG, test_file) == integration_runs.CHANGED
    assert _kind(integration_runs.CHANGED_FLAG, short=False) == integration_runs.ALL
    assert _kind(integration_runs.REPEAT_CHANGED_FLAG, "origin/main") == integration_runs.NO_FLAKES
    assert _kind(test_file, checkout=integration_runs.VERIFYING_MAIN) == integration_runs.AGAIN
    assert _kind(test_file, integration_runs.WITHOUT_COVERAGE_FLAG,
                 checkout=integration_runs.VERIFYING_MAIN) == integration_runs.MEASURING


def test_runs_that_joined_too_long_before_a_moment_to_be_in_view_since_it_are_never_read(tmp_path: Path, monkeypatch):
    now = a_run().joined
    for days_ago in range(5):
        integration_runs.write_run(tmp_path, a_run(pid=100 + days_ago, joined=now - timedelta(days=days_ago)))
    (tmp_path / "named some other way.json").write_text("{}", encoding="utf-8")
    read = []
    real_read = integration_runs.read_whole
    monkeypatch.setattr(integration_runs, "read_whole", lambda path: read.append(path.name) or real_read(path))
    since = now - timedelta(hours=1)

    runs = integration_runs.read_runs(tmp_path, since=since)

    assert [run.pid for run in runs] == [101, 100]
    assert len(read) == 3
