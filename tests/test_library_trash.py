from __future__ import annotations

import json
from pathlib import Path

import pytest

from app_support import library_trash
from app_support.testing import give_the_trash_a_place_in_pcloud, link_the_vr_videos_to_pcloud

PLACE = "videos/2D/portrait/AI/origenerator/a_workflow"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"
VR = "videos/VR/equirect_180_sbs/non_AI/full/a_site"


def _filed(library: Path, tree_and_stage: str, name: str, place: str = PLACE, text: str = "a file") -> Path:
    file = library / tree_and_stage / place / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def test_an_item_goes_to_the_same_place_in_the_trash_with_its_record(tmp_path):
    enhanced = _filed(tmp_path, "items/enhanced", "video one_topaz.mp4")
    _filed(tmp_path, "metadata/enhanced", "video one_topaz.json", text='{"title": "Video One"}')

    trashed = library_trash.to_the_trash(enhanced)

    assert trashed == tmp_path / "items/trash" / PLACE / "video one_topaz.mp4"
    assert (trashed.is_file(), enhanced.exists()) == (True, False)
    assert json.loads((tmp_path / "metadata/trash" / PLACE / "video one_topaz.json").read_text(encoding="utf-8")) == {
        "title": "Video One", "trashed_from": "enhanced"}
    assert not (tmp_path / "metadata/enhanced" / PLACE / "video one_topaz.json").exists()


def test_restoring_puts_the_item_and_its_record_back_where_they_were(tmp_path):
    original = _filed(tmp_path, "items/originals", "video one.mp4")
    _filed(tmp_path, "metadata/originals", "video one.json", text='{"title": "Video One"}')

    restored = library_trash.restore(library_trash.to_the_trash(original))

    assert (restored, original.is_file()) == (original, True)
    assert json.loads((tmp_path / "metadata/originals" / PLACE / "video one.json").read_text(encoding="utf-8")) == {
        "title": "Video One"}
    assert not (tmp_path / "metadata/trash" / PLACE / "video one.json").exists()


def test_an_item_with_no_record_leaves_none_behind_once_restored(tmp_path):
    enhanced = _filed(tmp_path, "items/enhanced", "video one.mp4")

    trashed = library_trash.to_the_trash(enhanced)
    where = library_trash.where_it_was(trashed)
    library_trash.restore(trashed)

    assert (where, enhanced.is_file()) == (enhanced, True)
    assert not list((tmp_path / "metadata").rglob("*.json"))


def test_the_funscript_and_the_sound_stay_while_another_version_of_the_item_is_kept(tmp_path):
    _filed(tmp_path, "items/originals", "flick one.mp4", CUT)
    enhanced = _filed(tmp_path, "items/enhanced", "flick one_topaz.mp4", CUT)
    sound = _filed(tmp_path, "audio/non_trash", "flick one.mp3", CUT)

    library_trash.to_the_trash(enhanced)

    assert sound.is_file()


def test_the_funscript_and_the_sound_follow_the_last_version_into_the_trash_and_back(tmp_path):
    video = _filed(tmp_path, "items/originals", "video one.mp4")
    funscript = _filed(tmp_path, "funscripts/non_trash", "video one.funscript")
    flick = _filed(tmp_path, "items/originals", "flick one.mp4", CUT)
    sound = _filed(tmp_path, "audio/non_trash", "flick one.mp3", CUT)

    trashed = [library_trash.to_the_trash(video), library_trash.to_the_trash(flick)]

    assert [(tmp_path / "funscripts/trash" / PLACE / "video one.funscript").is_file(), funscript.exists(),
            (tmp_path / "audio/trash" / CUT / "flick one.mp3").is_file(), sound.exists()] == [True, False, True, False]
    for each in trashed:
        library_trash.restore(each)
    assert (funscript.is_file(), sound.is_file()) == (True, True)


def test_a_trashed_item_whose_record_does_not_say_is_restored_by_what_its_name_says(tmp_path):
    enhanced = _filed(tmp_path, "items/trash", "video one_topaz.mp4")
    original = _filed(tmp_path, "items/trash", "video two.mp4")

    assert library_trash.where_it_was(enhanced) == tmp_path / "items/enhanced" / PLACE / "video one_topaz.mp4"
    assert library_trash.where_it_was(original) == tmp_path / "items/originals" / PLACE / "video two.mp4"


