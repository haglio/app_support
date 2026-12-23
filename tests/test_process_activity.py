from __future__ import annotations

import ctypes
import os
import struct
import sys
import threading
import time
from collections import Counter

import pytest

from app_support.process_activity import (
    Activity,
    Program,
    activity_of,
    programs_running,
    windows_table_of_processes,
)

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows' table of processes")

READY, RUNNING, WAITING = 1, 2, 5
USER_REQUEST, QUEUE = 6, 15
TOO_SMALL = ctypes.c_int32(0xC0000004).value
ACCESS_DENIED = ctypes.c_int32(0xC0000022).value


def _a_thread(state: int, wait_reason: int = 0) -> bytes:
    record = bytearray(0x50)
    struct.pack_into("<II", record, 0x44, state, wait_reason)
    return bytes(record)


def _a_process(pid: int, *threads: bytes, user_s: float = 0, kernel_s: float = 0,
               read: int = 0, written: int = 0, other: int = 0, started: int = 0, parent: int = 0,
               priority: int = 8, image: ctypes.Array[ctypes.c_wchar] | None = None) -> bytes:
    record = bytearray(0x100)
    struct.pack_into("<q", record, 0x20, started)
    if image is not None:
        struct.pack_into("<HHxxxxQ", record, 0x38, len(image.value) * 2, len(image) * 2, ctypes.addressof(image))
    struct.pack_into("<i", record, 0x48, priority)
    struct.pack_into("<Q", record, 0x58, parent)
    struct.pack_into("<I", record, 0x04, len(threads))
    struct.pack_into("<qq", record, 0x28, int(user_s * 10_000_000), int(kernel_s * 10_000_000))
    struct.pack_into("<Q", record, 0x50, pid)
    struct.pack_into("<qqq", record, 0xE8, read, written, other)
    return bytes(record) + b"".join(threads)


def _the_table_of(*processes: bytes) -> bytes:
    table = b""
    for place, process in enumerate(processes):
        is_last = place == len(processes) - 1
        table += struct.pack("<I", 0 if is_last else len(process)) + process[4:]
    return table


def test_a_processs_activity_is_read_out_of_windows_table_of_them_all():
    table = _the_table_of(
        _a_process(4, _a_thread(RUNNING), user_s=99),
        _a_process(7, _a_thread(WAITING, USER_REQUEST), _a_thread(WAITING, USER_REQUEST), _a_thread(WAITING, QUEUE),
                   _a_thread(READY, USER_REQUEST), user_s=1.5, kernel_s=0.5, read=10, written=20, other=30),
        _a_process(9, _a_thread(RUNNING)))

    assert activity_of(7, table=lambda: table) == Activity(
        processor_s=2.0, read=10, written=20, other=30,
        threads=Counter({"waiting for UserRequest": 2, "waiting for WrQueue": 1, "ready": 1}))


def test_a_thread_state_or_wait_windows_has_added_since_is_told_by_its_number():
    table = _the_table_of(_a_process(7, _a_thread(WAITING, 200), _a_thread(90)))

    assert activity_of(7, table=lambda: table).threads == Counter({"waiting for reason 200": 1, "state 90": 1})


def test_a_process_that_has_ended_has_no_activity_to_read():
    with pytest.raises(ProcessLookupError):
        activity_of(8, table=lambda: _the_table_of(_a_process(7)))


@windows_only
def test_this_process_is_seen_running_with_the_processor_time_it_has_used():
    seen = activity_of(os.getpid())

    assert seen.threads["running"] >= 1
    assert seen.threads.total() >= threading.active_count()
    assert 0 < seen.processor_s <= time.process_time() + 1
    assert seen.read > 0


def _windows_answering_once_given(room: int, record: bytes):
    asked_with: list[int] = []

    def query(_kind, buffer, size, needed) -> int:
        asked_with.append(size.value)
        if size.value < room:
            needed._obj.value = room
            return TOO_SMALL
        ctypes.memmove(buffer, record, len(record))
        return 0
    return query, asked_with


def test_the_table_is_asked_for_again_with_more_room_when_it_has_outgrown_what_it_was_given():
    record = _the_table_of(_a_process(7))
    query, asked_with = _windows_answering_once_given(5_000_000, record)

    assert windows_table_of_processes(query=query).raw.startswith(record)
    assert len(asked_with) == 2


def test_a_table_windows_refuses_is_an_error_rather_than_an_idle_process():
    with pytest.raises(OSError, match="0xc0000022"):
        windows_table_of_processes(query=lambda *_: ACCESS_DENIED)


def test_every_program_running_is_listed_by_its_number_and_start_but_the_idle_processors_own():
    image = ctypes.create_unicode_buffer("made-up.exe")
    table = _the_table_of(
        _a_process(0, user_s=900),
        _a_process(7, _a_thread(RUNNING), started=50, parent=4, priority=10, image=image, user_s=1.5, kernel_s=0.5),
        _a_process(9, started=60))

    assert programs_running(table=lambda: table) == {
        (7, 50): Program(pid=7, parent=4, started=50, image="made-up.exe", priority=10, seconds=2.0),
        (9, 60): Program(pid=9, parent=0, started=60, image="", priority=8, seconds=0.0)}


@windows_only
def test_this_program_is_listed_with_its_image_and_what_started_it():
    [this_one] = [program for program in programs_running().values() if program.pid == os.getpid()]

    assert this_one.parent == os.getppid()
    assert this_one.image.lower().startswith("python")
