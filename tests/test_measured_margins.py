from __future__ import annotations

import json
import os
from pathlib import Path

from app_support import measured_margins
from app_support.black_margins import ShownPart
from app_support.json_store import read_json
from app_support.measured_margins import RECORD_ENV, MeasuredMargins, measured_margins_in, record_in
from app_support.video_ids import path_key

PILLARBOXED = ShownPart(1440, 1080, 240, 0)


class _Measures:
    def __init__(self, shown: ShownPart | None = PILLARBOXED) -> None:
        self.shown = shown
        self.measured: list[Path] = []

    def __call__(self, video: Path) -> ShownPart | None:
        self.measured.append(video)
        return self.shown


def _video(tmp_path: Path, name: str = "scene.mp4", size: int = 10) -> Path:
    video = tmp_path / name
    video.write_bytes(b"x" * size)
    return video


def _margins(tmp_path: Path, measure=None) -> MeasuredMargins:
    return MeasuredMargins(tmp_path / "record.json", measure=measure or _Measures(), key_of=path_key)


def test_a_video_never_measured_is_not_known(tmp_path):
    assert _margins(tmp_path).known(_video(tmp_path)) == (False, None)


def test_a_measured_video_is_known_to_every_app_that_reads_the_record(tmp_path):
    video = _video(tmp_path)

    assert _margins(tmp_path).measure(video) == PILLARBOXED
    assert _margins(tmp_path).known(video) == (True, PILLARBOXED)


def test_a_video_with_no_margins_is_known_to_have_none(tmp_path):
    video = _video(tmp_path)
    _margins(tmp_path, _Measures(None)).measure(video)

    assert _margins(tmp_path).known(video) == (True, None)


def test_a_video_changed_since_it_was_measured_is_not_known(tmp_path):
    video = _video(tmp_path)
    _margins(tmp_path).measure(video)

    _video(tmp_path, size=20)

    assert _margins(tmp_path).known(video) == (False, None)


def test_a_video_redated_since_it_was_measured_is_not_known(tmp_path):
    video = _video(tmp_path)
    _margins(tmp_path).measure(video)

    os.utime(video, ns=(1, 1))

    assert _margins(tmp_path).known(video) == (False, None)


def test_a_video_gone_from_disk_is_never_measured(tmp_path):
    measures = _Measures()

    assert _margins(tmp_path, measures).measure(tmp_path / "gone.mp4") is None
    assert measures.measured == []
    assert not _margins(tmp_path).on_disk(tmp_path / "gone.mp4")


def test_a_record_that_cannot_be_read_counts_as_nothing_measured(tmp_path):
    video = _video(tmp_path)
    (tmp_path / "record.json").write_text("{not json", encoding="utf-8")

    assert _margins(tmp_path).known(video) == (False, None)


def test_a_record_written_keeps_what_another_app_wrote_meanwhile(tmp_path):
    first, second = _video(tmp_path, "one.mp4"), _video(tmp_path, "two.mp4")
    one_app, another = _margins(tmp_path), _margins(tmp_path)

    another.measure(first)
    one_app.measure(second)

    assert _margins(tmp_path).known(first) == (True, PILLARBOXED)
    assert _margins(tmp_path).known(second) == (True, PILLARBOXED)


def test_the_record_lives_in_the_librarys_app_data_for_funestra(tmp_path, monkeypatch):
    monkeypatch.delenv(RECORD_ENV, raising=False)
    margins = measured_margins_in(tmp_path, measure=_Measures())

    margins.measure(_video(tmp_path))

    assert (tmp_path / "app_data" / "funestra" / "black_margins.json").is_file()


def test_a_test_run_that_names_a_record_of_its_own_leaves_the_librarys_record_alone(tmp_path, monkeypatch):
    the_runs_own = tmp_path / "the_run" / "black_margins.json"
    monkeypatch.setenv(RECORD_ENV, str(the_runs_own))

    measured_margins_in(tmp_path / "library", measure=_Measures()).measure(_video(tmp_path))

    assert record_in(tmp_path / "library") == the_runs_own
    assert the_runs_own.is_file()
    assert not (tmp_path / "library" / "app_data").exists()


