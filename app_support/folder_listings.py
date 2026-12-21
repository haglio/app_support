# pCloud lists a folder at once and can take hours over one file in it, and Windows cannot end a program
# whose thread waits on such a file, so a file's size and date come from its folder's listing.
from __future__ import annotations

import os
from pathlib import Path
from typing import NamedTuple


class _Listed(NamedTuple):
    name: str
    stat: os.stat_result


class FolderListings:
    def __init__(self) -> None:
        self._read: dict[str, dict[str, _Listed]] = {}

    def stat(self, path: str | Path) -> os.stat_result | None:
        listed = self._listed(path)
        return None if listed is None else listed.stat

    def size(self, video: str | Path) -> int:
        found = self.stat(video)
        return 0 if found is None else found.st_size

    def modified(self, video: str | Path) -> float:
        found = self.stat(video)
        return 0.0 if found is None else found.st_mtime

    def holds(self, path: str | Path) -> bool:
        return self._listed(path) is not None

    def _listed(self, path: str | Path) -> _Listed | None:
        folder, name = os.path.split(os.path.abspath(path))
        key = os.path.normcase(folder)
        if key not in self._read:
            self._read[key] = _listing_of(folder)
        return self._read[key].get(os.path.normcase(name))


def _listing_of(folder: str) -> dict[str, _Listed]:
    try:
        with os.scandir(folder) as listing:
            return {
                os.path.normcase(entry.name): _Listed(entry.name, entry.stat(follow_symlinks=False))
                for entry in listing
            }
    except OSError:
        return {}