def test_a_trashed_enhanced_copy_whose_record_does_not_say_comes_back_among_the_enhanced_under_a_second_name_too(tmp_path):
    trashed_beside_one_of_its_name = _filed(tmp_path, "items/trash", "video one_topaz__dup1.mp4")

    assert library_trash.where_it_was(trashed_beside_one_of_its_name) == (
        tmp_path / "items/enhanced" / PLACE / "video one_topaz.mp4")


def test_a_record_that_says_where_the_item_was_outweighs_what_its_name_suggests(tmp_path):
    original_named_like_an_enhanced_copy = _filed(tmp_path, "items/originals", "video one_enh.mp4")
    enhanced_named_like_an_original = _filed(tmp_path, "items/enhanced", "image_enhance_00001_.png")

    assert [library_trash.restore(library_trash.to_the_trash(original_named_like_an_enhanced_copy)),
            library_trash.restore(library_trash.to_the_trash(enhanced_named_like_an_original))] == [
        original_named_like_an_enhanced_copy, enhanced_named_like_an_original]


def test_nothing_is_restored_over_something_already_there(tmp_path):
    kept = _filed(tmp_path, "items/originals", "video one.mp4")
    trashed = _filed(tmp_path, "items/trash", "video one.mp4", text="an earlier one")

    with pytest.raises(FileExistsError):
        library_trash.restore(trashed)
    assert (kept.read_text(encoding="utf-8"), trashed.read_text(encoding="utf-8")) == ("a file", "an earlier one")


def test_an_item_whose_name_the_trash_holds_goes_in_beside_it_with_what_is_kept_for_it_and_both_come_back(tmp_path):
    first = _filed(tmp_path, "items/originals", "video one.mp4", text="the first")
    _filed(tmp_path, "metadata/originals", "video one.json", text='{"title": "First"}')
    trashed_first = library_trash.to_the_trash(first)
    second = _filed(tmp_path, "items/originals", "video one.mp4", text="the second")
    _filed(tmp_path, "metadata/originals", "video one.json", text='{"title": "Second"}')
    funscript = _filed(tmp_path, "funscripts/non_trash", "video one.funscript", text="the second's script")

    trashed_second = library_trash.to_the_trash(second)

    assert trashed_second == tmp_path / "items/trash" / PLACE / "video one__dup1.mp4"
    assert [trashed_first.read_text(encoding="utf-8"), trashed_second.read_text(encoding="utf-8")] == [
        "the first", "the second"]
    assert json.loads((tmp_path / "metadata/trash" / PLACE / "video one__dup1.json").read_text(encoding="utf-8")) == {
        "title": "Second", "trashed_from": "originals"}
    assert (tmp_path / "funscripts/trash" / PLACE / "video one__dup1.funscript").is_file()
    assert library_trash.restore(trashed_second) == second
    assert (second.read_text(encoding="utf-8"), funscript.read_text(encoding="utf-8")) == (
        "the second", "the second's script")
    assert json.loads((tmp_path / "metadata/originals" / PLACE / "video one.json").read_text(encoding="utf-8")) == {
        "title": "Second"}
    second.unlink()
    assert (library_trash.restore(trashed_first).read_text(encoding="utf-8")) == "the first"


def test_only_an_item_filed_in_the_library_goes_to_the_trash_and_only_a_trashed_one_comes_back(tmp_path):
    loose = tmp_path / "video one.mp4"
    filed = _filed(tmp_path, "items/originals", "video one.mp4")

    with pytest.raises(ValueError, match="not an item filed"):
        library_trash.to_the_trash(loose)
    with pytest.raises(ValueError, match="not in the library's trash"):
        library_trash.restore(filed)


def test_deleting_the_last_version_for_good_takes_its_record_funscript_and_sound_with_it(tmp_path):
    video = _filed(tmp_path, "items/originals", "video one.mp4")
    _filed(tmp_path, "metadata/originals", "video one.json", text='{"title": "Video One"}')
    _filed(tmp_path, "funscripts/non_trash", "video one.funscript")
    _filed(tmp_path, "audio/non_trash", "video one.mp3")

    library_trash.delete_for_good(library_trash.to_the_trash(video))

    assert [left.name for left in tmp_path.rglob("*") if left.is_file()] == []


