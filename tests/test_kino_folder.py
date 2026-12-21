from __future__ import annotations

from pathlib import PurePosixPath

from app_support import kino_folder


def test_an_ai_video_is_one_under_a_2d_ai_folder_whatever_shelf_it_is_on():
    assert [kino_folder.is_ai_video(PurePosixPath(place)) for place in (
        "kino/2D/AI/portrait/a-site/scene one_topaz.mp4",
        "genau/loops/2D/AI/portrait/scene one.mp4",
        "genau/loops/2D/non_AI/portrait/scene one.mp4",
        "genau/loops/VR/scene one.mp4",
        "kino/VR/scene one.mp4",
        "kino/2D/scene AI.mp4",
        "kino/AI/2D/scene one.mp4",
    )] == [True, True, False, False, False, False, False]


def test_in_the_reorganized_library_an_ai_video_is_one_filed_under_its_geometrys_ai_folder():
    assert [kino_folder.is_ai_video(PurePosixPath(place)) for place in (
        "items/enhanced/videos/2D/portrait/AI/external_site/a-site/scene one_topaz.mp4",
        "items/originals/videos/VR/equirect_180_sbs/AI/external_site/a-site/scene one.mp4",
        "items/originals/videos/2D/portrait/non_AI/full/other/scene one.mp4",
        "items/originals/videos/2D/portrait/non_AI/full/AI/scene one.mp4",
    )] == [True, True, False, False]
