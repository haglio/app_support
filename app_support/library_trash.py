from __future__ import annotations

import json
from pathlib import Path

from app_support import library_layout
from app_support.file_channel import write_whole
from app_support.json_store import read_json_or_empty
from app_support.video_names import strip_processing_suffixes

TRASHED_FROM = "trashed_from"
_STAGES_A_VERSION_IS_KEPT_IN = (library_layout.INBOX, library_layout.ORIGINALS, library_layout.ENHANCED)


def to_the_trash(item: Path) -> Path:
    filed = library_layout.place_filed_at(item)
    if filed is None or filed.stage == library_layout.TRASH:
        raise ValueError(f"{item} is not an item filed in the library")
    trashed = library_layout.filed_again(item, stage=library_layout.TRASH)
    if trashed.exists():
        raise FileExistsError(f"Something of the same name is in the trash already: {trashed}")
    the_last_version = not _other_versions_of(item)
    kept, kept_in_the_trash = library_layout.kept_for(item), library_layout.kept_for(trashed)
    _move(item, trashed)
    record, *shared_by_every_version = zip(kept, kept_in_the_trash, strict=True)
    _move(*record)
    _write(record[1], {**read_json_or_empty(record[1]), TRASHED_FROM: filed.stage})
    if the_last_version:
        for held, in_the_trash in shared_by_every_version:
            _move(held, in_the_trash)
    return trashed


def restore(trashed: Path) -> Path:
    home = where_it_was(trashed)
    if home is None:
        raise ValueError(f"{trashed} is not in the library's trash")
    if home.exists():
        raise FileExistsError(f"Something else is at {home} now")
    kept_in_the_trash, kept = library_layout.kept_for(trashed), library_layout.kept_for(home)
    _move(trashed, home)
    record, *shared_by_every_version = zip(kept_in_the_trash, kept, strict=True)
    _move(*record)
    remembered = {key: value for key, value in read_json_or_empty(record[1]).items() if key != TRASHED_FROM}
    if remembered:
        _write(record[1], remembered)
    else:
        record[1].unlink(missing_ok=True)
    for in_the_trash, held in shared_by_every_version:
        _move(in_the_trash, held)
    return home


def where_it_was(trashed: Path) -> Path | None:
    filed = library_layout.place_filed_at(trashed)
    if filed is None or filed.stage != library_layout.TRASH:
        return None
    record, _funscript, _sound = library_layout.kept_for(trashed)
    stage = read_json_or_empty(record).get(TRASHED_FROM)
    if stage not in _STAGES_A_VERSION_IS_KEPT_IN:
        stage = library_layout.ENHANCED if _is_an_enhanced_version(trashed) else library_layout.ORIGINALS
    return library_layout.filed_again(trashed, stage=stage)


def _is_an_enhanced_version(item: Path) -> bool:
    return strip_processing_suffixes(Path(item).stem) != Path(item).stem


def _other_versions_of(item: Path) -> list[Path]:
    made_from = strip_processing_suffixes(Path(item).stem)
    folders = [library_layout.filed_again(item, stage=stage).parent for stage in _STAGES_A_VERSION_IS_KEPT_IN]
    return [version for folder in folders if folder.is_dir() for version in folder.iterdir()
            if version != Path(item) and strip_processing_suffixes(version.stem) == made_from]


def _move(held: Path | None, home: Path | None) -> None:
    if held is None or home is None or not held.exists() or home.exists():
        return
    home.parent.mkdir(parents=True, exist_ok=True)
    held.replace(home)


def _write(record: Path, remembered: dict) -> None:
    record.parent.mkdir(parents=True, exist_ok=True)
    write_whole(record, json.dumps(remembered, indent=2) + "\n")
