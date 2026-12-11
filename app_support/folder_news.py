from __future__ import annotations

import ctypes
import ctypes.wintypes
import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from .win32_loader import WIN32_AVAILABLE, load_dll

_kernel32 = load_dll("kernel32", use_last_error=True)
_kernel32.FindFirstChangeNotificationW.restype = ctypes.wintypes.HANDLE
_kernel32.FindFirstChangeNotificationW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.BOOL,
                                                   ctypes.wintypes.DWORD]
_kernel32.FindNextChangeNotification.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.FindCloseChangeNotification.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.CreateEventW.restype = ctypes.wintypes.HANDLE
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.wintypes.BOOL, ctypes.wintypes.BOOL,
                                   ctypes.wintypes.LPCWSTR]
_kernel32.SetEvent.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.WaitForMultipleObjects.restype = ctypes.wintypes.DWORD
_kernel32.WaitForMultipleObjects.argtypes = [ctypes.wintypes.DWORD, ctypes.POINTER(ctypes.wintypes.HANDLE),
                                             ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]

_A_NAME_CHANGED = 0x1 | 0x2
_NO_WATCH = ctypes.wintypes.HANDLE(-1).value
_INFINITE = 0xFFFFFFFF
_WAIT_OBJECT_0 = 0


class FolderNews:
    def __init__(self, folders: Iterable[Path], *, on_change: Callable[[], None]) -> None:
        self._on_change = on_change
        self._watches = [watch for folder in folders if (watch := _watch(folder))] if WIN32_AVAILABLE else []
        self._stop = _kernel32.CreateEventW(None, True, False, None) if self._watches else None
        self._listener: threading.Thread | None = None
        if self._watches:
            self._listener = threading.Thread(target=self._listen, daemon=True, name="folder news")
            self._listener.start()

    def close(self) -> None:
        if self._listener is None:
            return
        _kernel32.SetEvent(self._stop)
        self._listener.join()
        self._listener = None
        for watch in self._watches:
            _kernel32.FindCloseChangeNotification(watch)
        _kernel32.CloseHandle(self._stop)

    def _listen(self) -> None:
        handles = (ctypes.wintypes.HANDLE * (len(self._watches) + 1))(self._stop, *self._watches)
        while True:
            ready = _kernel32.WaitForMultipleObjects(len(handles), handles, False, _INFINITE) - _WAIT_OBJECT_0
            if not 1 <= ready < len(handles):
                return
            self._on_change()
            _kernel32.FindNextChangeNotification(handles[ready])


def _watch(folder: Path):
    handle = _kernel32.FindFirstChangeNotificationW(str(folder), True, _A_NAME_CHANGED)
    return None if not handle or handle == _NO_WATCH else handle
