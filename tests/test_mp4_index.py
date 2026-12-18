from __future__ import annotations

import subprocess
from pathlib import Path

from app_support import mp4_index, topaz
from app_support.video_names import is_partial


def _box(kind: bytes, payload: bytes = b"") -> bytes:
    return (8 + len(payload)).to_bytes(4, "big") + kind + payload


FRAGMENTED = (_box(b"ftyp") + _box(b"moov") + _box(b"moof") + _box(b"mdat", b"frames one")
              + _box(b"moof") + _box(b"mdat", b"frames two"))
INDEX_IN_FRONT = _box(b"ftyp") + _box(b"moov", b"the index") + _box(b"mdat", b"frames one and two")


class FakeFfmpeg:
    def __init__(self, writes: bytes = INDEX_IN_FRONT, exit_code: int = 0) -> None:
        self.writes = writes
        self.returncode = exit_code
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, argv: list[str], **kwargs) -> subprocess.CompletedProcess:
        self.calls.append((argv, kwargs))
        Path(argv[-1]).write_bytes(self.writes)
        return subprocess.CompletedProcess(argv, self.returncode, stdout="", stderr="it went wrong")


def test_a_fragmented_video_is_rewritten_with_its_index_in_front(tmp_path):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)

    mp4_index.put_the_index_in_front(video, run=FakeFfmpeg())

    assert video.read_bytes() == INDEX_IN_FRONT


def test_a_video_whose_index_is_already_in_front_is_left_alone(tmp_path):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(INDEX_IN_FRONT)
    ffmpeg = FakeFfmpeg()

    mp4_index.put_the_index_in_front(video, run=ffmpeg)

    assert (ffmpeg.calls, video.read_bytes()) == ([], INDEX_IN_FRONT)


def test_a_file_that_is_no_mp4_is_left_alone(tmp_path):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(b"upscaled")
    ffmpeg = FakeFfmpeg()

    mp4_index.put_the_index_in_front(video, run=ffmpeg)

    assert (ffmpeg.calls, video.read_bytes()) == ([], b"upscaled")


def test_the_rewrite_copies_every_stream_but_data_without_compressing_again(tmp_path):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)
    ffmpeg = FakeFfmpeg()

    mp4_index.put_the_index_in_front(video, run=ffmpeg)

    (argv, _kwargs), = ffmpeg.calls
    copy = Path(argv[-1])
    assert argv[:-1] == [
        topaz.ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(video),
        "-map", "0", "-map", "-0:d", "-c", "copy", "-map_metadata", "0",
        "-movflags", "+faststart+use_metadata_tags+write_colr", "-tag:v", "hvc1", "-f", "mp4",
    ]
    assert copy.parent == video.parent
    assert is_partial(copy.name)
    assert copy != video


def test_the_rewrite_runs_hidden_and_has_a_time_limit(tmp_path):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)
    ffmpeg = FakeFfmpeg()

    mp4_index.put_the_index_in_front(video, run=ffmpeg)

    (_argv, kwargs), = ffmpeg.calls
    assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert kwargs["timeout"] > 0


def test_when_ffmpeg_fails_the_fragmented_video_is_kept_and_a_warning_logged(tmp_path, caplog):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)

    mp4_index.put_the_index_in_front(video, run=FakeFfmpeg(exit_code=1))

    assert video.read_bytes() == FRAGMENTED
    assert [path.name for path in tmp_path.iterdir()] == [video.name]
    assert "it went wrong" in caplog.text
    assert caplog.records[-1].levelname == "WARNING"


def test_when_the_rewrite_is_still_fragmented_the_video_is_kept_as_it_was(tmp_path, caplog):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)

    mp4_index.put_the_index_in_front(video, run=FakeFfmpeg(writes=FRAGMENTED + _box(b"free")))

    assert video.read_bytes() == FRAGMENTED
    assert [path.name for path in tmp_path.iterdir()] == [video.name]
    assert caplog.records[-1].levelname == "WARNING"


def test_when_the_rewrite_runs_out_of_time_the_video_is_kept_as_it_was(tmp_path, caplog):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)

    def runs_out_of_time(argv, **kwargs):
        Path(argv[-1]).write_bytes(b"half")
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    mp4_index.put_the_index_in_front(video, run=runs_out_of_time)

    assert video.read_bytes() == FRAGMENTED
    assert [path.name for path in tmp_path.iterdir()] == [video.name]
    assert caplog.records[-1].levelname == "WARNING"


def test_when_ffmpeg_cannot_start_the_video_is_kept_as_it_was(tmp_path, caplog):
    video = tmp_path / "video one.partial.ab12"
    video.write_bytes(FRAGMENTED)

    def cannot_start(argv, **kwargs):
        raise FileNotFoundError(argv[0])

    mp4_index.put_the_index_in_front(video, run=cannot_start)

    assert video.read_bytes() == FRAGMENTED
    assert caplog.records[-1].levelname == "WARNING"
