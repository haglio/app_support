from __future__ import annotations

from pathlib import Path


def size_if_still_there(file: Path) -> int:
    try:
        return file.stat().st_size
    except OSError:
        return 0
