from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from app_support.bell import (
    LISTENERS_PER_PATH,
    ListeningBell,
    NewsListener,
    PublishedFile,
    WrittenSinceAsked,
    bell_name,
    ring,
)
from app_support.file_channel import append_command, publish_whole


def test_every_writer_names_the_bell_the_same_way_whatever_its_slashes_and_case():
    assert bell_name(Path("C:/Example/State/status.txt")) == bell_name(
        "c:\\example\\state\\STATUS.TXT")
    assert bell_name("C:/Example/State/status.txt") == "Local\\Haglio_c__example_state_status_txt"


def test_a_ring_from_another_writer_wakes_the_bell(tmp_path):
    path = tmp_path / "status.txt"
    bell = ListeningBell(path)
    try:
        assert bell.wait(0) is False
        assert ring(path) is True
        assert bell.wait(None) is True
        assert bell.wait(0) is False
    finally:
        bell.close()


def test_a_ring_with_nobody_listening_does_nothing(tmp_path):
    assert ring(tmp_path / "nobody_listens.txt") is False


def test_every_app_listening_to_one_file_hears_each_ring(tmp_path):
    path = tmp_path / "status.txt"
    bells = [ListeningBell(path) for _ in range(LISTENERS_PER_PATH)]
    try:
        assert ring(path) is True
        assert [bell.wait(None) for bell in bells] == [True] * LISTENERS_PER_PATH
    finally:
        for bell in bells:
            bell.close()


def _rung_by_another_process(path: Path) -> None:
    subprocess.run([sys.executable, "-c", "import sys; from app_support.bell import ring; ring(sys.argv[1])",
                    str(path)], check=True, env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})


def test_a_bell_hands_each_ring_from_another_process_to_its_listener_before_it_wakes_a_waiter(tmp_path):
    path = tmp_path / "status.txt"
    heard: list[str] = []
    bell = ListeningBell(path, on_ring=lambda: heard.append("rang"))
    try:
        _rung_by_another_process(path)
        assert bell.wait(None) is True
        assert heard == ["rang"]
    finally:
        bell.close()


def test_a_file_published_whole_rings_its_bell(tmp_path):
    path = tmp_path / "status.txt"
    bell = ListeningBell(path)
    try:
        assert publish_whole(path, "playing=1\n") is True
        assert bell.wait(None) is True
    finally:
        bell.close()


def test_a_command_sent_to_a_file_rings_its_bell(tmp_path):
    path = tmp_path / "cmd.txt"
    bell = ListeningBell(path)
    try:
        assert append_command(path, "PARK") is True
        assert bell.wait(None) is True
    finally:
        bell.close()


def test_a_published_file_is_read_once_at_the_start_and_once_for_each_news_of_it(tmp_path):
    path = tmp_path / "status.txt"
    publish_whole(path, "one\n")
    reads: list[str] = []

    def read(p: Path) -> str:
        reads.append(p.read_text(encoding="utf-8"))
        return reads[-1]

    heard = threading.Event()
    published = PublishedFile(path, read, on_news=heard.set)
    try:
        assert published.latest == "one\n"
        publish_whole(path, "two\n")
        heard.wait()
        assert (published.latest, reads) == ("two\n", ["one\n", "two\n"])
    finally:
        published.close()


def test_a_bell_in_the_ringing_process_has_heard_the_ring_by_the_time_ring_returns(tmp_path):
    listener_may_go_on = threading.Event()
    bell = ListeningBell(tmp_path / "cmd.txt", on_ring=listener_may_go_on.wait)
    try:
        ring(tmp_path / "cmd.txt")

        assert bell.wait(0)
    finally:
        listener_may_go_on.set()
        bell.close()


def test_a_file_is_taken_as_written_when_first_asked_and_then_only_once_its_bell_rings(tmp_path):
    path = tmp_path / "status.txt"
    written = WrittenSinceAsked(path)
    try:
        first, again = written(), written()
        ring(path)

        assert (first, again, written(), written()) == (True, False, True, False)
    finally:
        written.close()


def test_a_file_whose_bell_cannot_be_heard_is_taken_as_written_each_time_asked(tmp_path):
    path = tmp_path / "status.txt"
    others = [ListeningBell(path) for _ in range(LISTENERS_PER_PATH)]
    written = WrittenSinceAsked(path)
    try:
        assert [written() for _ in range(3)] == [True, True, True]
    finally:
        written.close()
        for bell in others:
            bell.close()


class _Heard:
    def __init__(self) -> None:
        self.times = threading.Semaphore(0)

    def __call__(self) -> None:
        self.times.release()


def test_one_listener_hears_every_path_it_was_given_and_one_it_is_given_later(tmp_path):
    heard = _Heard()
    listener = NewsListener(heard, paths=[tmp_path / "first", tmp_path / "second"], name="test")
    try:
        ring(tmp_path / "first")
        heard.times.acquire()
        ring(tmp_path / "second")
        heard.times.acquire()
        listener.listen_to(tmp_path / "third")
        ring(tmp_path / "third")
        heard.times.acquire()
    finally:
        listener.close()


def test_a_listener_hears_the_process_it_names_end(tmp_path):
    running = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    watched = [running.pid]
    heard = _Heard()

    def ended() -> None:
        watched[0] = None
        heard()

    listener = NewsListener(ended, process=lambda: watched[0], name="test")
    try:
        running.communicate(b"\n")
        heard.times.acquire()
    finally:
        listener.close()


def test_a_listener_may_be_closed_by_what_it_calls(tmp_path):
    closed = threading.Event()

    def heard() -> None:
        listener.close()
        closed.set()

    listener = NewsListener(heard, name="test")

    listener.ring()

    closed.wait()


def test_a_closed_listener_calls_nothing_more(tmp_path):
    heard = _Heard()
    listener = NewsListener(heard, paths=[tmp_path / "first"], name="test")

    listener.close()
    ring(tmp_path / "first")

    assert not heard.times.acquire(blocking=False)


def test_a_path_more_programs_listen_to_than_usual_rings_every_one_of_them(tmp_path):
    path = tmp_path / "news"
    bells = [ListeningBell(path, listeners=LISTENERS_PER_PATH + 1) for _ in range(LISTENERS_PER_PATH + 1)]
    try:
        ring(path, listeners=LISTENERS_PER_PATH + 1)

        assert [bell.wait(None) for bell in bells] == [True] * (LISTENERS_PER_PATH + 1)
        assert all(bell.hears for bell in bells)
    finally:
        for bell in bells:
            bell.close()
