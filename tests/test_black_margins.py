from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app_support import black_margins, video_probe
from app_support.black_margins import (
    SHOWN_PART_AT_LEAST,
    ShownPart,
    lit_corners,
    shown_part_inside,
    shown_part_of,
)


def _lines(rows: list[int], columns: list[int]) -> bytes:
    return bytes(rows) + bytes(columns)


def _pillarboxed(width: int = 64, height: int = 36, bar: int = 8, black: int = 16) -> bytes:
    return _lines([120] * height, [black] * bar + [120] * (width - 2 * bar) + [black] * bar)


class TestLitCorners:
    def test_the_black_margins_either_side_are_left_outside(self):
        assert lit_corners([_pillarboxed()], 64, 36) == (8, 0, 56, 36)

    def test_a_line_as_dark_as_ffmpegs_old_limit_counts_as_black(self):
        assert lit_corners([_pillarboxed(black=24)], 64, 36) == (8, 0, 56, 36)

    def test_a_line_lit_in_any_frame_is_shown(self):
        dark = _lines([16] * 36, [16] * 64)

        assert lit_corners([dark, _pillarboxed(), dark], 64, 36) == (8, 0, 56, 36)

    def test_frames_that_are_black_throughout_measure_nothing(self):
        assert lit_corners([_lines([16] * 36, [16] * 64)], 64, 36) is None

    def test_no_frames_measure_nothing(self):
        assert lit_corners([], 64, 36) is None

    def test_a_frame_cut_short_is_not_read(self):
        assert lit_corners([_pillarboxed()[:50]], 64, 36) is None


class TestShownPartInside:
    def _corners(self, width: int, height: int, x: int = 0, y: int = 0) -> tuple[int, int, int, int]:
        return x, y, x + width, y + height

    def test_finds_the_shown_part_inside_a_pillarboxed_frame(self):
        assert shown_part_inside([self._corners(1440, 1080, x=240)], 1920, 1080) == ShownPart(1440, 1080, 240, 0)

    def test_a_frame_with_no_margins_is_left_alone(self):
        assert shown_part_inside([self._corners(1920, 1080)], 1920, 1080) is None

    def test_the_widest_reading_wins(self):
        dark = self._corners(600, 400, x=660, y=340)
        lit = self._corners(1440, 1080, x=240)

        assert shown_part_inside([dark, lit, dark], 1920, 1080) == ShownPart(1440, 1080, 240, 0), (
            "a dark moment can only make margins appear that are not there")

    def test_a_video_that_reads_as_nearly_all_black_is_left_alone(self):
        sliver = int(1080 * SHOWN_PART_AT_LEAST) - 20

        assert shown_part_inside([self._corners(1920, sliver, y=(1080 - sliver) // 2)], 1920, 1080) is None

    def test_nothing_measured_means_no_margins(self):
        assert shown_part_inside([None, None], 1920, 1080) is None

    def test_the_shown_part_is_even_on_every_side(self):
        shown = shown_part_inside([self._corners(1437, 1077, x=241, y=1)], 1920, 1080)

        assert shown is not None
        assert not any(value % 2 for value in shown)

    def test_an_odd_shown_part_is_rounded_outward(self):
        width, height, left, upper = shown_part_inside([self._corners(1436, 1076, x=241, y=1)], 1920, 1080)

        outward = "rounding inward would make it the tightest reading, not the widest"
        assert left <= 241, outward
        assert upper <= 1, outward
        assert left + width >= 241 + 1436, outward
        assert upper + height >= 1 + 1076, outward

    def test_mpv_and_ffmpeg_read_the_shown_part_the_same_way(self):
        shown = ShownPart(1440, 1080, 240, 0)

        assert shown.as_mpv_crop == "1440x1080+240+0"
        assert shown.as_ffmpeg_crop == "crop=1440:1080:240:0"


class _Ran:
    def __init__(self, *, geometry: str = "64,36", seconds: str = "100.0", frames: bytes = b"") -> None:
        self.answers = {"stream=width,height:stream_tags=rotate": geometry, "format=duration": seconds}
        self.frames = frames
        self.commands: list[list[str]] = []
        self.kwargs: list[dict] = []

    def __call__(self, command, *, timeout, **kwargs):
        assert timeout == video_probe.A_STALLED_CLOUD_FILE_IS_WAITED_FOR_S
        self.commands.append(command)
        self.kwargs.append(kwargs)
        if command[0] == "ffprobe":
            said = (self.answers[command[command.index("-show_entries") + 1]] + "\n").encode()
        else:
            said = self.frames
        return subprocess.CompletedProcess(command, 0, said, b"")

    @property
    def measured(self) -> list[list[str]]:
        return [command for command in self.commands if command[0] == "ffmpeg"]


@pytest.fixture
def running(monkeypatch):
    def install(ran: _Ran) -> _Ran:
        monkeypatch.setattr(video_probe, "run_process_tree", ran)
        return ran
    return install


class TestShownPartOf:
    def test_a_pillarboxed_video_is_measured_at_every_probe_point(self, running):
        ran = running(_Ran(frames=_pillarboxed() * 8))

        assert shown_part_of(Path("scene.mp4")) == ShownPart(48, 36, 8, 0)
        starts = [command[command.index("-ss") + 1] for command in ran.measured]
        assert starts == ["20.000", "50.000", "80.000"]

    def test_ffmpeg_hands_back_one_line_of_rows_and_columns_a_frame(self, running):
        ran = running(_Ran())

        shown_part_of(Path("scene.mp4"))

        command = ran.measured[0]
        assert command[command.index("-t") + 1] == str(black_margins.PROBE_SECONDS)
        assert "scale=1:36:flags=area" in command[command.index("-filter_complex") + 1]
        assert "scale=64:1:flags=area" in command[command.index("-filter_complex") + 1]

    def test_every_child_runs_below_normal_priority(self, running):
        ran = running(_Ran())

        shown_part_of(Path("scene.mp4"))

        assert all(kwargs["creationflags"] & subprocess.BELOW_NORMAL_PRIORITY_CLASS for kwargs in ran.kwargs), (
            "whatever he is doing comes first")

    def test_a_video_ffprobe_cannot_read_has_no_margins(self, running):
        running(_Ran(geometry="N/A"))

        assert shown_part_of(Path("gone.mp4")) is None

    def test_a_video_with_no_length_has_no_margins(self, running):
        running(_Ran(seconds="N/A"))

        assert shown_part_of(Path("still.png")) is None

    def test_a_rotated_video_is_left_alone(self, running):
        ran = running(_Ran(geometry="64,36,90", frames=_pillarboxed() * 8))

        assert shown_part_of(Path("phone.mp4")) is None, "its margins would be measured on the frame as stored, not as shown"
        assert ran.measured == []

    @pytest.mark.parametrize("error", [OSError("no ffmpeg"), subprocess.TimeoutExpired("ffprobe", 1)])
    def test_a_child_that_cannot_run_or_never_answers_measures_nothing(self, monkeypatch, error):
        def refuse(*_args, **_kwargs):
            raise error

        monkeypatch.setattr(video_probe, "run_process_tree", refuse)

        assert shown_part_of(Path("scene.mp4")) is None


    def test_a_video_that_gives_no_answer_is_said_so_to_a_prober_that_asks(self, running):
        def stalled(command, *, timeout, **_kwargs):
            raise subprocess.TimeoutExpired(command, timeout)

        running(stalled)

        with pytest.raises(video_probe.NoAnswer):
            shown_part_of(Path("stalled.mp4"), prober=video_probe.BEHIND_HIM.saying_no_answer())
