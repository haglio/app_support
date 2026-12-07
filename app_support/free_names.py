from __future__ import annotations

from collections.abc import Callable
from itertools import chain, count
from pathlib import Path

COPY_COUNT_IN_PARENTHESES = "{stem} ({n})"


def first_free_path(path: Path, *, numbered: str = COPY_COUNT_IN_PARENTHESES,
                    taken: Callable[[Path], bool] = Path.exists) -> Path:
    numbered_paths = (path.with_name(numbered.format(stem=path.stem, n=n) + path.suffix) for n in count(2))
    return next(candidate for candidate in chain([path], numbered_paths) if not taken(candidate))
