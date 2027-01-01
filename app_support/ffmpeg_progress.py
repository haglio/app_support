from __future__ import annotations

import os
import re
from pathlib import Path

TOLD_ON_STDOUT = ("-progress", "pipe:1")
_A_FEW_REPORTS_IN_BYTES = 4096
_WRITTEN = re.compile(r"^out_time_us=(\d+)\r?$", re.MULTILINE)


def seconds_in(reports: str) -> float | None:
    written = _WRITTEN.findall(reports)
    return int(written[-1]) / 1_000_000 if written else None


def seconds_written(told: Path) -> float | None:
    with open(told, "rb") as reports:
        reports.seek(max(0, os.fstat(reports.fileno()).st_size - _A_FEW_REPORTS_IN_BYTES))
        return seconds_in(reports.read().decode("ascii", errors="replace"))
