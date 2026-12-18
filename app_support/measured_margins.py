from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path

from app_support import item_keys
from app_support.black_margins import ShownPart, shown_part_of
from app_support.file_stamp import stamp_of
from app_support.json_store import locked_update, read_json
from app_support.written_file import ReadWhenChanged

RECORD_NAME = "black_margins.json"
RECORD_ENV = "HAGLIO_BLACK_MARGINS_RECORD"


def _stamp(video: Path) -> str | None:
    stamp = stamp_of(video)
    return None if stamp is None else " ".join(map(str, stamp))


def _nothing_measured_if_unreadable(record: Path) -> dict:
    try:
        return read_json(record)
    except ValueError:
        return {}


class MeasuredMargins:
    def __init__(self, record: Path, *, measure: Callable[[Path], ShownPart | None] = shown_part_of,
                 key_of: Callable[[Path], str] = item_keys.key_of) -> None:
        self._record = record
        self._measure = measure
        self._key_of = key_of
        self._kept = ReadWhenChanged(record, _nothing_measured_if_unreadable, guard=threading.Lock())

    def on_disk(self, video: Path) -> bool:
        return _stamp(Path(video)) is not None

    def known(self, video: Path) -> tuple[bool, ShownPart | None]:
        stamp = _stamp(Path(video))
        measured = (self._kept.latest() or {}).get(self._key_of(Path(video)))
        if stamp is None or not isinstance(measured, dict) or stamp not in measured:
            return False, None
        shown = measured[stamp]
        return True, None if shown is None else ShownPart(*shown)

    def measure(self, video: Path) -> ShownPart | None:
        stamp = _stamp(Path(video))
        if stamp is None:
            return None
        shown = self._measure(Path(video))
        key = self._key_of(Path(video))

        def add(record: dict) -> dict:
            kept = record.get(key)
            record[key] = {**(kept if isinstance(kept, dict) and "stamp" not in kept else {}),
                           stamp: None if shown is None else list(shown)}
            return record

        locked_update(self._record, add)
        return shown


def record_in(library: Path) -> Path:
    named = os.environ.get(RECORD_ENV)
    return Path(named) if named else library / "app_data" / "funestra" / RECORD_NAME


def measured_margins_in(library: Path, **how) -> MeasuredMargins:
    return MeasuredMargins(record_in(library), **how)
