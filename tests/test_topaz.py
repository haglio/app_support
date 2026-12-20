from __future__ import annotations

import hashlib
import json
import subprocess
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import pytest

from app_support import haglio_settings, library_layout, topaz
from app_support.library_layout import LANDSCAPE, PORTRAIT

_EXAMPLE = topaz.Settings(name="example", version="v000",
                        filter_complex="the-filter", videoai_tag="the-tag")


def _turned_to_an_example_video(settings: topaz.Settings, geometry: str) -> topaz.Settings:
    return topaz.framed(settings, geometry, video_fps=Fraction(112), generated_fps=Fraction(16),
                        video_size=(1280, 720) if geometry == LANDSCAPE else (720, 1280))


class TestCommand(unittest.TestCase):
    def test_builds_silent_video_command(self):
        cmd = topaz.command(Path("in.mp4"), Path("tmp.mp4"), _EXAMPLE)
        assert cmd[0] == topaz.ffmpeg()
        assert "in.mp4" in cmd
        assert "the-filter" in cmd
        assert "videoai=the-tag" in cmd
        assert "-an" in cmd
        assert cmd[-1] == "tmp.mp4"

    def test_saves_the_video_at_the_settings_quality(self):
        cmd = topaz.command(Path("in.mp4"), Path("tmp.mp4"), replace(_EXAMPLE, quality=29))
        assert cmd[cmd.index("-qp") + 1] == "29"

    def test_every_enhanced_video_is_saved_small_enough_to_play_from_pcloud(self):
        assert {settings.quality for settings in topaz.ALL_SETTINGS} == {31}

    def test_keep_audio_reencodes_instead_of_stripping(self):
        cmd = topaz.command(Path("in.mp4"), Path("tmp.mp4"), replace(_EXAMPLE, keep_audio=True))
        assert "-an" not in cmd
        assert "aac" in cmd

    def test_all_settings_keep_the_sound(self):
        for settings in topaz.ALL_SETTINGS:
            with self.subTest(settings=settings.name):
                runnable = _turned_to_an_example_video(settings, LANDSCAPE)
                assert "-an" not in topaz.command(Path("in.mp4"), Path("tmp.mp4"), runnable)

    def test_names_the_container_outright_since_the_file_it_writes_has_no_extension(self):
        cmd = topaz.command(Path("in.mp4"), Path("scene one.partial.ab12"), _EXAMPLE)
        assert cmd[cmd.index("-f") + 1] == "mp4"

    def test_settings_aimed_at_a_frame_are_refused_until_turned_to_the_video(self):
        with pytest.raises(ValueError, match="non_ai_upscale still names"):
            topaz.command(Path("in.mp4"), Path("tmp.mp4"), topaz.NON_AI_UPSCALE)


_TRIAL_CHAIN = (
    "select='not(mod(n,7))',fps=16,"
    "tvai_up=model=rxl-1:scale=4:estimate=20:preblur=-0.4:noise=0:details=0.7:halo=0:blur=0.8:"
    "compression=0.8:blend=0:download=0:device=0:vram=1:instances=1,"
    "tvai_fi=model=apo-8:slowmo=1:fps=60:rdt=0.01:download=0:device=0:vram=1:instances=1"
)


def _frames_given_to_topaz(**rates) -> str:
    turned = topaz.framed(topaz.AI_UPSCALE_ORIGENERATOR, PORTRAIT, **rates)
    return turned.filter_complex[:turned.filter_complex.index(",tvai_up=")]


class TestTheOrigeneratorSettings(unittest.TestCase):
    def test_a_video_written_at_seven_times_its_generated_rate_runs_the_trials_chain(self):
        turned = topaz.framed(topaz.AI_UPSCALE_ORIGENERATOR, PORTRAIT,
                              video_fps=Fraction(112), generated_fps=Fraction(16))

        assert turned.filter_complex == _TRIAL_CHAIN, "the chain a trial chose by comparing versions side by side; a change to it wants another such trial"

    def test_a_video_written_at_no_whole_multiple_of_its_generated_rate_keeps_every_frame(self):
        assert _frames_given_to_topaz(video_fps=Fraction(24), generated_fps=Fraction(16)) == "select='not(mod(n,1))',fps=24"

    def test_a_video_whose_generated_rate_nothing_publishes_keeps_every_frame(self):
        assert _frames_given_to_topaz(video_fps=Fraction(112), generated_fps=None) == "select='not(mod(n,1))',fps=112"

    def test_a_video_whose_own_rate_cannot_be_read_keeps_every_frame_at_that_rate(self):
        assert _frames_given_to_topaz(video_fps=None, generated_fps=Fraction(16)) == "select='not(mod(n,1))',fps=source_fps"

    def test_is_refused_until_it_is_turned_to_the_video(self):
        with pytest.raises(ValueError, match="ai_upscale_origenerator still names"):
            topaz.command(Path("in.mp4"), Path("tmp.mp4"), topaz.AI_UPSCALE_ORIGENERATOR)


