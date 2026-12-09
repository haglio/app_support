from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .bell import INFINITE, WAIT_OBJECT_0, PublishedFile
from .file_channel import publish_whole
from .osr2_device import Osr2Mode, Osr2Trouble
from .processes import is_running
from .state_files import BROKER_STATE
from .win32_loader import WIN32_AVAILABLE, load_dll

_kernel32 = load_dll("kernel32", use_last_error=True)
_kernel32.CreateEventW.restype = ctypes.wintypes.HANDLE
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.wintypes.BOOL, ctypes.wintypes.BOOL,
                                   ctypes.wintypes.LPCWSTR]
_kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]
_kernel32.SetEvent.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.WaitForMultipleObjects.restype = ctypes.wintypes.DWORD
_kernel32.WaitForMultipleObjects.argtypes = [ctypes.wintypes.DWORD, ctypes.c_void_p, ctypes.wintypes.BOOL,
                                             ctypes.wintypes.DWORD]
_kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]


@dataclass(frozen=True)
class BrokerState:
    pid: int
    mode: Osr2Mode
    trouble: Osr2Trouble | None
    connected: bool = True

    @property
    def running(self) -> bool:
        return self.connected or self.trouble is Osr2Trouble.NOT_FOUND


def publish(path: Path, state: BrokerState) -> bool:
    return publish_whole(path, json.dumps({
        "pid": state.pid, "mode": state.mode.value,
        "trouble": state.trouble.value if state.trouble else None, "connected": state.connected,
    }))


def read(path: Path) -> BrokerState | None:
    try:
        said = json.loads(path.read_text(encoding="utf-8"))
        trouble = said["trouble"]
        state = BrokerState(pid=said["pid"], mode=Osr2Mode(said["mode"]),
                            trouble=Osr2Trouble(trouble) if trouble else None,
                            connected=bool(said["connected"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return state if is_running(state.pid) else None


def running(state_dir: Path) -> bool:
    state = read(Path(state_dir) / BROKER_STATE)
    return state is not None and state.running


def mode(state_dir: Path) -> Osr2Mode:
    state = read(Path(state_dir) / BROKER_STATE)
    return Osr2Mode.OFF if state is None else state.mode


def trouble(state_dir: Path) -> Osr2Trouble | None:
    state = read(Path(state_dir) / BROKER_STATE)
    return None if state is None else state.trouble


_SYNCHRONIZE = 0x00100000


class BrokerStateFile:
    def __init__(self, path: Path, *, on_news: Callable[[], None] | None = None) -> None:
        self._path = path
        self._on_news = on_news
        self._closing = False
        self._news = _kernel32.CreateEventW(None, False, False, None) if WIN32_AVAILABLE else None
        self._said = PublishedFile(path, read, on_news=self._heard)
        self.latest: BrokerState | None = self._said.latest
        self._ending = None
        if self._news:
            self._ending = threading.Thread(target=self._wait_for_the_broker_to_end, daemon=True,
                                            name="broker ending")
            self._ending.start()

    def _heard(self) -> None:
        self._update(self._said.latest)
        if self._news:
            _kernel32.SetEvent(self._news)

    def _update(self, state: BrokerState | None) -> None:
        self.latest = state
        if self._on_news is not None:
            self._on_news()

    def _wait_for_the_broker_to_end(self) -> None:
        while not self._closing:
            state = self.latest
            broker = _kernel32.OpenProcess(_SYNCHRONIZE, False, state.pid) if state else None
            try:
                handles = (ctypes.wintypes.HANDLE * 2)(self._news, broker) if broker else \
                    (ctypes.wintypes.HANDLE * 1)(self._news)
                woke = _kernel32.WaitForMultipleObjects(len(handles), handles, False, INFINITE)
            finally:
                if broker:
                    _kernel32.CloseHandle(broker)
            if woke == WAIT_OBJECT_0 + 1 and not self._closing:
                self._update(read(self._path))

    def close(self) -> None:
        self._said.close()
        if not self._news:
            return
        self._closing = True
        _kernel32.SetEvent(self._news)
        if self._ending is not None:
            self._ending.join()
        _kernel32.CloseHandle(self._news)
        self._news = None
