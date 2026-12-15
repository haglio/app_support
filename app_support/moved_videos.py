from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path, PureWindowsPath


def key_it_was_kept_under(keys: Iterable[str], video: Path | str, *,
                          trusted: Callable[[str], bool] = lambda _key: True) -> str | None:
    name = Path(video).name.lower()
    moved_from = [key for key in keys
                  if key.lower().endswith(name)
                  and PureWindowsPath(key).is_absolute() and PureWindowsPath(key).name.lower() == name
                  and not os.path.exists(key) and trusted(key)]
    return moved_from[0] if len(moved_from) == 1 else None
