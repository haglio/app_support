from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from app_support import win32
from app_support.bell import ListeningBell
from app_support.his_mark import HisMark

LIVE_SESSION = "Local\\Haglio.LiveSession"
BEGAN = Path("Haglio.LiveSession.began")


def _checkout_of_this_program() -> Path | None:
    started_as = getattr(sys.modules.get("__main__"), "__file__", None) or (sys.argv[0] if sys.argv else "")
    if not started_as:
        return None
    return next((folder for folder in Path(started_as).resolve().parents if (folder / ".git").exists()), None)


def _is_a_preview(checkout: Path | None) -> bool:
    return checkout is not None and (checkout / ".git").is_file()


def is_live(*, is_held: Callable[[str], bool] = win32.is_mutex_held) -> bool:
    return is_held(LIVE_SESSION)


def when_one_begins(then: Callable[[], None], *,
                    is_held: Callable[[str], bool] = win32.is_mutex_held) -> ListeningBell:
    def rung() -> None:
        if is_live(is_held=is_held):
            then()

    return ListeningBell(BEGAN, on_ring=rung)


@contextmanager
def holding_a_live_session(*, checkout: Callable[[], Path | None] = _checkout_of_this_program, **his) -> Iterator[None]:
    with HisMark(LIVE_SESSION, BEGAN, **his) as mark:
        mark.say(not _is_a_preview(checkout()))
        yield
