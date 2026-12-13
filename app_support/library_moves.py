from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from app_support import library_layout
from app_support.video_names import strip_processing_suffixes

STAGES_A_VERSION_IS_KEPT_IN = (library_layout.INBOX, library_layout.ORIGINALS, library_layout.ENHANCED)


def into_an_empty_place(held: Path, home: Path) -> None:
    if home.exists():
        return
    home.parent.mkdir(parents=True, exist_ok=True)
    held.replace(home)


def move_with_what_is_kept_for_it(item: Path, home: Path, *, with_what_its_versions_share: bool = True,
                                  move: Callable[[Path, Path], None] = into_an_empty_place) -> None:
    record, *shared_by_every_version = zip(library_layout.kept_for(item), library_layout.kept_for(home), strict=True)
    for held, there in ((item, home), record, *(shared_by_every_version if with_what_its_versions_share else ())):
        if held is not None and there is not None and held.exists():
            move(held, there)


def other_versions_of(item: Path, *, kept_in: Iterable[str] = STAGES_A_VERSION_IS_KEPT_IN) -> list[Path]:
    made_from = strip_processing_suffixes(Path(item).stem)
    folders = [folder for stage in kept_in
               for folder in library_layout.everywhere_filed(library_layout.filed_again(item, stage=stage).parent)]
    return [version for folder in folders if folder.is_dir() for version in folder.iterdir()
            if version != Path(item) and strip_processing_suffixes(version.stem) == made_from]


def filed_again_with_every_version(item: Path, **layers: str) -> Path:
    for version in other_versions_of(item):
        move_with_what_is_kept_for_it(version, library_layout.filed_again(version, **layers),
                                      with_what_its_versions_share=False)
    home = library_layout.filed_again(item, **layers)
    move_with_what_is_kept_for_it(item, home)
    return home
