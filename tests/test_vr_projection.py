from __future__ import annotations

import pytest

from app_support import vr_projection
from app_support.vr_projection import Projection


@pytest.mark.parametrize(("name", "projection"), [
    ("video one MKX200.mp4", Projection.MKX200_SBS),
    ("video one fisheye.mp4", Projection.FISHEYE_190_SBS),
    ("video one rf52.mp4", Projection.FISHEYE_190_SBS),
    ("video one_360.mp4", Projection.EQUIRECT_360),
    ("video one_180.mp4", Projection.EQUIRECT_180_SBS),
    ("180_video one.mp4", Projection.EQUIRECT_180_SBS),
])
def test_a_file_name_can_name_its_projection(name, projection):
    assert vr_projection.named_in(name) == projection
    assert projection in vr_projection.OF_VR_VIDEOS


def test_a_file_name_that_says_nothing_names_no_projection():
    assert vr_projection.named_in("video one.mp4") is None


def test_the_earlier_hint_wins_where_a_name_carries_two():
    assert vr_projection.named_in("video one_180 fisheye.mp4") == Projection.FISHEYE_190_SBS


def test_a_vr_video_whose_name_says_nothing_is_half_equirectangular_side_by_side():
    assert vr_projection.of_a_vr_video("video one.mp4") == Projection.EQUIRECT_180_SBS
    assert vr_projection.of_a_vr_video("video one_360.mp4") == Projection.EQUIRECT_360


def test_the_flat_projection_is_no_vr_videos():
    assert Projection.FLAT not in vr_projection.OF_VR_VIDEOS
    assert len(set(vr_projection.OF_VR_VIDEOS)) == len(vr_projection.OF_VR_VIDEOS) == 9


def test_a_projection_is_its_name_wherever_a_folder_or_a_record_spells_it():
    assert Projection.EQUIRECT_360 == "equirect_360"
    assert f"{Projection.MKX200_SBS}" == "mkx200_sbs"


def test_a_vr_video_is_filed_under_the_projection_its_record_says_he_chose_whatever_its_name_suggests():
    record = {"vr": {"projection": "fisheye_190_sbs"}}

    assert vr_projection.filed_under("video one_180_lr.mp4", record) == Projection.FISHEYE_190_SBS


@pytest.mark.parametrize("record", [{}, {"vr": {}}, {"vr": "not a block"}, {"vr": {"projection": "flat"}},
                                    {"vr": {"projection": "no projection there is"}}])
def test_a_vr_video_whose_record_names_no_vr_projection_is_filed_under_the_one_its_name_suggests(record):
    assert vr_projection.filed_under("video one_360.mp4", record) == Projection.EQUIRECT_360
