from __future__ import annotations

from app_support.library_layout import GEOMETRIES

RECORDED_GEOMETRY = "geometry"


def geometry_entries(geometry: str) -> dict[str, str]:
    return {RECORDED_GEOMETRY: geometry}


def geometry_recorded_in(record: dict) -> str:
    video = record.get("video")
    if not isinstance(video, dict):
        return ""
    geometry = video.get(RECORDED_GEOMETRY)
    return geometry if geometry in GEOMETRIES else ""
