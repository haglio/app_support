from __future__ import annotations

import json
import sqlite3
import threading

from app_support import gallery_rows, item_keys
from app_support.gallery_testing import a_gallery_keeping
from app_support.item_keys import READ_AGAIN_AFTER_S, ItemKeys
from app_support.video_ids import path_key

THE_LIBRARYS = item_keys.the_librarys


def _gallery(tmp_path, *rows: tuple[str, str]):
    db_path = tmp_path / "made up gallery.db"
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE generations (prompt_id TEXT, output_files TEXT)")
    connection.executemany("INSERT INTO generations VALUES (?, ?)", [
        (prompt_id, json.dumps([{"filename": "x.mp4", "library_path": str(kept_at)}]))
        for prompt_id, kept_at in rows])
    connection.commit()
    connection.close()
    return db_path


def _at_once(job):
    job()


def test_a_video_the_gallery_has_is_kept_under_its_items_id(tmp_path):
    video = tmp_path / "items" / "video one.mp4"
    keys = ItemKeys(_gallery(tmp_path, ("item-1", video)), behind=_at_once)

    assert keys.key_of(video) == "item-1"


def test_a_video_outside_the_gallery_is_kept_under_its_path(tmp_path):
    keys = ItemKeys(_gallery(tmp_path, ("item-1", tmp_path / "video one.mp4")), behind=_at_once)

    assert keys.key_of(tmp_path / "elsewhere.mp4") == path_key(tmp_path / "elsewhere.mp4")


def test_with_no_gallery_every_video_is_kept_under_its_path(tmp_path):
    keys = ItemKeys(None, behind=_at_once)

    assert keys.key_of(tmp_path / "video one.mp4") == path_key(tmp_path / "video one.mp4")


def test_an_item_added_since_the_gallery_was_read_is_found_on_the_next_ask(tmp_path):
    db_path = _gallery(tmp_path, ("item-1", tmp_path / "video one.mp4"))
    now = [0.0]
    keys = ItemKeys(db_path, behind=_at_once, clock=lambda: now[0])
    keys.key_of(tmp_path / "video one.mp4")
    now[0] += READ_AGAIN_AFTER_S
    connection = sqlite3.connect(db_path)
    connection.execute("INSERT INTO generations VALUES (?, ?)", (
        "item-2", json.dumps([{"filename": "y.mp4", "library_path": str(tmp_path / "video two.mp4")}])))
    connection.commit()
    connection.close()

    keys.key_of(tmp_path / "video two.mp4")

    assert keys.key_of(tmp_path / "video two.mp4") == "item-2"


def test_a_video_the_gallery_lacks_has_it_read_again_on_another_thread(tmp_path):
    db_path = _gallery(tmp_path, ("item-1", tmp_path / "video one.mp4"))
    jobs = []
    now = [0.0]
    keys = ItemKeys(db_path, behind=jobs.append, clock=lambda: now[0])
    jobs.pop()()
    now[0] += READ_AGAIN_AFTER_S

    keys.key_of(tmp_path / "video two.mp4")

    assert len(jobs) == 1


def test_the_gallery_is_read_again_at_most_once_while_a_reading_is_under_way(tmp_path):
    jobs, now = [], [0.0]
    keys = ItemKeys(_gallery(tmp_path), behind=jobs.append, clock=lambda: now[0])
    jobs.pop()()
    now[0] += READ_AGAIN_AFTER_S

    keys.key_of(tmp_path / "video one.mp4")
    now[0] += READ_AGAIN_AFTER_S
    keys.key_of(tmp_path / "video two.mp4")

    assert len(jobs) == 1


def test_after_a_reading_videos_the_gallery_lacks_ask_for_no_other_for_half_a_minute(tmp_path):
    jobs, now = [], [100.0]
    keys = ItemKeys(_gallery(tmp_path), behind=jobs.append, clock=lambda: now[0])
    jobs.pop()()
    jobs.clear()

    keys.key_of(tmp_path / "video one.mp4")
    now[0] += 29
    keys.key_of(tmp_path / "video two.mp4")
    asked_within_the_half_minute = len(jobs)
    now[0] += 2
    keys.key_of(tmp_path / "video three.mp4")

    assert (asked_within_the_half_minute, len(jobs)) == (0, 1)


def test_the_first_ask_waits_for_the_first_reading(tmp_path):
    video = tmp_path / "video one.mp4"
    keys = ItemKeys(_gallery(tmp_path, ("item-1", video)),
                    behind=lambda job: threading.Thread(target=job, daemon=True).start())

    assert keys.key_of(video) == "item-1"


def test_a_gallery_that_cannot_be_read_leaves_every_video_under_its_path(tmp_path):
    broken = tmp_path / "gallery.db"
    broken.write_text("not a database", encoding="utf-8")
    keys = ItemKeys(broken, behind=_at_once)

    assert keys.key_of(tmp_path / "video one.mp4") == path_key(tmp_path / "video one.mp4")


def test_every_caller_in_one_program_shares_the_librarys_keys(tmp_path, monkeypatch):
    video = tmp_path / "video one.mp4"
    db_path = _gallery(tmp_path, ("item-1", video))
    monkeypatch.setattr(gallery_rows, "the_librarys_gallery_database", lambda: db_path)
    monkeypatch.setattr(item_keys, "the_librarys", THE_LIBRARYS)
    THE_LIBRARYS.cache_clear()
    try:
        assert item_keys.the_librarys() is item_keys.the_librarys()
        assert item_keys.the_librarys().item_of(video) == "item-1"
    finally:
        THE_LIBRARYS.cache_clear()


def test_a_test_can_give_the_library_a_gallery_of_its_own(tmp_path, monkeypatch):
    video = tmp_path / "video one.mp4"

    a_gallery_keeping(tmp_path, monkeypatch, {"item-1": video})

    assert item_keys.key_of(video) == "item-1"
