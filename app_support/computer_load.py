from __future__ import annotations

import ctypes
from typing import NamedTuple

_FILETIME_TICKS_A_SECOND = 10_000_000
_KERNEL32_KEEPING_THE_LOCK = ctypes.PyDLL("kernel32") if hasattr(ctypes, "WinDLL") else None


class ComputerSeconds(NamedTuple):
    busy: float
    all: float

    def busy_share_since(self, earlier: ComputerSeconds) -> float:
        spent = self.all - earlier.all
        return (self.busy - earlier.busy) / spent if spent > 0 else 0.0


def read_computer_seconds() -> ComputerSeconds:
    idle, kernel_with_idle_in_it, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
    if not _KERNEL32_KEEPING_THE_LOCK.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel_with_idle_in_it), ctypes.byref(user)):
        raise OSError("GetSystemTimes failed")
    every = (kernel_with_idle_in_it.value + user.value) / _FILETIME_TICKS_A_SECOND
    return ComputerSeconds(busy=every - idle.value / _FILETIME_TICKS_A_SECOND, all=every)


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                *((name, ctypes.c_ulonglong) for name in (
                    "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                    "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual"))]


class MemoryStatus(NamedTuple):
    physical_free: int
    commit_free: int
    commit_limit: int


def memory_status() -> MemoryStatus:
    status = _MemoryStatusEx(dwLength=ctypes.sizeof(_MemoryStatusEx))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("GlobalMemoryStatusEx failed")
    return MemoryStatus(physical_free=status.ullAvailPhys, commit_free=status.ullAvailPageFile,
                        commit_limit=status.ullTotalPageFile)
