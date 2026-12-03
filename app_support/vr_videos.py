from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from app_support import vr_projection

VR_FILENAME_TOKENS: tuple[str, ...] = tuple(hint for hint, _ in vr_projection.HINTS_IN_A_FILE_NAME)


def is_vr_video(video_path: str | Path, vr_dirs: Sequence[Path | str]) -> bool:
    path = Path(video_path)
    name = path.name.lower()
    return any(token in name for token in VR_FILENAME_TOKENS) or in_a_vr_folder(path, vr_dirs)


def in_a_vr_folder(video_path: str | Path, vr_dirs: Sequence[Path | str]) -> bool:
    path = Path(video_path)
    for root in vr_dirs:
        try:
            path.relative_to(Path(root))
        except ValueError:
            continue
        return True
    return False
