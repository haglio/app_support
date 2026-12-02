from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import astuple, dataclass, fields, replace
from itertools import product
from pathlib import Path

from app_support.video_names import strip_processing_suffixes

ITEMS, METADATA, FUNSCRIPTS, AUDIO = "items", "metadata", "funscripts", "audio"
INBOX, ORIGINALS, ENHANCED, TRASH = "inbox", "originals", "enhanced", "trash"
NON_TRASH = "non_trash"
IMAGES, VIDEOS = "images", "videos"
FLAT, VR = "2D", "VR"
UNSPECIFIED_GEOMETRY = "unspecified_geometry"
AI, NON_AI = "AI", "non_AI"
NEVER_ENHANCED = frozenset({"poses", "training"})

_STAGES_WHAT_IS_ENHANCED_GOES_THROUGH = (INBOX, ORIGINALS, ENHANCED, TRASH)
_STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE = (NON_TRASH, TRASH)
_STAGES = {ITEMS: _STAGES_WHAT_IS_ENHANCED_GOES_THROUGH, METADATA: _STAGES_WHAT_IS_ENHANCED_GOES_THROUGH,
           FUNSCRIPTS: _STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE, AUDIO: _STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE}
_MADE_BY = ("origenerator", "external_site")

_ORIENTATIONS = ("portrait", "landscape")


@dataclass(frozen=True)
class Place:
    stage: str
    item_type: str
    presentation: str
    geometry: str
    intelligence: str
    category: str
    subcategory: str

    def folder_in(self, library: Path, tree: str) -> Path:
        return Path(library).joinpath(tree, *astuple(self))

    @property
    def made_by_a_model(self) -> bool:
        return self.intelligence == AI

    def in_the_inbox(self) -> Place:
        return replace(self, stage=INBOX, geometry=UNSPECIFIED_GEOMETRY)

    def enhanced(self) -> Place | None:
        if self.presentation == VR or self.category in NEVER_ENHANCED:
            return None
        return replace(self, stage=ENHANCED)


def place_of(file: Path, library: Path) -> Place | None:
    try:
        tree, *layers, _name = Path(file).relative_to(library).parts
    except ValueError:
        return None
    return Place(*layers) if tree in _STAGES and len(layers) == len(fields(Place)) else None


def record_of(item: Path, library: Path) -> Path:
    filed = Path(item).relative_to(Path(library) / ITEMS)
    return (Path(library) / METADATA / filed).with_suffix(".json")


def funscript_of(video: Path, library: Path) -> Path:
    return _kept_whatever_the_stage(video, library, FUNSCRIPTS, ".funscript")


def sound_of(flick: Path, library: Path) -> Path:
    return _kept_whatever_the_stage(flick, library, AUDIO, ".mp3")


def _kept_whatever_the_stage(item: Path, library: Path, tree: str, suffix: str) -> Path:
    filed = place_of(item, library)
    kept = replace(filed, stage=TRASH if filed.stage == TRASH else NON_TRASH)
    return kept.folder_in(library, tree) / f"{strip_processing_suffixes(Path(item).stem)}{suffix}"


def every_folder(*, subcategories: Mapping[str, Iterable[str]], projections: Iterable[str],
                 flicks: str) -> Iterator[Path]:
    geometries = {FLAT: _ORIENTATIONS, VR: tuple(projections)}
    item_types = {ITEMS: (IMAGES, VIDEOS, flicks), METADATA: (IMAGES, VIDEOS, flicks),
                  FUNSCRIPTS: (VIDEOS,), AUDIO: (flicks,)}
    categories = {
        (IMAGES, AI): _MADE_BY, (IMAGES, NON_AI): ("training", "poses"),
        (VIDEOS, AI): _MADE_BY, (VIDEOS, NON_AI): ("full", "clips"),
        (flicks, AI): _MADE_BY[:1], (flicks, NON_AI): ("genaumacher",),
    }
    for tree, stages in _STAGES.items():
        for stage, item_type, (presentation, measured) in product(stages, item_types[tree], geometries.items()):
            unmeasured_while_waiting = (UNSPECIFIED_GEOMETRY,) if stage == INBOX else measured
            for geometry, intelligence in product(unmeasured_while_waiting, (AI, NON_AI)):
                for category in categories[item_type, intelligence]:
                    for subcategory in subcategories[category]:
                        place = Place(stage, item_type, presentation, geometry, intelligence, category, subcategory)
                        if stage != ENHANCED or place.enhanced() is not None:
                            yield Path(tree, *astuple(place))
