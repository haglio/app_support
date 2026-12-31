from __future__ import annotations

import io
import os
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import call, patch

import pytest
from held_files import held_until_the_first_wait_on_it

from app_support import file_channel
from app_support.bell import LISTENERS_PER_PATH, ListeningBell, ring
from app_support.drive_testing import files_flushed_to_the_disk
from app_support.file_channel import (
    CommandInbox,
    VerbSender,
    append_command,
    consume_command_file,
    publish_whole,
    read_paused_state,
    read_whole,
    retried_while_held,
    write_flag,
    write_whole,
)
from app_support.file_held_alone import held_alone, let_go_of
from app_support.threading_utils import wait_until

_GENERIC_READ = 0x80000000
_SHARED_WITH_NOBODY = 0
_CREATE_IF_MISSING = 4


def test_append_command_queues_a_verb_without_losing_the_one_before_it(tmp_path: Path):
    path = tmp_path / "cmd.txt"

    assert append_command(path, "SET_ACTIVE 1")
    assert append_command(path, "SET_TCODE_ENABLED 0")

    assert consume_command_file(path, uppercase=False) == ["SET_ACTIVE 1", "SET_TCODE_ENABLED 0"]


def test_append_command_starts_a_line_of_its_own_after_an_unterminated_write(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")

    assert append_command(path, "SET_ACTIVE 1")

    assert consume_command_file(path, uppercase=False) == ["NEXT", "SET_ACTIVE 1"]


def test_append_command_does_not_double_space_a_terminated_file(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT\n", encoding="utf-8")

    assert append_command(path, "PREV")

    assert path.read_text(encoding="utf-8") == "NEXT\nPREV\n"


def test_append_command_creates_the_file_and_its_directory(tmp_path: Path):
    path = tmp_path / "state" / "cmd.txt"

    assert append_command(path, "QUIT")

    assert consume_command_file(path) == ["QUIT"]


def test_a_verb_the_drain_outlasts_is_given_up_with_false_never_a_raise_into_the_loop(tmp_path: Path, held_open):
    path = tmp_path / "cmd.txt"

    with held_open(path, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING):
        assert append_command(path, "NEXT", attempts=2, delay_s=0) is False

    assert consume_command_file(path) == []


class _WriterRunByHand:
    def __init__(self) -> None:
        self.started: list = []

    def __call__(self, write_in_order) -> None:
        self.started.append(write_in_order)

    def run(self) -> None:
        while self.started:
            self.started.pop(0)()


def _sender_run_by_hand() -> tuple[VerbSender, _WriterRunByHand]:
    writer = _WriterRunByHand()
    return VerbSender(sleep=lambda _s: None, start_writer=writer), writer


def test_a_verb_for_a_held_file_is_handed_to_the_writer_instead_of_holding_up_the_caller(
        tmp_path: Path, held_open):
    path = tmp_path / "cmd.txt"
    sender, writer = _sender_run_by_hand()

    with held_open(path, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING) as let_go:
        assert sender.append(path, "LANDSCAPE_OPEN_SLIDESHOW")
        let_go()
        writer.run()

    assert consume_command_file(path) == ["LANDSCAPE_OPEN_SLIDESHOW"]


def test_verbs_sent_while_a_file_is_held_arrive_once_each_in_the_order_sent(tmp_path: Path, held_open):
    path = tmp_path / "cmd.txt"
    sender, writer = _sender_run_by_hand()

    with held_open(path, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING) as let_go:
        for verb in ("PAUSE", "SEEK 10", "RESUME"):
            sender.append(path, verb)
        let_go()
        writer.run()

    assert consume_command_file(path) == ["PAUSE", "SEEK 10", "RESUME"]
    assert len(writer.started) == 0


def test_a_verb_to_a_free_file_waits_behind_one_still_waiting_for_a_held_file(tmp_path: Path, held_open):
    held, free = tmp_path / "held.txt", tmp_path / "free.txt"
    sender, writer = _sender_run_by_hand()
    written = []
    append_line = file_channel._append_line

    def noting_each_write(path: Path, line: str) -> None:
        append_line(path, line)
        written.append(line)

    with patch("app_support.file_channel._append_line", side_effect=noting_each_write), \
            held_open(held, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                      disposition=_CREATE_IF_MISSING) as let_go:
        sender.append(held, "SET_TCODE_ENABLED 0")
        sender.append(free, "SET_TCODE_ENABLED 1")
        assert not free.exists()
        let_go()
        writer.run()

    assert written == ["SET_TCODE_ENABLED 0", "SET_TCODE_ENABLED 1"]


def test_a_verb_the_writer_gives_up_on_is_logged_and_the_verbs_behind_it_still_go(
        tmp_path: Path, held_open, caplog):
    held, free = tmp_path / "held.txt", tmp_path / "free.txt"
    sender, writer = _sender_run_by_hand()

    with held_open(held, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING):
        assert sender.append(held, "NEXT", attempts=9)
        sender.append(free, "PREV")
        writer.run()

    assert "NEXT" in caplog.text
    assert consume_command_file(free) == ["PREV"]
    assert consume_command_file(held) == []


def test_a_held_verb_is_written_by_a_thread_that_keeps_the_program_open_until_it_is_sent(
        tmp_path: Path, held_open):
    path = tmp_path / "cmd.txt"
    sender = VerbSender()

    with held_open(path, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING) as let_go:
        sender.append(path, "QUIT")
        writer = next(thread for thread in threading.enumerate() if thread.name == "verbs in order")
        let_go()
        writer.join()

    assert not writer.daemon
    assert consume_command_file(path) == ["QUIT"]


def test_a_verb_given_up_on_is_logged_by_name(tmp_path: Path, held_open, caplog):
    path = tmp_path / "cmd.txt"

    with held_open(path, access=_GENERIC_READ, share=_SHARED_WITH_NOBODY,
                   disposition=_CREATE_IF_MISSING):
        assert append_command(path, "NEXT", attempts=2, delay_s=0) is False

    assert "NEXT" in caplog.text
    assert str(path) in caplog.text


def test_two_senders_at_once_lose_neither_ones_commands(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    sent_by_each = 400
    both_ready = threading.Barrier(2)

    def send(sender: str) -> None:
        both_ready.wait()
        for number in range(sent_by_each):
            append_command(path, f"{sender} {number}")

    senders = [threading.Thread(target=send, args=(sender,)) for sender in ("NEXT", "PREV")]
    for sender in senders:
        sender.start()
    for sender in senders:
        sender.join()

    arrived = consume_command_file(path, uppercase=False)
    assert sorted(arrived) == sorted(f"{sender} {number}" for sender in ("NEXT", "PREV")
                                     for number in range(sent_by_each))


def test_a_channel_nobody_has_written_to_yet_holds_no_commands(tmp_path: Path):
    path = tmp_path / "cmd.txt"

    result = consume_command_file(path)

    assert result == []


def test_an_emptied_channel_holds_no_commands(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("", encoding="utf-8")

    result = consume_command_file(path)

    assert result == []


def test_one_written_command_comes_back_whole(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")

    result = consume_command_file(path)

    assert result == ["NEXT"]


def test_commands_come_back_one_per_line_in_the_order_written(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("RESUME\nHUD_ON", encoding="utf-8")

    result = consume_command_file(path)

    assert result == ["RESUME", "HUD_ON"]


def test_consume_skips_blank_lines(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("RESUME\n\nHUD_ON\n", encoding="utf-8")

    result = consume_command_file(path)

    assert result == ["RESUME", "HUD_ON"]


def test_consume_takes_the_queue_away(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")

    consume_command_file(path)

    assert not path.exists()
    assert not path.with_suffix(path.suffix + ".consuming").exists()


def test_a_verb_appended_while_the_queue_is_being_read_is_drained_next_tick(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")
    read = file_channel._read_text

    def a_late_verb_arrives_as_the_queue_is_read(claimed: Path) -> str:
        text = read(claimed)
        append_command(path, "LATE")
        return text

    with patch("app_support.file_channel._read_text", side_effect=a_late_verb_arrives_as_the_queue_is_read):
        assert consume_command_file(path) == ["NEXT"]

    assert consume_command_file(path) == ["LATE"]


def test_a_queue_another_program_holds_a_moment_is_drained_once_it_lets_go(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")
    held_until_the_first_wait_on_it(path, monkeypatch)

    assert consume_command_file(path) == ["NEXT"]


def test_a_queue_held_past_every_retry_is_taken_by_the_inbox_once_it_lets_go(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    tries: list[list[str]] = []

    def consume(queue: Path, **how) -> list[str]:
        tries.append(consume_command_file(queue, **how))
        return tries[-1]

    inbox = CommandInbox(path, consume=consume)
    try:
        assert inbox.take() == []
        path.write_text("NEXT", encoding="utf-8")
        held = held_alone(path)
        try:
            ring(path)
            wait_until(lambda: inbox.take() == [] and len(tries) > 1)
        finally:
            let_go_of(held)

        taken: list[str] = []
        wait_until(lambda: taken.extend(inbox.take()) or taken)

        assert taken == ["NEXT"]
    finally:
        inbox.close()


def test_a_verb_appended_after_a_consume_is_read_by_the_next(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")

    assert consume_command_file(path) == ["NEXT"]
    append_command(path, "PAUSE")

    assert consume_command_file(path) == ["PAUSE"]


def test_consume_uppercases_commands(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("resume\nhud_on", encoding="utf-8")

    result = consume_command_file(path)

    assert result == ["RESUME", "HUD_ON"]


def test_with_uppercase_off_nothing_is_folded_the_keyword_is_the_callers_to_fold(tmp_path: Path):
    cmd_file = tmp_path / "cmd.txt"
    cmd_file.write_text("play_file C:/Videos/MyClip.mp4\n", encoding="utf-8")

    commands = consume_command_file(cmd_file, uppercase=False)

    assert commands == ["play_file C:/Videos/MyClip.mp4"]


def test_consume_strips_a_byte_order_mark(tmp_path: Path):
    # A hand-edited command file (Notepad, PowerShell redirection) carries a BOM
    # that would otherwise fuse onto the first verb and match nothing.
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8-sig")

    assert consume_command_file(path) == ["NEXT"]


def test_read_paused_state_reads_flag(tmp_path: Path):
    paused_file = tmp_path / "paused.txt"

    assert read_paused_state(paused_file) is False

    paused_file.write_text("1", encoding="utf-8")
    assert read_paused_state(paused_file) is True

    paused_file.write_text("0", encoding="utf-8")
    assert read_paused_state(paused_file) is False


def test_pause_is_a_state_read_again_and_again_not_an_event_consumed_once(tmp_path: Path):
    paused = tmp_path / "paused.txt"
    write_flag(paused, True)

    assert [read_paused_state(paused) for _ in range(3)] == [True, True, True]


def test_read_paused_state_strips_a_byte_order_mark(tmp_path: Path):
    paused_file = tmp_path / "paused.txt"
    paused_file.write_text("1", encoding="utf-8-sig")

    assert read_paused_state(paused_file) is True


def test_publish_retries_past_a_reader_holding_the_file_open(tmp_path: Path):
    path = tmp_path / "status.txt"
    path.write_text("old\n", encoding="utf-8")
    real_replace = os.replace
    calls = []

    def flaky_replace(src, dst):
        calls.append(src)
        if len(calls) == 1:
            raise PermissionError(5, "Access is denied")
        real_replace(src, dst)

    with patch("app_support.file_channel.os.replace", side_effect=flaky_replace):
        assert publish_whole(path, "new\n") is True

    assert len(calls) == 2
    assert path.read_text(encoding="utf-8") == "new\n"


def test_a_publish_keeps_the_line_endings_the_format_asks_for(tmp_path: Path):
    path = tmp_path / "rows.csv"

    assert publish_whole(path, "one\r\ntwo\r\n", newline="") is True

    assert path.read_bytes() == b"one\r\ntwo\r\n"


def test_bytes_are_published_whole_the_same_way_with_nothing_left_beside_them(tmp_path: Path):
    path = tmp_path / "made up.bin"
    path.write_bytes(b"old")

    assert publish_whole(path, b"\x00new\xff") is True

    assert (path.read_bytes(), [found.name for found in tmp_path.iterdir()]) == (b"\x00new\xff", ["made up.bin"])


@pytest.mark.parametrize("content", ["made up\n", b"made up\n"])
def test_a_file_that_must_outlast_a_crash_reaches_the_disk_before_it_takes_the_old_ones_place(
        tmp_path: Path, content: str | bytes):
    path = tmp_path / "settings.ini"
    path.write_bytes(b"old\n")
    on_the_disk: list[tuple[bytes, bytes]] = []

    def flushed(_handle: int) -> None:
        [unplaced] = tmp_path.glob("*.tmp")
        on_the_disk.append((unplaced.read_bytes().replace(b"\r\n", b"\n"), path.read_bytes()))

    with patch("app_support.file_channel.os.fsync", side_effect=flushed):
        write_whole(path, content, outlasts_a_crash=True)

    assert on_the_disk == [(b"made up\n", b"old\n")]
    assert read_whole(path) == "made up\n"


def test_a_disk_that_refuses_the_flush_still_takes_the_new_file_and_the_log_says_so(tmp_path: Path, caplog):
    path = tmp_path / "settings.ini"
    path.write_text("old", encoding="utf-8")

    with patch("app_support.file_channel.os.fsync", side_effect=OSError("a made-up refusal")):
        assert publish_whole(path, "new", outlasts_a_crash=True) is True

    assert read_whole(path) == "new"
    assert "settings.ini" in caplog.text


def test_only_a_file_that_must_outlast_a_crash_waits_on_the_disk(tmp_path: Path):
    with files_flushed_to_the_disk() as flushed:
        assert publish_whole(tmp_path / "status.txt", "1") is True
        assert publish_whole(tmp_path / "settings.ini", "1", outlasts_a_crash=True) is True

    assert flushed == [(tmp_path / "settings.ini").stat().st_ino]


def test_a_rewrite_that_could_not_land_raises_since_an_unread_false_reads_as_landed(tmp_path: Path):
    path = tmp_path / "session.json"

    with (
        patch("app_support.file_channel.os.replace", side_effect=OSError("held")),
        pytest.raises(OSError, match="could not replace"),
    ):
        write_whole(path, "{}", attempts=1)


def test_a_write_that_landed_says_nothing(tmp_path: Path):
    path = tmp_path / "session.json"

    assert write_whole(path, '{"act": "alpha"}\n') is None

    assert path.read_text(encoding="utf-8") == '{"act": "alpha"}\n'
def test_a_file_that_is_not_there_is_reported_at_once_rather_than_waited_for(tmp_path: Path):
    with (
        patch("app_support.file_channel.time.sleep") as waited,
        pytest.raises(FileNotFoundError),
    ):
        read_whole(tmp_path / "never-written.txt")

    waited.assert_not_called()


def test_an_act_refused_while_its_file_is_held_is_tried_again_on_the_callers_budget():
    answers = iter([PermissionError(13, "Permission denied"), PermissionError(13, "Permission denied"),
                    "moved"])

    def move():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    with patch("app_support.file_channel.time.sleep") as waited:
        assert retried_while_held(move, attempts=3, delay_s=0.2) == "moved"

    assert waited.call_args_list == [call(0.2), call(0.2)]


def test_a_refusal_that_outlasts_the_callers_attempts_is_raised():
    tried = []

    def move():
        tried.append(move)
        raise PermissionError(13, "Permission denied")

    with patch("app_support.file_channel.time.sleep"), pytest.raises(PermissionError):
        retried_while_held(move, attempts=4, delay_s=0.2)

    assert len(tried) == 4


def test_a_write_makes_the_directory_it_writes_into(tmp_path: Path):
    path = tmp_path / "not" / "yet" / "record.json"

    write_whole(path, "{}")

    assert path.is_file()


def test_a_write_that_dies_part_way_leaves_the_old_file_whole(tmp_path: Path):
    path = tmp_path / "record.json"
    path.write_text("the old one", encoding="utf-8")

    with (
        patch("app_support.file_channel.os.replace", side_effect=OSError("interrupted")),
        pytest.raises(OSError, match="could not replace"),
    ):
        write_whole(path, "the new one", attempts=1)

    assert path.read_text(encoding="utf-8") == "the old one"


def test_a_write_that_dies_part_way_leaves_no_temp_file_that_reads_as_someones(tmp_path: Path):
    path = tmp_path / "record.json"

    with (
        patch("app_support.file_channel.os.replace", side_effect=OSError("interrupted")),
        pytest.raises(OSError, match="could not replace"),
    ):
        write_whole(path, "the new one", attempts=1)

    assert list(tmp_path.iterdir()) == []


def test_a_temp_file_another_program_holds_a_moment_after_a_failed_replace_is_still_taken_away(tmp_path: Path):
    path = tmp_path / "record.json"
    real_unlink = Path.unlink
    refused = []

    def held_a_moment(self, *args, **kwargs):
        if not refused:
            refused.append(self)
            raise PermissionError(32, "The process cannot access the file")
        return real_unlink(self, *args, **kwargs)

    with (
        patch("app_support.file_channel.os.replace", side_effect=PermissionError(32, "held")),
        patch("app_support.file_channel.time.sleep"),
        patch.object(Path, "unlink", held_a_moment),
        pytest.raises(OSError, match="could not replace"),
    ):
        write_whole(path, "the new one", attempts=2)

    assert list(tmp_path.iterdir()) == []


class _FileOnAFullDisk(io.FileIO):
    def write(self, _content) -> int:
        raise OSError(28, "There is not enough space on the disk")


def test_a_temp_file_whose_writing_failed_part_way_is_taken_away(tmp_path: Path):
    path = tmp_path / "record.bin"

    with patch("app_support.file_channel._opened_for", lambda _content, temp, newline: _FileOnAFullDisk(temp, "w")):
        assert publish_whole(path, b"the new one") is False

    assert list(tmp_path.iterdir()) == []


def test_two_publishers_of_one_file_never_share_a_temp_file_and_the_run_loop_hears_false_never_a_raise(tmp_path: Path):
    path = tmp_path / "status.txt"
    shared = path.with_suffix(".tmp")
    still_open = ExitStack()

    def hold_it_open_and_fail(src, _dst):
        still_open.enter_context(Path(src).open(encoding="utf-8"))  # noqa: SIM115
        raise OSError("held")

    with still_open, patch("app_support.file_channel.os.replace",
                           side_effect=hold_it_open_and_fail):
        landed = publish_whole(path, "one\n", attempts=1)

    assert landed is False
    assert not shared.exists(), "the temp file is named for the file, not for the writer"


def test_a_queue_a_writer_holds_this_instant_is_left_intact_for_the_next_drain(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    path.write_text("NEXT", encoding="utf-8")

    with path.open(encoding="utf-8"):
        assert consume_command_file(path) == []

    assert consume_command_file(path) == ["NEXT"]


def _counting_consume(taken: list[Path]):
    def consume(path: Path, **how) -> list[str]:
        taken.append(path)
        return consume_command_file(path, **how)
    return consume


def test_an_inbox_takes_the_commands_sent_before_it_was_opened(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    append_command(path, "park")
    inbox = CommandInbox(path)
    try:
        assert inbox.take() == ["PARK"]
    finally:
        inbox.close()


def test_an_inbox_nobody_has_written_to_since_does_not_read_its_file_again(tmp_path: Path):
    path, taken = tmp_path / "cmd.txt", []
    inbox = CommandInbox(path, consume=_counting_consume(taken))
    try:
        for _ in range(5):
            inbox.take()

        assert taken == [path]
    finally:
        inbox.close()


def test_an_inbox_takes_a_command_the_moment_its_sender_says_so(tmp_path: Path):
    path, rung = tmp_path / "cmd.txt", threading.Event()
    inbox = CommandInbox(path, on_news=rung.set)
    try:
        inbox.take()
        append_command(path, "resume")
        rung.wait()

        assert inbox.take() == ["RESUME"]
    finally:
        inbox.close()


def test_an_inbox_left_without_a_bell_of_its_own_reads_its_file_each_time_instead(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    others = [ListeningBell(path) for _ in range(LISTENERS_PER_PATH)]
    inbox = CommandInbox(path)
    try:
        inbox.take()
        (path).write_text("park\n", encoding="utf-8")

        assert inbox.take() == ["PARK"]
    finally:
        inbox.close()
        for bell in others:
            bell.close()


def test_an_inbox_takes_its_commands_the_way_each_take_asks(tmp_path: Path):
    path = tmp_path / "cmd.txt"
    append_command(path, "Play_file Made Up.mp4")
    inbox = CommandInbox(path)
    try:
        assert inbox.take(uppercase=False) == ["Play_file Made Up.mp4"]
    finally:
        inbox.close()
