from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path

from app_support import library_layout
from app_support.library_layout import Filing, Place

LIBRARY = Path("L:/library")


def test_an_items_folder_reads_stage_item_type_presentation_geometry_intelligence_category_subcategory():
    place = Place(stage="originals", item_type="videos", presentation="2D", geometry="portrait",
                  intelligence="AI", category="external_site", subcategory="a_site")

    assert place.folder_in(LIBRARY, "items") == \
        LIBRARY / "items/originals/videos/2D/portrait/AI/external_site/a_site"


def test_the_inbox_has_one_geometry_folder_since_nothing_there_has_been_measured():
    assert _a_video(stage="originals", geometry="landscape").in_the_inbox() == \
        _a_video(stage="inbox", geometry="unspecified_geometry")


def test_an_enhanced_version_is_filed_where_its_original_is_but_among_the_enhanced():
    assert _a_video(stage="originals").enhanced() == _a_video(stage="enhanced")


def test_vr_items_and_pose_and_training_images_have_no_place_among_the_enhanced():
    image = replace(_a_video(), item_type="images", intelligence="non_AI", subcategory="unsorted")

    assert [never.enhanced() for never in (
        _a_video(presentation="VR", geometry="equirect_180_sbs"),
        replace(image, category="poses"),
        replace(image, category="training"),
    )] == [None, None, None]


def test_whether_a_model_made_an_item_is_the_intelligence_folder_it_is_filed_under():
    assert [_a_video(intelligence=filed).made_by_a_model for filed in ("AI", "non_AI")] == [True, False]


SUBCATEGORIES = {"origenerator": ["a_workflow"], "external_site": ["a_site"], "training": ["a_lora"],
                 "poses": ["unsorted"], "full": ["other"], "clips": ["other"], "genaumacher": ["other"]}


def _every_folder() -> set[str]:
    return {folder.as_posix() for folder in library_layout.every_folder(
        subcategories=SUBCATEGORIES, projections=["equirect_180_sbs"], flicks="flicks")}


def test_every_folder_is_made_whether_or_not_anything_is_in_it_yet():
    assert {"items/originals/images/VR/equirect_180_sbs/non_AI/poses/unsorted",
            "items/trash/flicks/2D/landscape/AI/origenerator/a_workflow",
            "metadata/originals/videos/2D/portrait/non_AI/clips/other",
            "funscripts/non_trash/videos/2D/portrait/AI/external_site/a_site",
            "audio/trash/flicks/VR/equirect_180_sbs/non_AI/genaumacher/other"} <= _every_folder()


def test_a_videos_sound_has_a_folder_in_the_audio_tree_beside_the_flicks_folder():
    home = "videos/2D/landscape/AI/origenerator/a_workflow"

    assert {f"audio/non_trash/{home}", f"audio/trash/{home}"} <= _every_folder()
    assert library_layout.sound_of(LIBRARY / "items/originals" / home / "video one.mp4") ==         LIBRARY / "audio/non_trash" / home / "video one.mp3"


def test_the_only_geometry_folder_the_inbox_is_given_is_the_unmeasured_one():
    assert {_layer(folder, "geometry") for folder in _every_folder() if _layer(folder, "stage") == "inbox"} == \
        {"unspecified_geometry"}


def test_no_folder_is_made_among_the_enhanced_for_what_is_never_enhanced():
    enhanced = [folder for folder in _every_folder() if _layer(folder, "stage") == "enhanced"]

    assert enhanced
    assert {_layer(folder, "presentation") for folder in enhanced} == {"2D"}
    assert {_layer(folder, "category") for folder in enhanced} & {"poses", "training"} == set()


def _layer(folder: str, name: str) -> str:
    return folder.split("/")[1 + [layer.name for layer in fields(Place)].index(name)]


def _a_video(**changed) -> Place:
    return replace(Place(stage="originals", item_type="videos", presentation="2D", geometry="portrait",
                         intelligence="AI", category="external_site", subcategory="a_site"), **changed)


