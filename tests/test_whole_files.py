from __future__ import annotations

import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from app_support.testing import no_wait_for_a_held_file
from app_support.video_names import is_partial, partial_path
from app_support.whole_files import move_a_whole_file, retry_while_in_use, take_its_place

_IN_USE = PermissionError(32, "The process cannot access the file")
_THE_OLD_FILES_DATE = 1_000_000


def _each_folder_on_a_drive_of_its_own():
    rename = Path.replace

    def refused_across_drives(moved: Path, target: Path) -> Path:
        if moved.parent != Path(target).parent:
            raise OSError(0, "The system cannot move the file to a different disk drive", str(moved), 17)
        return rename(moved, target)

    return patch.object(Path, "replace", refused_across_drives)


def _replaced_over_a_file_of_the_old_date(root: Path) -> Path:
    old, new = root / "video one.mp4", root / "video one_new.mp4"
    old.write_bytes(b"old")
    new.write_bytes(b"new")
    os.utime(old, (_THE_OLD_FILES_DATE, _THE_OLD_FILES_DATE))
    take_its_place(new, old)
    assert not new.exists()
    return old


def test_a_replacement_keeps_its_place_by_date(tmp_path):
    dated = _replaced_over_a_file_of_the_old_date(tmp_path).stat().st_mtime

    assert _THE_OLD_FILES_DATE < dated <= _THE_OLD_FILES_DATE + 1


def test_a_replacement_reads_as_a_changed_file(tmp_path):
    replaced = _replaced_over_a_file_of_the_old_date(tmp_path)

    assert replaced.read_bytes() == b"new"
    assert replaced.stat().st_mtime != _THE_OLD_FILES_DATE


def test_with_nothing_to_replace_it_keeps_its_own_date(tmp_path):
    old, new = tmp_path / "video one.mp4", tmp_path / "video one_new.mp4"
    new.write_bytes(b"new")
    os.utime(new, (2_000_000, 2_000_000))

    take_its_place(new, old)

    assert old.read_bytes() == b"new"
    assert old.stat().st_mtime == 2_000_000


def test_waits_out_a_player_that_still_holds_the_file_open():
    tries = []

    def held_open_once():
        tries.append(None)
        if len(tries) == 1:
            raise _IN_USE
        return "moved"

    with no_wait_for_a_held_file() as sleep:
        assert retry_while_in_use(held_open_once) == "moved"

    assert len(tries) == 2
    sleep.assert_called_once()


def test_the_player_gets_ten_short_chances_to_let_go():
    tries = []

    def held_open_until_the_last_chance():
        tries.append(None)
        if len(tries) < 10:
            raise _IN_USE

    with no_wait_for_a_held_file() as sleep:
        retry_while_in_use(held_open_until_the_last_chance)

    assert len(tries) == 10
    assert [call.args[0] for call in sleep.call_args_list] == [0.2] * 9


def test_gives_up_on_a_file_that_is_never_let_go():
    def always_held_open():
        raise _IN_USE

    with no_wait_for_a_held_file(), pytest.raises(PermissionError):
        retry_while_in_use(always_held_open)


def _an_unfinished_encode_and_its_place(tmp_path: Path) -> tuple[Path, Path]:
    encode = partial_path(tmp_path / "this computer", "video one")
    encode.parent.mkdir()
    encode.write_bytes(b"whole")
    final = tmp_path / "pcloud drive" / "video one_apo8_iris2.mp4"
    final.parent.mkdir()
    return encode, final


def test_a_whole_file_moves_onto_another_drive(tmp_path):
    encode, final = _an_unfinished_encode_and_its_place(tmp_path)

    with _each_folder_on_a_drive_of_its_own():
        move_a_whole_file(encode, final)

    assert (final.read_bytes(), list(final.parent.iterdir()), encode.exists()) == (b"whole", [final], False)


def test_a_file_on_its_way_to_another_drive_has_a_name_pclouds_sync_and_the_apps_pass_over(tmp_path):
    encode, final = _an_unfinished_encode_and_its_place(tmp_path)
    written: list[Path] = []
    copied = shutil.copyfile

    def seen(source, target):
        written.append(Path(target))
        return copied(source, target)

    with _each_folder_on_a_drive_of_its_own(), patch("shutil.copyfile", seen):
        move_a_whole_file(encode, final)

    assert [(path.parent, path.suffix, is_partial(path.name)) for path in written] == [(final.parent, ".part", True)]


def test_a_move_onto_another_drive_that_fails_partway_keeps_the_file_and_leaves_no_piece_of_it(tmp_path):
    encode, final = _an_unfinished_encode_and_its_place(tmp_path)

    def cut_short(_source, target):
        Path(target).write_bytes(b"wh")
        raise OSError("the drive went away")

    with _each_folder_on_a_drive_of_its_own(), patch("shutil.copyfile", cut_short), \
            pytest.raises(OSError, match="went away"):
        move_a_whole_file(encode, final)

    assert (encode.read_bytes(), list(final.parent.iterdir())) == (b"whole", [])


def test_an_encode_takes_the_place_of_an_upscale_on_another_drive(tmp_path):
    encode, final = _an_unfinished_encode_and_its_place(tmp_path)

    with _each_folder_on_a_drive_of_its_own():
        take_its_place(encode, final)

    assert (final.read_bytes(), list(final.parent.iterdir()), encode.exists()) == (b"whole", [final], False)


def test_an_encode_replaces_an_older_upscale_on_another_drive_and_keeps_its_place_by_date(tmp_path):
    encode, final = _an_unfinished_encode_and_its_place(tmp_path)
    final.write_bytes(b"old")
    os.utime(final, (_THE_OLD_FILES_DATE, _THE_OLD_FILES_DATE))

    with _each_folder_on_a_drive_of_its_own():
        take_its_place(encode, final)

    assert (final.read_bytes(), encode.exists()) == (b"whole", False)
    assert _THE_OLD_FILES_DATE < final.stat().st_mtime <= _THE_OLD_FILES_DATE + 1
