from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app_support.bell import ring
from app_support.file_channel import read_whole, write_whole
from app_support.win32 import process_started

REPEAT_CHANGED_FLAG = "--repeat-changed"
CHANGED_FLAG = "--changed"
WITHOUT_COVERAGE_FLAG = "--no-cov"
VERIFYING_MAIN = "verifying-main"

ALL = "all"
CHANGED = "changed"
NAMED = "named"
NO_FLAKES = "no flakes"
AGAIN = "again"
MEASURING = "measuring"

_TIMES = ("joined", "got_the_machine", "ended", "seen")


def runs_dir(fun_time: Path) -> Path:
    return fun_time / "state" / "integration_runs"


@dataclass(frozen=True)
class RunRecord:
    checkout: str
    branch: str
    what: list[str]
    short: bool
    pid: int
    joined: datetime
    session: str = ""
    process_started: int | None = None
    got_the_machine: datetime | None = None
    ended: datetime | None = None
    exit_code: int | None = None
    seen: datetime | None = None

    def to_json(self) -> str:
        written = {key: value for key, value in asdict(self).items() if value is not None}
        for key in _TIMES:
            if key in written:
                written[key] = written[key].isoformat(timespec="seconds")
        return json.dumps(written, indent=1)

    @classmethod
    def from_json(cls, text: str) -> RunRecord:
        read = {key: value for key, value in json.loads(text).items() if key in _FIELDS}
        for key in _TIMES:
            if read.get(key):
                read[key] = datetime.fromisoformat(read[key])
        return cls(**read)


_FIELDS = {each.name for each in fields(RunRecord)}


def kind_of(record: RunRecord) -> str:
    if record.what[:1] == [REPEAT_CHANGED_FLAG]:
        return NO_FLAKES
    if not record.short:
        return ALL
    if record.what[:1] == [CHANGED_FLAG]:
        return CHANGED
    if record.checkout == VERIFYING_MAIN:
        return MEASURING if WITHOUT_COVERAGE_FLAG in record.what else AGAIN
    return NAMED


_NAMED_FOR_ITS_JOINING = "%Y%m%d-%H%M%S"
LONGEST_A_RUN_WAITS_AND_RUNS = timedelta(days=1)


def write_run(folder: Path, run: RunRecord) -> Path:
    path = folder / f"{run.joined:{_NAMED_FOR_ITS_JOINING}}-{run.pid}.json"
    only_seen_again = _is_written_already_but_for_when_it_was_seen(path, run)
    write_whole(path, run.to_json())
    if not only_seen_again:
        ring(folder)
    return path


def _is_written_already_but_for_when_it_was_seen(path: Path, run: RunRecord) -> bool:
    try:
        return replace(read_run(path), seen=run.seen).to_json() == run.to_json()
    except (OSError, ValueError, TypeError):
        return False


_FILETIME_ZERO = datetime(1601, 1, 1, tzinfo=UTC)
_JOINED_TO_THE_SECOND = timedelta(seconds=1)


def still_going(run: RunRecord) -> bool:
    if run.ended is not None:
        return False
    started = process_started(run.pid)
    if started is None:
        return False
    if run.process_started is None:
        return _FILETIME_ZERO + timedelta(microseconds=started // 10) < run.joined + _JOINED_TO_THE_SECOND
    return started == run.process_started


def read_run(path: Path) -> RunRecord:
    return RunRecord.from_json(read_whole(path))


def _joined_too_early(path: Path, since: datetime | None) -> bool:
    if since is None:
        return False
    try:
        joined = datetime.strptime(path.stem[:15], _NAMED_FOR_ITS_JOINING).astimezone()
    except ValueError:
        return False
    return joined < since - LONGEST_A_RUN_WAITS_AND_RUNS


def read_runs(folder: Path, *, since: datetime | None = None) -> list[RunRecord]:
    runs = []
    for path in sorted(folder.glob("*.json")):
        if _joined_too_early(path, since):
            continue
        try:
            runs.append(read_run(path))
        except (OSError, ValueError, TypeError):
            continue
    return runs
