from __future__ import annotations

from pathlib import Path

from app_support import library_layout, library_moves

IN_VR = "videos/VR/{}/non_AI/full/other"


def _filed(library: Path, tree_and_stage: str, name: str, projection: str) -> Path:
    file = library / tree_and_stage / IN_VR.format(projection) / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("a file", encoding="utf-8")
    return file


def test_an_item_moves_to_its_new_place_with_its_record_its_funscript_and_its_sound(tmp_path):
    video = _filed(tmp_path, "items/originals", "video one.mp4", "equirect_180_sbs")
    kept = [_filed(tmp_path, "metadata/originals", "video one.json", "equirect_180_sbs"),
            _filed(tmp_path, "funscripts/non_trash", "video one.funscript", "equirect_180_sbs"),
            _filed(tmp_path, "audio/non_trash", "video one.mp3", "equirect_180_sbs")]
    home = library_layout.filed_again(video, geometry="fisheye_190_sbs")

    library_moves.move_with_what_is_kept_for_it(video, home)

    there = IN_VR.format("fisheye_190_sbs")
    assert [file.exists() for file in (video, *kept)] == [False] * 4
    assert [(tmp_path / file).is_file() for file in (
        f"items/originals/{there}/video one.mp4", f"metadata/originals/{there}/video one.json",
        f"funscripts/non_trash/{there}/video one.funscript", f"audio/non_trash/{there}/video one.mp3")] == [True] * 4


def test_every_version_of_an_item_is_filed_again_with_it_and_the_funscript_they_share(tmp_path):
    as_made = _filed(tmp_path, "items/originals", "video one.mp4", "equirect_180_sbs")
    enhanced = _filed(tmp_path, "items/enhanced", "video one_topaz.mp4", "equirect_180_sbs")
    _filed(tmp_path, "metadata/enhanced", "video one_topaz.json", "equirect_180_sbs")
    _filed(tmp_path, "funscripts/non_trash", "video one.funscript", "equirect_180_sbs")
    another = _filed(tmp_path, "items/originals", "video two.mp4", "equirect_180_sbs")

    home = library_moves.filed_again_with_every_version(as_made, geometry="fisheye_190_sbs")

    there = IN_VR.format("fisheye_190_sbs")
    assert home == tmp_path / f"items/originals/{there}/video one.mp4"
    assert [file.exists() for file in (as_made, enhanced, another)] == [False, False, True]
    assert [(tmp_path / file).is_file() for file in (
        f"items/originals/{there}/video one.mp4", f"items/enhanced/{there}/video one_topaz.mp4",
        f"metadata/enhanced/{there}/video one_topaz.json",
        f"funscripts/non_trash/{there}/video one.funscript")] == [True] * 4


def test_the_versions_of_an_item_are_found_in_whichever_stages_are_asked_for(tmp_path):
    as_made = _filed(tmp_path, "items/originals", "video one.mp4", "equirect_180_sbs")
    enhanced = _filed(tmp_path, "items/enhanced", "video one_topaz.mp4", "equirect_180_sbs")
    trashed = _filed(tmp_path, "items/trash", "video one.mp4", "equirect_180_sbs")
    _filed(tmp_path, "items/trash", "video two.mp4", "equirect_180_sbs")

    assert library_moves.other_versions_of(as_made) == [enhanced]
    assert library_moves.other_versions_of(as_made, stages=(library_layout.TRASH,)) == [trashed]
