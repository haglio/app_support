from __future__ import annotations

import threading
from pathlib import Path

from app_support.folder_news import FolderNews


def _hearing(folders, heard):
    return FolderNews(folders, on_change=heard.set)


def test_a_file_added_anywhere_under_a_watched_folder_is_heard(tmp_path: Path):
    inner = tmp_path / "landscape" / "example"
    inner.mkdir(parents=True)
    heard = threading.Event()
    news = _hearing([tmp_path], heard)
    try:
        (inner / "video one.mp4").write_bytes(b"made up")

        heard.wait()
    finally:
        news.close()


def test_a_file_taken_out_of_a_watched_folder_is_heard(tmp_path: Path):
    leaving = tmp_path / "video one.mp4"
    leaving.write_bytes(b"made up")
    heard = threading.Event()
    news = _hearing([tmp_path], heard)
    try:
        leaving.rename(tmp_path.parent / f"{tmp_path.name}-gone.mp4")

        heard.wait()
    finally:
        news.close()


def test_a_folder_that_is_not_there_is_passed_over_and_the_others_are_still_heard(tmp_path: Path):
    there = tmp_path / "there"
    there.mkdir()
    heard = threading.Event()
    news = _hearing([tmp_path / "not there", there], heard)
    try:
        (there / "video one.mp4").write_bytes(b"made up")

        heard.wait()
    finally:
        news.close()


def test_closing_ends_the_watch_with_nothing_heard(tmp_path: Path):
    heard = threading.Event()

    _hearing([tmp_path], heard).close()

    assert not heard.is_set()
