from __future__ import annotations

import time
import uuid
from argparse import Namespace
from pathlib import Path

from consumer_runs import run_pytest_in

from app_support import win32, worker_processes
from app_support.computer_load import ComputerSeconds

_SAYS_IT_RUNS_BELOW_NORMAL = """\
import ctypes
import subprocess


def test_this_worker_runs_below_normal_priority():
    kernel32 = ctypes.WinDLL("kernel32")
    assert kernel32.GetPriorityClass(ctypes.c_void_p(-1)) == subprocess.BELOW_NORMAL_PRIORITY_CLASS
"""


def _repo(tmp_path: Path, test: str, *, first_plugin: str = "no:cacheprovider") -> Path:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npythonpath = "."\n'
        f'addopts = "-p no:cacheprovider -p {first_plugin} -p app_support.repo_checks"\n', encoding="utf-8")
    (tmp_path / "test_it.py").write_text(test, encoding="utf-8")
    return tmp_path


def _controller(**options):
    return Namespace(option=Namespace(**options))


def test_a_worker_of_a_run_side_by_side_gives_way_to_what_he_is_using(tmp_path):
    done = run_pytest_in(_repo(tmp_path, _SAYS_IT_RUNS_BELOW_NORMAL), "-n", "1")

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_run_in_one_process_gives_way_to_what_he_is_using_too(tmp_path):
    done = run_pytest_in(_repo(tmp_path, _SAYS_IT_RUNS_BELOW_NORMAL))

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_run_that_stops_at_its_first_failure_deals_its_workers_few_tests_at_a_time():
    config = _controller(numprocesses=8, maxfail=1, maxschedchunk=None)

    worker_processes.deal_tests_as_chosen(config.option)

    assert config.option.maxschedchunk == worker_processes.TESTS_DEALT_AT_A_TIME_WHEN_STOPPING_AT_A_FAILURE


def test_a_run_that_goes_on_past_failures_is_dealt_as_the_workers_plugin_chooses():
    config = _controller(numprocesses=8, maxfail=0, maxschedchunk=None)

    worker_processes.deal_tests_as_chosen(config.option)

    assert config.option.maxschedchunk is None


def test_a_deal_the_run_asked_for_stands():
    config = _controller(numprocesses=8, maxfail=1, maxschedchunk=50)

    worker_processes.deal_tests_as_chosen(config.option)

    assert config.option.maxschedchunk == 50


def test_a_clock_given_the_computer_ends_the_test_at_its_ceiling():
    ended = []
    clock = worker_processes.StarvedClock(0.05, lambda: ended.append(True), tick=0.005, idle_share=lambda: 1.0)

    clock.start()
    clock.join(30)

    assert ended == [True]


def _wakes_until_the_ceiling(idle: float) -> int:
    wakes = []
    clock = worker_processes.StarvedClock(10 * 2**-7, lambda: None, tick=2**-7,
                                          idle_share=lambda: wakes.append(True) or idle)
    clock.start()
    clock.join()
    return len(wakes)


def test_on_a_computer_with_processors_to_spare_the_ceiling_is_its_seconds():
    assert _wakes_until_the_ceiling(idle=1.0) == 10


def test_a_computer_whose_processors_are_all_busy_starves_the_worker_so_its_seconds_count_less():
    assert _wakes_until_the_ceiling(idle=0.0) == 10 / worker_processes.StarvedClock.LEAST_SHARE_COUNTED


def test_a_clock_stopped_with_its_test_ends_nothing():
    ended = []
    clock = worker_processes.StarvedClock(5.0, lambda: ended.append(True), tick=0.005)

    clock.start()
    clock.stop()

    assert ended == []
    assert not clock.is_alive()


def _a_test_in(config) -> Namespace:
    return Namespace(config=config)


def test_a_run_in_one_process_keeps_the_ceiling_pytest_timeout_sets():
    settings = Namespace(method="thread", timeout=5.0)

    assert worker_processes.pytest_timeout_set_timer(_a_test_in(_controller()), settings) is None


def test_a_worker_sets_a_ceiling_its_test_stops_when_it_ends():
    expired = []
    timeout_plugin = Namespace(timeout_timer=lambda item, settings: expired.append(item))
    worker = Namespace(workerinput={}, pluginmanager=Namespace(getplugin=lambda name: timeout_plugin))
    test = _a_test_in(worker)

    assert worker_processes.pytest_timeout_set_timer(test, Namespace(method="thread", timeout=60.0))
    test.cancel_timeout()

    assert expired == []


