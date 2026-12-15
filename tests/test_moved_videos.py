from __future__ import annotations

from pathlib import Path, PureWindowsPath

from app_support import moved_videos
from app_support.moved_videos import key_it_was_kept_under


def _video(folder: Path, name: str = "scene.mp4") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / name
    video.write_bytes(b"x")
    return video


def test_a_moved_video_is_found_under_the_key_of_where_it_was(tmp_path):
    moved = _video(tmp_path / "now")

    assert key_it_was_kept_under([str(tmp_path / "was" / "scene.mp4")], moved) == str(tmp_path / "was" / "scene.mp4")


def test_a_key_is_matched_whatever_its_capitals(tmp_path):
    moved = _video(tmp_path / "now", "Scene.mp4")
    kept = str(tmp_path / "was" / "scene.mp4").lower()

    assert key_it_was_kept_under([kept], moved) == kept


def test_a_namesake_still_where_its_key_says_is_another_video(tmp_path):
    other = _video(tmp_path / "one")
    moved = _video(tmp_path / "two")

    assert key_it_was_kept_under([str(other)], moved) is None


def test_two_vanished_namesakes_leave_it_unknown_which_one_moved(tmp_path):
    moved = _video(tmp_path / "now")
    keys = [str(tmp_path / "a" / "scene.mp4"), str(tmp_path / "b" / "scene.mp4")]

    assert key_it_was_kept_under(keys, moved) is None


def test_a_key_that_is_no_path_is_never_taken(tmp_path):
    moved = _video(tmp_path / "now")

    assert key_it_was_kept_under(["0123456789abcdef"], moved) is None


def test_only_the_keys_a_record_still_trusts_are_considered(tmp_path):
    moved = _video(tmp_path / "now")
    kept = str(tmp_path / "was" / "scene.mp4")

    assert key_it_was_kept_under([kept], moved, trusted=lambda key: False) is None


def test_the_keys_of_other_videos_are_passed_over_without_taking_each_one_apart(tmp_path, monkeypatch):
    moved = _video(tmp_path / "now")
    was = str(tmp_path / "was" / "scene.mp4")
    taken_apart = []
    monkeypatch.setattr(moved_videos, "PureWindowsPath",
                        lambda key: taken_apart.append(key) or PureWindowsPath(key))

    found = key_it_was_kept_under([*(str(tmp_path / "was" / f"other {n}.mp4") for n in range(50)), was], moved)

    assert (found, set(taken_apart)) == (was, {was})


def test_a_video_whose_name_only_ends_the_same_is_another_video(tmp_path):
    moved = _video(tmp_path / "now")

    assert key_it_was_kept_under([str(tmp_path / "was" / "another scene.mp4")], moved) is None
