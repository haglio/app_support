from __future__ import annotations

from pathlib import Path

from app_support.vr_projection import Projection
from app_support.vr_videos import in_a_vr_folder, is_vr_video


class TestIsVrVideo:
    def test_a_video_under_a_vr_library_dir_is_one(self, tmp_path: Path):
        assert is_vr_video(tmp_path / "vr" / "deep" / "scene.mp4", [tmp_path / "vr"])

    def test_a_video_outside_every_vr_dir_is_not(self, tmp_path: Path):
        assert not is_vr_video(tmp_path / "flat" / "scene.mp4", [tmp_path / "vr"])

    def test_a_name_that_reads_like_a_vr_master_is_not_one_outside_every_vr_dir(self, tmp_path: Path):
        assert not is_vr_video(tmp_path / "flat" / "scene_360p.mp4", [tmp_path / "vr"])
        assert not is_vr_video(tmp_path / "flat" / "scene_180_sbs.mp4", [tmp_path / "vr"])
        assert not is_vr_video(tmp_path / "flat" / "scene_mkx200.mp4", [])

    def test_a_video_the_library_files_as_vr_is_one_whatever_folders_were_named(self, tmp_path: Path):
        videos = tmp_path / "library" / "items" / "originals" / "videos"
        vr_video = videos / "VR" / Projection.EQUIRECT_180_SBS / "non_AI" / "full" / "other" / "scene one.mp4"
        flat_video = videos / "2D" / "landscape" / "non_AI" / "full" / "other" / "scene two.mp4"

        assert is_vr_video(vr_video, [])
        assert not is_vr_video(flat_video, [videos])

    def test_a_sibling_dir_whose_name_merely_starts_the_same_is_outside(self, tmp_path: Path):
        assert not is_vr_video(tmp_path / "vr_old" / "scene.mp4", [tmp_path / "vr"])


def test_a_vr_folder_is_judged_by_where_the_video_lives_not_its_name(tmp_path: Path):
    assert in_a_vr_folder(tmp_path / "vr" / "scene.mp4", [tmp_path / "vr"])
    assert not in_a_vr_folder(tmp_path / "flat" / "scene_180.mp4", [tmp_path / "vr"])

