from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app_support.black_margins import Picture, picture_of
from app_support.json_store import locked_update, read_json_or_empty

RECORD_NAME = "black_margins.json"


def _stamp(video: Path) -> list[int] | None:
    try:
        stat = video.stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


class MeasuredMargins:
    def __init__(self, record: Path, *, measure: Callable[[Path], Picture | None] = picture_of) -> None:
        self._record = record
        self._measure = measure

    def on_disk(self, video: Path) -> bool:
        return _stamp(Path(video)) is not None

    def known(self, video: Path) -> tuple[bool, Picture | None]:
        entry = read_json_or_empty(self._record).get(str(video))
        if not isinstance(entry, dict) or entry.get("stamp") != _stamp(Path(video)):
            return False, None
        picture = entry.get("picture")
        return True, None if picture is None else Picture(*picture)

    def measure(self, video: Path) -> Picture | None:
        stamp = _stamp(Path(video))
        if stamp is None:
            return None
        picture = self._measure(Path(video))

        def add(record: dict) -> dict:
            record[str(video)] = {"stamp": stamp, "picture": None if picture is None else list(picture)}
            return record

        locked_update(self._record, add)
        return picture


def measured_margins_in(library: Path, **how) -> MeasuredMargins:
    return MeasuredMargins(library / "app_data" / "funestra" / RECORD_NAME, **how)
