from __future__ import annotations

from pathlib import Path

import pytest

from app_support import flick_sound
from app_support.video_probe import Prober

FLICK = "items/enhanced/flicks/2D/portrait/AI/origenerator/a_workflow/flick one_topaz.mp4"
ITS_SOUND = "audio/non_trash/flicks/2D/portrait/AI/origenerator/a_workflow/flick one.mp3"


class _Ran:
    def __init__(self):
        self.asked: list[list[str]] = []

    def __call__(self, command: list[str]) -> None:
        self.asked.append(command)
        Path(command[-1]).write_bytes(b"written by ffmpeg")


def _probed(audio: bytes) -> Prober:
    class Answering(Prober):
        def run(self, command):
            return audio

    return Answering(0)


def _a_flick(tmp_path) -> Path:
    flick = tmp_path / FLICK
    flick.parent.mkdir(parents=True)
    flick.write_bytes(b"flick")
    return flick


def test_a_flick_with_sound_has_it_saved_as_an_mp3_where_the_library_keeps_a_flicks_sound(tmp_path):
    flick, ran = _a_flick(tmp_path), _Ran()

    flick_sound.save_the_sound_it_lacks(flick, run=ran, prober=_probed(b"audio\n"))

    sound = tmp_path / ITS_SOUND
    assert sound.read_bytes() == b"written by ffmpeg"
    assert [asked[-3:] for asked in ran.asked] == [["-f", "mp3", str(sound.with_name("flick one.partial.mp3"))]]
    assert not sound.with_name("flick one.partial.mp3").exists()


def test_a_flick_with_no_sound_has_none_saved(tmp_path):
    flick, ran = _a_flick(tmp_path), _Ran()

    flick_sound.save_the_sound_it_lacks(flick, run=ran, prober=_probed(b""))

    assert ran.asked == []


def test_a_sound_already_saved_is_left_as_it_is(tmp_path):
    flick, ran = _a_flick(tmp_path), _Ran()
    sound = tmp_path / ITS_SOUND
    sound.parent.mkdir(parents=True)
    sound.write_bytes(b"saved before")

    flick_sound.save_the_sound_it_lacks(flick, run=ran, prober=_probed(b"audio\n"))

    assert ran.asked == []
    assert sound.read_bytes() == b"saved before"


def test_a_video_filed_outside_the_library_has_no_sound_saved(tmp_path):
    ran = _Ran()

    flick_sound.save_the_sound_it_lacks(tmp_path / "elsewhere.mp4", run=ran, prober=_probed(b"audio\n"))

    assert ran.asked == []


def test_a_save_that_fails_leaves_no_half_written_sound(tmp_path):
    flick = _a_flick(tmp_path)

    def failing(command: list[str]) -> None:
        Path(command[-1]).write_bytes(b"half")
        raise OSError("ffmpeg could not run")

    with pytest.raises(OSError, match="ffmpeg could not run"):
        flick_sound.save_the_sound_it_lacks(flick, run=failing, prober=_probed(b"audio\n"))

    assert not (tmp_path / ITS_SOUND).exists()
    assert not (tmp_path / ITS_SOUND).with_name("flick one.partial.mp3").exists()
