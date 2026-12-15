from __future__ import annotations

import os
from pathlib import Path

from app_support import library_changes
from app_support.library_changes import Change

ORIGINALS = "items/originals/videos/2D/portrait/non_AI/full/a_studio"
ENHANCED = "items/enhanced/videos/2D/portrait/non_AI/full/a_studio"
A_DAY_AGO = 1_700_000_000


def _file(library: Path, relative: str, *, size: int = 10, modified: float = A_DAY_AGO) -> Path:
    path = library / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (modified, modified))
    return path


def test_a_file_whose_modified_date_a_job_changed_is_reported(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    os.utime(video, (A_DAY_AGO - 3600, A_DAY_AGO - 3600))

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.REDATED, Path(f"{ORIGINALS}/video one.mp4"))]


def test_a_file_the_job_meant_to_change_is_not_reported(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    os.utime(video, (A_DAY_AGO - 3600, A_DAY_AGO - 3600))

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path),
                                   meant=lambda path: path.name == "video one.mp4") == []


def test_a_file_gone_without_a_trace_is_reported(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    video.unlink()

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.GONE, Path(f"{ORIGINALS}/video one.mp4"))]


def test_a_file_found_under_another_name_with_its_size_is_reported_as_moved_there(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4", size=11)
    _file(tmp_path, f"{ORIGINALS}/video two.mp4", size=12)
    before = library_changes.recorded(tmp_path)

    video.rename(tmp_path / ORIGINALS / "video one renamed.mp4")

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.MOVED, Path(f"{ORIGINALS}/video one.mp4"),
               to=Path(f"{ORIGINALS}/video one renamed.mp4"))]


def test_an_enhanced_version_gone_while_its_original_stays_is_reported_as_such(tmp_path):
    _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    enhanced = _file(tmp_path, f"{ENHANCED}/video one_topaz.mp4", size=40)
    before = library_changes.recorded(tmp_path)

    enhanced.unlink()

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.ENHANCED_GONE, Path(f"{ENHANCED}/video one_topaz.mp4"))]


def test_an_enhanced_version_gone_while_its_original_of_another_file_type_stays_is_reported(tmp_path):
    _file(tmp_path, f"{ORIGINALS}/video one.mkv")
    enhanced = _file(tmp_path, f"{ENHANCED}/video one_topaz.mp4", size=40)
    before = library_changes.recorded(tmp_path)

    enhanced.unlink()

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.ENHANCED_GONE, Path(f"{ENHANCED}/video one_topaz.mp4"))]


def test_a_file_sent_to_the_trash_while_the_job_ran_is_not_reported(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    trashed = tmp_path / ORIGINALS.replace("originals", "trash") / video.name
    trashed.parent.mkdir(parents=True)
    video.rename(trashed)

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == []


def test_a_file_dated_later_than_it_was_is_reported_as_one_the_all_row_would_now_show_as_new(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    os.utime(video, (A_DAY_AGO + 3600, A_DAY_AGO + 3600))

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.DATED_LATER, Path(f"{ORIGINALS}/video one.mp4"))]


def test_a_file_moved_and_dated_again_is_reported_for_both(tmp_path):
    video = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    before = library_changes.recorded(tmp_path)

    moved = video.rename(tmp_path / ORIGINALS / "video one renamed.mp4")
    os.utime(moved, (A_DAY_AGO - 60, A_DAY_AGO - 60))

    assert library_changes.unmeant(before, library_changes.recorded(tmp_path)) == [
        Change(library_changes.MOVED, Path(f"{ORIGINALS}/video one.mp4"),
               to=Path(f"{ORIGINALS}/video one renamed.mp4")),
        Change(library_changes.REDATED, Path(f"{ORIGINALS}/video one renamed.mp4"))]


def test_only_the_items_funscripts_and_sound_are_recorded_since_records_and_app_data_change_all_day(tmp_path):
    for relative in (f"{ORIGINALS}/video one.mp4", "funscripts/non_trash/videos/a/video one.funscript",
                     "audio/non_trash/videos/a/video one.mp3", "metadata/originals/videos/a/video one.json",
                     "app_data/origenerator/thumbnails/one.jpg", "projects/a project/notes.txt"):
        _file(tmp_path, relative)

    assert sorted(library_changes.recorded(tmp_path)) == [
        Path("audio/non_trash/videos/a/video one.mp3"), Path("funscripts/non_trash/videos/a/video one.funscript"),
        Path(f"{ORIGINALS}/video one.mp4")]


