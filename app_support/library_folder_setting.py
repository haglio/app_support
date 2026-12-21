from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app_support import library_layout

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
