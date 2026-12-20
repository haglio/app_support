from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree

log = logging.getLogger(__name__)

A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S = 60

_GEOMETRY_ENTRIES = "stream=width,height:stream_tags=rotate"


class NoAnswer(Exception):
    pass


class Geometry(NamedTuple):
    width: int
    height: int
    rotation: int


@dataclass(frozen=True)
class Prober:
    priority_class: int
    says_no_answer: bool = False

    def saying_no_answer(self) -> Prober:
        return replace(self, says_no_answer=True)

    def run(self, command: Sequence[str]) -> bytes:
        try:
            return run_process_tree(
                list(command), timeout=A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S,
                **hidden_subprocess_kwargs(creationflags=self.priority_class),
            ).stdout
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("%s gave no answer about %s: %s", command[0], command[-1], exc)
            if self.says_no_answer:
                raise NoAnswer(command[-1]) from exc
            return b""

    def ffprobe(self, arguments: Sequence[str], *, printed_as: str = "csv=p=0") -> str:
        said = self.run(["ffprobe", "-v", "error", "-of", printed_as, *arguments])
        return said.decode("utf-8", errors="replace").strip()

    def stream_entries(self, video: Path, entries: str) -> str:
        return self.ffprobe(["-select_streams", "v:0", "-show_entries", entries, str(video)])

    def has_sound(self, video: Path) -> bool:
        return bool(self.ffprobe(["-select_streams", "a", "-show_entries", "stream=codec_type", str(video)]))

    def format_entries(self, video: Path, entries: str) -> str:
        return self.ffprobe(["-show_entries", entries, str(video)])

    def format_tag(self, video: Path, tag: str) -> str:
        return self.ffprobe(["-show_entries", f"format_tags={tag}", str(video)],
                            printed_as="default=noprint_wrappers=1:nokey=1")

    def geometry(self, video: Path) -> Geometry | None:
        fields = self.stream_entries(video, _GEOMETRY_ENTRIES).split(",")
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

    def duration_seconds(self, video: Path) -> float | None:
        try:
            return float(self.format_entries(video, "format=duration"))
        except ValueError:
            return None


BEHIND_HIM = Prober(subprocess.BELOW_NORMAL_PRIORITY_CLASS)
WHILE_HE_WAITS = Prober(subprocess.NORMAL_PRIORITY_CLASS)

run_behind_him = BEHIND_HIM.run
ffprobe = BEHIND_HIM.ffprobe
stream_entries = BEHIND_HIM.stream_entries
format_entries = BEHIND_HIM.format_entries
format_tag = BEHIND_HIM.format_tag
geometry = BEHIND_HIM.geometry
duration_seconds = BEHIND_HIM.duration_seconds