def test_each_video_measured_keeps_its_measurement_under_its_key_and_the_files_stamp(tmp_path):
    video = _video(tmp_path)
    _margins(tmp_path).measure(video)

    written = json.loads((tmp_path / "record.json").read_text(encoding="utf-8"))
    stat = video.stat()
    assert written == {path_key(video): {f"{stat.st_size} {stat.st_mtime_ns}": list(PILLARBOXED)}}


def _in(tmp_path: Path, folder: str) -> Path:
    (tmp_path / folder).mkdir(exist_ok=True)
    return tmp_path / folder


def test_a_video_the_gallery_has_is_known_wherever_its_item_moves_it(tmp_path):
    video = _video(_in(tmp_path, "was"))
    item_of = {video: "item-1"}
    MeasuredMargins(tmp_path / "record.json", measure=_Measures(), key_of=item_of.get).measure(video)
    moved = video.rename(_in(tmp_path, "now") / video.name)
    item_of = {moved: "item-1"}

    assert MeasuredMargins(tmp_path / "record.json", measure=_Measures(), key_of=item_of.get).known(moved) == (
        True, PILLARBOXED)


def test_each_file_of_one_item_keeps_a_measurement_of_its_own(tmp_path):
    original, enhanced = _video(tmp_path, "one.mp4", 10), _video(tmp_path, "one_topaz.mp4", 20)
    margins = MeasuredMargins(tmp_path / "record.json", measure=_Measures(),
                              key_of=lambda video: "item-1")
    margins.measure(original)
    margins.measure(enhanced)

    assert [_margins_keyed_by_item(tmp_path).known(video) for video in (original, enhanced)] == [
        (True, PILLARBOXED)] * 2


def test_a_measurement_kept_the_old_way_under_the_same_key_gives_way_to_a_new_one(tmp_path):
    video = _video(tmp_path)
    (tmp_path / "record.json").write_text(json.dumps({path_key(video): {"stamp": [1, 2], "shown_part": None}}),
                                          encoding="utf-8")
    _margins(tmp_path).measure(video)

    stat = video.stat()
    assert json.loads((tmp_path / "record.json").read_text(encoding="utf-8")) == {
        path_key(video): {f"{stat.st_size} {stat.st_mtime_ns}": list(PILLARBOXED)}}


def _margins_keyed_by_item(tmp_path: Path) -> MeasuredMargins:
    return MeasuredMargins(tmp_path / "record.json", measure=_Measures(), key_of=lambda video: "item-1")


def test_the_record_is_read_once_however_many_videos_are_asked_about_until_it_is_written_again(tmp_path, monkeypatch):
    videos = [_video(tmp_path, f"scene {n}.mp4") for n in range(5)]
    for video in videos[:4]:
        _margins(tmp_path).measure(video)
    record = tmp_path / "record.json"
    os.utime(record, ns=(1, 1))
    margins = _margins(tmp_path)
    reads = []
    monkeypatch.setattr(measured_margins, "read_json", lambda path: reads.append(path) or read_json(path))

    asked = [margins.known(video) for _ in range(3) for video in videos]
    _margins(tmp_path).measure(videos[4])

    assert asked == [*[(True, PILLARBOXED)] * 4, (False, None)] * 3
    assert reads == [record]
    assert margins.known(videos[4]) == (True, PILLARBOXED)


def test_a_record_another_app_is_busy_with_leaves_what_was_last_read_standing(tmp_path, monkeypatch):
    video = _video(tmp_path)
    margins = _margins(tmp_path)
    margins.measure(video)
    margins.known(video)

    def busy(path: Path) -> dict:
        raise PermissionError(path)

    monkeypatch.setattr(measured_margins, "read_json", busy)
    os.utime(tmp_path / "record.json", ns=(1, 1))

    assert margins.known(video) == (True, PILLARBOXED)
