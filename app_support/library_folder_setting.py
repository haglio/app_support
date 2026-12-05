from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from app_support import library_layout
from app_support.library_layout import Place

_ANY_NAME = "any name"


def folder(settings: Mapping[str, Any], key: str) -> Path | None:
    named = settings.get(key)
    return Path(settings["library_root"]) / named if named else None


def folders(settings: Mapping[str, Any], key: str) -> tuple[Path, ...]:
    named = folder(settings, key)
    return () if named is None else (named, *_its_enhanced_versions_folder(named))


def _its_enhanced_versions_folder(folder: Path) -> tuple[Path, ...]:
    filed = library_layout.place_filed_at(folder / _ANY_NAME)
    if filed is None or filed.stage != library_layout.ORIGINALS or filed.enhanced() is None:
        return ()
    return (library_layout.filed_again(folder / _ANY_NAME, stage=library_layout.ENHANCED).parent,)


class FiledInSeveralPlaces(Exception):
    pass


@dataclass(frozen=True)
class FiledByTheMove:
    key: str
    files: int
    places: frozenset[Place]

    def setting(self) -> dict[str, str]:
        if not self.places:
            return {}
        if len(self.places) > 1:
            raise FiledInSeveralPlaces(f"the move files what {self.key} names in {len(self.places)} places")
        (place,) = self.places
        return {self.key: place.folder_in(Path(), library_layout.ITEMS).as_posix()}


def filed_by_the_move(settings: Mapping[str, Any], key: str,
                      moves: Iterable[tuple[Path, Path]]) -> FiledByTheMove:
    named = folders(settings, key)
    homes = [home for file, home in moves if any(file.is_relative_to(folder) for folder in named)]
    return FiledByTheMove(key, len(homes), frozenset(map(_as_among_the_originals, homes)))


def _as_among_the_originals(home: Path) -> Place:
    filed = library_layout.place_filed_at(home)
    return replace(filed, stage=library_layout.ORIGINALS) if filed.stage == library_layout.ENHANCED else filed
