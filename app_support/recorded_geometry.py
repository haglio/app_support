from __future__ import annotations

from app_support.library_layout import GEOMETRIES

RECORDED_GEOMETRY = "orientation"
_READ_UNDER = ("geometry", RECORDED_GEOMETRY)


def geometry_recorded_in(record: dict) -> str:
    video = record.get("video")
    if not isinstance(video, dict):
        return ""
    return next((video[key] for key in _READ_UNDER if video.get(key) in GEOMETRIES), "")
