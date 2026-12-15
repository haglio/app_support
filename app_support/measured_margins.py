from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path

from app_support.black_margins import ShownPart, shown_part_of
from app_support.json_store import locked_update, read_json
from app_support.moved_videos import key_it_was_kept_under
from app_support.written_file import ReadWhenChanged

RECORD_NAME = "black_margins.json"
RECORD_ENV = "HAGLIO_BLACK_MARGINS_RECORD"


def _stamp(video: Path) -> list[int] | None:
    try:
        stat = video.stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


def _nothing_measured_if_unreadable(record: Path) -> dict:
    try:
        return read_json(record)
    except ValueError:
        return {}


class MeasuredMargins:
    KEY = "shown_part"

    def __init__(self, record: Path, *, measure: Callable[[Path], ShownPart | None] = shown_part_of) -> None:
        self._record = record
        self._measure = measure
        self._kept = ReadWhenChanged(record, _nothing_measured_if_unreadable, guard=threading.Lock())

    def on_disk(self, video: Path) -> bool:
        return _stamp(Path(video)) is not None

    def known(self, video: Path) -> tuple[bool, ShownPart | None]:
        record = self._kept.latest() or {}
        entry = record.get(str(video)) or self._followed_here(record, Path(video))
        if not isinstance(entry, dict) or entry.get("stamp") != _stamp(Path(video)) or self.KEY not in entry:
            return False, None
        shown = entry[self.KEY]
        return True, None if shown is None else ShownPart(*shown)

    def _followed_here(self, record: dict, video: Path) -> dict | None:
        stamp = _stamp(video)
        moved_from = None if stamp is None else key_it_was_kept_under(
            record, video, trusted=lambda key: isinstance(record[key], dict) and record[key].get("stamp") == stamp)
        if moved_from is None:
            return None

        def follow(record: dict) -> dict:
            if moved_from in record:
                record[str(video)] = record.pop(moved_from)
            return record

        locked_update(self._record, follow)
        return record[moved_from]

    def measure(self, video: Path) -> ShownPart | None:
        stamp = _stamp(Path(video))
        if stamp is None:
            return None
        shown = self._measure(Path(video))

        def add(record: dict) -> dict:
            record[str(video)] = {"stamp": stamp, self.KEY: None if shown is None else list(shown)}
            return record

        locked_update(self._record, add)
        return shown


def record_in(library: Path) -> Path:
    named = os.environ.get(RECORD_ENV)
    return Path(named) if named else library / "app_data" / "funestra" / RECORD_NAME


def measured_margins_in(library: Path, **how) -> MeasuredMargins:
    return MeasuredMargins(record_in(library), **how)
