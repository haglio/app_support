from __future__ import annotations

from pathlib import Path

from app_support.json_store import locked_update

FAVORITE_KEY = "favorite"
PAGE_KEY = "web_url"


def is_favorite(record: dict) -> bool:
    return record.get(FAVORITE_KEY) is True


def mark(record_path: Path, favorite: bool, *, page: str = "") -> bool:
    record_path = Path(record_path)
    if not favorite and not record_path.exists():
        return False

    def marked(record: dict) -> dict | None:
        wanted = {key: value for key, value in record.items()
                  if favorite or key not in (FAVORITE_KEY, PAGE_KEY)}
        if favorite:
            wanted[FAVORITE_KEY] = True
            if page:
                wanted[PAGE_KEY] = page
        return wanted if wanted != record else None

    try:
        return locked_update(record_path, marked) is not None
    except ValueError:
        return False
