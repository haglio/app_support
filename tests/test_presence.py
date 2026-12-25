from __future__ import annotations

import math

import pytest

from app_support import presence


def _since(*, input_s: float, disconnected_s: float | None) -> float:
    return presence.seconds_since_he_was_here(since_input=lambda: input_s, since_disconnected=lambda: disconnected_s)


def test_with_no_remote_session_ever_he_was_here_at_the_last_input():
    assert _since(input_s=20.0, disconnected_s=None) == 20.0


def test_a_remote_session_that_ended_after_the_last_input_took_him_with_it():
    assert _since(input_s=20.0, disconnected_s=5.0) == math.inf


def test_input_since_a_remote_session_ended_is_his():
    assert _since(input_s=5.0, disconnected_s=20.0) == 5.0


def test_a_refusal_to_read_the_input_clock_reaches_the_caller():
    def refuse() -> float:
        raise OSError("GetLastInputInfo failed")

    with pytest.raises(OSError, match="GetLastInputInfo"):
        presence.seconds_since_he_was_here(since_input=refuse, since_disconnected=lambda: None)


def test_the_end_of_a_remote_session_is_read_from_the_time_windows_stamped_on_it():
    record = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
              "<TimeCreated SystemTime='2026-01-02T03:04:05.5000000Z'/></System></Event>")

    assert presence.seconds_since_a_remote_session_ended(
        newest=lambda log, query: record, now=lambda: 1767323055.5) == 10.0


def test_a_computer_nobody_connected_to_has_no_remote_session_to_have_ended():
    assert presence.seconds_since_a_remote_session_ended(newest=lambda log, query: None, now=lambda: 0.0) is None
