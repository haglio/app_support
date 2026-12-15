from __future__ import annotations

from app_support.exit_codes import exit_code_said


def test_a_small_exit_code_is_said_as_a_plain_number():
    assert exit_code_said(3) == "exit code 3"


def test_a_windows_crash_code_is_said_in_hex_with_what_ends_a_program_that_way():
    assert exit_code_said(0xC0000409).startswith("exit code 0xC0000409, a fail-fast: the C runtime's abort")


def test_a_crash_code_python_hands_back_as_a_negative_number_is_said_as_windows_writes_it():
    assert exit_code_said(0xC0000005 - 2**32) == "exit code 0xC0000005, an access violation"
