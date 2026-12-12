from __future__ import annotations

import ctypes
import ctypes.wintypes
import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from .bell import Wakeup
from .win32_loader import WIN32_AVAILABLE, load_dll

_kernel32 = load_dll("kernel32", use_last_error=True)
_kernel32.FindFirstChangeNotificationW.restype = ctypes.wintypes.HANDLE
_kernel32.FindFirstChangeNotificationW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.BOOL,
                                                   ctypes.wintypes.DWORD]
_kernel32.FindNextChangeNotification.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.FindCloseChangeNotification.argtypes = [ctypes.wintypes.HANDLE]

_A_NAME_CHANGED = 0x1 | 0x2
_NO_WATCH = ctypes.wintypes.HANDLE(-1).value


class FolderNews:
    def __init__(self, folders: Iterable[Path], *, on_change: Callable[[], None]) -> None:
        self._on_change = on_change
        self._watches = [watch for folder in folders if (watch := _watch(folder))] if WIN32_AVAILABLE else []
        self._stop = Wakeup() if self._watches else None
        self._listener: threading.Thread | None = None
        if self._watches:
            self._listener = threading.Thread(target=self._listen, daemon=True, name="folder news")
            self._listener.start()

    def close(self) -> None:
        if self._listener is None:
            return
        self._stop.ring()
        self._listener.join()
        self._listener = None
        for watch in self._watches:
            _kernel32.FindCloseChangeNotification(watch)
        self._stop.close()

    def _listen(self) -> None:
        while (changed := self._stop.wait_for_a_ring_or_one_of(self._watches)) is not None:
            self._on_change()
            _kernel32.FindNextChangeNotification(self._watches[changed])


def _watch(folder: Path):
    handle = _kernel32.FindFirstChangeNotificationW(str(folder), True, _A_NAME_CHANGED)
    return None if not handle or handle == _NO_WATCH else handle
