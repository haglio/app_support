from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from app_support.json_store import read_json

LIBRARY_DIR_NAME = "videos"
REORGANIZED_LIBRARY_DIR_NAME = "items"
PCLOUDS_MARK_ON_A_CONFLICTED_COPY = "[conflicted"


def library_roots_beside(mirror_root: Path) -> tuple[Path, ...]:
    beside = Path(mirror_root).parent
    return (beside / REORGANIZED_LIBRARY_DIR_NAME, beside / LIBRARY_DIR_NAME, beside)


def mirrored_path(
    source: Path,
    *,
    roots: Sequence[Path],
    mirror_root: Path,
    suffix: str,
) -> Path | None:
    for ask_the_disk in (False, True):
        for root in roots:
            relative = relative_under(source, root, ask_the_disk=ask_the_disk)
            if relative is not None:
                return (Path(mirror_root) / relative).with_suffix(suffix)
    return None


def relative_under(path: Path, root: Path, *, ask_the_disk: bool = True) -> Path | None:
    for spelling in (Path, _as_the_disk_has_it) if ask_the_disk else (Path,):
        below = below_folder(folder_text(spelling(path)), folder_text(spelling(root)))
        if below is not None:
            return Path(below)
    return None


def folder_text(path: Path) -> str:
    return os.path.abspath(path).rstrip(os.sep) + os.sep


def below_folder(path: str, folder: str) -> str | None:
    """Case folded: Windows treats a folder named with other capitals as the same place."""
    return path[len(folder):-1] if path.lower().startswith(folder.lower()) else None


def mirrored_source(
    counterpart: Path,
    *,
    roots: Sequence[Path],
    mirror_root: Path,
    suffixes: Iterable[str],
    is_file: Callable[[Path], bool] = Path.is_file,
) -> Path | None:
    relative, suffixes = Path(counterpart).relative_to(mirror_root), tuple(suffixes)
    for root in roots:
        for suffix in suffixes:
            source = (Path(root) / relative).with_suffix(suffix)
            if is_file(source):
                return source
    return None


def records_under(mirror_root: Path) -> list[Path]:
    return sorted(record for record in Path(mirror_root).rglob("*.json")
                  if PCLOUDS_MARK_ON_A_CONFLICTED_COPY not in record.name)


class ListedFolders:
    def __init__(self) -> None:
        self._names: dict[Path, frozenset[str]] = {}

    def __call__(self, path: Path) -> bool:
        folder = Path(path).parent
        if folder not in self._names:
            self._names[folder] = _file_names_in(folder)
        return os.path.normcase(Path(path).name) in self._names[folder]


def _file_names_in(folder: Path) -> frozenset[str]:
    try:
        with os.scandir(folder) as entries:
            return frozenset(os.path.normcase(entry.name) for entry in entries if entry.is_file())
    except OSError:
        return frozenset()


def _as_the_disk_has_it(path: Path) -> Path:
    """Follows junctions and links; on a Windows drive pCloud is syncing that can block for minutes."""
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path)


def record_path(video: Path, records_folder: Path, *, more_roots: Sequence[Path] = ()) -> Path | None:
    return mirrored_path(video, roots=(*library_roots_beside(records_folder), *more_roots),
                         mirror_root=records_folder, suffix=".json")


def filed_record(video: Path, records_folder: Path | None, *,
                 more_roots: Sequence[Path] = ()) -> dict:
    record = (record_path(video, records_folder, more_roots=more_roots)
              if records_folder is not None else None)
    if record is None:
        return {}
    try:
        filed = read_json(record)
    except (OSError, ValueError):
        return {}
    return filed if isinstance(filed, dict) else {}
