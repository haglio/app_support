from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import NamedTuple

from app_support.bell import ListeningBell, ring
from app_support.file_channel import read_whole, retried_while_held
from app_support.library_layout import GEOMETRIES
from app_support.siblings import primary_checkout_of
from app_support.win32 import process_started

OFFER = "fun_time_offer.txt"
SHOWING = "fun_time_showing.txt"
TAKEOVER = "fun_time_takeover.json"
SESSION = "fun_time_session.txt"
STARTING = "fun_time_starting.txt"

STILL_STARTING = "starting"
GEOMETRIES_AND_BOTH = (*GEOMETRIES, "both")

_A_PROCESS = r"(\d+) (\d+)"
_AN_OFFER = re.compile(rf"{_A_PROCESS}(?: ({STILL_STARTING}))?")
_A_MARK = re.compile(rf"{_A_PROCESS}(?: ({'|'.join(GEOMETRIES_AND_BOTH)}))?")
_ONE_PROCESS = re.compile(_A_PROCESS)
_PID, _ARGS = "pid", "args"


class Process(NamedTuple):
    pid: int
    created_at: int

    def __str__(self) -> str:
        return f"{self.pid} {self.created_at}"

    def is_running(self) -> bool:
        return process_started(self.pid) == self.created_at


class Offer(NamedTuple):
    process: Process
    starting: bool


class Takeover(NamedTuple):
    pid: int
    args: list[str]


def this_process() -> Process:
    created_at = process_started(os.getpid())
    if created_at is None:
        raise OSError("Windows would not say when this process started")
    return Process(os.getpid(), created_at)


def meeting_places(checkout: Path) -> tuple[Path, ...]:
    return tuple(dict.fromkeys(place / "state" for place in (checkout, primary_checkout_of(checkout))))


def offer_of(process: Process, *, starting: bool = False) -> str:
    return f"{process} {STILL_STARTING}" if starting else str(process)


def offer_this_process(*places: Path, starting: bool = False) -> None:
    offer = offer_of(this_process(), starting=starting)
    for place in places:
        place.mkdir(parents=True, exist_ok=True)
        (place / OFFER).write_text(offer, encoding="utf-8")
        ring(place / OFFER)


def the_offer_in(place: Path) -> Offer | None:
    offer = _read(place / OFFER, _AN_OFFER)
    if offer is None:
        return None
    process = _process_of(offer)
    return Offer(process, starting=offer[3] is not None) if process.is_running() else None


def slideshow_mark_of(process: Process, geometry: str) -> str:
    return f"{process} {geometry}"


def the_geometry_shown_in(place: Path, *, by: Process) -> str | None:
    mark = _read(place / SHOWING, _A_MARK)
    if mark is None or _process_of(mark) != by:
        return None
    return mark[3] or "both"


the_orientation_shown_in = the_geometry_shown_in


def withdraw_the_offer(*places: Path) -> None:
    for place in places:
        for left in (OFFER, SHOWING):
            _take_down(place / left)


def hand_over(place: Path, *, pid: int, args: list[str]) -> None:
    takeover = place / TAKEOVER
    staged = takeover.with_name(f"{TAKEOVER}.tmp")
    staged.write_text(json.dumps({_PID: pid, _ARGS: args}), encoding="utf-8")
    os.replace(staged, takeover)
    ring(takeover)


def hand_over_and_see_it_taken(place: Path, *, pid: int, args: list[str],
                               within_s: float | None) -> bool:
    bell = ListeningBell(place / TAKEOVER)
    try:
        hand_over(place, pid=pid, args=args)
        give_up_at = None if within_s is None else time.monotonic() + within_s
        while a_takeover_waits_in(place):
            left = None if give_up_at is None else give_up_at - time.monotonic()
            if left is not None and left <= 0:
                return False
            bell.wait(left)
        return True
    finally:
        bell.close()


def a_takeover_waits_in(place: Path) -> bool:
    return (place / TAKEOVER).exists()


def take_the_takeover(place: Path) -> Takeover | None:
    takeover = place / TAKEOVER
    if not takeover.exists():
        return None
    try:
        asked = json.loads(read_whole(takeover))
        return Takeover(asked[_PID], asked[_ARGS])
    except (ValueError, TypeError, KeyError) as not_one:
        raise ValueError(f"{takeover} holds no takeover: {not_one!r}") from not_one
    finally:
        _take_down(takeover)


def say_a_session_is_starting(*places: Path) -> None:
    _sign(STARTING, places)


def the_session_starting_in(place: Path) -> Process | None:
    start = _read(place / STARTING, _ONE_PROCESS)
    if start is None or not _process_of(start).is_running():
        return None
    return _process_of(start)


def the_start_is_over(*places: Path) -> None:
    for place in places:
        if the_session_starting_in(place) == this_process():
            _take_down(place / STARTING)


def claim_the_osr2(*places: Path) -> None:
    _sign(SESSION, places)


def a_session_claims_the_osr2(place: Path) -> bool:
    try:
        claim = the_osr2_claim_in(place / SESSION)
    except OSError:
        return False
    return claim is not None and claim.is_running()


def the_osr2_claim_in(claim_file: Path) -> Process | None:
    try:
        claim = _ONE_PROCESS.fullmatch(read_whole(claim_file).strip())
    except FileNotFoundError:
        return None
    return None if claim is None else _process_of(claim)


def _sign(name: str, places: tuple[Path, ...]) -> None:
    me = str(this_process())
    for place in places:
        place.mkdir(parents=True, exist_ok=True)
        (place / name).write_text(me, encoding="utf-8")
        ring(place / name)


def _take_down(path: Path) -> None:
    retried_while_held(lambda: path.unlink(missing_ok=True))
    ring(path)


def _read(path: Path, line: re.Pattern) -> re.Match | None:
    try:
        return line.fullmatch(read_whole(path).strip())
    except OSError:
        return None


def _process_of(line: re.Match) -> Process:
    return Process(int(line[1]), int(line[2]))
