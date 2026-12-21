from __future__ import annotations

import os
from pathlib import Path


def stamp_of(file: Path) -> list[int] | None:
    try:
        with os.scandir(file.parent) as listing:
            found = next((entry.stat() for entry in listing if entry.name == file.name), None)
    except OSError:
        return None
    return None if found is None else [found.st_size, found.st_mtime_ns]
