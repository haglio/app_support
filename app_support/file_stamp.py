from __future__ import annotations

from pathlib import Path

from app_support.folder_listings import FolderListings


def stamp_of(file: Path) -> list[int] | None:
    found = FolderListings().stat(file)
    return None if found is None else [found.st_size, found.st_mtime_ns]