def test_where_an_item_is_filed_is_read_back_from_its_folders_in_any_of_the_trees():
    folder = "videos/2D/portrait/AI/external_site/a_site"
    filed = Place(stage="trash", item_type="videos", presentation="2D", geometry="portrait",
                  intelligence="AI", category="external_site", subcategory="a_site")

    assert [library_layout.place_filed_at(LIBRARY / tree / "trash" / folder / name)
            for tree, name in (("items", "video one.mp4"), ("metadata", "video one.json"),
                               ("funscripts", "video one.funscript"))] == [filed, filed, filed]


def test_a_file_outside_the_trees_or_short_of_a_leaf_folder_is_filed_nowhere():
    assert [library_layout.place_filed_at(LIBRARY / beside)
            for beside in ("app_data/an_app/thumbnails/one.jpg", "items/originals/videos/2D/one.mp4")] == \
        [None, None]


def test_a_video_and_its_enhanced_version_share_one_funscript_kept_out_of_the_stages():
    folder = "videos/2D/landscape/AI/external_site/a_site"
    script = LIBRARY / "funscripts/non_trash" / folder / "video one.funscript"

    assert [library_layout.funscript_of(LIBRARY / "items" / stage / folder / name)
            for stage, name in (("originals", "video one.mp4"), ("enhanced", "video one_topaz.mp4"),
                                ("inbox", "video one.mp4"))] == [script, script, script]


def test_an_enhanced_video_finds_its_original_whatever_file_type_the_original_is(tmp_path):
    folder = "videos/2D/landscape/non_AI/full/a_source"
    original = tmp_path / "items/originals" / folder / "video one.mkv"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"v")

    assert library_layout.original_on_disk(
        tmp_path / "items/enhanced" / folder / "video one_apo8_iris2.mp4") == original


def test_an_enhanced_video_whose_original_is_away_finds_none(tmp_path):
    folder = "videos/2D/landscape/non_AI/full/a_source"

    assert library_layout.original_on_disk(
        tmp_path / "items/enhanced" / folder / "video one_apo8_iris2.mp4") is None


def test_a_trashed_videos_funscript_is_in_the_funscripts_own_trash():
    folder = "videos/VR/equirect_180_sbs/non_AI/full/other"

    assert library_layout.funscript_of(LIBRARY / "items/trash" / folder / "video one.mp4") == \
        LIBRARY / "funscripts/trash" / folder / "video one.funscript"


def test_a_flick_and_its_enhanced_version_share_one_sound_file_which_follows_them_into_trash():
    folder = "flicks/2D/portrait/non_AI/genaumacher/other"

    assert [library_layout.sound_of(LIBRARY / "items" / stage / folder / name)
            for stage, name in (("originals", "flick one.mp4"), ("enhanced", "flick one_topaz.mp4"),
                                ("trash", "flick one_topaz.mp4"))] == [
        LIBRARY / "audio/non_trash" / folder / "flick one.mp3",
        LIBRARY / "audio/non_trash" / folder / "flick one.mp3",
        LIBRARY / "audio/trash" / folder / "flick one.mp3",
    ]


def test_until_the_library_is_reorganized_a_videos_funscript_and_record_mirror_the_videos_tree():
    filing = Filing(LIBRARY, reorganized=False)
    video = LIBRARY / "videos/videos/2D/non_AI/a_source/video one.mp4"

    assert (filing.script_of(video), filing.record_of(video)) == (
        LIBRARY / "videos/scripts/scripts/2D/non_AI/a_source/video one.funscript",
        LIBRARY / "videos/metadata/2D/non_AI/a_source/video one.json")


def test_once_the_library_is_reorganized_a_videos_funscript_and_record_are_in_the_trees_beside_the_items():
    filing = Filing(LIBRARY, reorganized=True)
    filed = "videos/2D/portrait/non_AI/full/other"
    video = LIBRARY / "items/enhanced" / filed / "video one_topaz.mp4"

    assert (filing.script_of(video), filing.record_of(video)) == (
        LIBRARY / "funscripts/non_trash" / filed / "video one.funscript",
        LIBRARY / "metadata/enhanced" / filed / "video one_topaz.json")


def test_the_tree_the_items_themselves_are_in_is_the_videos_tree_until_the_library_is_reorganized():
    assert [Filing(LIBRARY, reorganized=reorganized).items for reorganized in (False, True)] ==         [LIBRARY / "videos/videos", LIBRARY / "items"]


