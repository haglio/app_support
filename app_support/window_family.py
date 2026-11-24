from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol


class Windows(Protocol):
    def root_of(self, hwnd: int) -> int: ...
    def is_shown(self, hwnd: int) -> bool: ...
    def is_minimized(self, hwnd: int) -> bool: ...
    def is_on_top(self, hwnd: int) -> bool: ...
    def top_to_bottom(self, hwnds: Sequence[int]) -> list[int]: ...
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


def let_back_into_alt_tab(family: WindowFamily, windows: Windows) -> None:
    for hwnd in family.present():
        if windows.kept_out_of_alt_tab(hwnd):
            windows.let_back_into_alt_tab(hwnd)


def bring_forward_with(family: WindowFamily, windows: Windows, foreground: int) -> bool:
    picked = windows.root_of(foreground) if foreground else 0
    in_the_family = family.present()
    if picked not in in_the_family:
        return False
    keep_out_of_alt_tab(family, windows)
    picked_on_top = windows.is_on_top(picked)
    last_in_the_chain = picked
    for hwnd in windows.top_to_bottom([hwnd for hwnd in in_the_family if hwnd != picked]):
        if not windows.is_shown(hwnd):
            continue
        if windows.is_minimized(hwnd):
            if not family.may_bring_back(hwnd):
                continue
            windows.restore_without_activating(hwnd)
        on_top = windows.is_on_top(hwnd)
        if on_top == picked_on_top:
            windows.stack_under(hwnd, last_in_the_chain)
            last_in_the_chain = hwnd
        elif not on_top:
            windows.raise_over_every_window_not_on_top(hwnd)
    return True
