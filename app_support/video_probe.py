from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree

log = logging.getLogger(__name__)

A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S = 60

_GEOMETRY_ENTRIES = "stream=width,height:stream_tags=rotate"


class Geometry(NamedTuple):
    width: int
    height: int
    rotation: int


def run_behind_him(command: Sequence[str]) -> bytes:
    try:
        return run_process_tree(
            list(command), timeout=A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S,
            **hidden_subprocess_kwargs(creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS),
        ).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("%s gave no answer about %s: %s", command[0], command[-1], exc)
        return b""


def ffprobe(arguments: Sequence[str]) -> str:
    said = run_behind_him(["ffprobe", "-v", "error", "-of", "csv=p=0", *arguments])
    return said.decode("utf-8", errors="replace").strip()


def stream_entries(video: Path, entries: str) -> str:
    return ffprobe(["-select_streams", "v:0", "-show_entries", entries, str(video)])


def format_entries(video: Path, entries: str) -> str:
    return ffprobe(["-show_entries", entries, str(video)])


def geometry(video: Path) -> Geometry | None:
    fields = stream_entries(video, _GEOMETRY_ENTRIES).split(",")
    if len(fields) not in (2, 3):
        return None
    try:
        width, height = int(fields[0]), int(fields[1])
    except ValueError:
        return None
    try:
        rotation = int(fields[2]) if len(fields) == 3 else 0
    except ValueError:
        rotation = 0
    return Geometry(width, height, rotation)


def duration_seconds(video: Path) -> float | None:
    try:
        return float(format_entries(video, "format=duration"))
    except ValueError:
        return None
