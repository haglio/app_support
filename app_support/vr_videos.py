from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from app_support import library_layout


def is_vr_video(video_path: str | Path, vr_dirs: Sequence[Path | str]) -> bool:
    filed = library_layout.place_filed_at(Path(video_path))
    if filed is not None:
        return filed.presentation == library_layout.VR
    return in_a_vr_folder(video_path, vr_dirs)


def in_a_vr_folder(video_path: str | Path, vr_dirs: Sequence[Path | str]) -> bool:
    path = Path(video_path)
    for root in vr_dirs:
        try:
            path.relative_to(Path(root))
        except ValueError:
            continue
        return True
    return False
