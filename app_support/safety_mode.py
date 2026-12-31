from __future__ import annotations

from pathlib import Path

from app_support import haglio_settings


def record_file() -> Path:
    return haglio_settings.the_computers_haglio_folder() / "safety_mode.json"
