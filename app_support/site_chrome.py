from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from app_support.file_held_alone import held_alone, let_go_of
from app_support.haglio_settings import the_computers_haglio_folder
from app_support.threading_utils import wait_until

LOOKS_AGAIN_EVERY_S = 0.5


class InUse(Exception):
    pass


def profile() -> Path:
    return the_computers_haglio_folder() / "site_chrome"


def _claim_file() -> Path:
    return the_computers_haglio_folder() / "site_chrome.claim"


class Claim:
    def __init__(self, file: Path | None = None, *, sleep: Callable[[float], None] = time.sleep):
        self._file = _claim_file() if file is None else Path(file)
        self._sleep = sleep
        self._held: int | None = None

    def take(self) -> None:
        if not self._taken():
            raise InUse(str(self._file))

    def wait_to_take(self) -> None:
        wait_until(self._taken, interval=LOOKS_AGAIN_EVERY_S, sleep=self._sleep)

    def let_go(self) -> None:
        held, self._held = self._held, None
        if held is not None:
            let_go_of(held)

    @contextmanager
    def taken(self) -> Iterator[None]:
        self.take()
        try:
            yield
        finally:
            self.let_go()

    def _taken(self) -> bool:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._held = held_alone(self._file)
        except OSError:
            return False
        return True
