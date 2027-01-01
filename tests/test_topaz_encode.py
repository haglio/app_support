from __future__ import annotations

import subprocess
from pathlib import Path

from app_support import topaz
from app_support.testing import no_wait_for_a_held_file
from app_support.topaz_encode import Encoded, Outcome, encode
from app_support.video_names import partial_path

_EXAMPLE = topaz.Settings(name="example", version="v000", filter_complex="the-filter", videoai_tag="the-tag")


class _Encode:
    _handle = 0

    def __init__(self, writes: bytes | None = b"enhanced", exit_code: int | None = 0, says: bytes = b"",
                 runs_for: int = 0, reports: tuple[bytes, ...] = ()) -> None:
        self._reports = list(reports)
        self._writes, self._exit_code, self._says, self._runs_for = writes, exit_code, says, runs_for
        self.argv: list[str] = []
        self.kwargs: dict = {}
        self.waited_for: list[float | None] = []
        self.ended = False

    def __call__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        kwargs["stderr"].write(self._says)
        kwargs["stderr"].flush()
        if self._writes is not None:
            Path(argv[-1]).write_bytes(self._writes)
        return self

    def wait(self, timeout=None):
        self.waited_for.append(timeout)
        if self._reports:
            self.kwargs["stdout"].write(self._reports.pop(0))
            self.kwargs["stdout"].flush()
        if self.ended:
            return -9
        if self._exit_code is None or len(self.waited_for) <= self._runs_for:
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        return self._exit_code

    def kill(self):
        self.ended = True


class _Ticks:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1
        return self.now


def _places(tmp_path: Path) -> tuple[Path, Path, Path]:
    original = tmp_path / "originals" / "video one.mp4"
    original.parent.mkdir()
    original.write_bytes(b"original")
    unfinished = tmp_path / "unfinished"
    unfinished.mkdir()
    out = tmp_path / "enhanced" / "video one_topaz.mp4"
    out.parent.mkdir()
    return original, partial_path(unfinished, "video one"), out


def _encoded(tmp_path: Path, child: _Encode, **how) -> tuple[Encoded, Path, Path]:
    original, partial, out = _places(tmp_path)
    return encode(original, partial, out, _EXAMPLE, popen=child, **how), partial, out


def test_an_encode_puts_the_enhanced_video_in_its_place_and_leaves_nothing_unfinished(tmp_path):
    made, partial, out = _encoded(tmp_path, _Encode())

    assert made == Encoded(Outcome.MADE)
    assert out.read_bytes() == b"enhanced"
    assert list(partial.parent.iterdir()) == []


def test_it_runs_topaz_on_the_original_into_the_partial_the_caller_named(tmp_path):
    child = _Encode()
    original, partial, out = _places(tmp_path)

    encode(original, partial, out, _EXAMPLE, popen=child)

    assert child.argv == topaz.command(original, partial, _EXAMPLE)
    assert child.kwargs["env"]["TVAI_MODEL_DIR"] == str(topaz.model_folder())


def test_it_runs_with_no_window_below_normal_priority(tmp_path):
    child = _Encode()

    _encoded(tmp_path, child)

    assert child.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert child.kwargs["creationflags"] & subprocess.BELOW_NORMAL_PRIORITY_CLASS


def test_an_encode_ffmpeg_refused_fails_with_the_last_of_what_ffmpeg_said(tmp_path):
    said = b"".join(f"line {number}\n".encode() for number in range(40)) + b"Error: the last word\r\n"

    failed, partial, out = _encoded(tmp_path, _Encode(exit_code=1, says=said))

    assert failed.outcome is Outcome.FAILED
    assert failed.ffmpeg_said.splitlines()[-1] == "Error: the last word"
    assert "line 0" not in failed.ffmpeg_said.splitlines()
    assert (out.exists(), list(partial.parent.iterdir())) == (False, [])


def test_an_encode_that_wrote_an_empty_file_fails(tmp_path):
    failed, partial, out = _encoded(tmp_path, _Encode(writes=b""))

    assert failed.outcome is Outcome.FAILED
    assert (out.exists(), list(partial.parent.iterdir())) == (False, [])


def test_an_encode_that_wrote_no_file_fails(tmp_path):
    failed, _partial, out = _encoded(tmp_path, _Encode(writes=None))

    assert (failed.outcome, out.exists()) == (Outcome.FAILED, False)


def test_with_nothing_to_stop_it_the_encode_is_waited_for_in_one_wait_never_on_a_clock(tmp_path):
    child = _Encode()

    _encoded(tmp_path, child)

    assert child.waited_for == [None]


def test_an_encode_that_outruns_its_time_is_ended(tmp_path):
    child = _Encode(exit_code=None)

    ran_out, partial, out = _encoded(tmp_path, child, timeout=60, clock=_Ticks())

    assert ran_out.outcome is Outcome.OUT_OF_TIME
    assert child.ended
    assert child.waited_for[0] == 60
    assert (out.exists(), list(partial.parent.iterdir())) == (False, [])


def test_an_encode_the_caller_asks_to_stop_is_ended(tmp_path):
    child = _Encode(runs_for=3)
    asked = iter([False, False, True])

    stopped, partial, out = _encoded(tmp_path, child, should_stop=lambda: next(asked))

    assert stopped.outcome is Outcome.STOPPED
    assert child.ended
    assert (out.exists(), list(partial.parent.iterdir())) == (False, [])


def test_an_encode_nobody_asks_to_stop_runs_to_its_end_while_it_is_asked(tmp_path):
    child = _Encode(runs_for=2)

    made, _partial, _out = _encoded(tmp_path, child, should_stop=lambda: False)

    assert made == Encoded(Outcome.MADE)
    assert len(child.waited_for) == 3


def test_an_encode_says_how_many_seconds_it_has_written_as_it_goes(tmp_path):
    written = []
    child = _Encode(runs_for=2, reports=(b"out_time_us=1500000\n", b"out_time_us=4000000\n"))

    made, partial, _out = _encoded(tmp_path, child, progress=written.append)

    assert made == Encoded(Outcome.MADE)
    assert written == [1.5, 4.0]
    assert child.argv[1:3] == ["-progress", "pipe:1"]
    assert list(partial.parent.iterdir()) == []


def test_an_encode_that_says_how_far_it_is_can_still_be_stopped(tmp_path):
    asked = iter([False, False, True])

    stopped, _partial, _out = _encoded(tmp_path, _Encode(exit_code=None), progress=lambda _seconds: None,
                                       should_stop=lambda: next(asked))

    assert stopped.outcome is Outcome.STOPPED


def test_an_enhanced_video_that_cannot_be_put_in_place_fails_and_the_older_one_stays(tmp_path):
    original, partial, out = _places(tmp_path)
    out.mkdir()

    with no_wait_for_a_held_file():
        failed = encode(original, partial, out, _EXAMPLE, popen=_Encode())

    assert failed.outcome is Outcome.FAILED
    assert list(partial.parent.iterdir()) == []


def test_an_encode_that_may_be_stopped_still_ends_when_it_outruns_its_time(tmp_path):
    child = _Encode(exit_code=None)

    ran_out, _partial, _out = _encoded(tmp_path, child, timeout=3, should_stop=lambda: False, clock=_Ticks())

    assert ran_out.outcome is Outcome.OUT_OF_TIME
    assert child.ended
