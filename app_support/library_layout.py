from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import asdict, astuple, dataclass, fields, replace
from itertools import product
from pathlib import Path, PurePath

from app_support import funscript, haglio_settings, mirrored_tree
from app_support.video_names import UPSCALE_SUFFIX, VIDEO_SUFFIXES, strip_processing_suffixes

ITEMS = mirrored_tree.REORGANIZED_LIBRARY_DIR_NAME
METADATA, FUNSCRIPTS, AUDIO = "metadata", "funscripts", "audio"
INBOX, ORIGINALS, ENHANCED, TRASH = "inbox", "originals", "enhanced", "trash"
NON_TRASH = "non_trash"
IMAGES, VIDEOS = "images", "videos"
FLAT, VR = "2D", "VR"
UNSPECIFIED_GEOMETRY = "unspecified_geometry"
AI, NON_AI = "AI", "non_AI"
ORIGENERATOR, EXTERNAL_SITE = "origenerator", "external_site"
TRAINING, POSES = "training", "poses"
FULL, CLIPS = "full", "clips"
GENAUMACHER = "genaumacher"
NEVER_ENHANCED = frozenset({POSES, TRAINING})

_STAGES_WHAT_IS_ENHANCED_GOES_THROUGH = (INBOX, ORIGINALS, ENHANCED, TRASH)
_STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE = (NON_TRASH, TRASH)
_STAGES = {ITEMS: _STAGES_WHAT_IS_ENHANCED_GOES_THROUGH, METADATA: _STAGES_WHAT_IS_ENHANCED_GOES_THROUGH,
           FUNSCRIPTS: _STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE, AUDIO: _STAGES_OF_WHAT_ENHANCING_LEAVES_ALONE}
_MADE_BY = (ORIGENERATOR, EXTERNAL_SITE)
PORTRAIT, LANDSCAPE = "portrait", "landscape"
GEOMETRIES = (PORTRAIT, LANDSCAPE)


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


CUT_FROM_NO_SORTED_VIDEO = "other"


def place_of_a_cut(cut_from: Place | None, *, vr: bool, kept_among: str) -> Place:
    sorted_under = (CUT_FROM_NO_SORTED_VIDEO if cut_from is None or cut_from.made_by_a_model
                    else cut_from.subcategory)
    return Place(INBOX, kept_among, VR if vr else FLAT, UNSPECIFIED_GEOMETRY, NON_AI, GENAUMACHER, sorted_under)


def place_filed_at(file: PurePath) -> Place | None:
    found = _holding_tree_and_place_of(file)
    return None if found is None else found[2]


def filed_again(item: Path, **layers: str) -> Path | None:
    return _filed(item, **layers)


def enhanced_copy_of(original: Path) -> Path | None:
    filed = _filed(original, stage=ENHANCED)
    return None if filed is None else filed.with_name(f"{Path(original).stem}{UPSCALE_SUFFIX}.mp4")


def sent_copy_of(original: Path) -> Path | None:
    filed = place_filed_at(original)
    return None if filed is None else _filed(original, **asdict(filed.in_the_inbox()))


def kept_for(item: Path) -> tuple[Path | None, Path | None, Path | None]:
    record = _filed(item, tree=METADATA, name=f"{Path(item).stem}.json")
    return (record, funscript_of(item), sound_of(item))


def original_of(enhanced: Path) -> Path | None:
    return _beside(enhanced, ITEMS, lambda filed: ORIGINALS, Path(enhanced).suffix)


def original_on_disk(enhanced: Path) -> Path | None:
    where = original_of(enhanced)
    if where is None:
        return None
    return next((found for suffix in dict.fromkeys((where.suffix, *VIDEO_SUFFIXES))
                 if (found := where.with_suffix(suffix)).is_file()), None)


def funscript_of(video: Path) -> Path | None:
    return _beside(video, FUNSCRIPTS, _trashed_or_not, ".funscript")


