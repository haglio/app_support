from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from app_support import processes
from app_support.mirrored_tree import relative_under
from app_support.pcloud.places import where_pcloud_drive_shows_pcloud
from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree


class PcloudApp(Protocol):
    def installed(self) -> bool: ...
    def running(self) -> bool: ...
    def start(self) -> None: ...
    def restart(self) -> None: ...


Look = Callable[[Sequence[Path], float], "bool | None"]

ANSWER_WITHIN_S = 10.0
ASK_THE_DRIVE_EVERY_S = 1.0
LONG_PATH_PREFIX = "\\\\?\\"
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

    def restart(self) -> None:
        with self.stopped():
            pass

    @contextmanager
    def stopped(self) -> Iterator[None]:
        pid = self._pid()
        if pid is None:
            raise RuntimeError("pCloud is not running")
        if not processes.terminate(pid):
            raise RuntimeError("pCloud could not be stopped")
        processes.wait_for_end(pid)
        try:
            yield
        finally:
            self.start()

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


def _on_one_of(folder: Path, drives: Sequence[Path]) -> bool:
    return any(relative_under(folder, drive, ask_the_disk=False) is not None for drive in drives)


def where_its_links_lead(folder: Path, *, stop_at: Sequence[Path]) -> Path:
    if _on_one_of(folder, stop_at):
        return folder
    for place in reversed((folder, *folder.parents)):
        if os.path.isjunction(place) or os.path.islink(place):
            target = Path(os.readlink(place).removeprefix(LONG_PATH_PREFIX))
            return where_its_links_lead(target / folder.relative_to(place), stop_at=stop_at)
    return folder


def bring_up_pcloud(
        folders: Sequence[Path], *, on_starting: Callable[[], object], log: Callable[..., object],
        cancelled: Callable[[], bool], app: PcloudApp | None = None, look: Look = look_in_a_child,
        drives: Sequence[Path] | None = None,
        leads_to: Callable[..., Path] = where_its_links_lead,
        sleep: Callable[[float], None] = time.sleep) -> bool:
    app = Pcloud() if app is None else app
    drives = where_pcloud_drive_shows_pcloud() if drives is None else drives
    on_the_drive = [folder for folder in folders if _on_one_of(leads_to(folder, stop_at=drives), drives)]
    if not on_the_drive or not app.installed():
        return True
    the_drive = drives[:1]
    answer = look(on_the_drive, ANSWER_WITHIN_S)
    if answer or (answer is False and look(the_drive, ANSWER_WITHIN_S)):
        return True
    on_starting()
    if answer is None and app.running():
        log("The pCloud drive did not answer within %gs; restarting pCloud", ANSWER_WITHIN_S)
        app.restart()
    elif not app.running():
        log("pCloud is not running; starting it")
        app.start()
    if not wait_for_the_drive(cancelled=cancelled, look=look, drives=the_drive, sleep=sleep):
        return False
    log("The pCloud drive answered at %s", the_drive[0])
    return True


def wait_for_the_drive(*, cancelled: Callable[[], bool], look: Look = look_in_a_child,
                       drives: Sequence[Path] | None = None,
                       sleep: Callable[[float], None] = time.sleep) -> bool:
    the_drive = (where_pcloud_drive_shows_pcloud() if drives is None else drives)[:1]
    while not look(the_drive, ANSWER_WITHIN_S):
        if cancelled():
            return False
        sleep(ASK_THE_DRIVE_EVERY_S)
    return True
