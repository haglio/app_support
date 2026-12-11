from __future__ import annotations

from pathlib import Path

import pytest

from app_support import file_channel
from app_support.file_held_alone import held_alone, let_go_of


def held_until_the_first_wait_on_it(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    held = [held_alone(path)]

    def let_go_while_waiting(_delay_s: float) -> None:
        while held:
            let_go_of(held.pop())

    monkeypatch.setattr(file_channel.time, "sleep", let_go_while_waiting)
