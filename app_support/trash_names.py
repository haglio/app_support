from __future__ import annotations

import re
from itertools import chain, count
from pathlib import Path

_NUMBERED = "__dup"
_NUMBER_ENDING = re.compile(rf"{_NUMBERED}\d+$")


def spot_in_trash(trash_folder: Path, name: str, *also_free_in: Path) -> Path:
    stem, suffix = Path(name).stem, Path(name).suffix
    numbered = (f"{stem}{_NUMBERED}{number}{suffix}" for number in count(1))
    return trash_folder / next(spot for spot in chain([name], numbered)
                               if not any((folder / spot).exists() for folder in (trash_folder, *also_free_in)))


def name_before_trash(name: str) -> str:
    return f"{_NUMBER_ENDING.sub('', Path(name).stem)}{Path(name).suffix}"
