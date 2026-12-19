from __future__ import annotations

import json
import os
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from . import site_chrome
from .broker_state import BrokerState, publish
from .haglio_settings import SETTINGS_ENV
from .state_files import BROKER_STATE
from .subprocess_utils import hidden_subprocess_kwargs


def give_the_trash_a_place_in_pcloud(library: Path, monkeypatch: Any) -> Path:
    trash, settings = library / "pcloud/trash", library / "haglio_settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"library_root": str(library), "trash_in_pcloud": str(trash)}), encoding="utf-8")
    monkeypatch.setenv(SETTINGS_ENV, str(settings))
    return trash


def keep_the_sites_chrome_in(folder: Path, monkeypatch: Any) -> Path:
    monkeypatch.setattr(site_chrome, "the_computers_haglio_folder", lambda: folder)
    return site_chrome.profile()


def link_the_vr_videos_to_pcloud(library: Path) -> None:
    in_pcloud, linked = library / "pcloud/VR", library / "items/originals/videos/VR"
    in_pcloud.mkdir(parents=True)
    linked.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(linked), str(in_pcloud)],
                   check=True, capture_output=True, **hidden_subprocess_kwargs())


def no_wait_for_a_held_file(**how: Any):
    return patch("app_support.file_channel.time.sleep", **how)


def file_channel_clock_at(now: float):
    return patch("app_support.file_channel.time", SimpleNamespace(time=lambda: now, sleep=lambda _s: None))


def stood_down(answer: bool):
    return patch("app_support.peer_watch.is_stood_down", return_value=answer)


def stood_down_asking(**how: Any):
    return patch("app_support.peer_watch.is_stood_down", **how)


def stand_down_written():
    return patch("app_support.peer_watch.stand_down")


def stand_down_cleared():
    return patch("app_support.peer_watch.clear_stand_down")


def mutex_free():
    return patch("app_support.win32.try_acquire_mutex", return_value=object())


def error_popup(**how: Any):
    return patch("app_support.win32.show_error_popup", **how)


def app_id_claimed(**how: Any):
    return patch("app_support.win32.set_app_user_model_id", **how)


def app_id_already_claimed(app_id: str | None):
    return patch("app_support.win32.claimed_app_user_model_id", return_value=app_id)


def pinned_shortcuts_stamped(**how: Any):
    return patch("app_support.win32.stamp_pinned_shortcuts", **how)


def window_dressed(**how: Any):
    return patch("app_support.win32.dress_window", **how)


def no_taskbar_description():
    return patch("app_support.win32.described_taskbar_app", return_value=None)


def logging_left_alone():
    return patch("app_support.logging_utils.configure_logging")


def exception_hooks_left_alone():
    return patch("app_support.logging_utils.install_exception_logging")


def origenerator_handed_over(**how: Any):
    return patch("app_support.origenerator_handoff.hand_over", **how)


def osr2_slot_at(port: int):
    return patch("app_support.ports.OSR2_SLOT", port)


def screens_measured_as(screens: Any):
    return patch("app_support.loading_screen.screens", return_value=screens)


def start_again_stand_in(**how: Any):
    return patch("app_support.production_update.start_again_after", **how)


def processes_listed(**how: Any):
    return patch("app_support.processes.running", **how)


def process_alive(**how: Any):
    return patch("app_support.processes.is_running", **how)


def process_exe(**how: Any):
    return patch("app_support.processes.exe_of", **how)


def process_terminated(**how: Any):
    return patch("app_support.processes.terminate", **how)


def process_suspended(**how: Any):
    return patch("app_support.processes.suspend", **how)


def process_resumed(**how: Any):
    return patch("app_support.processes.resume", **how)


@contextmanager
def update_waiting_for(checkout: Path) -> Iterator[None]:
    with patch("app_support.production_update.UP_BEFORE_AN_UPDATE_S", 0.0), \
            patch("app_support.production_update.waits_for_programs_to_close",
                  side_effect=lambda asked: asked == checkout):
        yield


def no_session_live():
    return patch("app_support.live_session.LIVE_SESSION", f"Local\\app-support-test-{uuid.uuid4().hex}")


def ffprobe_answering(answers: dict[str, str]):
    def answered(command, **_how):
        asked = command[command.index("-show_entries") + 1] if "-show_entries" in command else None
        return subprocess.CompletedProcess(command, 0, f"{answers.get(asked, '')}\n".encode(), b"")
    return patch("app_support.video_probe.run_process_tree", side_effect=answered)


def ffprobe_missing():
    return patch("app_support.video_probe.run_process_tree", side_effect=FileNotFoundError("ffprobe"))


@dataclass
class StandInWindows:
    on_top: set[int] = field(default_factory=set)
    minimized: set[int] = field(default_factory=set)
    hidden: set[int] = field(default_factory=set)
    out_of_alt_tab: set[int] = field(default_factory=set)
    children: dict[int, int] = field(default_factory=dict)
    done: list[tuple] = field(default_factory=list)
    stacked: list[int] = field(default_factory=list)

    def root_of(self, hwnd):
        return self.children.get(hwnd, hwnd)

    def is_shown(self, hwnd):
        return hwnd not in self.hidden

    def is_minimized(self, hwnd):
        return hwnd in self.minimized

    def top_to_bottom(self, hwnds):
        return sorted(hwnds, key=lambda hwnd: self.stacked.index(hwnd) if hwnd in self.stacked else len(self.stacked))

    def is_on_top(self, hwnd):
        return hwnd in self.on_top

    def shown_top_to_bottom(self):
        return [hwnd for hwnd in self.stacked
                if hwnd not in self.hidden and hwnd not in self.minimized]

    def kept_out_of_alt_tab(self, hwnd):
        return hwnd in self.out_of_alt_tab

    def keep_out_of_alt_tab(self, hwnd):
        self.out_of_alt_tab.add(hwnd)
        self.done.append(("out of alt-tab", hwnd))

    def let_back_into_alt_tab(self, hwnd):
        self.out_of_alt_tab.discard(hwnd)
        self.done.append(("into alt-tab", hwnd))

    def restore_without_activating(self, hwnd):
        self.minimized.discard(hwnd)
        self.done.append(("restore", hwnd))

    def stack_under(self, hwnd, above):
        self.done.append(("under", hwnd, above))

    def raise_over_every_window_not_on_top(self, hwnd):
        self.done.append(("raise", hwnd))

    def stacking(self):
        return [step for step in self.done if step[0] in ("under", "raise")]


def a_broker_says(state_dir: Path, mode: Any, *, trouble: Any = None, connected: bool = True) -> None:
    publish(Path(state_dir) / BROKER_STATE,
            BrokerState(pid=os.getpid(), mode=mode, trouble=trouble, connected=connected))