def _flick_filters(size: tuple[int, int]) -> str:
    return topaz.framed(topaz.GENAU_FLICK_UPSCALE, LANDSCAPE, video_size=size).filter_complex


class TestTheGenauFlickSettings(unittest.TestCase):
    def test_keep_every_frame_a_flick_was_cut_with_since_genau_plays_it_frame_by_frame(self):
        assert "tvai_fi" not in _flick_filters((1260, 700))

    def test_a_flick_smaller_than_the_long_edge_is_upscaled_to_it_keeping_its_shape(self):
        assert _flick_filters((1260, 700)).endswith(",scale=w=2560:h=1422:flags=lanczos")

    def test_a_tall_flick_puts_the_long_edge_on_its_height(self):
        assert _flick_filters((700, 1260)).endswith(",scale=w=1422:h=2560:flags=lanczos")

    def test_a_flick_already_larger_keeps_its_size(self):
        assert _flick_filters((3840, 2160)).endswith(",scale=w=3840:h=2160:flags=lanczos")

    def test_is_refused_until_it_is_turned_to_the_flick(self):
        with pytest.raises(ValueError, match="genau_flick_upscale still names"):
            topaz.command(Path("in.mp4"), Path("tmp.mp4"), topaz.GENAU_FLICK_UPSCALE)


SHIPPED = {
    ("ai_upscale", "v001"): "331b7820c79ffd05",
    ("ai_upscale_t2v", "v001"): "1bc077192329ded7",
    ("non_ai_upscale", "v001"): "ef8252d3a2229fff",
    ("ai_upscale", "v002"): "d129575ee873c148",
    ("ai_upscale_t2v", "v002"): "791a3e537d4e15fb",
    ("ai_upscale_origenerator", "v001"): "c1715044e0abb6ba",
    ("genau_flick_upscale", "v001"): "3e7499d8722570a4",
    ("non_ai_upscale", "v002"): "1b7f13c699951daf",
    ("genau_flick_upscale", "v002"): "ffe915cda40ecb5f",
    ("ai_upscale", "v003"): "cec5173c60a78ab8",
    ("ai_upscale_t2v", "v003"): "7c27f224ae1f89e0",
    ("ai_upscale_origenerator", "v002"): "2778ec55aaa4af9c",
}


_PLACEHOLDER_FILES = (Path("in"), Path("out"))


def _argv_without_the_computers_paths(settings: topaz.Settings, geometry: str) -> list[str]:
    _path_to_topaz, *settings_argv = topaz.command(*_PLACEHOLDER_FILES, _turned_to_an_example_video(settings, geometry))
    return [argument for argument in settings_argv if not argument.startswith("videoai=")]


def _fingerprint(settings: topaz.Settings) -> str:
    argvs = [_argv_without_the_computers_paths(settings, geometry) for geometry in (LANDSCAPE, PORTRAIT)]
    return hashlib.sha256(json.dumps(argvs).encode("utf-8")).hexdigest()[:16]


class TestRetunedSettingsOweANewVersion(unittest.TestCase):
    def test_each_settings_run_the_filters_their_version_shipped_with(self):
        running = {(settings.name, settings.version): _fingerprint(settings)
                   for settings in (*topaz.ALL_SETTINGS, *topaz.RETIRED_SETTINGS)}

        assert running == SHIPPED, "a set of settings changed under a version outputs already record: bump its version in app_support/topaz.py, then add the new version's fingerprint to SHIPPED, and never edit a line already there, since files on disk name that version"


_RETIRED_WITH_A_NOTE_OF_THEIR_OWN = [retired for retired in topaz.RETIRED_SETTINGS
                                     if retired.videoai_tag not in {settings.videoai_tag for settings in topaz.ALL_SETTINGS}]