def test_each_thread_s_stack_in_a_timeout_s_report_is_headed_by_its_name():
    stacks = worker_processes._Stacks()

    stacks.sep("~", title="Stack of MainThread (1)")

    assert stacks.getvalue() == "~~~~ Stack of MainThread (1) ~~~~\n"


def test_the_share_of_the_computer_left_idle_is_read_as_a_fraction():
    idle_share = worker_processes._IdleShare()
    time.sleep(0.05)

    assert 0.0 <= idle_share() <= 1.0


_HANGS = """\
import time


def test_it_hangs():
    time.sleep(120)
"""


_LOOKS_FOR_ITS_CEILING = """\
import threading


def test_its_ceiling_counts_the_computers_spare_time():
    assert "app_support hang ceiling" in [thread.name for thread in threading.enumerate()]
"""


def test_a_worker_s_ceiling_is_the_one_that_counts_the_computer_s_spare_time(tmp_path):
    done = run_pytest_in(_repo(tmp_path, _LOOKS_FOR_ITS_CEILING), "-n", "1", "--timeout=60",
                         "--timeout-method=thread")

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_hang_in_a_worker_is_still_ended_at_its_ceiling(tmp_path):
    done = run_pytest_in(_repo(tmp_path, _HANGS), "-n", "1", "--timeout=2", "--timeout-method=thread")

    assert "FAILED test_it.py::test_it_hangs - Timeout: ran past 2 s" in done.stdout, done.stdout + done.stderr
    assert "time.sleep(120)" in done.stdout


def test_a_run_in_one_process_starts_where_ctypes_has_no_windows_half_as_the_apps_import_checks_ask(monkeypatch):
    monkeypatch.delattr(worker_processes.ctypes, "WinDLL")

    worker_processes.pytest_configure(_controller(maxfail=1))


def test_a_run_in_one_process_has_nothing_dealt():
    config = _controller(maxfail=1)

    worker_processes.deal_tests_as_chosen(config.option)

    assert not hasattr(config.option, "maxschedchunk")


_ENDS_MID_TEST = """\
import os


def test_its_worker_ends():
    os._exit(3)
"""


def test_a_worker_that_ends_mid_test_says_with_what_exit_code(tmp_path):
    done = run_pytest_in(_repo(tmp_path, _ENDS_MID_TEST), "-n", "1", "-x")

    assert "crashed while running 'test_it.py::test_its_worker_ends': it ended with exit code 3;" in done.stdout, \
        done.stdout + done.stderr


_FREE_AND_LIMIT = (2 * 2**30, 64 * 2**30)


def test_a_worker_ended_by_a_fail_fast_is_said_to_have_been_and_what_makes_one():
    said = worker_processes.how_it_ended(0xC0000409, None, _FREE_AND_LIMIT)

    assert said.startswith("it ended with exit code 0xC0000409, a fail-fast: the C runtime's abort")


def test_what_a_worker_had_committed_and_what_the_computer_had_left_are_said_beside_its_ending():
    said = worker_processes.how_it_ended(1, 3 * 2**29, _FREE_AND_LIMIT)

    assert said.endswith("; it had committed at most 1.50 GB; the least the computer had free of its "
                         "64.0 GB commit limit in the last two minutes was 2.0 GB")


def test_a_worker_still_running_long_after_it_went_down_is_said_to_be():
    said = worker_processes.how_it_ended(None, None, _FREE_AND_LIMIT)

    assert said.startswith("it had still not ended 30 s later;")


def test_the_watch_keeps_the_least_commit_the_computer_had_free():
    readings = iter([(5, 9), (2, 9), (7, 9)])
    watch = worker_processes.CommitWatch(read=lambda: next(readings, (7, 9)), tick=0.001)

    watch.start()
    while watch.least_free_lately() != (2, 9):
        time.sleep(0.001)
    watch.stop()

    assert not watch.is_alive()


def test_the_computer_s_commit_is_read_in_bytes():
    free, limit = worker_processes.commit_free_and_limit()

    assert 0 < free <= limit


_READS_ITS_BLAS_THREADS = """\
import os


def test_numpy_s_blas_runs_one_thread_in_this_worker():
    assert os.environ.get("OPENBLAS_NUM_THREADS") == "1"
"""


