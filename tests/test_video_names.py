from __future__ import annotations

from app_support.video_names import (
    SOUND_MARK,
    UPSCALE_SUFFIX,
    clip_title,
    full_video_id_of,
    generation_stem,
    is_named_by_its_id,
    is_partial,
    is_processed_stem,
    names_the_performer,
    normalize_title,
    origin_stem,
    stable_title,
    stem_as_made,
    stem_of_either_copy,
    strip_processing_suffixes,
    strip_uniquifier,
    title_while_playing,
    version_group_of,
)


class TestNormalizeTitle:
    def test_lowercases(self):
        assert normalize_title("Jane-Doe") == "jane doe"

    def test_strips_quality_and_upscaler_tokens(self):
        assert normalize_title("scene-three-upscale-mp4-1080p_60fps") == "scene three"
        assert normalize_title("Jane-Doe-&-John-Roe-old_iris2") == "jane doe & john roe"

    def test_strips_trailing_hash_tokens(self):
        assert normalize_title("redacted_540-EhWGJW62") == "redacted"
        assert normalize_title("Jane-Doe-&-John-Roe-ab12cd34-old_iris2") == "jane doe & john roe"

    def test_strips_a_trailing_hash_a_quality_tag_left_last(self):
        assert normalize_title("example_video-7c4d9e21_topaz") == "example video"

    def test_keeps_a_hash_that_is_all_a_one_word_name_has_after_its_word(self):
        assert normalize_title("video-3f9a1c7e") == "video 3f9a1c7e"
        assert normalize_title("video-3f9a1c7e_topaz") == "video 3f9a1c7e"

    def test_a_title_of_a_word_and_an_id_is_named_by_its_id(self):
        assert is_named_by_its_id(normalize_title("video-3f9a1c7e_topaz"))
        assert is_named_by_its_id(normalize_title("video-30917452_topaz"))
        assert not is_named_by_its_id(normalize_title("video_topaz"))
        assert not is_named_by_its_id(normalize_title("Example-Studio"))
        assert not is_named_by_its_id(normalize_title("Jane-Doe-ab12cd34"))
        assert not is_named_by_its_id(normalize_title("Jane-Doe"))

    def test_keeps_a_trailing_word_or_number_that_is_no_hash(self):
        assert normalize_title("Jane-Doe-compilation") == "jane doe compilation"
        assert normalize_title("Jane-Doe-scene-1") == "jane doe scene 1"


def test_a_stem_an_enhancer_named_is_processed_and_one_it_did_not_is_not():
    assert [is_processed_stem("clip_apo8_gcg5_topaz"), is_processed_stem("clip")] == [True, False]


class TestStripProcessingSuffixes:
    def test_strips_single_model_suffix(self):
        assert strip_processing_suffixes("clip_iris2") == "clip"

    def test_strips_composite_model_chains(self):
        assert strip_processing_suffixes("clip_apo8_iris2") == "clip"
        assert strip_processing_suffixes("clip_apo8_prob4") == "clip"
        assert strip_processing_suffixes("clip_apo8_ghq5") == "clip"
        assert strip_processing_suffixes("clip_apo8_gcg5_topaz") == "clip"
        assert strip_processing_suffixes("clip_apo8_gcg5_topaz_cfr") == "clip"

    def test_plain_stem_unchanged(self):
        assert strip_processing_suffixes("Jane Doe - Beta Cut (1080)") == "Jane Doe - Beta Cut (1080)"

    def test_mid_name_tokens_are_not_suffixes(self):
        assert strip_processing_suffixes("clip_iris2_scene") == "clip_iris2_scene"

    def test_a_cfr_suffix_is_stripped_only_after_topaz(self):
        assert strip_processing_suffixes("clip_cfr") == "clip_cfr"

    def test_the_upscale_stages_suffix_is_one_of_the_suffixes_stripped(self):
        assert strip_processing_suffixes(f"clip{UPSCALE_SUFFIX}") == "clip"
        assert strip_processing_suffixes(f"clip{UPSCALE_SUFFIX}_cfr") == "clip"


