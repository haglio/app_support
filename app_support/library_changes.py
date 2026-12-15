from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app_support import haglio_settings, library_layout
from app_support.video_names import VIDEO_SUFFIXES, could_be_finished, strip_processing_suffixes

GONE, ENHANCED_GONE, MOVED = "gone", "enhanced gone", "moved"
REDATED, DATED_LATER = "redated", "dated later"


@dataclass(frozen=True)
class Kept:
    size: int
    modified_ns: int


@dataclass(frozen=True)
class Change:
    kind: str
    path: Path
    to: Path | None = None


RECORDED_TREES = (library_layout.ITEMS, library_layout.FUNSCRIPTS, library_layout.AUDIO)


def recorded(library: Path) -> dict[Path, Kept]:
    kept: dict[Path, Kept] = {}
    for tree in RECORDED_TREES:
        _record_the_folder(Path(library) / tree, Path(tree), kept)
    return kept


def _record_the_folder(folder: Path, relative: Path, kept: dict[Path, Kept]) -> None:
    try:
        with os.scandir(folder) as listing:
            entries = list(listing)
    except OSError:
        return
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            _record_the_folder(Path(entry.path), relative / entry.name, kept)
        elif entry.is_file(follow_symlinks=False) and could_be_finished(entry.name):
            stat = entry.stat(follow_symlinks=False)
            kept[relative / entry.name] = Kept(stat.st_size, stat.st_mtime_ns)


class CheckedJob:
    def __init__(self) -> None:
        self._items: set[str] = set()

    def worked_on(self, *files: Path) -> None:
        self._items.update(_item_of(Path(file)) for file in files)

    def meant(self, path: Path) -> bool:
        return _item_of(path) in self._items


def _item_of(file: Path) -> str:
    return strip_processing_suffixes(file.stem).lower()


@contextmanager
def checked(job: str, *, library: Path, tell: Callable[[str], None]) -> Iterator[CheckedJob]:
    before, checking = recorded(library), CheckedJob()
    yield checking
    changes = unmeant(before, recorded(library), meant=checking.meant)
    if changes:
        tell(report(job, changes))


def _nothing(_path: Path) -> bool:
    return False


def unmeant(before: dict[Path, Kept], after: dict[Path, Kept], *,
            meant: Callable[[Path], bool] = _nothing) -> list[Change]:
    arrivals = _arrivals_by_size(before, after)
    changes = []
    for path, was in before.items():
        if meant(path):
            continue
        if path in after:
            changes += _redated(path, was, after[path])
            continue
        to = _where_it_went(path, arrivals[was.size])
        if to is None:
            changes.append(Change(ENHANCED_GONE if _its_original_stays(path, after) else GONE, path))
        elif _stage_of(to) != library_layout.TRASH:
            changes += [Change(MOVED, path, to=to), *_redated(to, was, after[to])]
    return changes


def _arrivals_by_size(before: dict[Path, Kept], after: dict[Path, Kept]) -> defaultdict[int, list[Path]]:
    arrivals: defaultdict[int, list[Path]] = defaultdict(list)
    for path, now in after.items():
        if path not in before:
            arrivals[now.size].append(path)
    return arrivals


def _where_it_went(gone: Path, same_size: list[Path]) -> Path | None:
    if not same_size:
        return None
    to = next((arrival for arrival in same_size if arrival.name == gone.name), same_size[0])
    same_size.remove(to)
    return to


def _its_original_stays(path: Path, after: dict[Path, Kept]) -> bool:
    if _stage_of(path) != library_layout.ENHANCED:
        return False
    original = library_layout.original_of(path)
    return any(original.with_suffix(suffix) in after for suffix in VIDEO_SUFFIXES)


def _stage_of(path: Path) -> str | None:
    filed = library_layout.place_filed_at(path)
    return None if filed is None else filed.stage


def _redated(path: Path, was: Kept, now: Kept) -> list[Change]:
    if now.modified_ns == was.modified_ns:
        return []
    return [Change(DATED_LATER if now.modified_ns > was.modified_ns else REDATED, path)]


_HEADINGS = {
    GONE: "Gone",
    ENHANCED_GONE: "Enhanced versions gone while their originals stay",
    MOVED: "Moved",
    REDATED: "Modified dates changed",
    DATED_LATER: "Dated later than they were, so the All row in Origenerator's gallery would show them as new",
}
_NAMED_OF_A_KIND = 10


def report(job: str, changes: list[Change]) -> str:
    sections = [f"{job} changed files in the library that it did not mean to change."]
    for kind, heading in _HEADINGS.items():
        of_the_kind = [change for change in changes if change.kind == kind]
        if of_the_kind:
            sections.append("\n".join([f"{heading} ({len(of_the_kind)}):",
                                       *(f"  {_said(change)}" for change in of_the_kind[:_NAMED_OF_A_KIND]),
                                       *_the_rest(len(of_the_kind))]))
    return "\n\n".join(sections)


def _said(change: Change) -> str:
    return str(change.path) if change.to is None else f"{change.path} -> {change.to}"


def _the_rest(count: int) -> list[str]:
    return [f"  and {count - _NAMED_OF_A_KIND} more"] if count > _NAMED_OF_A_KIND else []


def saved(kept: dict[Path, Kept], file: Path) -> None:
    Path(file).write_text(json.dumps({path.as_posix(): [was.size, was.modified_ns] for path, was in kept.items()}),
                          encoding="utf-8")


def loaded(file: Path) -> dict[Path, Kept]:
    return {Path(path): Kept(*was) for path, was in json.loads(Path(file).read_text(encoding="utf-8")).items()}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app_support.library_changes")
    parser.add_argument("when", choices=("before", "after"))
    parser.add_argument("kept_in", type=Path, help="Where the record of the library taken before the job is kept.")
    parser.add_argument("--library", type=Path, default=None)
    parser.add_argument("--job", default="The job")
    parser.add_argument("--worked-on", type=Path, nargs="*", default=[])
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    library = args.library or Path(haglio_settings.value("library_root"))
    if args.when == "before":
        saved(recorded(library), args.kept_in)
        return 0
    job = CheckedJob()
    job.worked_on(*args.worked_on)
    changes = unmeant(loaded(args.kept_in), recorded(library), meant=job.meant)
    print(report(args.job, changes) if changes
          else f"{args.job} changed nothing in the library that it did not mean to change.")
    return 1 if changes else 0


if __name__ == "__main__":
    raise SystemExit(main())
