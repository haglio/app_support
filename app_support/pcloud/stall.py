from __future__ import annotations

import shutil
import time
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path

from app_support.computer_load import ComputerSeconds, read_computer_seconds
from app_support.pcloud.own_list import changes_on, where_pcloud_keeps_it
from app_support.process_activity import Activity, activity_of
from app_support.threading_utils import start_daemon_thread

WATCH_FOR_S = 2.0
LOOKS_AFTER_THE_FIRST = 10
ANSWER_WITHIN_S = 5.0


def what_pcloud_is_doing(pid_of_pcloud: Callable[[], int], *, database: Path | None = None,
                         within_s: float | None = ANSWER_WITHIN_S,
                         sleep: Callable[[float], None] = time.sleep) -> list[str]:
    of_pcloud, *of_the_computer = told_within(within_s, {
        "pCloud": lambda: what_a_process_did(pid_of_pcloud(), sleep=sleep),
        "computer": lambda: how_busy_the_computer_was(sleep=sleep),
        "C": lambda: room_on(Path("C:/")),
        "pCloud's list": lambda: what_is_on_pclouds_list(database or where_pcloud_keeps_it()),
    })
    return [of_pcloud, "; ".join(of_the_computer)]


def what_a_process_did(pid: int, *, look: Callable[[int], Activity] = activity_of,
                       sleep: Callable[[float], None] = time.sleep,
                       clock: Callable[[], float] = time.monotonic) -> str:
    began = clock()
    seen = [look(pid)]
    for _ in range(LOOKS_AFTER_THE_FIRST):
        sleep(WATCH_FOR_S / LOOKS_AFTER_THE_FIRST)
        seen.append(look(pid))
    first, last = seen[0], seen[-1]
    threads = sum((activity.threads for activity in seen), Counter[str]())
    return (f"in {clock() - began:.1f} s used {last.processor_s - first.processor_s:.2f} s of processor, "
            f"read {_kb(last.read - first.read)}, wrote {_kb(last.written - first.written)}, "
            f"other transfers {_kb(last.other - first.other)}; "
            f"{last.threads.total()} threads, over {len(seen)} looks "
            + ", ".join(f"{count} {doing}" for doing, count in threads.most_common()))


def how_busy_the_computer_was(*, read: Callable[[], ComputerSeconds] = read_computer_seconds,
                              sleep: Callable[[float], None] = time.sleep) -> str:
    before = read()
    sleep(WATCH_FOR_S)
    return f"{read().busy_share_since(before):.0%} busy"


def what_is_on_pclouds_list(database: Path) -> str:
    changes = changes_on(database)
    return f"{changes.listed} changes, {changes.in_progress} in progress, {changes.given_up} given up"


def room_on(drive: Path) -> str:
    return f"{shutil.disk_usage(drive).free / 1024 ** 3:,.1f} GB free"


def told_within(budget_s: float | None, parts: Mapping[str, Callable[[], str]]) -> list[str]:
    told = dict.fromkeys(parts, f"could not be read (no answer in {budget_s} s)")

    def tell(name: str) -> None:
        try:
            told[name] = parts[name]()
        except Exception as error:
            told[name] = f"could not be read ({type(error).__name__})"

    asked_at = time.monotonic()
    asking = [start_daemon_thread(target=tell, args=(name,), name=f"pcloud-stall-{name}") for name in parts]
    for thread in asking:
        thread.join(None if budget_s is None else max(0.0, asked_at + budget_s - time.monotonic()))
    return [f"{name}: {told[name]}" for name in parts]


def _kb(size: int) -> str:
    return f"{size / 1024:,.0f} KB"
