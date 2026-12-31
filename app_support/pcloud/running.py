from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from app_support import processes
from app_support.pcloud import stall
from app_support.pcloud.places import (
    on_the_pcloud_drive,
    where_its_links_lead,
    where_pcloud_drive_shows_pcloud,
)
from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree


class PcloudApp(Protocol):
    def installed(self) -> bool: ...
    def running(self) -> bool: ...
    def start(self) -> None: ...
    def what_it_is_doing(self) -> Sequence[str]: ...
    def restart(self) -> None: ...


Look = Callable[[Sequence[Path], float], "bool | None"]

ANSWER_WITHIN_S = 10.0
ASK_THE_DRIVE_EVERY_S = 1.0
PCLOUD_EXE = Path(r"C:\Program Files\pCloud Drive\pCloud.exe")
LOOK_AT_EACH_FOLDER = "import os, sys; sys.exit(0 if all(os.path.isdir(f) for f in sys.argv[1:]) else 1)"
THE_INTERPRETER_ITSELF = str(Path(sys.base_prefix, "python.exe"))


class Pcloud:
    def __init__(self, exe: Path = PCLOUD_EXE, *, popen: Callable[..., object] | None = None) -> None:
        self._exe = exe
        self._popen = subprocess.Popen if popen is None else popen

    def installed(self) -> bool:
        return self._exe.is_file()

    def running(self) -> bool:
        return self._pid() is not None

    def start(self) -> None:
        self._popen(["explorer.exe", str(self._exe)], **hidden_subprocess_kwargs())

    def what_it_is_doing(self) -> list[str]:
        return stall.what_pcloud_is_doing(self._running_pid)

    def restart(self) -> None:
        with self.stopped():
            pass

    def stop(self) -> None:
        pid = self._running_pid()
        if not processes.terminate(pid):
            raise RuntimeError("pCloud could not be stopped")
        processes.wait_for_end(pid)

    @contextmanager
    def stopped(self) -> Iterator[None]:
        self.stop()
        try:
            yield
        finally:
            self.start()

    def _running_pid(self) -> int:
        pid = self._pid()
        if pid is None:
            raise RuntimeError("pCloud is not running")
        return pid

    def _pid(self) -> int | None:
        return next((process.pid for process in processes.running()
                     if process.name.lower() == self._exe.name.lower()), None)


def look_in_a_child(folders: Sequence[Path], budget_s: float, *, look: str = LOOK_AT_EACH_FOLDER) -> bool | None:
    try:
        done = run_process_tree([THE_INTERPRETER_ITSELF, "-I", "-S", "-c", look, *map(str, folders)],
                                timeout=budget_s, stdin=subprocess.DEVNULL, **hidden_subprocess_kwargs())
    except subprocess.TimeoutExpired:
        return None
    return done.returncode == 0


def bring_up_pcloud(
        folders: Sequence[Path], *, on_starting: Callable[[], object], log: Callable[..., object],
        canceled: Callable[[], bool], app: PcloudApp | None = None, look: Look = look_in_a_child,
        drives: Sequence[Path] | None = None,
        leads_to: Callable[..., Path] = where_its_links_lead,
        sleep: Callable[[float], None] = time.sleep) -> bool:
    app = Pcloud() if app is None else app
    drives = where_pcloud_drive_shows_pcloud() if drives is None else drives
    on_the_drive = [place for folder in folders for place in on_the_pcloud_drive(folder, drives, leads_to=leads_to)]
    if not on_the_drive or not app.installed():
        return True
    the_drive = drives[:1]
    answer = look(on_the_drive, ANSWER_WITHIN_S)
    if answer or (answer is False and look(the_drive, ANSWER_WITHIN_S)):
        return True
    on_starting()
    if answer is None and app.running():
        log("The pCloud drive did not answer within %gs; restarting pCloud", ANSWER_WITHIN_S)
        _log_what_it_is_doing(app, log)
        app.restart()
    elif not app.running():
        log("pCloud is not running; starting it")
        app.start()
    if not wait_for_the_drive(canceled=canceled, look=look, drives=the_drive, sleep=sleep):
        return False
    log("The pCloud drive answered at %s", the_drive[0])
    return True


def _log_what_it_is_doing(app: PcloudApp, log: Callable[..., object]) -> None:
    try:
        for line in app.what_it_is_doing():
            log("Before the restart: %s", line)
    except Exception as error:
        log("Before the restart: nothing could be read (%s)", type(error).__name__)


def wait_for_the_drive(*, canceled: Callable[[], bool], look: Look = look_in_a_child,
                       drives: Sequence[Path] | None = None,
                       sleep: Callable[[float], None] = time.sleep) -> bool:
    the_drive = (where_pcloud_drive_shows_pcloud() if drives is None else drives)[:1]
    while not look(the_drive, ANSWER_WITHIN_S):
        if canceled():
            return False
        sleep(ASK_THE_DRIVE_EVERY_S)
    return True
