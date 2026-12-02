from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app_support import video_probe
from app_support.video_probe import (
    Geometry,
    duration_seconds,
    format_entries,
    geometry,
    stream_entries,
)

GEOMETRY = "stream=width,height:stream_tags=rotate"


class _Ffprobe:
    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.commands: list[list[str]] = []
        self.kwargs: list[dict] = []

    def __call__(self, command, *, timeout, **kwargs):
        assert timeout == video_probe.A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S, "a stalled cloud file is never waited on for good"
        self.commands.append(command)
        self.kwargs.append(kwargs)
        said = self.answers.get(command[command.index("-show_entries") + 1], "")
        return subprocess.CompletedProcess(command, 0, (said + "\n").encode(), b"")


@pytest.fixture
def answering(monkeypatch):
    def install(answers: dict[str, str]) -> _Ffprobe:
        ffprobe = _Ffprobe(answers)
        monkeypatch.setattr(video_probe, "run_process_tree", ffprobe)
        return ffprobe
    return install


def test_ffprobe_runs_below_normal_priority_so_what_he_is_using_comes_first(answering):
    ffprobe = answering({"format=duration": "1.0"})

    duration_seconds(Path("example.mp4"))

    assert ffprobe.kwargs[0]["creationflags"] & subprocess.BELOW_NORMAL_PRIORITY_CLASS


def test_the_containers_duration_is_read_in_seconds(answering):
    answering({"format=duration": "1434.877098"})

    assert duration_seconds(Path("x.mp4")) == pytest.approx(1434.877098, abs=5e-8)


def test_a_duration_ffprobe_cannot_read_is_unknown(answering):
    answering({"format=duration": "N/A"})

    assert duration_seconds(Path("x.mp4")) is None


def test_one_process_answers_width_height_and_rotation(answering):
    ffprobe = answering({GEOMETRY: "1080,1920,90"})

    assert geometry(Path("x.mp4")) == Geometry(1080, 1920, 90)
    assert len(ffprobe.commands) == 1
    assert "-select_streams" in ffprobe.commands[0]


def test_a_video_with_no_rotate_tag_is_unrotated(answering):
    answering({GEOMETRY: "1920,1080"})

    assert geometry(Path("x.mp4")) == Geometry(1920, 1080, 0)


def test_an_unreadable_rotate_tag_is_no_rotation_not_no_answer(answering):
    answering({GEOMETRY: "1920,1080,N/A"})

    assert geometry(Path("x.mp4")) == Geometry(1920, 1080, 0)


@pytest.mark.parametrize("said", ["", "N/A", "1920"])
def test_a_size_ffprobe_cannot_read_is_unknown(answering, said):
    answering({GEOMETRY: said})

    assert geometry(Path("x.mp4")) is None


def test_a_format_entry_is_read_from_the_whole_file_not_one_stream(answering):
    ffprobe = answering({"format_tags=videoai": "Enhanced"})

    assert format_entries(Path("x.mp4"), "format_tags=videoai") == "Enhanced"
    assert "-select_streams" not in ffprobe.commands[0]


def test_a_stream_entry_is_read_from_the_first_video_stream(answering):
    ffprobe = answering({"stream=r_frame_rate": "30000/1001"})

    assert stream_entries(Path("x.mp4"), "stream=r_frame_rate") == "30000/1001"
    assert ffprobe.commands[0][ffprobe.commands[0].index("-select_streams") + 1] == "v:0"


@pytest.mark.parametrize("error", [OSError("no ffprobe"), subprocess.TimeoutExpired("ffprobe", 60)])
def test_a_probe_that_cannot_run_or_never_answers_is_unknown(monkeypatch, error):
    def refuse(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(video_probe, "run_process_tree", refuse)

    assert duration_seconds(Path("cloud/scene one.mp4")) is None
