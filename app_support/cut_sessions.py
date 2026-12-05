from __future__ import annotations

from pathlib import Path

from app_support.json_store import read_json_or_empty
from app_support.video_ids import REFERENCE_ID_KEY, REFERENCE_PATH_KEY
from app_support.video_names import strip_processing_suffixes

FOLDER = "sessions"


def folder_in(checkout: Path) -> Path:
    return Path(checkout) / FOLDER


def video_cut_into(cut: Path, sessions: Path) -> dict[str, str]:
    named = Path(cut).stem
    session = read_json_or_empty(Path(sessions) / f"{named}.json") or read_json_or_empty(
        Path(sessions) / f"{strip_processing_suffixes(named)}.json")
    return {key: named for key in (REFERENCE_ID_KEY, REFERENCE_PATH_KEY)
            if isinstance(named := session.get(key), str) and named}
