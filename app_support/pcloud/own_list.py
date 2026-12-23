from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

NOT_BEGUN = 0
GAVE_UP = 4


class Changes(NamedTuple):
    listed: int
    in_progress: int
    given_up: int


def where_pcloud_keeps_it() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "pCloud" / "data.db"


def read_only(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{database.as_uri()}?mode=ro&immutable=1", uri=True)


def changes_on(database: Path) -> Changes:
    with closing(read_only(database)) as db:
        counted = dict(db.execute("select inprogress, count(*) from task group by inprogress"))
    not_begun, given_up = counted.get(NOT_BEGUN, 0), counted.get(GAVE_UP, 0)
    listed = sum(counted.values())
    return Changes(listed=listed, in_progress=listed - not_begun - given_up, given_up=given_up)
