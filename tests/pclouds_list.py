from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


def a_list_whose_changes_stand_at(database: Path, *standings: int) -> Path:
    with closing(sqlite3.connect(database)) as db:
        db.execute("create table task (id integer primary key, inprogress integer)")
        db.executemany("insert into task (inprogress) values (?)", [(standing,) for standing in standings])
        db.commit()
    return database
