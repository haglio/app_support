from __future__ import annotations

from app_support import ffmpeg_progress


def test_the_seconds_written_are_the_last_ones_ffmpeg_reported(tmp_path):
    told = tmp_path / "told"
    told.write_bytes(b"frame=8\nout_time_us=500000\nprogress=continue\n"
                     b"frame=40\nout_time_us=2500000\nprogress=continue\n")

    assert ffmpeg_progress.seconds_written(told) == 2.5


def test_an_encode_that_has_written_nothing_yet_has_no_seconds(tmp_path):
    told = tmp_path / "told"
    told.write_bytes(b"frame=0\nout_time_us=N/A\nprogress=continue\n")

    assert ffmpeg_progress.seconds_written(told) is None


def test_a_long_encodes_reports_are_read_from_their_end_alone(tmp_path):
    told = tmp_path / "told"
    told.write_bytes(b"out_time_us=1000000\n" + b"frame=40\n" * 5000 + b"progress=continue\n")

    assert ffmpeg_progress.seconds_written(told) is None, (
        "an hour of reports is read again every second of the encode")


def test_a_report_read_as_it_arrives_says_its_seconds_line_by_line():
    lines = ["frame=8", "out_time_us=N/A", "out_time_us=1500000", "out_time=00:00:01.500000", "progress=end"]

    assert [ffmpeg_progress.seconds_in(line) for line in lines] == [None, None, 1.5, None, None]
