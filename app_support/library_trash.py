from __future__ import annotations

from pathlib import Path

from app_support import library_layout, library_moves
from app_support.json_store import locked_update, read_json_or_empty
from app_support.pcloud.places import where_its_links_lead, where_pcloud_drive_shows_pcloud
from app_support.trash_names import name_before_trash, spot_in_trash
from app_support.video_names import strip_processing_suffixes

TRASHED_FROM = "trashed_from"


def to_the_trash(item: Path) -> Path:
    filed = library_layout.place_filed_at(item)
    if filed is None or filed.stage == library_layout.TRASH:
        raise ValueError(f"{item} is not an item filed in the library")
    places = library_layout.everywhere_filed(library_layout.filed_again(item, stage=library_layout.TRASH))
    goes_to = places[-1 if _is_linked_to_pcloud(item) else 0]
    trashed = spot_in_trash(goes_to.parent, goes_to.name, *(place.parent for place in places if place != goes_to))
    record_in_the_trash, _funscript, _sound = library_layout.kept_for(trashed)
    library_moves.move_with_what_is_kept_for_it(item, trashed, with_what_its_versions_share=not library_moves.other_versions_of(item))
    locked_update(record_in_the_trash, lambda remembered: {**remembered, TRASHED_FROM: filed.stage})
    return trashed


def _is_linked_to_pcloud(item: Path) -> bool:
    return where_its_links_lead(item.parent, stop_at=where_pcloud_drive_shows_pcloud()) != item.parent


def restore(trashed: Path) -> Path:
    home = where_it_was(trashed)
    if home is None:
        raise ValueError(f"{trashed} is not in the library's trash")
    if home.exists():
        raise FileExistsError(f"Something else is at {home} now")
    record, _funscript, _sound = library_layout.kept_for(home)
    library_moves.move_with_what_is_kept_for_it(trashed, home)
    if not locked_update(record, _all_but_where_it_was_trashed_from):
        record.unlink(missing_ok=True)
    return home


def delete_for_good(trashed: Path) -> None:
    if where_it_was(trashed) is None:
        raise ValueError(f"{trashed} is not in the library's trash")
    record, *shared_by_every_version = library_layout.kept_for(trashed)
    another_still_needs_them = library_moves.other_versions_of(trashed, kept_in=(library_layout.TRASH,))
    for gone in (trashed, record, *(() if another_still_needs_them else shared_by_every_version)):
        gone.unlink(missing_ok=True)


def where_it_was(trashed: Path) -> Path | None:
    filed = library_layout.place_filed_at(trashed)
    if filed is None or filed.stage != library_layout.TRASH:
        return None
    record, _funscript, _sound = library_layout.kept_for(trashed)
    name = name_before_trash(trashed.name)
    stage = read_json_or_empty(record).get(TRASHED_FROM)
    if stage not in library_moves.STAGES_A_VERSION_IS_KEPT_IN:
        stage = library_layout.ENHANCED if _is_named_as_an_enhanced_copy(name) else library_layout.ORIGINALS
    return library_layout.filed_again(trashed, stage=stage).with_name(name)


def _all_but_where_it_was_trashed_from(remembered: dict) -> dict | None:
    return {key: value for key, value in remembered.items() if key != TRASHED_FROM} or None


def _is_named_as_an_enhanced_copy(name: str) -> bool:
    return strip_processing_suffixes(Path(name).stem) != Path(name).stem

