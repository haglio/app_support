from __future__ import annotations

from pathlib import PurePath

from app_support import library_layout

AI_FOLDER = (library_layout.FLAT, library_layout.AI)


def is_ai_video(path: PurePath) -> bool:
    filed = library_layout.place_filed_at(path)
    if filed is not None:
        return filed.made_by_a_model
    parts = PurePath(path).parent.parts
    return any(parts[at:at + len(AI_FOLDER)] == AI_FOLDER for at in range(len(parts)))
