from __future__ import annotations

import os
import subprocess
import sys
import threading

from app_support.broker_state import (
    NO_BROKER,
    BrokerState,
    BrokerStateFile,
    mode,
    publish,
    read,
    running,
    trouble,
)
from app_support.osr2_device import Osr2Mode, Osr2Trouble
from app_support.state_files import BROKER_STATE
from app_support.testing import a_broker_says


def test_what_the_broker_publishes_is_what_an_app_reads(tmp_path):
    path = tmp_path / "broker_state.txt"
    said = BrokerState(pid=os.getpid(), mode=Osr2Mode.AUTO, trouble=None)

    publish(path, said)

    assert read(path) == said


def test_no_broker_has_said_anything_reads_as_no_broker(tmp_path):
    assert read(tmp_path / "broker_state.txt") is None


def test_a_broker_whose_process_has_ended_reads_as_no_broker(tmp_path):
    path = tmp_path / "broker_state.txt"
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait()
    publish(path, BrokerState(pid=ended.pid, mode=Osr2Mode.CONTROLLED, trouble=Osr2Trouble.NOT_FOUND))

    assert read(path) is None


def test_an_app_hears_the_broker_end_without_a_word_from_it(tmp_path):
    path = tmp_path / "broker_state.txt"
    broker = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    publish(path, BrokerState(pid=broker.pid, mode=Osr2Mode.AUTO, trouble=None))
    heard = threading.Event()
    watched = BrokerStateFile(path, on_news=heard.set)
    try:
        assert watched.latest is not None

        broker.stdin.close()

        assert heard.wait()
        assert watched.latest is None
    finally:
        watched.close()
        broker.wait()


def test_an_app_hears_what_the_broker_says_next(tmp_path):
    path = tmp_path / "broker_state.txt"
    publish(path, BrokerState(pid=os.getpid(), mode=Osr2Mode.OFF, trouble=Osr2Trouble.NOT_FOUND))
    heard = threading.Event()
    watched = BrokerStateFile(path, on_news=heard.set)
    try:
        publish(path, BrokerState(pid=os.getpid(), mode=Osr2Mode.AUTO, trouble=None))

        assert heard.wait()
        assert watched.latest == BrokerState(pid=os.getpid(), mode=Osr2Mode.AUTO, trouble=None)
    finally:
        watched.close()


def test_a_broker_counts_as_running_while_it_holds_the_port_or_finds_no_osr2():
    assert BrokerState(pid=1, mode=Osr2Mode.OFF, trouble=None, connected=True).running
    assert BrokerState(pid=1, mode=Osr2Mode.OFF, trouble=Osr2Trouble.NOT_FOUND, connected=False).running
    assert not BrokerState(pid=1, mode=Osr2Mode.OFF, trouble=Osr2Trouble.NOT_ANSWERING, connected=False).running


def test_an_app_asking_once_gets_the_brokers_word_from_the_state_folder(tmp_path):
    publish(tmp_path / BROKER_STATE, BrokerState(pid=os.getpid(), mode=Osr2Mode.AUTO, trouble=None))

    assert (running(tmp_path), mode(tmp_path), trouble(tmp_path)) == (True, Osr2Mode.AUTO, None)


def test_with_no_broker_the_osr2_reads_as_off_and_the_broker_as_stopped(tmp_path):
    assert (running(tmp_path), mode(tmp_path), trouble(tmp_path)) == (False, Osr2Mode.OFF, None)


def test_a_test_can_stand_in_for_a_running_broker_in_one_line(tmp_path):
    a_broker_says(tmp_path, Osr2Mode.CONTROLLED)

    assert (running(tmp_path), mode(tmp_path), trouble(tmp_path)) == (True, Osr2Mode.CONTROLLED, None)


def test_what_no_broker_says_reads_as_an_osr2_off_with_the_broker_stopped():
    assert (NO_BROKER.running, NO_BROKER.mode, NO_BROKER.trouble) == (False, Osr2Mode.OFF, None)
