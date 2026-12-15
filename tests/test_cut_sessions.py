from __future__ import annotations

import json
from pathlib import Path

from app_support import cut_sessions, video_ids


def _session(sessions: Path, name: str, held: dict) -> None:
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f"{name}.json").write_text(json.dumps({"fps": 30, **held}), encoding="utf-8")


def test_the_sessions_are_kept_in_their_own_folder_of_the_checkout_that_cuts():
    assert cut_sessions.folder_in(Path("C:/example/cutter")) == Path("C:/example/cutter/sessions")


def test_a_cut_and_its_enhanced_version_name_the_video_their_session_was_cut_from(tmp_path):
    _session(tmp_path, "cut one", {video_ids.REFERENCE_ID_KEY: "an id"})
    _session(tmp_path, "cut two", {video_ids.REFERENCE_PATH_KEY: "D:/gone/video two.mp4"})

    assert [cut_sessions.video_cut_into(Path("E:/somewhere") / name, tmp_path)
            for name in ("cut one.mp4", "cut one_topaz.mp4", "cut two.mp4")] == [
        {video_ids.REFERENCE_ID_KEY: "an id"}, {video_ids.REFERENCE_ID_KEY: "an id"},
        {video_ids.REFERENCE_PATH_KEY: "D:/gone/video two.mp4"}]


def test_a_cut_with_no_session_names_no_video(tmp_path):
    assert cut_sessions.video_cut_into(tmp_path / "cut three.mp4", tmp_path) == {}


def test_a_cut_whose_own_name_ends_like_an_enhanced_one_s_is_found_by_its_whole_name(tmp_path):
    _session(tmp_path, "cut one_enh", {video_ids.REFERENCE_ID_KEY: "an id"})

    assert cut_sessions.video_cut_into(tmp_path / "cut one_enh.mp4", tmp_path) == {video_ids.REFERENCE_ID_KEY: "an id"}


def _videos() -> cut_sessions.VideosCutFrom[str]:
    return cut_sessions.VideosCutFrom.among([
        ("first", Path("E:/library/video one.mp4"), "id one"),
        ("second", Path("E:/library/video two_topaz.mp4"), None),
        ("third", Path("E:/library/twin.mp4"), None),
        ("fourth", Path("E:/elsewhere/twin.mp4"), None)])


def test_the_video_a_cut_was_cut_from_is_found_by_its_id_first():
    assert _videos().named_by({video_ids.REFERENCE_ID_KEY: "id one",
                               video_ids.REFERENCE_PATH_KEY: "E:/library/twin.mp4"}) == (
        "first", cut_sessions.FOUND_BY_ITS_ID)


def test_then_at_the_path_the_cut_names_even_when_another_video_shares_its_name():
    assert _videos().named_by({video_ids.REFERENCE_PATH_KEY: "E:/elsewhere/twin.mp4"}) == (
        "fourth", cut_sessions.FOUND_AT_ITS_PATH)


def test_then_by_the_one_video_whose_name_it_was_made_under_matches():
    assert _videos().named_by({video_ids.REFERENCE_PATH_KEY: "D:/gone/video two.mp4"}) == (
        "second", cut_sessions.FOUND_BY_ITS_FILE_NAME)


def test_a_name_two_videos_share_or_no_reference_finds_none():
    assert [_videos().named_by(reference) for reference in (
        {video_ids.REFERENCE_PATH_KEY: "D:/gone/twin.mp4"}, {video_ids.REFERENCE_ID_KEY: "an unknown id"}, {})] == [
        (None, cut_sessions.NOT_FOUND)] * 3