class TestStableTitle:
    def test_a_processing_suffix_and_a_quality_tag_leave_the_same_title(self):
        assert stable_title("Ada-Roe-Beta-Cut_apo8_iris2") == stable_title("Ada-Roe-Beta-Cut-1080p_60fps")

    def test_a_trailing_hash_comes_off(self):
        assert stable_title("Jane-Doe_540-xq3k9v2w") == "jane doe"

    def test_two_scenes_of_one_performer_keep_different_titles(self):
        assert stable_title("Jane-Doe_540-xq3k9v2w") != stable_title("Jane Doe Beta Cut 4k 60fps")

    def test_two_videos_a_site_named_by_id_alone_keep_different_titles(self):
        assert stable_title("video-3f9a1c7e_topaz") == stable_title("video-3f9a1c7e")
        assert stable_title("video-3f9a1c7e") != stable_title("video-8b2d4e60")

    def test_a_name_of_nothing_but_tags_reduces_to_nothing(self):
        assert stable_title("1080p_60fps_topaz") == ""


class TestClipTitle:
    def test_is_the_performer_and_the_movie_its_clip_record_names(self):
        assert clip_title({"clip": {"performer": "Jane Doe", "source": "Alpha Study 3"}}) == (
            "Jane Doe - Alpha Study 3")

    def test_is_whichever_half_the_record_names(self):
        assert clip_title({"clip": {"performer": " Jane Doe ", "source": ""}}) == "Jane Doe"
        assert clip_title({"clip": {"source": "Alpha Study 3", "performer": None}}) == "Alpha Study 3"

    def test_is_nothing_for_a_video_no_clip_record_describes(self):
        assert clip_title({}) == ""
        assert clip_title({"clip": "Alpha Study 3"}) == ""


def test_a_videos_version_family_is_the_group_evolver_recorded_and_fun_time_reads():
    assert version_group_of({"version": {"group": "y", "processed": True}}) == "y"
    assert version_group_of({"clip": {"compilation": "Vol6"}}) == ""
    assert version_group_of({"version": "y"}) == ""


class TestStemAsMade:
    def test_is_the_file_name_without_its_folder_or_extension(self):
        assert stem_as_made("C:/library/videos/wan_loop_00042_.mp4") == "wan_loop_00042_"

    def test_reads_the_name_whatever_its_case(self):
        assert stem_as_made("WAN_LOOP_00042_.MP4") == "wan_loop_00042_"

    def test_drops_the_count_a_second_copy_was_given(self):
        assert stem_as_made("wan_loop_00042_ (2).mp4") == "wan_loop_00042_"

    def test_drops_the_upscale_mark_and_counts_around_it(self):
        assert stem_as_made(f"wan_loop_00042_ (2){UPSCALE_SUFFIX} (3).mp4") == "wan_loop_00042_"

    def test_reads_a_frame_by_the_name_comfyui_gave_it(self):
        assert stem_as_made("wan_loop_00042_.png [output]") == "wan_loop_00042_"


class TestStemOfEitherCopy:
    def test_a_video_with_sound_and_its_soundless_copy_share_one_stem(self):
        assert stem_of_either_copy("wan_loop_00042_-audio.mp4") == stem_of_either_copy(
            "wan_loop_00042_.mp4") == "wan_loop_00042_"

    def test_reads_past_what_the_library_did_to_either_copy(self):
        assert stem_of_either_copy(f"wan_loop_00042_-audio (2){UPSCALE_SUFFIX}.mp4") == (
            "wan_loop_00042_")