def sound_of(flick: Path) -> Path | None:
    return _beside(flick, AUDIO, _trashed_or_not, ".mp3")


def _trashed_or_not(filed: Place) -> str:
    return TRASH if filed.stage == TRASH else NON_TRASH


def _beside(item: Path, tree: str, stage_for: Callable[[Place], str], suffix: str) -> Path | None:
    filed = place_filed_at(item)
    if filed is None:
        return None
    return _filed(item, tree=tree, name=f"{strip_processing_suffixes(Path(item).stem)}{suffix}",
                  stage=stage_for(filed))


def _filed(item: Path, *, tree: str | None = None, name: str | None = None, **layers: str) -> Path | None:
    found = _library_tree_and_place_of(item)
    if found is None:
        return None
    library, own_tree, filed = found
    return replace(filed, **layers).folder_in(library, tree or own_tree) / (name or Path(item).name)


def _library_tree_and_place_of(file: PurePath) -> tuple[Path, str, Place] | None:
    found = _holding_tree_and_place_of(file)
    if found is None:
        return None
    holding, tree, filed = found
    return _library_trashing_to(holding) if filed.stage == TRASH else holding, tree, filed


def _holding_tree_and_place_of(file: PurePath) -> tuple[Path, str, Place] | None:
    folders = PurePath(file).parent.parts
    for at, folder in enumerate(folders):
        layers = folders[at + 1:at + 1 + len(fields(Place))]
        if len(layers) == len(fields(Place)) and layers[0] in _STAGES.get(folder, ()):
            return Path(*folders[:at]), folder, Place(*layers)
    return None


def _library_trashing_to(holding: Path) -> Path:
    return Path(haglio_settings.value("library_root")) if holding == haglio_settings.trash_in_pcloud() else holding


def everywhere_filed(in_the_library: Path) -> tuple[Path, ...]:
    in_pcloud, library = haglio_settings.trash_in_pcloud(), Path(haglio_settings.value("library_root"))
    if in_pcloud is None or not in_the_library.is_relative_to(library / ITEMS / TRASH):
        return (in_the_library,)
    return in_the_library, in_pcloud / in_the_library.relative_to(library)


@dataclass(frozen=True)
class Filing:
    library: Path
    reorganized: bool

    @property
    def _trees_of_today(self) -> Path:
        return Path(self.library) / mirrored_tree.LIBRARY_DIR_NAME

    @property
    def items(self) -> Path:
        return Path(self.library) / ITEMS if self.reorganized else self._trees_of_today / mirrored_tree.LIBRARY_DIR_NAME

    @property
    def reorganized_items(self) -> Path | None:
        return self.items if self.reorganized else None

    @property
    def records(self) -> Path:
        return Path(self.library) / METADATA if self.reorganized else self._trees_of_today / METADATA

    def record_of(self, item: Path) -> Path | None:
        return mirrored_tree.record_path(item, self.records)

    def script_of(self, video: Path) -> Path | None:
        if self.reorganized:
            return funscript_of(video)
        return funscript.script_of(video, library=self.items,
                                   scripts_tree=funscript.scripts_tree_in(self._trees_of_today))


def every_folder(*, subcategories: Mapping[str, Iterable[str]], projections: Iterable[str],
                 flicks: str) -> Iterator[Path]:
    geometries = {FLAT: GEOMETRIES, VR: tuple(projections)}
    item_types = {ITEMS: (IMAGES, VIDEOS, flicks), METADATA: (IMAGES, VIDEOS, flicks),
                  FUNSCRIPTS: (VIDEOS,), AUDIO: (VIDEOS, flicks)}
    categories = {
        (IMAGES, AI): _MADE_BY, (IMAGES, NON_AI): (TRAINING, POSES),
        (VIDEOS, AI): _MADE_BY, (VIDEOS, NON_AI): (FULL, CLIPS),
        (flicks, AI): _MADE_BY[:1], (flicks, NON_AI): (GENAUMACHER,),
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
