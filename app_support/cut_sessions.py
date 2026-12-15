from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from app_support.json_store import read_json_or_empty
from app_support.video_ids import REFERENCE_ID_KEY, REFERENCE_PATH_KEY
from app_support.video_names import origin_stem, strip_processing_suffixes

FOLDER = "sessions"

FOUND_BY_ITS_ID = "by its id"
FOUND_AT_ITS_PATH = "at its path"
FOUND_BY_ITS_FILE_NAME = "by its file name"
NOT_FOUND = "not at all"


def folder_in(checkout: Path) -> Path:
    return Path(checkout) / FOLDER


def video_cut_into(cut: Path, sessions: Path) -> dict[str, str]:
    named = Path(cut).stem
    session = read_json_or_empty(Path(sessions) / f"{named}.json") or read_json_or_empty(
        Path(sessions) / f"{strip_processing_suffixes(named)}.json")
    return {key: named for key in (REFERENCE_ID_KEY, REFERENCE_PATH_KEY)
            if isinstance(named := session.get(key), str) and named}


@dataclass(frozen=True)
class VideosCutFrom[Video]:
    by_id: Mapping[str, Video]
    by_path: Mapping[str, Video]
    by_name: Mapping[str, frozenset[Video]]

    @classmethod
    def among(cls, videos: Iterable[tuple[Video, Path, str | None]]) -> VideosCutFrom[Video]:
        by_id, by_path, by_name = {}, {}, {}
        for video, path, given in videos:
            by_path[str(Path(path))] = video
            by_name.setdefault(origin_stem(Path(path).stem), set()).add(video)
            if given is not None:
                by_id[given] = video
        return cls(by_id, by_path, {name: frozenset(held) for name, held in by_name.items()})

    def named_by(self, reference: Mapping[str, str]) -> tuple[Video | None, str]:
        if (video := self.by_id.get(reference.get(REFERENCE_ID_KEY, ""))) is not None:
            return video, FOUND_BY_ITS_ID
        if not (path := reference.get(REFERENCE_PATH_KEY)):
            return None, NOT_FOUND
        if (video := self.by_path.get(str(Path(path)))) is not None:
            return video, FOUND_AT_ITS_PATH
        match tuple(self.by_name.get(origin_stem(Path(path).stem), ())):
            case (video,):
                return video, FOUND_BY_ITS_FILE_NAME
        return None, NOT_FOUND
