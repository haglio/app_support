from __future__ import annotations

import contextlib
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree

GIT_TIMEOUT_S = 120.0
_PIPS_NOTICE = "[notice]"

Run = Callable[..., str]


class StepFailed(Exception):
    def __init__(self, said: str, *, exit_status: int | None = None):
        super().__init__(said)
        self.exit_status = exit_status


def run(arguments: Sequence[str], *, cwd: Path | None = None, timeout: float = GIT_TIMEOUT_S,
        env: Mapping[str, str] | None = None) -> str:
    try:
        finished = run_process_tree(list(arguments), cwd=cwd, text=True, encoding="utf-8", errors="replace",
                                    timeout=timeout, env={**os.environ, **env} if env else None,
                                    stdin=subprocess.DEVNULL, **hidden_subprocess_kwargs())
    except subprocess.TimeoutExpired:
        raise StepFailed(f"{_step(arguments)} did not finish in {timeout:g} s") from None
    except OSError as cannot:
        raise StepFailed(f"{_step(arguments)} could not start: {cannot}") from None
    if finished.returncode != 0:
        said = " / ".join(_why_it_failed(_what_it_printed(finished)))
        raise StepFailed(f"{_step(arguments)} said: {said or f'exit status {finished.returncode}'}",
                         exit_status=finished.returncode)
    return finished.stdout


def _what_it_printed(finished: subprocess.CompletedProcess) -> list[str]:
    said = [line for line in (finished.stderr or "").splitlines() if line.strip() and not line.startswith(_PIPS_NOTICE)]
    return said or (finished.stdout or "").strip().splitlines()


def _why_it_failed(printed: list[str]) -> list[str]:
    # pip ends a failed clone with three closing lines of its own, after the line that names the cause.
    lines = [line.strip() for line in printed]
    cause = next((line for line in lines if line.startswith(("error:", "fatal:"))), None)
    return [cause, lines[-1]] if cause and cause != lines[-1] else lines[-3:]


def _step(arguments: Sequence[str]) -> str:
    if "pip" in arguments:
        return "pip " + arguments[list(arguments).index("pip") + 1]
    return " ".join(arguments[:2])


def git(checkout: Path, *arguments: str, run: Run) -> str:
    return run(["git", *arguments], cwd=checkout, timeout=GIT_TIMEOUT_S).strip()


def git_or_none(checkout: Path, *arguments: str, run: Run) -> str | None:
    try:
        return git(checkout, *arguments, run=run) or None
    except StepFailed:
        return None


def commit_here_or_on_github(checkout: Path, revision: str, *, run: Run) -> str | None:
    if found := commit_here(checkout, revision, run=run):
        return found
    with contextlib.suppress(StepFailed):
        git(checkout, "fetch", "--quiet", "origin", f"refs/tags/{revision}:refs/tags/{revision}", run=run)
    return commit_here(checkout, revision, run=run)


def commit_here(checkout: Path, revision: str, *, run: Run) -> str | None:
    return git_or_none(checkout, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}", run=run)


def uncommitted_changes(checkout: Path, *, run: Run) -> str:
    """What ``git status`` says is changed and not committed, asked without the index lock
    a refresh of the index would take from an update running beside it."""
    return run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=checkout, timeout=GIT_TIMEOUT_S,
               env={"GIT_OPTIONAL_LOCKS": "0"}).strip()


class Refs(NamedTuple):
    tips: Mapping[str, str]
    followed: str | None
    head: str | None
    on: str | None

    def tip(self, ref: str) -> str | None:
        return self.tips.get(ref)

    @property
    def default_branch(self) -> str | None:
        if self.followed and self.followed.startswith(_ORIGIN):
            return self.followed[len(_ORIGIN):]
        return next((name for name in ("main", "master") if f"refs/heads/{name}" in self.tips), None)


_ORIGIN = "refs/remotes/origin/"
_EACH_REF = "%(refname)%09%(objectname)%09%(symref)%09%(HEAD)"


def refs_of(checkout: Path, *, run: Run) -> Refs:
    listed = git(checkout, "for-each-ref", f"--format={_EACH_REF}", "refs/heads", "refs/remotes/origin",
                 "refs/haglio", run=run)
    tips, followed, head, on = {}, None, None, None
    for line in listed.splitlines():
        name, commit, points_at, current = [*line.split("\t"), "", ""][:4]
        tips[name] = commit
        if name == f"{_ORIGIN}HEAD":
            followed = points_at
        if current == "*":
            head, on = commit, name.removeprefix("refs/heads/")
    return Refs(tips, followed, head, on)


def default_branch(checkout: Path, *, run: Run) -> str | None:
    return refs_of(checkout, run=run).default_branch


def is_ancestor(checkout: Path, older: str, newer: str, *, run: Run) -> bool:
    try:
        git(checkout, "merge-base", "--is-ancestor", older, newer, run=run)
    except StepFailed:
        return False
    return True
