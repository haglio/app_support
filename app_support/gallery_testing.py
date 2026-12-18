from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app_support import item_keys


def a_gallery_keeping(tmp_path: Path, monkeypatch, items: dict[str, Path]) -> Path:
    db_path = tmp_path / "made up gallery.db"
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE generations (prompt_id TEXT, output_files TEXT)")
    connection.executemany("INSERT INTO generations VALUES (?, ?)", [
        (item, json.dumps([{"filename": Path(video).name, "library_path": str(video)}]))
        for item, video in items.items()])
    connection.commit()
    connection.close()
    keys = item_keys.ItemKeys(db_path, behind=lambda job: job())
    monkeypatch.setattr(item_keys, "the_librarys", lambda: keys)
    return db_path


def no_gallery(monkeypatch) -> None:
    keys = item_keys.ItemKeys(None, behind=lambda job: job())
    monkeypatch.setattr(item_keys, "the_librarys", lambda: keys)
