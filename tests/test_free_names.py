from __future__ import annotations

from app_support.free_names import first_free_path
from app_support.video_names import strip_uniquifier


def test_a_free_name_is_returned_unchanged(tmp_path):
    assert first_free_path(tmp_path / "clip.mp4") == tmp_path / "clip.mp4"


def test_a_taken_name_gets_the_first_number_not_taken(tmp_path):
    (tmp_path / "clip.mp4").write_bytes(b"one")
    (tmp_path / "clip (2).mp4").write_bytes(b"two")

    assert first_free_path(tmp_path / "clip.mp4") == tmp_path / "clip (3).mp4"


def test_the_number_goes_before_the_suffix(tmp_path):
    (tmp_path / "clip one.mkv").write_bytes(b"one")

    assert first_free_path(tmp_path / "clip one.mkv") == tmp_path / "clip one (2).mkv"


def test_the_number_added_is_the_one_strip_uniquifier_takes_off(tmp_path):
    (tmp_path / "clip.mp4").write_bytes(b"one")

    assert strip_uniquifier(first_free_path(tmp_path / "clip.mp4").stem) == "clip"


def test_a_caller_may_number_with_a_space_and_a_bare_number(tmp_path):
    (tmp_path / "session.json").write_text("{}", encoding="utf-8")

    assert first_free_path(tmp_path / "session.json", numbered="{stem} {n}") == tmp_path / "session 2.json"


def test_a_caller_may_say_what_else_makes_a_name_taken(tmp_path):
    (tmp_path / "clip.funscript").write_text("{}", encoding="utf-8")

    def taken_with_its_funscript(candidate):
        return candidate.exists() or candidate.with_suffix(".funscript").exists()

    assert first_free_path(tmp_path / "clip.mp4", taken=taken_with_its_funscript) == tmp_path / "clip (2).mp4"