def test_an_item_filed_again_keeps_its_name_and_every_layer_it_is_not_given_anew():
    folder = "videos/2D/{}/non_AI/full/other"
    waiting = LIBRARY / "items/inbox" / folder.format("unspecified_geometry") / "video one.mp4"

    assert library_layout.filed_again(waiting, stage="originals", geometry="landscape") ==         LIBRARY / "items/originals" / folder.format("landscape") / "video one.mp4"


def test_a_file_outside_the_library_cannot_be_filed_again():
    assert library_layout.filed_again(Path("D:/downloads/video one.mp4"), stage="originals") is None


def test_what_is_kept_for_an_item_is_its_record_in_its_own_stage_and_its_funscript_and_sound_outside_the_stages():
    filed = "videos/2D/portrait/AI/external_site/a_site"

    assert library_layout.kept_for(LIBRARY / "items/enhanced" / filed / "video one_topaz.mp4") == (
        LIBRARY / "metadata/enhanced" / filed / "video one_topaz.json",
        LIBRARY / "funscripts/non_trash" / filed / "video one.funscript",
        LIBRARY / "audio/non_trash" / filed / "video one.mp3",
    )


def test_nothing_is_kept_for_a_file_outside_the_library():
    assert library_layout.kept_for(Path("D:/downloads/video one.mp4")) == (None, None, None)


def test_the_copy_sent_for_enhancing_waits_at_the_item_s_own_place_in_the_inbox():
    original = LIBRARY / "items/originals/videos/2D/portrait/AI/origenerator/example_workflow/video one.mp4"

    assert library_layout.sent_copy_of(original) ==         LIBRARY / "items/inbox/videos/2D/unspecified_geometry/AI/origenerator/example_workflow/video one.mp4"
    assert library_layout.sent_copy_of(LIBRARY / "elsewhere/video one.mp4") is None


def test_the_items_tree_of_a_reorganized_library_is_none_until_the_library_is_reorganized():
    assert [Filing(LIBRARY, reorganized=reorganized).reorganized_items for reorganized in (False, True)] ==         [None, LIBRARY / "items"]


def test_each_category_has_a_name_the_apps_file_and_find_by():
    named = {library_layout.ORIGENERATOR, library_layout.EXTERNAL_SITE, library_layout.TRAINING,
             library_layout.POSES, library_layout.FULL, library_layout.CLIPS, library_layout.GENAUMACHER}
    every = set(named)
    folders = library_layout.every_folder(subcategories=dict.fromkeys(every, ("one",)),
                                          projections=("equirect_360",), flicks="flicks")

    assert {folder.parts[6] for folder in folders} == named


def test_a_cut_waits_in_the_inbox_under_the_folder_its_video_is_sorted_under():
    video = library_layout.place_filed_at(LIBRARY / "items/originals/videos/2D/landscape/non_AI/full/a source/one.mp4")

    assert library_layout.place_of_a_cut(video, vr=True, kept_among="flicks") == Place(
        "inbox", "flicks", "VR", "unspecified_geometry", "non_AI", "genaumacher", "a source")


def test_a_cut_of_a_video_a_model_made_or_of_no_video_filed_in_the_library_waits_under_other():
    made_by_a_model = library_layout.place_filed_at(
        LIBRARY / "items/originals/videos/2D/portrait/AI/origenerator/example_workflow/one.mp4")

    assert {library_layout.place_of_a_cut(video, vr=False, kept_among="flicks").subcategory
            for video in (made_by_a_model, None)} == {library_layout.CUT_FROM_NO_SORTED_VIDEO}


def test_a_videos_enhanced_copy_is_filed_among_the_enhanced_items_under_its_name_and_the_enhanced_mark():
    folder = "videos/2D/portrait/AI/origenerator/a_workflow"

    assert library_layout.enhanced_copy_of(LIBRARY / "items/originals" / folder / "video one.webm") == \
        LIBRARY / "items/enhanced" / folder / "video one_topaz.mp4"
    assert library_layout.enhanced_copy_of(Path("elsewhere/video one.mp4")) is None
