from __future__ import annotations

from app_support.library_layout import GEOMETRIES

RECORDED_GEOMETRY = "geometry"
_READ_UNDER = (RECORDED_GEOMETRY, "orientation")


def geometry_recorded_in(record: dict) -> str:
    video = record.get("video")
    if not isinstance(video, dict):
        return ""
    return next((video[key] for key in _READ_UNDER if video.get(key) in GEOMETRIES), "")