class TestStripUniquifier:
    def test_drops_the_number_a_second_copy_was_given(self):
        assert strip_uniquifier("clip (2)") == "clip"

    def test_a_stem_with_no_number_comes_back_whole(self):
        assert strip_uniquifier("clip one") == "clip one"

    def test_only_a_trailing_number_in_parentheses_is_stripped(self):
        assert strip_uniquifier("clip (director's cut)") == "clip (director's cut)"
        assert strip_uniquifier("clip (2) more") == "clip (2) more"


class TestOriginStem:
    def test_a_stem_is_taken_back_to_what_arrived_through_every_layer_added_after(self):
        assert origin_stem("scene one (2)_topaz (3)") == "scene one"
        assert origin_stem("scene one_topaz (2)_topaz") == "scene one"

    def test_a_stem_with_nothing_added_comes_back_whole(self):
        assert origin_stem("scene one") == "scene one"


class TestGenerationStem:
    def test_is_the_name_the_video_was_made_with_under_every_suffix_the_library_adds(self):
        made = "wan_loop_00042"
        for added in ("_", f"_{SOUND_MARK}", f"_{UPSCALE_SUFFIX}", f"_{SOUND_MARK}{UPSCALE_SUFFIX}",
                      f"_{SOUND_MARK}_apo8_iris2", f"_{SOUND_MARK}{UPSCALE_SUFFIX} (2)",
                      f"_ (3){UPSCALE_SUFFIX}_cfr", "_enh", f"_{UPSCALE_SUFFIX}{SOUND_MARK}",
                      f"_{SOUND_MARK} (2)"):
            assert generation_stem(made + added) == made, added

    def test_a_name_with_nothing_added_comes_back_whole(self):
        assert generation_stem("scene one") == "scene one"

    def test_a_sound_mark_inside_the_name_stays(self):
        assert generation_stem("scene-audio one") == "scene-audio one"



class TestWhatAVideoIsCalledWhileItPlays:
    def test_the_recorded_name_is_what_the_video_is_called(self):
        assert title_while_playing(
            {"title": "Jane Doe - Alpha Study: Part Two",
             "version": {"group": "Jane Doe - Alpha Study Part Two"}},
            "C:/lib/Jane Doe - Alpha Study Part Two_apo8.mp4",
        ) == "Jane Doe - Alpha Study: Part Two"

    def test_a_clip_evolver_has_not_named_is_called_by_its_performer_and_source(self):
        assert title_while_playing(
            {"clip": {"performer": "Jane Doe", "source": "Alpha Study 3"}},
            "C:/lib/whatever.mp4",
        ) == "Jane Doe - Alpha Study 3"

    def test_a_video_with_neither_is_called_by_its_family_then_by_its_filename(self):
        assert title_while_playing({"version": {"group": "Sample Set"}},
                                   "C:/lib/Sample Set (3)_apo8.mp4") == "Sample Set"
        assert title_while_playing({}, "C:/lib/Sample Set (3).mp4") == "Sample Set (3)"


def test_a_clips_record_names_the_full_video_it_was_cut_from_by_that_videos_id():
    assert full_video_id_of({"clip": {"full_video_id": "the-full-videos-id"}}) == "the-full-videos-id"


def test_a_record_that_names_no_full_video_answers_none():
    assert [full_video_id_of(record) for record in ({}, {"clip": {}}, {"clip": "x"})] == [None] * 3


def test_a_name_still_being_written_is_partial_whatever_its_capitals():
    assert [is_partial(name) for name in ("video one.partial.1234", "video one.PARTIAL.mp4", "video one.mp4")] == [
        True, True, False]


def test_a_video_names_a_performer_when_every_word_of_the_name_is_in_it():
    assert names_the_performer("Jane Doe - Alpha Study 3", "jane doe")
    assert not names_the_performer("Jane Roe - Alpha Study 3", "Jane Doe")


def test_a_performer_spelled_with_other_doubled_letters_is_the_same_performer():
    assert names_the_performer("Anna Dooe - Alpha Study", "Ana Doe")


def test_no_video_names_a_performer_nobody_named():
    assert not names_the_performer("Alpha Study", "")
