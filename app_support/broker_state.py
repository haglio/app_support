from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .bell import NewsListener
from .file_channel import publish_whole
from .osr2_device import Osr2Mode, Osr2Trouble
from .processes import is_running
from .state_files import BROKER_STATE


@dataclass(frozen=True)
class BrokerState:
    pid: int
    mode: Osr2Mode
    trouble: Osr2Trouble | None
    connected: bool = True

    @property
    def running(self) -> bool:
        return self.connected or self.trouble is Osr2Trouble.NOT_FOUND


NO_BROKER = BrokerState(pid=0, mode=Osr2Mode.OFF, trouble=None, connected=False)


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


def _said(state_dir: Path) -> BrokerState:
    return read(Path(state_dir) / BROKER_STATE) or NO_BROKER


def running(state_dir: Path) -> bool:
    return _said(state_dir).running


def mode(state_dir: Path) -> Osr2Mode:
    return _said(state_dir).mode


def trouble(state_dir: Path) -> Osr2Trouble | None:
    return _said(state_dir).trouble


class BrokerStateFile:
    def __init__(self, path: Path, *, on_news: Callable[[], None] | None = None) -> None:
        self._path = path
        self._on_news = on_news
        self.latest: BrokerState | None = None
        self._news = NewsListener(self._heard, paths=[path], process=self._broker, name="broker news")
        self.latest = read(path)
        self._news.ring()

    def _broker(self) -> int | None:
        return self.latest.pid if self.latest else None

    def _heard(self) -> None:
        said = read(self._path)
        if said == self.latest:
            return
        self.latest = said
        if self._on_news is not None:
            self._on_news()

    def close(self) -> None:
        self._news.close()
