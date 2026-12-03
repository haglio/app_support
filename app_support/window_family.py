from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

KEEP_OUT_OF_ALT_TAB_EVERY_S = 1.0


class Windows(Protocol):
    def root_of(self, hwnd: int) -> int: ...
    def is_shown(self, hwnd: int) -> bool: ...
    def is_minimized(self, hwnd: int) -> bool: ...
    def is_on_top(self, hwnd: int) -> bool: ...
    def top_to_bottom(self, hwnds: Sequence[int]) -> list[int]: ...
    def shown_top_to_bottom(self) -> list[int]: ...
    def kept_out_of_alt_tab(self, hwnd: int) -> bool: ...
    def keep_out_of_alt_tab(self, hwnd: int) -> None: ...
    def let_back_into_alt_tab(self, hwnd: int) -> None: ...
    def restore_without_activating(self, hwnd: int) -> None: ...
    def stack_under(self, hwnd: int, above: int) -> None: ...
    def raise_over_every_window_not_on_top(self, hwnd: int) -> None: ...


def _any_window(_hwnd: int) -> bool:
    return True


@dataclass(frozen=True)
class WindowFamily:
    everyone: Callable[[], Sequence[int]]
    entry: Callable[[], int]
    may_bring_back: Callable[[int], bool] = _any_window

    def present(self) -> list[int]:
        return [hwnd for hwnd in dict.fromkeys(self.everyone()) if hwnd]


def keep_out_of_alt_tab(family: WindowFamily, windows: Windows) -> None:
    entry = family.entry()
    if entry and windows.kept_out_of_alt_tab(entry):
        windows.let_back_into_alt_tab(entry)
    for hwnd in family.present():
        if hwnd != entry and not windows.kept_out_of_alt_tab(hwnd):
            windows.keep_out_of_alt_tab(hwnd)


def others_among(family: WindowFamily, windows: Windows) -> int:
    ours = family.present()
    stack = windows.shown_top_to_bottom()
    places = [stack.index(hwnd) for hwnd in ours if hwnd in stack]
    between = stack[min(places):max(places) + 1] if places else []
    return sum(1 for hwnd in between if hwnd not in ours)


def say_what_became(what_became: Sequence[tuple[int, str]], name_of: Callable[[int], str]) -> str:
    return "; ".join(f"{name_of(hwnd)} was {what}" for hwnd, what in what_became)


def let_back_into_alt_tab(family: WindowFamily, windows: Windows) -> None:
    for hwnd in family.present():
        if windows.kept_out_of_alt_tab(hwnd):
            windows.let_back_into_alt_tab(hwnd)


def bring_forward_with(family: WindowFamily, windows: Windows,
                       foreground: int) -> list[tuple[int, str]] | None:
    picked = windows.root_of(foreground) if foreground else 0
    in_the_family = family.present()
    if picked not in in_the_family:
        return None
    keep_out_of_alt_tab(family, windows)
    picked_on_top = windows.is_on_top(picked)
    last_in_the_chain = picked
    what_became: list[tuple[int, str]] = []
    for hwnd in windows.top_to_bottom([hwnd for hwnd in in_the_family if hwnd != picked]):
        if not windows.is_shown(hwnd):
            what_became.append((hwnd, "left hidden"))
            continue
        brought_back = windows.is_minimized(hwnd)
        if brought_back:
            if not family.may_bring_back(hwnd):
                what_became.append((hwnd, "left minimized"))
                continue
            windows.restore_without_activating(hwnd)
        if windows.is_on_top(hwnd):
            what_became.append((hwnd, "brought back" if brought_back else "already in front"))
            continue
        if picked_on_top:
            windows.raise_over_every_window_not_on_top(hwnd)
        else:
            windows.stack_under(hwnd, last_in_the_chain)
            last_in_the_chain = hwnd
        what_became.append(
            (hwnd, "brought back and brought forward" if brought_back else "brought forward"))
    return what_became
