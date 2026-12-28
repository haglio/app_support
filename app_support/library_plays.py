from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path

from app_support import library_layout


def folders_played(library: Path, item_type: str) -> tuple[Path, Path]:
    items = Path(library) / library_layout.ITEMS
    return (items / library_layout.ENHANCED / item_type, items / library_layout.ORIGINALS / item_type)


def vr_as_it_was_made(library: Path, item_type: str) -> Path:
    _enhanced, as_made = folders_played(library, item_type)
    return as_made / library_layout.VR


def playable[Found: (str, Path)](found: Iterable[Found]) -> list[Found]:
    items = list(found)
    enhanced_version_of = enhanced_versions_among(items)
    return [item for item in items if enhanced_version_of(item) is None]


def enhanced_versions_among[Found: (str, Path)](found: Iterable[Found]) -> Callable[[str | Path], Found | None]:
    enhanced = {_as_windows_reads(library_layout.original_of(Path(item))): item
                for item in found if _is_enhanced(library_layout.place_filed_at(Path(item)))}
    return lambda original: enhanced.get(_as_windows_reads(Path(original)))


def _is_enhanced(place: library_layout.Place | None) -> bool:
    return place is not None and place.stage == library_layout.ENHANCED


def plays_as_it_was_made(place: library_layout.Place) -> bool:
    return not place.made_by_a_model or place.presentation == library_layout.VR


def _as_windows_reads(item: Path) -> str:
    return os.path.normcase(item.with_suffix(""))