class TestWhatAFilesNoteSaysMadeIt(unittest.TestCase):
    def test_a_note_in_the_settings_own_words_names_those_settings(self):
        for settings in topaz.ALL_SETTINGS:
            with self.subTest(settings=settings.name):
                assert topaz.settings_noted(settings.videoai_tag) is settings

    def test_a_note_written_before_the_ai_settings_kept_sound_names_the_version_that_wrote_it(self):
        for retired in _RETIRED_WITH_A_NOTE_OF_THEIR_OWN:
            with self.subTest(settings=retired.name):
                noted = topaz.settings_noted(retired.videoai_tag)

                assert (noted.name, noted.version, noted.keep_audio) == (retired.name, "v001", False)

    def test_a_note_a_retired_version_shares_with_todays_settings_names_todays(self):
        shared = [retired for retired in topaz.RETIRED_SETTINGS if retired not in _RETIRED_WITH_A_NOTE_OF_THEIR_OWN]

        assert [topaz.settings_noted(retired.videoai_tag) for retired in shared] == [topaz.NON_AI_UPSCALE, topaz.GENAU_FLICK_UPSCALE, topaz.AI_UPSCALE, topaz.AI_UPSCALE_T2V, topaz.AI_UPSCALE_ORIGENERATOR]

    def test_an_older_wording_in_parentheses_still_names_its_settings(self):
        note = topaz.AI_UPSCALE_T2V.videoai_tag
        written_then = note[:note.rindex("(")] + "(t2v examplesite)"

        assert written_then != note
        assert topaz.settings_noted(written_then) is topaz.AI_UPSCALE_T2V, "files written under an earlier wording of the note must still name their settings"

    def test_a_note_keeping_whatever_the_clause_once_called_the_sound_names_todays_settings(self):
        for settings in topaz.ALL_SETTINGS:
            note = settings.videoai_tag
            if ", keeping the " not in note:
                continue
            with self.subTest(settings=settings.name):
                clause_start = note.index(", keeping the ") + len(", keeping the ")
                clause_end = note.index(" (") if " (" in note[clause_start:] else len(note)
                written_then = note[:clause_start] + "madeupword" + note[clause_end:]

                assert written_then != note
                assert topaz.settings_noted(written_then) is settings

    def test_a_note_none_of_these_settings_wrote_names_none(self):
        for written_by, note in (("Topaz, on an export made by hand", "Processed using apo-8 replacing duplicate frames. "
                                  "Enhanced using gcg-5. 4x upscale"), ("nothing", "")):
            with self.subTest(written_by=written_by):
                assert topaz.settings_noted(note) is None


class TestEnvironment(unittest.TestCase):
    def test_points_topaz_at_the_model_directory(self):
        env = topaz.environment()
        assert env["TVAI_MODEL_DIR"] == str(topaz.model_folder())
        assert env["TVAI_MODEL_DATA_DIR"] == str(topaz.model_folder())


def topaz_check_reporting(log: str):
    return patch("app_support.topaz.run_process_tree", return_value=subprocess.CompletedProcess([], 0, "", log))


class TestSignInExpired(unittest.TestCase):
    def test_topaz_saying_its_sign_in_token_expired_means_the_sign_in_expired(self):
        log = ("INFO:  Authentication token expired\n"
               "INFO:  Will attempt to refresh\n"
               "INFO:  Refresh succeeded. Reusing existing license.\n")
        with topaz_check_reporting(log):
            assert topaz.sign_in_expired()

    def test_topaz_failing_to_authenticate_or_turning_its_watermark_on_means_the_same(self):
        for log in ("ERROR: Authentication Failure: login to your account using the login tool\n",
                    "WARNING: Refresh failed. Watermark will be enabled\n"):
            with self.subTest(log=log), topaz_check_reporting(log):
                assert topaz.sign_in_expired()

    def test_a_check_that_reports_no_expiry_means_the_sign_in_is_good(self):
        with topaz_check_reporting("INFO:  Relogin valid\nINFO:  Auth Check Watermark: 0 0 0\n"):
            assert not topaz.sign_in_expired()

    def test_the_check_is_a_tiny_verbose_topaz_run_with_no_window_and_a_time_limit(self):
        with topaz_check_reporting("") as run:
            topaz.sign_in_expired()

        argv, kwargs = run.call_args.args[0], run.call_args.kwargs
        assert argv[0] == topaz.ffmpeg()
        assert argv[argv.index("-loglevel") + 1] == "verbose"
        assert "tvai_up" in argv[argv.index("-vf") + 1]
        assert argv[-3:] == ["-f", "null", "-"]
        assert kwargs["env"]["TVAI_MODEL_DIR"] == str(topaz.model_folder())
        assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
        assert kwargs["timeout"] > 0

    def test_a_check_that_cannot_run_does_not_claim_the_sign_in_expired(self):
        for failure in (OSError("no ffmpeg"), subprocess.TimeoutExpired("ffmpeg", 90)):
            with self.subTest(failure=repr(failure)), \
                 patch("app_support.topaz.run_process_tree", side_effect=failure), \
                 self.assertLogs("app_support.topaz", level="WARNING"):
                assert not topaz.sign_in_expired()



