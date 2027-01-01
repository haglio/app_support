from __future__ import annotations

import shutil
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path

from process_trees import LOOK_EVERY_S

from app_support import processes
from app_support.threading_utils import wait_until


def git_bash() -> Path:
    git = shutil.which("git")
    for folder in Path(git).resolve().parents if git else ():
        if (bash := folder / "usr" / "bin" / "bash.exe").is_file():
            return bash
    raise AssertionError("no Git Bash beside the git on PATH")


def waited_for(fits: Callable[[processes.Process], object]) -> processes.Process:
    found: list[processes.Process] = []

    def one_shows() -> bool:
        found.extend(process for process in processes.running() if fits(process))
        return bool(found)

    wait_until(one_shows, interval=LOOK_EVERY_S)
    return found[0]


class GitBashPrograms:
    def __init__(self) -> None:
        self._shells: list[subprocess.Popen] = []
        self._programs: list[processes.Process] = []

    def start(self, env: dict[str, str], *, naming: str = "") -> tuple[subprocess.Popen, processes.Process]:
        mark = "git-bash-program-" + uuid.uuid4().hex
        shell = subprocess.Popen([str(git_bash()), "-c",
                                  f"/usr/bin/bash -c 'echo running; read -t 120' {mark}-$0 \"$1\"; true", "it", naming],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
        self._shells.append(shell)
        # On Windows, Git Bash's runtime has not set up the program's environment until the program has said running.
        said_running = shell.stdout.readline()
        assert said_running
        self._programs.append(waited_for(lambda process: f"{mark}-it" in process.cmdline))
        return shell, self._programs[-1]

    def close(self) -> None:
        for shell in self._shells:
            shell.stdin.close()
            shell.stdout.close()
            shell.kill()
            shell.wait()
        for program in self._programs:
            _ended(program)


def _ended(program: processes.Process) -> None:
    wait_until(lambda: (program.pid, program.started) not in {(p.pid, p.started) for p in processes.running()},
               interval=LOOK_EVERY_S)
