from __future__ import annotations

import argparse
import functools
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app_support import launcher, windows_settings
from app_support.siblings import workspace_of
from app_support.windows_settings import Change, WindowsSettingsError

LABEL_PREFIX = "haglio."
SEARCHED_FOR = ("git", "gh")
WHERE_MACOS_KEEPS_ITS_OWN = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
_NOT_IN_A_LABEL = re.compile(r"[^a-z0-9]+")

Launchctl = Callable[..., int]


@dataclass(frozen=True)
class LaunchAgent:
    label: str
    arguments: tuple[str, ...]
    working_directory: str
    environment: tuple[tuple[str, str], ...]
    every_seconds: int
    owner: str


def agents_declared(workspace: Path, *, python: str, path: str) -> list[LaunchAgent]:
    agents = []
    for checkout, declarations in windows_settings.checkouts_declaring(workspace).values():
        started_by = {found.file: found for found in launcher.launchers(checkout)}
        for task in declarations.scheduled_tasks:
            if not task.also_on_macos:
                continue
            started = started_by[task.launcher]
            agents.append(LaunchAgent(
                label=LABEL_PREFIX + _NOT_IN_A_LABEL.sub("-", task.name.lower()).strip("-"),
                arguments=(python, *shlex.split(started.run)),
                working_directory=str(checkout),
                environment=(*started.environment, ("PATH", path)),
                every_seconds=task.every_minutes * 60,
                owner=checkout.name,
            ))
    return agents


def render(agent: LaunchAgent) -> bytes:
    return plistlib.dumps({
        "Label": agent.label,
        "ProgramArguments": list(agent.arguments),
        "WorkingDirectory": agent.working_directory,
        "EnvironmentVariables": dict(agent.environment),
        "StartInterval": agent.every_seconds,
        "RunAtLoad": True,
        "ProcessType": "Background",
    })


def installed_python(*, bin_folder: str = sysconfig.get_config_var("BINDIR"),
                     version: tuple[int, int] = sys.version_info[:2]) -> str:
    return str(PurePosixPath(bin_folder) / f"python{version[0]}.{version[1]}")


def searched_path(*, which: Callable[[str], str | None] = shutil.which) -> str:
    folders = [str(PurePosixPath(found).parent) for program in SEARCHED_FOR if (found := which(program))]
    return ":".join(dict.fromkeys([*folders, *WHERE_MACOS_KEEPS_ITS_OWN]))


def changes(workspace: Path, *, folder: Path, launchctl: Launchctl, domain: str, python: str,
            path: str) -> list[Change]:
    wanted: dict[str, LaunchAgent] = {}
    for agent in agents_declared(workspace, python=python, path=path):
        if agent.label in wanted:
            raise WindowsSettingsError(f"the launch agent {agent.label} is listed by both "
                                       f"{wanted[agent.label].owner} and {agent.owner}")
        wanted[agent.label] = agent
    found = []
    for label, agent in wanted.items():
        file = folder / f"{label}.plist"
        load = functools.partial(_load, launchctl, domain, file, agent)
        if not file.is_file():
            found.append(Change(f"add {file}", load))
        elif differences := _what_differs(file, agent):
            found.append(Change(f"fix {file}: {'; '.join(differences)}", load))
        elif launchctl("print", f"{domain}/{label}") != 0:
            found.append(Change(f"load {label}", load))
    found.extend(Change(f"remove {file}: no checkout lists it", functools.partial(_remove, launchctl, domain, file))
                 for file in sorted(folder.glob(f"{LABEL_PREFIX}*.plist")) if file.stem not in wanted)
    return found


def _what_differs(file: Path, agent: LaunchAgent) -> list[str]:
    try:
        held = plistlib.loads(file.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return ["macOS cannot read it as a launch agent"]
    return [f"{key} {windows_settings.spelled(held.get(key))} instead of {windows_settings.spelled(value)}"
            for key, value in plistlib.loads(render(agent)).items() if held.get(key) != value]


def _load(launchctl: Launchctl, domain: str, file: Path, agent: LaunchAgent) -> None:
    launchctl("bootout", f"{domain}/{agent.label}")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(render(agent))
    _must(launchctl, "bootstrap", domain, str(file))


def _remove(launchctl: Launchctl, domain: str, file: Path) -> None:
    launchctl("bootout", f"{domain}/{file.stem}")
    file.unlink()


def _must(launchctl: Launchctl, *arguments: str) -> None:
    if (code := launchctl(*arguments)) != 0:
        raise OSError(f"launchctl {' '.join(arguments)} ended with {code}")


def launchctl(*arguments: str) -> int:
    return subprocess.run(["launchctl", *arguments], capture_output=True, check=False).returncode


def main(argv: list[str] | None = None, *, run: Launchctl = launchctl, folder: Path | None = None,
         domain: str | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app_support.mac_settings",
        description="Name what on this Mac differs from the launch agents every checkout lists, "
                    "or make it match.")
    parser.add_argument("--write", action="store_true",
                        help="make this Mac match, rather than only naming what differs")
    parser.add_argument("--workspace", type=Path, default=None,
                        help="the folder holding the checkouts, if not the one holding this one")
    options = parser.parse_args(argv)
    found = changes(options.workspace or workspace_of(Path(__file__)),
                    folder=folder or Path.home() / "Library" / "LaunchAgents", launchctl=run,
                    domain=domain or f"gui/{os.getuid()}", python=installed_python(), path=searched_path())
    return windows_settings.report_or_make(found, write=options.write)


if __name__ == "__main__":
    sys.exit(main())
