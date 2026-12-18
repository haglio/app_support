from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path

from app_support import gallery_rows
from app_support.gallery_rows import VideoRows, rows
from app_support.video_ids import path_key

log = logging.getLogger(__name__)

FIRST_READING_WAIT_S = 5.0
READ_AGAIN_AFTER_S = 30.0
_COLUMNS = ("prompt_id", "output_files")
_OPTIONAL = ("evolver_upscale",)


def _on_a_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, daemon=True, name="item keys").start()


def _read(database: Path | None) -> VideoRows:
    if database is None:
        return VideoRows([])
    try:
        return VideoRows(rows(_COLUMNS, db_path=database, optional=_OPTIONAL))
    except (OSError, sqlite3.Error) as error:
        log.warning("Could not read the gallery at %s (%s), so videos are kept under their paths",
                    database, error)
        return VideoRows([])


class ItemKeys:
    def __init__(self, database: Path | None, *,
                 behind: Callable[[Callable[[], None]], None] = _on_a_thread,
                 first_reading_wait_s: float = FIRST_READING_WAIT_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._database = None if database is None else Path(database)
        self._behind = behind
        self._first_reading_wait_s = first_reading_wait_s
        self._item_of = VideoRows([])
        self._first_read = threading.Event()
        self._reading = threading.Lock()
        self._clock = clock
        self._read_at = -READ_AGAIN_AFTER_S
        self._read_again()

    def item_of(self, video: Path | str) -> str | None:
        self._first_read.wait(self._first_reading_wait_s)
        found = self._item_of(video)
        if found is None:
            self._read_again()
        return found

    def key_of(self, video: Path | str) -> str:
        return self.item_of(video) or path_key(video)

    def _read_again(self) -> None:
        if self._first_read.is_set() and (
                self._database is None or self._clock() - self._read_at < READ_AGAIN_AFTER_S):
            return
        if not self._reading.acquire(blocking=False):
            return
        self._read_at = self._clock()

        def reading() -> None:
            try:
                self._item_of = _read(self._database)
            finally:
                self._first_read.set()
                self._reading.release()

        self._behind(reading)


@cache
def the_librarys() -> ItemKeys:
    return ItemKeys(gallery_rows.the_librarys_gallery_database())


def key_of(video: Path | str) -> str:
    return the_librarys().key_of(video)
