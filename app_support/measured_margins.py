from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app_support.black_margins import ShownPart, shown_part_of
from app_support.json_store import locked_update, read_json_or_empty

RECORD_NAME = "black_margins.json"


def _stamp(video: Path) -> list[int] | None:
    try:
        stat = video.stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


class MeasuredMargins:
    KEY = "shown_part"
    KEY_WRITTEN_BEFORE = "picture"

    def __init__(self, record: Path, *, measure: Callable[[Path], ShownPart | None] = shown_part_of) -> None:
        self._record = record
        self._measure = measure

    def on_disk(self, video: Path) -> bool:
        return _stamp(Path(video)) is not None

    def known(self, video: Path) -> tuple[bool, ShownPart | None]:
        entry = read_json_or_empty(self._record).get(str(video))
        if not isinstance(entry, dict) or entry.get("stamp") != _stamp(Path(video)):
            return False, None
        if self.KEY_WRITTEN_BEFORE in entry:
            locked_update(self._record, self._renamed)
            entry = {**entry, self.KEY: entry[self.KEY_WRITTEN_BEFORE]}
        shown = entry.get(self.KEY)
        return True, None if shown is None else ShownPart(*shown)

    def _renamed(self, record: dict) -> dict:
        for entry in record.values():
            if isinstance(entry, dict) and self.KEY_WRITTEN_BEFORE in entry:
                entry[self.KEY] = entry.pop(self.KEY_WRITTEN_BEFORE)
        return record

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


def measured_margins_in(library: Path, **how) -> MeasuredMargins:
    return MeasuredMargins(library / "app_data" / "funestra" / RECORD_NAME, **how)