def test_deleting_one_version_for_good_leaves_what_another_still_in_the_trash_shares_with_it(tmp_path):
    original = _filed(tmp_path, "items/trash", "video one.mp4")
    enhanced = _filed(tmp_path, "items/trash", "video one_topaz.mp4")
    funscript = _filed(tmp_path, "funscripts/trash", "video one.funscript")

    library_trash.delete_for_good(original)
    assert (original.exists(), enhanced.is_file(), funscript.is_file()) == (False, True, True)

    library_trash.delete_for_good(enhanced)
    assert (enhanced.exists(), funscript.exists()) == (False, False)


def test_only_an_item_in_the_trash_is_deleted_for_good(tmp_path):
    kept = _filed(tmp_path, "items/originals", "video one.mp4")

    with pytest.raises(ValueError, match="not in the library's trash"):
        library_trash.delete_for_good(kept)
    assert kept.is_file()


@pytest.fixture
def library_with_its_vr_videos_in_pcloud(tmp_path, monkeypatch) -> Path:
    give_the_trash_a_place_in_pcloud(tmp_path, monkeypatch)
    link_the_vr_videos_to_pcloud(tmp_path)
    return tmp_path


def test_a_video_linked_to_pcloud_goes_to_the_trash_in_pcloud_and_its_record_to_the_librarys(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud
    video = _filed(library, "items/originals", "video one.mp4", VR)
    _filed(library, "metadata/originals", "video one.json", VR, text='{"title": "Video One"}')

    trashed = library_trash.to_the_trash(video)

    assert trashed == library / "pcloud/trash/items/trash" / VR / "video one.mp4"
    assert (trashed.is_file(), video.exists()) == (True, False)
    assert json.loads((library / "metadata/trash" / VR / "video one.json").read_text(encoding="utf-8")) == {
        "title": "Video One", "trashed_from": "originals"}


def test_restoring_a_video_from_the_trash_in_pcloud_puts_it_back_through_its_link(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud
    video = _filed(library, "items/originals", "video one.mp4", VR)
    script = _filed(library, "funscripts/non_trash", "video one.funscript", VR)

    trashed = library_trash.to_the_trash(video)
    where, script_waited = library_trash.where_it_was(trashed), script.exists()
    library_trash.restore(trashed)

    assert (where, script_waited) == (video, False)
    assert (video.is_file(), script.is_file(), trashed.exists()) == (True, True, False)


def test_deleting_a_video_in_the_trash_in_pcloud_for_good_takes_all_that_was_kept_for_it(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud
    video = _filed(library, "items/originals", "video one.mp4", VR)
    _filed(library, "metadata/originals", "video one.json", VR, text="{}")
    _filed(library, "funscripts/non_trash", "video one.funscript", VR)

    library_trash.delete_for_good(library_trash.to_the_trash(video))

    assert [left.name for left in library.rglob("video one*")] == []


def test_a_version_waiting_in_the_trash_in_pcloud_keeps_the_funscript_it_shares(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud
    in_pcloud = library_trash.to_the_trash(_filed(library, "items/originals", "video one.mp4", VR))
    in_the_library = _filed(library, "items/trash", "video one_topaz.mp4", VR)
    script = _filed(library, "funscripts/trash", "video one.funscript", VR)

    library_trash.delete_for_good(in_the_library)
    assert (in_pcloud.is_file(), script.is_file()) == (True, True)

    library_trash.delete_for_good(in_pcloud)
    assert (in_pcloud.exists(), script.exists()) == (False, False)


def test_a_video_kept_in_the_library_itself_goes_to_the_librarys_trash_though_pcloud_has_one(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud

    trashed = library_trash.to_the_trash(_filed(library, "items/originals", "video one.mp4"))

    assert trashed == library / "items/trash" / PLACE / "video one.mp4"


def test_a_video_whose_name_the_librarys_trash_holds_goes_into_the_trash_in_pcloud_under_a_name_neither_holds(
        library_with_its_vr_videos_in_pcloud):
    library = library_with_its_vr_videos_in_pcloud
    _filed(library, "items/trash", "video one.mp4", VR, text="the first")
    video = _filed(library, "items/originals", "video one.mp4", VR, text="the second")

    trashed = library_trash.to_the_trash(video)

    assert trashed == library / "pcloud/trash/items/trash" / VR / "video one__dup1.mp4"
    assert trashed.read_text(encoding="utf-8") == "the second"
    assert library_trash.restore(trashed) == video
