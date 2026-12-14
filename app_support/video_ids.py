from __future__ import annotations

import functools
import os
import uuid
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path

from app_support import haglio_settings, kino_folder, library_layout, mirrored_tree
from app_support.json_store import locked_update, read_json_or_empty
from app_support.pcloud import places

ID_KEY = "id"
REFERENCE_ID_KEY = "video_id"
REFERENCE_PATH_KEY = "video_path"
VIDEO_SUFFIXES = (".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".m4v")


def _library_records() -> Path:
    return library_layout.Filing(Path(haglio_settings.value("library_root")),
                                 reorganized=haglio_settings.library_is_reorganized()).records


def _library_trees() -> tuple[tuple[Path, Sequence[Path]], ...]:
    records = _library_records()
    return ((records, mirrored_tree.library_roots_beside(records)),)


def _record_of_what_a_pcloud_drive_shows(video: Path, records: Path) -> Path | None:
    library = Path(haglio_settings.value("library_root"))
    in_pcloud = places.library_in_pcloud(library).strip("/").split("/")
    for drive in places.where_pcloud_drive_shows_pcloud():
        for root in mirrored_tree.library_roots_beside(drive.joinpath(*in_pcloud) / records.name):
            relative = mirrored_tree.relative_under(video, root, ask_the_disk=False)
            if relative is not None:
                return (records / relative).with_suffix(".json")
    return None


def record_of(video: Path) -> Path | None:
    records = _library_records()
    return (_record_of_what_a_pcloud_drive_shows(video, records)
            or mirrored_tree.record_path(video, records))


def recorded_id(record: dict) -> str | None:
    given = record.get(ID_KEY)
    return given if isinstance(given, str) and given else None


def id_of(record_path: Path) -> str:
    record_path = Path(record_path)
    given = recorded_id(read_json_or_empty(record_path))
    if given is not None:
        return given

    def given_one(record: dict) -> dict | None:
        return None if recorded_id(record) else {**record, ID_KEY: uuid.uuid4().hex}

    written = locked_update(record_path, given_one)
    return recorded_id(written if written is not None else read_json_or_empty(record_path)) or ""


def path_key(video: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(video).strip()))


def key_in(record: dict, video: Path | str) -> str:
    if kino_folder.is_ai_video(Path(video)):
        return path_key(video)
    return recorded_id(record) or path_key(video)


def key_of(video: Path | str, *, give_one: bool = False) -> str:
    record = None if kino_folder.is_ai_video(Path(video)) else record_of(Path(video))
    if record is None:
        return path_key(video)
    if give_one and Path(video).is_file():
        return id_of(record)
    return key_in(read_json_or_empty(record), video)


def carried_forward(current: dict, replacement: dict) -> dict:
    given = recorded_id(current)
    return replacement if given is None else {**replacement, ID_KEY: given}


def _videos_carrying_ids(
    trees: Iterable[tuple[Path, Sequence[Path]]] | None, video_suffixes: Iterable[str],
    is_file: Callable[[Path], bool] = Path.is_file,
) -> Iterator[tuple[str, Callable[[], Path | None]]]:
    trees = _library_trees() if trees is None else trees
    video_suffixes = tuple(video_suffixes)
    for record_root, video_roots in trees:
        for record_path in mirrored_tree.records_under(record_root):
            given = recorded_id(read_json_or_empty(record_path))
            if given is not None:
                yield given, functools.partial(mirrored_tree.mirrored_source, record_path, roots=video_roots,
                                               mirror_root=record_root, suffixes=video_suffixes, is_file=is_file)


def videos_by_id(
    trees: Iterable[tuple[Path, Sequence[Path]]] | None = None, *,
    video_suffixes: Iterable[str] = VIDEO_SUFFIXES,
) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for given, video_of in _videos_carrying_ids(trees, video_suffixes, mirrored_tree.ListedFolders()):
        if given not in found and (video := video_of()) is not None:
            found[given] = video
    return found


def reference_to(video: Path | str) -> dict[str, str]:
    record = record_of(Path(video)) if Path(video).is_file() else None
    if record is None:
        return {REFERENCE_PATH_KEY: str(video)}
    return {REFERENCE_ID_KEY: id_of(record)}


def video_named_by(reference: dict) -> str | None:
    given = reference.get(REFERENCE_ID_KEY)
    if isinstance(given, str) and given:
        found = next((video for carried, video_of in _videos_carrying_ids(None, VIDEO_SUFFIXES)
                      if carried == given and (video := video_of()) is not None), None)
        return str(found) if found is not None else None
    path = reference.get(REFERENCE_PATH_KEY)
    return path if isinstance(path, str) and path else None


def named_by_id(holder: dict) -> dict | None:
    path = holder.get(REFERENCE_PATH_KEY)
    if not isinstance(path, str) or not path:
        return None
    reference = reference_to(path)
    if REFERENCE_ID_KEY not in reference:
        return None
    return {**{key: value for key, value in holder.items() if key != REFERENCE_PATH_KEY},
            **reference}
