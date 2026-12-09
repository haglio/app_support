from __future__ import annotations

import ctypes
import ctypes.wintypes
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from .win32_loader import WIN32_AVAILABLE, load_dll

_kernel32 = load_dll("kernel32", use_last_error=True)
_kernel32.CreateEventW.restype = ctypes.wintypes.HANDLE
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.wintypes.BOOL, ctypes.wintypes.BOOL,
                                   ctypes.wintypes.LPCWSTR]
_kernel32.OpenEventW.restype = ctypes.wintypes.HANDLE
_kernel32.OpenEventW.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL,
                                 ctypes.wintypes.LPCWSTR]
_kernel32.SetEvent.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.WaitForSingleObject.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = ctypes.wintypes.DWORD
_kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]
_kernel32.WaitForMultipleObjects.restype = ctypes.wintypes.DWORD
_kernel32.WaitForMultipleObjects.argtypes = [ctypes.wintypes.DWORD, ctypes.c_void_p, ctypes.wintypes.BOOL,
                                             ctypes.wintypes.DWORD]
_SYNCHRONIZE = 0x00100000

EVENT_MODIFY_STATE = 0x0002
ERROR_ALREADY_EXISTS = 183
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0
_LONGEST_NAME = 250
LISTENERS_PER_PATH = 4


def bell_name(path: str | Path, listener: int = 0) -> str:
    name = r"Local\Haglio_" + re.sub(r"[^a-z0-9]", "_", str(path).lower())
    return name if listener == 0 else f"{name}_{listener}"


def ring(path: str | Path) -> bool:
    if not WIN32_AVAILABLE:
        return False
    heard = False
    for listener in range(LISTENERS_PER_PATH):
        heard |= _ring_one(bell_name(path, listener))
    return heard


def _ring_one(name: str) -> bool:
    if len(name) > _LONGEST_NAME:
        return False
    handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(_kernel32.SetEvent(handle))
    finally:
        _kernel32.CloseHandle(handle)


class Bell(Protocol):
    def wait(self, timeout: float | None) -> bool: ...

    def ring_here(self) -> None: ...

    def close(self) -> None: ...


def _a_bell_of_its_own(path: str | Path):
    for listener in range(LISTENERS_PER_PATH):
        name = bell_name(path, listener)
        if len(name) > _LONGEST_NAME:
            return None
        ctypes.set_last_error(0)
        handle = _kernel32.CreateEventW(None, False, False, name)
        if not handle:
            return None
        if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
            return handle
        _kernel32.CloseHandle(handle)
    return None


class ListeningBell:
    def __init__(self, path: str | Path, *, on_ring: Callable[[], None] | None = None) -> None:
        self._rung = threading.Event()
        self._on_ring = on_ring
        self._closing = False
        self._handle = _a_bell_of_its_own(path) if WIN32_AVAILABLE else None
        self._listener: threading.Thread | None = None
        if self._handle:
            self._listener = threading.Thread(target=self._listen, daemon=True,
                                              name=f"bell {Path(path).name}")
            self._listener.start()

    @property
    def hears(self) -> bool:
        return bool(self._handle)

    def wait(self, timeout: float | None) -> bool:
        rang = self._rung.wait(timeout)
        self._rung.clear()
        return rang

    def ring_here(self) -> None:
        self._rung.set()

    def close(self) -> None:
        if not self._handle:
            return
        self._closing = True
        _kernel32.SetEvent(self._handle)
        if self._listener is not None:
            self._listener.join()
        _kernel32.CloseHandle(self._handle)
        self._handle = None

    def _listen(self) -> None:
        while _kernel32.WaitForSingleObject(self._handle, INFINITE) == WAIT_OBJECT_0:
            if self._closing:
                return
            if self._on_ring is not None:
                self._on_ring()
            self._rung.set()


class PublishedFile[T]:
    def __init__(self, path: Path, read: Callable[[Path], T], *,
                 on_news: Callable[[], None] | None = None) -> None:
        self._path = path
        self._read = read
        self._on_news = on_news
        self._bell = ListeningBell(path, on_ring=self._heard)
        self.latest: T = read(path)

    def _heard(self) -> None:
        self.latest = self._read(self._path)
        if self._on_news is not None:
            self._on_news()

    def close(self) -> None:
        self._bell.close()


class Wakeup:
    def __init__(self) -> None:
        self._handle = _kernel32.CreateEventW(None, False, False, None)

    def ring(self) -> None:
        _kernel32.SetEvent(self._handle)

    def close(self) -> None:
        _kernel32.CloseHandle(self._handle)

    def wait_for_a_ring_or_the_end_of(self, pid: int | None) -> bool:
        process = _kernel32.OpenProcess(_SYNCHRONIZE, False, pid) if pid else None
        try:
            handles = ((ctypes.wintypes.HANDLE * 2)(self._handle, process) if process
                       else (ctypes.wintypes.HANDLE * 1)(self._handle))
            woke = _kernel32.WaitForMultipleObjects(len(handles), handles, False, INFINITE)
        finally:
            if process:
                _kernel32.CloseHandle(process)
        return woke == WAIT_OBJECT_0 + 1
