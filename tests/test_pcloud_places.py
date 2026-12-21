from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath

from app_support.pcloud.places import (
    CloudPlaces,
    folders_linked_inside,
    library_in_pcloud,
    on_the_pcloud_drive,
    where_its_links_lead,
)
from app_support.testing import link_the_vr_videos_to_pcloud


def test_a_file_in_a_folder_kept_in_pcloud_has_that_folders_cloud_path_and_its_own_below_it(tmp_path: Path):
    places = CloudPlaces({tmp_path / "library": "/the library"})

    assert places.cloud_path_of(tmp_path / "library" / "videos" / "Video One.mp4") == "/the library/videos/Video One.mp4"


def test_a_file_in_no_folder_kept_in_pcloud_has_no_cloud_path_and_plays_from_where_it_is(tmp_path: Path):
    assert CloudPlaces({tmp_path / "library": "/the library"}).cloud_path_of(tmp_path / "elsewhere" / "video.mp4") is None


def test_a_folder_named_with_other_capitals_still_holds_the_file_whose_own_capitals_are_kept_since_windows_reads_both_alike(
        tmp_path: Path):
    places = CloudPlaces({tmp_path / "Library": "/the library"})

    assert places.cloud_path_of(tmp_path / "library" / "Video One.mp4") == "/the library/Video One.mp4"


def test_a_file_on_a_drive_kept_whole_in_pcloud_has_its_path_from_pclouds_top(tmp_path: Path):
    assert CloudPlaces({tmp_path: "/"}).cloud_path_of(tmp_path / "vr" / "video one.mp4") == "/vr/video one.mp4"


def test_a_cloud_path_leads_back_to_where_its_file_sits_on_this_computer(tmp_path: Path):
    places = CloudPlaces({tmp_path / "library": "/the library", tmp_path / "drive": "/"})

    assert [places.local_path_of("/the library/videos/video one.mp4"), places.local_path_of("/vr/video two.mp4")] == [
        tmp_path / "library" / "videos" / "video one.mp4", tmp_path / "drive" / "vr" / "video two.mp4"]


def test_a_cloud_path_in_no_folder_this_computer_keeps_leads_nowhere(tmp_path: Path):
    assert CloudPlaces({tmp_path / "library": "/the library"}).local_path_of("/elsewhere/video one.mp4") is None


def test_a_library_inside_a_pcloud_drive_folder_sits_in_pcloud_at_its_place_inside_that_folder(tmp_path: Path):
    drive = tmp_path / "pCloud Drive"

    assert library_in_pcloud(drive / "made up" / "library", pcloud_drives=[drive]) == "/made up/library"


def test_a_library_on_a_drive_of_its_own_sits_in_pcloud_at_its_place_below_that_drive_as_the_pc_keeps_it():
    assert library_in_pcloud(PureWindowsPath("C:/made up/library"), pcloud_drives=[]) == "/made up/library"


def test_unless_told_otherwise_a_library_is_looked_for_in_the_folder_pcloud_drive_shows_on_a_mac(computer):
    assert library_in_pcloud(computer.home / "pCloud Drive" / "made up" / "library") == "/made up/library"


def test_a_link_into_the_pcloud_drive_is_followed_without_looking_inside_the_drive(tmp_path, monkeypatch):
    link = tmp_path / "videos"
    looked_at: list[Path] = []

    def is_a_link(place):
        looked_at.append(Path(place))
        return Path(place) == link

    monkeypatch.setattr(os.path, "isjunction", is_a_link)
    monkeypatch.setattr(os.path, "islink", lambda place: False)
    monkeypatch.setattr(os, "readlink", lambda place: "P:/library/videos")

    assert where_its_links_lead(link / "flat", stop_at=[Path("P:/")]) == Path("P:/library/videos/flat")
    assert not [place for place in looked_at if place.drive == "P:"]


def test_the_folders_linked_from_inside_a_folder_are_named_however_deep_and_never_walked_into(tmp_path, monkeypatch):
    link_the_vr_videos_to_pcloud(tmp_path)
    (tmp_path / "pcloud/VR/flat").mkdir()
    (tmp_path / "items/originals/videos/2D").mkdir()
    listed: list[Path] = []
    scandir = os.scandir
    monkeypatch.setattr(os, "scandir", lambda place: listed.append(Path(place)) or scandir(place))

    linked = folders_linked_inside(tmp_path / "items")

    assert linked == [tmp_path / "items/originals/videos/VR"]
    assert listed == [tmp_path / place for place in (
        "items", "items/originals", "items/originals/videos", "items/originals/videos/2D")]


def test_a_folder_that_leads_to_the_drive_itself_is_the_one_on_it_and_is_never_listed(tmp_path, monkeypatch):
    link_the_vr_videos_to_pcloud(tmp_path)
    vr = tmp_path / "items/originals/videos/VR"
    monkeypatch.delattr(os, "scandir")

    assert on_the_pcloud_drive(vr, [tmp_path / "pcloud"]) == [vr]


def test_a_folder_linked_to_somewhere_off_the_drive_is_not_on_it(tmp_path):
    link_the_vr_videos_to_pcloud(tmp_path)

    assert on_the_pcloud_drive(tmp_path / "items", [tmp_path / "another drive"]) == []
