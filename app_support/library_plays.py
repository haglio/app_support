from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from app_support import library_layout


def folders_played(library: Path, item_type: str) -> tuple[Path, Path]:
    items = Path(library) / library_layout.ITEMS
    return (items / library_layout.ENHANCED / item_type, items / library_layout.ORIGINALS / item_type)


def vr_as_it_was_made(library: Path, item_type: str) -> Path:
    _enhanced, as_made = folders_played(library, item_type)
    return as_made / library_layout.VR


def played[Found: (str, Path)](found: Iterable[Found]) -> list[Found]:
    return [item for item in playable(found) if _played_before_origenerator_enhanced(Path(item))]


def _played_before_origenerator_enhanced(item: Path) -> bool:
    place = library_layout.place_filed_at(item)
    return place is None or _is_enhanced(place) or plays_as_it_was_made(place)


def playable[Found: (str, Path)](found: Iterable[Found]) -> list[Found]:
    filed = [(item, library_layout.place_filed_at(Path(item))) for item in found]
    enhanced = {_as_windows_reads(library_layout.original_of(Path(item)))
                for item, place in filed if _is_enhanced(place)}
    return [item for item, place in filed
            if place is None or _is_enhanced(place) or _as_windows_reads(Path(item)) not in enhanced]


def _is_enhanced(place: library_layout.Place | None) -> bool:
    return place is not None and place.stage == library_layout.ENHANCED


def plays_as_it_was_made(place: library_layout.Place) -> bool:
    return not place.made_by_a_model or place.presentation == library_layout.VR


def _as_windows_reads(item: Path) -> str:
    return os.path.normcase(item.with_suffix(""))
