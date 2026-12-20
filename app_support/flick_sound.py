from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from app_support import library_layout, video_probe
from app_support.subprocess_utils import hidden_subprocess_kwargs

Run = Callable[[list[str]], object]


def _run(command: list[str]) -> None:
    subprocess.run(command, check=True, capture_output=True, **hidden_subprocess_kwargs())


def save_the_sound_it_lacks(flick: Path, *, run: Run = _run,
                            prober: video_probe.Prober = video_probe.BEHIND_HIM) -> None:
    sound = library_layout.sound_of(flick)
    if sound is None or sound.is_file() or not prober.has_sound(flick):
        return
    written = sound.with_name(f"{sound.stem}.partial.mp3")
    sound.parent.mkdir(parents=True, exist_ok=True)
    try:
        run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(flick), "-vn", "-map", "0:a:0",
             "-map_metadata", "-1", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", str(written)])
        os.replace(written, sound)
    finally:
        written.unlink(missing_ok=True)