def _haglio_settings_saying(tmp_path, monkeypatch, **topaz_places):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"library_root": str(tmp_path), **topaz_places}), encoding="utf-8")
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(settings))


def test_topaz_is_found_where_its_installer_puts_it_when_the_haglio_settings_name_no_other_place(tmp_path, monkeypatch):
    _haglio_settings_saying(tmp_path, monkeypatch)

    assert (topaz.ffmpeg(), topaz.model_folder()) == (
        r"C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe",
        Path(r"C:\ProgramData\Topaz Labs LLC\Topaz Video\models"))


def test_the_haglio_settings_say_once_for_every_app_where_topaz_and_its_models_are(tmp_path, monkeypatch):
    _haglio_settings_saying(tmp_path, monkeypatch, topaz_ffmpeg=str(tmp_path / "topaz" / "ffmpeg.exe"),
                            topaz_models=str(tmp_path / "topaz models"))

    assert (topaz.ffmpeg(), topaz.model_folder()) == (str(tmp_path / "topaz" / "ffmpeg.exe"), tmp_path / "topaz models")


def test_an_empty_topaz_place_in_the_haglio_settings_counts_as_unset(tmp_path, monkeypatch):
    _haglio_settings_saying(tmp_path, monkeypatch, topaz_ffmpeg="", topaz_models="")

    assert (topaz.ffmpeg(), topaz.model_folder()) == (
        r"C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe",
        Path(r"C:\ProgramData\Topaz Labs LLC\Topaz Video\models"))


def test_topaz_s_models_can_move_without_its_ffmpeg(tmp_path, monkeypatch):
    _haglio_settings_saying(tmp_path, monkeypatch, topaz_models=str(tmp_path / "topaz models"))

    assert (topaz.ffmpeg(), topaz.model_folder()) == (
        r"C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe", tmp_path / "topaz models")


def test_topaz_s_ffmpeg_can_move_without_its_models(tmp_path, monkeypatch):
    _haglio_settings_saying(tmp_path, monkeypatch, topaz_ffmpeg=str(tmp_path / "topaz" / "ffmpeg.exe"))

    assert (topaz.ffmpeg(), topaz.model_folder()) == (
        str(tmp_path / "topaz" / "ffmpeg.exe"), Path(r"C:\ProgramData\Topaz Labs LLC\Topaz Video\models"))


def test_a_video_genaumacher_cut_is_grown_to_the_long_edge_and_keeps_every_frame():
    chosen = topaz.settings_for(LANDSCAPE, library_layout.GENAUMACHER, video_size=(1260, 700))

    assert chosen == topaz.framed(topaz.GENAU_FLICK_UPSCALE, LANDSCAPE, video_size=(1260, 700))


def test_a_video_or_flick_made_in_origenerator_is_enhanced_from_the_frames_it_generated():
    chosen = topaz.settings_for(PORTRAIT, library_layout.ORIGENERATOR,
                                video_fps=Fraction(112), generated_fps=Fraction(16))

    assert chosen.filter_complex == _TRIAL_CHAIN


def test_a_video_from_a_site_made_from_words_alone_is_enhanced_with_the_text_to_video_settings():
    assert topaz.settings_for(LANDSCAPE, library_layout.EXTERNAL_SITE, made_from_words_alone=True) is topaz.AI_UPSCALE_T2V


def test_any_other_video_from_a_site_is_enhanced_with_the_ai_settings():
    assert topaz.settings_for(PORTRAIT, library_layout.EXTERNAL_SITE) is topaz.AI_UPSCALE
