from __future__ import annotations

from app_support.library_layout import GEOMETRIES

RECORDED_GEOMETRY = "geometry"
_SAID_BEFORE_2026_12_15 = "orientation"
GEOMETRY_KEYS = (RECORDED_GEOMETRY, _SAID_BEFORE_2026_12_15)


def geometry_entries(geometry: str) -> dict[str, str]:
    return {RECORDED_GEOMETRY: geometry}


def geometry_recorded_in(record: dict) -> str:
    video = record.get("video")
    if not isinstance(video, dict):
        return ""
    return next((video[key] for key in GEOMETRY_KEYS if video.get(key) in GEOMETRIES), "")


def said_with_the_word_geometry(record: dict) -> dict:
    video = record.get("video")
    if not isinstance(video, dict) or _SAID_BEFORE_2026_12_15 not in video:
        return record
    renamed = {key: value for key, value in video.items() if key != _SAID_BEFORE_2026_12_15}
    renamed.setdefault(RECORDED_GEOMETRY, video[_SAID_BEFORE_2026_12_15])
    return {**record, "video": renamed}
