from __future__ import annotations

import subprocess
from contextlib import ExitStack
from pathlib import Path

import pytest

from app_support import testing, video_probe
from app_support.video_probe import (
    Geometry,
    duration_seconds,
    format_entries,
    geometry,
    stream_entries,
)

GEOMETRY = "stream=width,height:stream_tags=rotate"


@pytest.fixture
def answering():
    with ExitStack() as stack:
        yield lambda answers: stack.enter_context(testing.ffprobe_answering(answers))


def _commands(ffprobe) -> list[list[str]]:
    return [call.args[0] for call in ffprobe.call_args_list]


def test_ffprobe_runs_below_normal_priority_so_what_he_is_using_comes_first(answering):
    ffprobe = answering({"format=duration": "1.0"})

    duration_seconds(Path("example.mp4"))

    assert ffprobe.call_args.kwargs["creationflags"] & subprocess.BELOW_NORMAL_PRIORITY_CLASS
    assert ffprobe.call_args.kwargs["timeout"] == video_probe.A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S, (
        "a stalled cloud file is never waited on for good")


def test_a_probe_he_is_waiting_on_runs_at_normal_priority_so_a_busy_computer_cannot_hold_it_up(answering):
    ffprobe = answering({GEOMETRY: "1920,1080"})

    assert video_probe.WHILE_HE_WAITS.geometry(Path("example.mp4")) == Geometry(1920, 1080, 0)

    lowered = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.IDLE_PRIORITY_CLASS
    assert not ffprobe.call_args.kwargs["creationflags"] & lowered
    assert ffprobe.call_args.kwargs["timeout"] == video_probe.A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S


def test_the_containers_duration_is_read_in_seconds(answering):
    answering({"format=duration": "1434.877098"})

    assert duration_seconds(Path("x.mp4")) == pytest.approx(1434.877098, abs=5e-8)


def test_a_duration_ffprobe_cannot_read_is_unknown(answering):
    answering({"format=duration": "N/A"})

    assert duration_seconds(Path("x.mp4")) is None


def test_one_process_answers_width_height_and_rotation(answering):
    ffprobe = answering({GEOMETRY: "1080,1920,90"})

    assert geometry(Path("x.mp4")) == Geometry(1080, 1920, 90)
    assert len(_commands(ffprobe)) == 1
    assert "-select_streams" in _commands(ffprobe)[0]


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
    assert "-select_streams" not in _commands(ffprobe)[0]


def test_a_tag_holding_a_comma_is_read_as_written_never_wrapped_in_csv_quotation_marks(answering):
    ffprobe = answering({"format_tags=videoai": "Made with a, keeping b"})

    assert video_probe.format_tag(Path("x.mp4"), "videoai") == "Made with a, keeping b"
    command = _commands(ffprobe)[0]
    assert command[command.index("-of") + 1] == "default=noprint_wrappers=1:nokey=1"
    assert command.count("-of") == 1


def test_a_stream_entry_is_read_from_the_first_video_stream(answering):
    ffprobe = answering({"stream=r_frame_rate": "30000/1001"})

    assert stream_entries(Path("x.mp4"), "stream=r_frame_rate") == "30000/1001"
    assert _commands(ffprobe)[0][_commands(ffprobe)[0].index("-select_streams") + 1] == "v:0"


@pytest.mark.parametrize("error", [OSError("no ffprobe"), subprocess.TimeoutExpired("ffprobe", 60)])
def test_a_probe_that_cannot_run_or_never_answers_is_unknown(monkeypatch, error):
    def refuse(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(video_probe, "run_process_tree", refuse)

    assert duration_seconds(Path("cloud/scene one.mp4")) is None


@pytest.mark.parametrize("error", [OSError("no ffprobe"), subprocess.TimeoutExpired("ffprobe", 60)])
def test_a_caller_that_must_not_mistake_silence_for_an_unreadable_file_hears_no_answer(monkeypatch, error):
    def refuse(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(video_probe, "run_process_tree", refuse)

    with pytest.raises(video_probe.NoAnswer):
        video_probe.BEHIND_HIM.saying_no_answer().duration_seconds(Path("cloud/scene one.mp4"))
