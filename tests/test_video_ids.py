from __future__ import annotations

import json
import os
from pathlib import Path

from app_support import haglio_settings, video_ids
from app_support.pcloud import places
from app_support.video_ids import (
    carried_forward,
    id_of,
    key_in,
    key_of,
    named_by_id,
    path_key,
    record_of,
    reference_to,
    video_named_by,
    videos_by_id,
)


def _record(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")


def test_a_video_is_given_an_id_the_first_time_one_is_asked_for_and_the_same_one_after(tmp_path):
    record = tmp_path / "metadata" / "2D" / "scene one.json"
    _write(record, {"video": {"action": "alpha"}})

    given = id_of(record)

    assert given
    assert id_of(record) == given
    assert _record(record) == {"video": {"action": "alpha"}, "id": given}


def test_no_two_videos_are_given_the_same_id(tmp_path):
    assert id_of(tmp_path / "scene one.json") != id_of(tmp_path / "scene two.json")


def test_a_record_written_over_keeps_the_id_it_had(tmp_path):
    record = tmp_path / "scene one.json"
    given = id_of(record)

    assert carried_forward(_record(record), {"video": {"action": "beta"}}) == {
        "video": {"action": "beta"}, "id": given}
    assert carried_forward({}, {"video": {}}) == {"video": {}}


def test_each_id_is_found_at_the_video_its_record_mirrors_in_any_of_the_trees_asked(tmp_path):
    records, library, headset = tmp_path / "metadata", tmp_path / "videos", tmp_path / "vr drive"
    scene = library / "2D" / "scene one.mp4"
    far = headset / "far scene.mkv"
    for video in (scene, far):
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"")
    scene_id = id_of(records / "2D" / "scene one.json")
    far_id = id_of(records / "VR" / "far scene.json")
    id_of(records / "2D" / "gone.json")
    _write(records / "2D" / "never asked.json", {"video": {}})

    found = videos_by_id(((records, (library,)), (records / "VR", (headset,))))

    assert found == {scene_id: scene, far_id: far}


def _library(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"library_root": str(tmp_path / "library")}), encoding="utf-8")
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(settings))
    return tmp_path / "library"


def _video_in(library, name="scene one.mp4"):
    video = library / "videos" / "videos" / "2D" / name
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"")
    return video


def test_a_library_video_is_named_by_its_id_and_found_by_it_wherever_it_has_moved(
    tmp_path, monkeypatch,
):
    library = _library(tmp_path, monkeypatch)
    video = _video_in(library)

    reference = reference_to(video)
    moved = library / "videos" / "videos" / "elsewhere" / "scene one.mp4"
    for was, now in ((record_of(video), record_of(moved)), (video, moved)):
        now.parent.mkdir(parents=True, exist_ok=True)
        was.replace(now)

    assert reference == {"video_id": id_of(record_of(moved))}
    assert video_named_by(reference) == str(moved)


def test_a_video_outside_the_library_is_named_by_its_path(tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch)
    outside = tmp_path / "downloads" / "scene one.mp4"

    assert reference_to(outside) == {"video_path": str(outside)}
    assert video_named_by({"video_path": str(outside)}) == str(outside)
    assert video_named_by({"video_id": "no such id"}) is None
    assert video_named_by({}) is None


def test_a_saved_reference_by_path_to_a_library_video_is_moved_to_its_id_once(
    tmp_path, monkeypatch,
):
    video = _video_in(_library(tmp_path, monkeypatch))
    outside = tmp_path / "downloads" / "scene one.mp4"

    moved = named_by_id({"session_name": "demo", "video_path": str(video)})

    assert moved == {"session_name": "demo", "video_id": id_of(record_of(video))}
    assert named_by_id(moved) is None
    assert named_by_id({"video_path": str(outside)}) is None
    assert named_by_id({"session_name": "demo"}) is None


def test_without_trees_named_the_ids_are_looked_up_in_the_library_the_haglio_settings_name(
    tmp_path, monkeypatch,
):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"library_root": str(tmp_path / "library")}), encoding="utf-8")
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(settings))
    scene = tmp_path / "library" / "videos" / "videos" / "2D" / "scene one.mp4"
    scene.parent.mkdir(parents=True)
    scene.write_bytes(b"")

    record = record_of(scene)
    given = id_of(record)

    assert record == tmp_path / "library" / "videos" / "metadata" / "2D" / "scene one.json"
    assert videos_by_id() == {given: scene}
    assert record_of(tmp_path / "elsewhere" / "scene one.mp4") is None


