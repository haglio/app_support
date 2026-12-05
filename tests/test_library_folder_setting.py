from __future__ import annotations

from pathlib import Path

import pytest

from app_support import library_folder_setting

KEY = "made_up_folder"


def test_a_folder_named_relative_to_the_library_is_found_inside_it():
    assert library_folder_setting.folders({"library_root": "C:/root", KEY: "videos/clips"}, KEY) == \
        (Path("C:/root/videos/clips"),)


def test_a_folder_named_by_its_whole_path_is_that_folder():
    assert library_folder_setting.folders({"library_root": "C:/root", KEY: "D:/elsewhere/clips"}, KEY) == \
        (Path("D:/elsewhere/clips"),)


def test_a_setting_that_names_no_folder_names_none():
    assert [library_folder_setting.folders({"library_root": "C:/root", **named}, KEY)
            for named in ({}, {KEY: ""})] == [(), ()]


def test_the_one_folder_a_setting_names_is_found_the_same_way_or_is_none():
    assert [library_folder_setting.folder({"library_root": "C:/root", **named}, KEY)
            for named in ({KEY: "videos/clips"}, {})] == [Path("C:/root/videos/clips"), None]


def test_a_folder_of_originals_in_a_reorganized_library_is_named_with_its_enhanced_versions_beside_it():
    originals = "items/originals/videos/2D/landscape/non_AI/clips/a made-up source"

    assert library_folder_setting.folders({"library_root": "C:/root", KEY: originals}, KEY) == (
        Path("C:/root") / originals,
        Path("C:/root/items/enhanced/videos/2D/landscape/non_AI/clips/a made-up source"))


def test_a_folder_with_no_enhanced_versions_beside_it_is_named_alone():
    never_enhanced = "items/originals/videos/VR/equirect_180_sbs/non_AI/clips/a made-up source"
    the_enhanced_themselves = "items/enhanced/videos/2D/landscape/non_AI/clips/a made-up source"

    assert [library_folder_setting.folders({"library_root": "C:/root", KEY: alone}, KEY)
            for alone in (never_enhanced, the_enhanced_themselves)] == [
        (Path("C:/root") / never_enhanced,), (Path("C:/root") / the_enhanced_themselves,)]


LIBRARY = Path("C:/root")
TODAY = {"library_root": str(LIBRARY), KEY: "videos/a made-up folder/clips"}
PLACE = "videos/2D/landscape/non_AI/clips/a made-up source"


def test_once_its_videos_are_filed_among_the_originals_and_the_enhanced_of_one_place_the_setting_names_that_place():
    moves = [(LIBRARY / "videos/a made-up folder/clips/video one.mp4", LIBRARY / "items/originals" / PLACE / "video one.mp4"),
             (LIBRARY / "videos/a made-up folder/clips/video one_up.mp4",
              LIBRARY / "items/enhanced" / PLACE / "video one_up.mp4"),
             (LIBRARY / "videos/elsewhere/video two.mp4", LIBRARY / "items/originals/videos/2D/portrait/x/y/z/video two.mp4")]

    filed = library_folder_setting.filed_by_the_move(TODAY, KEY, moves)

    assert (filed.files, filed.setting()) == (2, {KEY: f"items/originals/{PLACE}"})


def test_videos_filed_in_more_than_one_place_leave_no_one_folder_for_the_setting_to_name():
    moves = [(LIBRARY / "videos/a made-up folder/clips/video one.mp4", LIBRARY / "items/originals" / PLACE / "video one.mp4"),
             (LIBRARY / "videos/a made-up folder/clips/video two.mp4",
              LIBRARY / "items/originals" / PLACE.replace("landscape", "portrait") / "video two.mp4")]

    filed = library_folder_setting.filed_by_the_move(TODAY, KEY, moves)

    with pytest.raises(library_folder_setting.FiledInSeveralPlaces):
        filed.setting()
    assert len(filed.places) == 2


def test_a_setting_naming_no_folder_or_a_folder_the_move_takes_nothing_from_stays_as_it_is():
    nothing_from_it = [(LIBRARY / "videos/elsewhere/video two.mp4", LIBRARY / "items/originals" / PLACE / "video two.mp4")]

    assert [library_folder_setting.filed_by_the_move(settings, KEY, nothing_from_it).setting()
            for settings in (TODAY, {"library_root": str(LIBRARY)})] == [{}, {}]
