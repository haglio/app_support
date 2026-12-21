from __future__ import annotations

from pathlib import Path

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