def test_one_id_is_found_by_reading_records_only_until_the_one_that_carries_it(tmp_path, monkeypatch):
    records, library = tmp_path / "metadata", tmp_path / "videos"
    ids = []
    for number in range(5):
        video = library / "2D" / f"scene {number}.mp4"
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"")
        ids.append(id_of(records / "2D" / f"scene {number}.json"))
    read = []
    monkeypatch.setattr(video_ids, "read_json_or_empty", lambda path: read.append(path) or _record(path))
    monkeypatch.setattr(video_ids, "_library_trees", lambda: ((records, (library,)),))

    found = video_named_by({"video_id": ids[1]})

    assert found == str(library / "2D" / "scene 1.mp4")
    assert read == [records / "2D" / "scene 0.json", records / "2D" / "scene 1.json"]


def test_the_whole_map_lists_each_video_folder_once_rather_than_asking_after_each_video(tmp_path, monkeypatch):
    records, library = tmp_path / "metadata", tmp_path / "videos"
    for number in range(5):
        video = library / "2D" / f"scene {number}.mkv"
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"")
        id_of(records / "2D" / f"scene {number}.json")
    asked = []
    real_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: asked.append(path) or real_is_file(path))

    found = videos_by_id(((records, (tmp_path / "elsewhere", library)),))

    assert len(found) == 5
    assert asked == []


def test_once_the_settings_say_the_library_is_reorganized_a_videos_record_is_looked_up_in_its_metadata_tree(
    tmp_path, monkeypatch,
):
    library = tmp_path / "library"
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"library_root": str(library), "library_reorganized": True}), encoding="utf-8")
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(settings))
    filed = Path("originals/videos/2D/portrait/non_AI/full/other")

    assert record_of(library / "items" / filed / "scene one.mp4") ==         library / "metadata" / filed / "scene one.json"


def test_a_library_video_played_where_the_pcloud_drive_shows_it_has_the_record_its_library_place_has(
    tmp_path, monkeypatch,
):
    library = tmp_path / "library"
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"library_root": str(library), "library_reorganized": True}), encoding="utf-8")
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(settings))
    drive = tmp_path / "pcloud drive"
    monkeypatch.setattr(places, "where_pcloud_drive_shows_pcloud", lambda: (drive,))
    filed = Path("originals/videos/VR/fisheye_190/non_AI/full/other")
    shown = drive.joinpath(*library.parts[1:]) / "items" / filed / "scene one.mp4"

    assert record_of(shown) == library / "metadata" / filed / "scene one.json"


class TestTheKeyAVideosCountsAndSavedPlaceAreKeptUnder:
    def test_read_from_a_record_already_open_is_its_id(self):
        assert key_in({"id": "made-up-id"}, Path("C:/lib/videos/scene.mp4")) == "made-up-id"

    def test_read_from_a_record_with_no_id_is_the_videos_path(self):
        video = Path("C:/lib/videos/scene.mp4")

        assert key_in({}, video) == path_key(video)

    def test_read_from_the_record_of_a_video_a_model_made_is_its_path(self):
        video = Path("C:/lib/videos/videos/2D/AI/made up site/scene_topaz.mp4")

        assert key_in({"id": "made-up-id"}, video) == path_key(video)

    def test_is_the_id_a_library_videos_record_is_given(self, tmp_path, monkeypatch):
        video = _video_in(_library(tmp_path, monkeypatch))

        assert key_of(video, give_one=True) == id_of(record_of(video)) == key_of(video)

    def test_gives_no_record_an_id_unless_asked_to(self, tmp_path, monkeypatch):
        video = _video_in(_library(tmp_path, monkeypatch))

        key_of(video)

        assert not record_of(video).exists()

    def test_gives_no_record_to_a_video_no_longer_there(self, tmp_path, monkeypatch):
        video = _video_in(_library(tmp_path, monkeypatch))
        video.unlink()

        key_of(video, give_one=True)

        assert not record_of(video).exists()

    def test_of_a_video_a_model_made_is_its_path_whatever_its_record_holds(self, tmp_path, monkeypatch):
        made = _library(tmp_path, monkeypatch) / "videos" / "videos" / "2D" / "AI" / "made up site"
        made.mkdir(parents=True)
        with_id, without_id = made / "scene one_topaz.mp4", made / "scene two_topaz.mp4"
        for video in (with_id, without_id):
            video.write_bytes(b"")
        id_of(record_of(with_id))

        assert (key_of(with_id, give_one=True), key_of(without_id, give_one=True),
                record_of(without_id).exists()) == (path_key(with_id), path_key(without_id), False)

    def test_of_a_video_outside_the_library_is_its_path_as_every_app_spells_it(self, tmp_path, monkeypatch):
        _library(tmp_path, monkeypatch)
        outside = tmp_path / "Downloads" / " Scene One.mp4"

        assert key_of(outside, give_one=True) == path_key(outside) == os.path.normcase(str(outside))
