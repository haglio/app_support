from __future__ import annotations

import ctypes
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from typing import NamedTuple

from app_support.win32_loader import load_dll

_PROCESSES_AND_THEIR_THREADS = 5
_TOO_SMALL = 0xC0000004
_ROOM_FOR_THE_TABLE = 1 << 20
_TICKS_A_SECOND = 10_000_000
_THREAD_STATES = ("initialized", "ready", "running", "standby", "terminated", "waiting", "in transition",
                  "deferred ready")
_WAITING = _THREAD_STATES.index("waiting")
_WAIT_REASONS = (
    "Executive", "FreePage", "PageIn", "PoolAllocation", "DelayExecution", "Suspended", "UserRequest",
    "WrExecutive", "WrFreePage", "WrPageIn", "WrPoolAllocation", "WrDelayExecution", "WrSuspended", "WrUserRequest",
    "WrEventPair", "WrQueue", "WrLpcReceive", "WrLpcReply", "WrVirtualMemory", "WrPageOut", "WrRendezvous",
    "WrKeyedEvent", "WrTerminated", "WrProcessInSwap", "WrCpuRateControl", "WrCalloutStack", "WrKernel",
    "WrResource", "WrPushLock", "WrMutex", "WrQuantumEnd", "WrDispatchInt", "WrPreempted", "WrYieldExecution",
    "WrFastMutex", "WrGuardedMutex", "WrRundown", "WrAlertByThreadId", "WrDeferredPreempt")


class Activity(NamedTuple):
    processor_s: float
    read: int
    written: int
    other: int
    threads: Counter[str]


class _ProcessRecord(ctypes.Structure):
    _fields_ = [("next_at", ctypes.c_uint32), ("thread_count", ctypes.c_uint32), ("_to_times", ctypes.c_byte * 0x20),
                ("user_ticks", ctypes.c_int64), ("kernel_ticks", ctypes.c_int64),
                ("_to_pid", ctypes.c_byte * 0x18), ("pid", ctypes.c_uint64), ("_to_transfers", ctypes.c_byte * 0x90),
                ("read", ctypes.c_int64), ("written", ctypes.c_int64), ("other", ctypes.c_int64)]


class _ThreadRecord(ctypes.Structure):
    _fields_ = [("_to_state", ctypes.c_byte * 0x44), ("state", ctypes.c_uint32), ("wait_reason", ctypes.c_uint32),
                ("_to_end", ctypes.c_byte * 4)]


def windows_table_of_processes(*, query: Callable[..., int] | None = None) -> bytes:
    query = load_dll("ntdll").NtQuerySystemInformation if query is None else query
    room, needed = _ROOM_FOR_THE_TABLE, ctypes.c_ulong(0)
    while True:
        table = ctypes.create_string_buffer(room)
        status = query(_PROCESSES_AND_THEIR_THREADS, table, ctypes.c_ulong(room), ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0:
            return table.raw
        if status != _TOO_SMALL:
            raise OSError(f"NtQuerySystemInformation failed: 0x{status:08x}")
        room = max(needed.value, room) + _ROOM_FOR_THE_TABLE


def activity_of(pid: int, *, table: Callable[[], bytes] = windows_table_of_processes) -> Activity:
    everything = table()
    at, process = next((found for found in _processes_in(everything) if found[1].pid == pid), (0, None))
    if process is None:
        raise ProcessLookupError(f"no process {pid}")
    threads = (_ThreadRecord * process.thread_count).from_buffer_copy(everything, at + ctypes.sizeof(_ProcessRecord))
    return Activity(processor_s=(process.user_ticks + process.kernel_ticks) / _TICKS_A_SECOND,
                    read=process.read, written=process.written, other=process.other,
                    threads=Counter(_doing(thread) for thread in threads))


def _processes_in(table: bytes) -> Iterator[tuple[int, _ProcessRecord]]:
    at = 0
    while True:
        record = _ProcessRecord.from_buffer_copy(table, at)
        yield at, record
        if not record.next_at:
            return
        at += record.next_at


def _doing(thread: _ThreadRecord) -> str:
    if thread.state == _WAITING:
        return f"waiting for {_named(_WAIT_REASONS, thread.wait_reason, 'reason')}"
    return _named(_THREAD_STATES, thread.state, "state")


def _named(names: Sequence[str], number: int, kind: str) -> str:
    return names[number] if number < len(names) else f"{kind} {number}"
