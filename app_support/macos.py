from __future__ import annotations

import ctypes
import os
import struct
from pathlib import Path

_PROC_PIDTBSDINFO, _SIZEOF_PROC_BSDINFO, _PBI_PPID_OFFSET, _PBI_START_TVSEC_OFFSET = 3, 136, 16, 120
_CTL_KERN, _KERN_ARGMAX, _KERN_PROCARGS2 = 1, 8, 49
_PROC_PIDPATHINFO_MAXSIZE = 4096


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def _libproc():
    return ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)


def lock_alone(path: Path) -> int:
    import fcntl  # noqa: PLC0415

    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        raise
    return descriptor


def pids() -> list[int]:
    libproc = _libproc()
    room = libproc.proc_listallpids(None, 0) + 64
    found = (ctypes.c_int * room)()
    count = libproc.proc_listallpids(found, ctypes.sizeof(found))
    return [pid for pid in found[:max(count, 0)] if pid]


def parent_and_start(pid: int) -> tuple[int, float] | None:
    answer = ctypes.create_string_buffer(_SIZEOF_PROC_BSDINFO)
    if _libproc().proc_pidinfo(pid, _PROC_PIDTBSDINFO, 0, answer, _SIZEOF_PROC_BSDINFO) != _SIZEOF_PROC_BSDINFO:
        return None
    (parent,) = struct.unpack_from("I", answer.raw, _PBI_PPID_OFFSET)
    seconds, microseconds = struct.unpack_from("QQ", answer.raw, _PBI_START_TVSEC_OFFSET)
    return parent, seconds + microseconds / 1e6


def exe_of(pid: int) -> str:
    path = ctypes.create_string_buffer(_PROC_PIDPATHINFO_MAXSIZE)
    length = _libproc().proc_pidpath(pid, path, _PROC_PIDPATHINFO_MAXSIZE)
    return path.raw[:length].decode("utf-8", "replace") if length > 0 else ""


def arguments_and_environment(pid: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    libc = _libc()
    space = ctypes.c_int()
    size = ctypes.c_size_t(ctypes.sizeof(space))
    asked = (ctypes.c_int * 2)(_CTL_KERN, _KERN_ARGMAX)
    if libc.sysctl(asked, 2, ctypes.byref(space), ctypes.byref(size), None, 0) != 0:
        return (), ()
    answer = ctypes.create_string_buffer(space.value)
    size = ctypes.c_size_t(space.value)
    asked = (ctypes.c_int * 3)(_CTL_KERN, _KERN_PROCARGS2, pid)
    if libc.sysctl(asked, 3, answer, ctypes.byref(size), None, 0) != 0:
        return (), ()
    return split_arguments_and_environment(answer.raw[:size.value])


def split_arguments_and_environment(raw: bytes) -> tuple[tuple[str, ...], tuple[str, ...]]:
    (count,) = struct.unpack_from("i", raw, 0)
    executable_ends = raw.index(b"\0", 4)
    rest = raw[executable_ends:].lstrip(b"\0")
    strings = [part.decode("utf-8", "replace") for part in rest.split(b"\0")]
    arguments = tuple(strings[:count])
    environment = []
    for entry in strings[count:]:
        if not entry:
            break
        environment.append(entry)
    return arguments, tuple(environment)
