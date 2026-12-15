from __future__ import annotations

import os
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support.file_channel import write_whole

ABANDONED_AFTER_S = 60
_BEING_WRITTEN = (".partial", ".tmp")
_PERCENT_FREED_PAST_A_LIMIT = 5


@dataclass(frozen=True)
class KeptFile:
    key: str
    path: str
    size: int
    last_read: float


def every_file_kept(folder: Path) -> Iterator[KeptFile]:
    if not folder.is_dir():
        return
    with os.scandir(folder) as keys:
        for key in keys:
            if not key.is_dir():
                continue
            with os.scandir(key.path) as files:
                for file in files:
                    if not file.name.endswith(_BEING_WRITTEN):
                        stat = file.stat()
                        yield KeptFile(key.name, file.path, stat.st_size, stat.st_mtime)


class Claim:
    def __init__(self, partial: Path, kept: Path, now: Callable[[], float], count: Callable[[int], None]) -> None:
        self._partial, self._kept, self._now, self._count = partial, kept, now, count
        self._written = 0
        self._stamp()

    def write(self, data: bytes) -> None:
        with self._partial.open("ab") as file:
            file.write(data)
        self._written += len(data)
        self._stamp()

    def keep(self) -> None:
        os.replace(self._partial, self._kept)
        self._count(self._written)

    def give_up(self) -> None:
        self._partial.unlink(missing_ok=True)

    def _stamp(self) -> None:
        moment = self._now()
        os.utime(self._partial, (moment, moment))


class ChunkStore:
    def __init__(self, folder: Path, *, now: Callable[[], float] = time.time,
                 remove: Callable[[Path], None] = Path.unlink,
                 free_bytes: Callable[[], int] | None = None,
                 look_through: Callable[[Path], Iterator[KeptFile]] = every_file_kept) -> None:
        self._folder, self._now, self._remove, self._look_through = folder, now, remove, look_through
        self._free_bytes = free_bytes or (lambda: shutil.disk_usage(folder).free)
        self._counting = threading.Lock()
        self._held_when_looked: int | None = None
        self._kept_since = 0

    def whole(self, key: str, suffix: str) -> Path:
        return self._folder / key / f"whole{suffix}"

    def keep_whole(self, key: str, suffix: str, data: bytes) -> Path:
        whole = self.whole(key, suffix)
        write_whole(whole, data)
        self._count(len(data))
        return whole

    def has(self, key: str, index: int) -> bool:
        return self._kept(key, index).is_file()

    def read(self, key: str, index: int) -> bytes:
        kept = self._kept(key, index)
        moment = self._now()
        os.utime(kept, (moment, moment))
        return kept.read_bytes()

    def claim(self, key: str, index: int) -> Claim | None:
        kept = self._kept(key, index)
        kept.parent.mkdir(parents=True, exist_ok=True)
        partial = kept.with_name(f"{index}.partial")
        if self._abandoned(partial):
            partial.unlink(missing_ok=True)
        try:
            partial.touch(exist_ok=False)
        except FileExistsError:
            return None
        return Claim(partial, kept, self._now, self._count)

    def trim(self, *, cap_bytes: int, keeping: set[str], leave_free_bytes: int = 0) -> None:
        if not self._may_hold_too_much(cap_bytes, leave_free_bytes):
            return
        with self._counting:
            self._kept_since = 0
        held = sorted(self._look_through(self._folder), key=lambda file: file.last_read)
        total = sum(file.size for file in held)
        allowed = min(cap_bytes, total + self._free_bytes() - leave_free_bytes) if held else cap_bytes
        if total > allowed:
            room = cap_bytes // 100 * _PERCENT_FREED_PAST_A_LIMIT
            total -= self._free_the_longest_unread(held, total - allowed + room, keeping)
        self._held_when_looked = total

    def _free_the_longest_unread(self, held: list[KeptFile], wanted_bytes: int, keeping: set[str]) -> int:
        freed = 0
        for file in held:
            if freed >= wanted_bytes:
                break
            if file.key not in keeping and self._removed(Path(file.path)):
                freed += file.size
        return freed

    def _may_hold_too_much(self, cap_bytes: int, leave_free_bytes: int) -> bool:
        if self._held_when_looked is None:
            return True
        held = self._held_when_looked + self._kept_since
        return held > cap_bytes or (held > 0 and self._free_bytes() < leave_free_bytes)

    def _count(self, kept_bytes: int) -> None:
        with self._counting:
            self._kept_since += kept_bytes

    def _removed(self, file: Path) -> bool:
        try:
            self._remove(file)
        except FileNotFoundError:
            return True
        except PermissionError:
            return False
        return True

    def _abandoned(self, partial: Path) -> bool:
        try:
            return self._now() - partial.stat().st_mtime > ABANDONED_AFTER_S
        except FileNotFoundError:
            return False

    def _kept(self, key: str, index: int) -> Path:
        return self._folder / key / str(index)