def test_a_worker_commits_no_blas_buffers_for_threads_it_never_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)

    done = run_pytest_in(_repo(tmp_path, _READS_ITS_BLAS_THREADS), "-n", "1", "-x")

    assert done.returncode == 0, done.stdout + done.stderr


_A_MARK_OF_THE_TESTS_OWN = """\
from pathlib import Path

from app_support import headset_worn

headset_worn.HEADSET_WORN = {mark!r}
headset_worn.PUT_ON_OR_TAKEN_OFF = Path({mark!r} + ".changed")
"""
_FOLLOWS_THE_HEADSET = """\
import os
import subprocess
import sys

from app_support import headset_worn, win32
from app_support.threading_utils import wait_until

EVERY = win32.processors_of_this_process().every
SAYS_ITS_PROCESSORS = '''\\
from app_support import win32
for _ in iter(input, "end"):
    print(win32.processors_of_this_process().mine, flush=True)
'''


def _processors_of(started):
    started.stdin.write("ask\\n")
    started.stdin.flush()
    return int(started.stdout.readline())


def test_the_run_and_what_it_started_make_room_only_while_the_headset_is_worn():
    started = subprocess.Popen([sys._base_executable, "-c", SAYS_ITS_PROCESSORS], text=True,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        with headset_worn.worn_mark(desktop=lambda: "WinSta0\\\\Default") as mark:
            mark.say(True)
            wait_until(lambda: win32.processors_of_this_process().mine != EVERY and _processors_of(started) != EVERY)
            mark.say(False)
            wait_until(lambda: win32.processors_of_this_process().mine == EVERY and _processors_of(started) == EVERY)
    finally:
        started.communicate("end\\n")
"""


def _repo_with_a_mark_of_its_own(tmp_path: Path, test: str) -> Path:
    mark = f"Local\\app-support-test-{uuid.uuid4().hex}"
    (tmp_path / "a_mark_of_its_own.py").write_text(_A_MARK_OF_THE_TESTS_OWN.format(mark=mark), encoding="utf-8")
    return _repo(tmp_path, test, first_plugin="a_mark_of_its_own")


def test_a_run_side_by_side_makes_room_for_the_headset_only_while_it_is_worn(tmp_path):
    done = run_pytest_in(_repo_with_a_mark_of_its_own(tmp_path, _FOLLOWS_THE_HEADSET), "-n", "1")

    assert done.returncode == 0, done.stdout + done.stderr


_STARTS_A_PROGRAM_OUT_OF_ITS_JOB = """\
import subprocess
import sys


def test_a_program_started_to_outlive_the_run_still_starts():
    flags = subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NO_WINDOW
    assert subprocess.Popen([sys._base_executable, "-c", "pass"], creationflags=flags).wait() == 0
"""


def test_a_run_may_still_start_a_program_that_is_to_outlive_it(tmp_path):
    done = run_pytest_in(_repo_with_a_mark_of_its_own(tmp_path, _STARTS_A_PROGRAM_OUT_OF_ITS_JOB))

    assert done.returncode == 0, done.stdout + done.stderr


def _processors_for_test_runs(*, worn: bool) -> int:
    return worker_processes.processors_for_test_runs(
        is_worn=lambda: worn, processors=lambda: win32.Processors(mine=0x000F, every=0xFFFF))


def test_test_runs_have_the_last_quarter_of_the_processors_while_the_headset_is_worn_and_all_of_them_otherwise():
    assert (_processors_for_test_runs(worn=True), _processors_for_test_runs(worn=False)) == (0xF000, 0xFFFF)


def test_a_run_leaves_the_headset_all_but_the_last_quarter_of_the_processors_and_never_none_for_itself():
    assert [worker_processes.spared_for_test_runs(every) for every in (0xFFFF, 0xFF, 0b11, 0b1)] \
        == [0xF000, 0xC0, 0b10, 0b1]


def test_a_test_kept_to_a_quarter_of_the_processors_is_given_a_quarter_of_the_idle_computer():
    readings = iter([ComputerSeconds(busy=0.0, all=0.0), ComputerSeconds(busy=2.0, all=10.0)])

    idle_share = worker_processes._IdleShare(read=lambda: next(readings),
                                             processors=lambda: win32.Processors(mine=0xF000, every=0xFFFF))

    assert idle_share() == 0.8 * 0.25
