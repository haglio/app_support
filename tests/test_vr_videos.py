from __future__ import annotations

from pathlib import Path

from app_support.vr_videos import VR_FILENAME_TOKENS, in_a_vr_folder, is_vr_video


class TestIsVrVideo:
    def test_a_video_under_a_vr_library_dir_is_one(self, tmp_path: Path):
        assert is_vr_video(tmp_path / "vr" / "deep" / "scene.mp4", [tmp_path / "vr"])

    def test_a_video_outside_every_vr_dir_is_not(self, tmp_path: Path):
        assert not is_vr_video(tmp_path / "flat" / "scene.mp4", [tmp_path / "vr"])

    def test_a_name_that_says_its_mastering_is_one_wherever_it_lives(self, tmp_path: Path):
        assert is_vr_video(tmp_path / "flat" / "scene_180_sbs.mp4", [tmp_path / "vr"])
        assert is_vr_video(tmp_path / "flat" / "scene_mkx200.mp4", [])

    def test_a_sibling_dir_whose_name_merely_starts_the_same_is_outside(self, tmp_path: Path):
        assert not is_vr_video(tmp_path / "vr_old" / "scene.mp4", [tmp_path / "vr"])


def test_a_vr_folder_is_judged_by_where_the_video_lives_not_its_name(tmp_path: Path):
    assert in_a_vr_folder(tmp_path / "vr" / "scene.mp4", [tmp_path / "vr"])
    assert not in_a_vr_folder(tmp_path / "flat" / "scene_180.mp4", [tmp_path / "vr"])


def test_fisheye_is_read_before_the_180_tokens_a_fisheye_master_also_carries():
    fisheye = VR_FILENAME_TOKENS.index("fisheye")

    assert fisheye < VR_FILENAME_TOKENS.index("_180")
    assert fisheye < VR_FILENAME_TOKENS.index("180_")
