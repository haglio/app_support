from __future__ import annotations

from app_support.library_layout import GEOMETRIES

RECORDED_GEOMETRY = "geometry"
_WORD_A_WARM_GUN_OLDER_THAN_2026_12_15_READS = "orientation"
GEOMETRY_KEYS = (RECORDED_GEOMETRY, _WORD_A_WARM_GUN_OLDER_THAN_2026_12_15_READS)


def geometry_entries(geometry: str) -> dict[str, str]:
    return dict.fromkeys(GEOMETRY_KEYS, geometry)


def geometry_recorded_in(record: dict) -> str:
    video = record.get("video")
    if not isinstance(video, dict):
        return ""
    return next((video[key] for key in GEOMETRY_KEYS if video.get(key) in GEOMETRIES), "")
