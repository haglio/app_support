from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from app_support.bell import LISTENERS_PER_PATH, ListeningBell, PublishedFile, bell_name, ring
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
