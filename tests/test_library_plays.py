from __future__ import annotations

from pathlib import Path

from app_support import library_layout, library_plays

ITEMS = Path("L:/library/items")
NO_MODEL_MADE = "videos/2D/landscape/non_AI/full/other"
A_MODEL_MADE = "videos/2D/portrait/AI/origenerator/a_workflow"
IN_VR = "videos/VR/equirect_180_sbs/non_AI/full/other"


def test_the_folders_played_are_the_enhanced_and_the_originals_of_one_item_type():
    assert library_plays.folders_played(Path("L:/library"), "videos") == (
        ITEMS / "enhanced/videos", ITEMS / "originals/videos")


def test_vr_plays_from_the_originals_as_they_were_made():
    assert library_plays.vr_as_it_was_made(Path("L:/library"), "videos") == ITEMS / "originals/videos/VR"


def test_an_original_no_model_made_plays_and_so_does_a_vr_one():
    found = [ITEMS / "originals" / NO_MODEL_MADE / "video one.mp4",
             ITEMS / "originals" / IN_VR / "video two.mp4"]

    assert library_plays.playable(found) == found


def test_an_original_a_model_made_plays_until_it_has_an_enhanced_version():
    never_enhanced = ITEMS / "originals" / A_MODEL_MADE / "video one.mp4"
    enhanced_since = ITEMS / "originals" / A_MODEL_MADE / "video two.mp4"
    its_enhanced_version = ITEMS / "enhanced" / A_MODEL_MADE / "video two_prob4.mp4"

    assert library_plays.playable([never_enhanced, enhanced_since, its_enhanced_version]) == [
        never_enhanced, its_enhanced_version]


def test_a_video_with_an_enhanced_version_plays_once_as_that_version():
    original = ITEMS / "originals" / NO_MODEL_MADE / "Video One.mkv"
    enhanced = ITEMS / "enhanced" / NO_MODEL_MADE / "video one_prob4.mp4"
    another = ITEMS / "originals" / NO_MODEL_MADE / "video three.mp4"

    assert library_plays.playable([original, enhanced, another]) == [enhanced, another]


def test_what_is_played_is_handed_back_spelled_as_it_was_found():
    found = [str(ITEMS / "originals" / NO_MODEL_MADE / "video one.mp4")]

    assert library_plays.playable(found) == found


def test_a_video_kept_outside_the_reorganized_library_plays():
    found = [Path("L:/library/videos/videos/2D/AI/portrait/a_site/video one.mp4")]

    assert library_plays.playable(found) == found


def test_only_a_2d_video_a_model_made_does_not_play_as_it_was_made():
    assert [library_plays.plays_as_it_was_made(library_layout.place_filed_at(ITEMS / "originals" / place / "one.mp4"))
            for place in (NO_MODEL_MADE, IN_VR, A_MODEL_MADE)] == [True, True, False]


def test_an_originals_enhanced_version_is_found_however_windows_spells_it():
    original = ITEMS / "originals" / NO_MODEL_MADE / "Video One.mkv"
    enhanced = ITEMS / "enhanced" / NO_MODEL_MADE / "video one_prob4.mp4"
    never_enhanced = ITEMS / "originals" / NO_MODEL_MADE / "video two.mp4"

    enhanced_version_of = library_plays.enhanced_versions_among([original, str(enhanced), never_enhanced])

    assert [enhanced_version_of(video) for video in (original, never_enhanced, enhanced)] == [
        str(enhanced), None, None]