def test_a_file_still_being_written_is_not_recorded(tmp_path):
    _file(tmp_path, f"{ORIGINALS}/video one.partial.1234")

    assert library_changes.recorded(tmp_path) == {}


def test_a_copy_pcloud_kept_from_a_conflict_is_not_recorded(tmp_path):
    _file(tmp_path, f"{ORIGINALS}/video one [Conflicted 1].mp4")

    assert library_changes.recorded(tmp_path) == {}


def test_the_report_says_what_the_job_changed_kind_by_kind_with_a_count_and_the_files():
    assert library_changes.report("Enhance AI videos", [
        Change(library_changes.ENHANCED_GONE, Path(f"{ENHANCED}/video one_topaz.mp4")),
        Change(library_changes.MOVED, Path(f"{ORIGINALS}/video two.mp4"), to=Path(f"{ORIGINALS}/video 2.mp4")),
        Change(library_changes.DATED_LATER, Path(f"{ORIGINALS}/video three.mp4")),
    ]) == (
        "Enhance AI videos changed files in the library that it did not mean to change.\n"
        "\n"
        "Enhanced versions gone while their originals stay (1):\n"
        f"  {Path(ENHANCED) / 'video one_topaz.mp4'}\n"
        "\n"
        "Moved (1):\n"
        f"  {Path(ORIGINALS) / 'video two.mp4'} -> {Path(ORIGINALS) / 'video 2.mp4'}\n"
        "\n"
        "Dated later than they were, so the All row in Origenerator's gallery would show them as new (1):\n"
        f"  {Path(ORIGINALS) / 'video three.mp4'}")


def test_the_report_names_the_first_ten_files_of_a_kind_and_counts_the_rest():
    said = library_changes.report("A job", [Change(library_changes.GONE, Path(f"video {n}.mp4")) for n in range(12)])

    assert said.splitlines()[2:] == ["Gone (12):", *[f"  video {n}.mp4" for n in range(10)], "  and 2 more"]


def test_a_checked_job_is_told_only_what_changed_outside_the_items_it_said_it_worked_on(tmp_path):
    worked_on = _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    left_alone = _file(tmp_path, f"{ORIGINALS}/video two.mp4", size=12)
    told = []

    with library_changes.checked("A job", library=tmp_path, tell=told.append) as job:
        _file(tmp_path, f"{ENHANCED}/video one_topaz.mp4", size=40)
        os.utime(worked_on, (A_DAY_AGO + 60, A_DAY_AGO + 60))
        os.utime(left_alone, (A_DAY_AGO + 60, A_DAY_AGO + 60))
        job.worked_on(worked_on)

    assert told == [library_changes.report("A job", [
        Change(library_changes.DATED_LATER, Path(f"{ORIGINALS}/video two.mp4"))])]


def test_a_checked_job_that_changed_nothing_it_did_not_mean_to_is_told_nothing(tmp_path):
    _file(tmp_path, f"{ORIGINALS}/video one.mp4")
    told = []

    with library_changes.checked("A job", library=tmp_path, tell=told.append):
        _file(tmp_path, f"{ENHANCED}/video one_topaz.mp4", size=40)

    assert told == []


def test_a_job_run_by_hand_records_the_library_before_and_hears_what_it_changed_after(tmp_path, capsys):
    library, kept_in = tmp_path / "library", tmp_path / "before.json"
    remade = _file(library, f"{ORIGINALS}/video one.mp4")
    left_alone = _file(library, f"{ORIGINALS}/video two.mp4", size=12)

    assert library_changes.main(["before", str(kept_in), "--library", str(library)]) == 0
    os.utime(remade, (A_DAY_AGO + 60, A_DAY_AGO + 60))
    left_alone.unlink()
    answered = library_changes.main(["after", str(kept_in), "--library", str(library),
                                     "--job", "A remake", "--worked-on", str(remade)])

    assert (answered, capsys.readouterr().out.strip()) == (1, library_changes.report("A remake", [
        Change(library_changes.GONE, Path(f"{ORIGINALS}/video two.mp4"))]))


def test_a_job_run_by_hand_that_changed_only_what_it_meant_to_says_so(tmp_path, capsys):
    library, kept_in = tmp_path / "library", tmp_path / "before.json"
    _file(library, f"{ORIGINALS}/video one.mp4")

    library_changes.main(["before", str(kept_in), "--library", str(library)])
    answered = library_changes.main(["after", str(kept_in), "--library", str(library), "--job", "A remake"])

    assert (answered, capsys.readouterr().out.strip()) == (
        0, "A remake changed nothing in the library that it did not mean to change.")
