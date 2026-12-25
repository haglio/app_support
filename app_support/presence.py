from __future__ import annotations

import math
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime

from app_support import win32

_CHROME_REMOTE_DESKTOP_LET_HIM_GO = "*[System[Provider[@Name='chromoting'] and (EventID=2)]]"
_STAMP = "{http://schemas.microsoft.com/win/2004/08/events/event}System/{*}TimeCreated"


def seconds_since_a_remote_session_ended(*, newest: Callable[[str, str], str | None] = win32.newest_event,
                                         now: Callable[[], float] = time.time) -> float | None:
    record = newest("Application", _CHROME_REMOTE_DESKTOP_LET_HIM_GO)
    if record is None:
        return None
    stamp = ET.fromstring(record).find(_STAMP).get("SystemTime")
    return now() - datetime.fromisoformat(stamp).timestamp()


def seconds_since_he_was_here(*, since_input: Callable[[], float] = win32.seconds_since_input,
                              since_disconnected: Callable[[], float | None] = seconds_since_a_remote_session_ended,
                              ) -> float:
    since_the_last_input = since_input()
    disconnected = since_disconnected()
    if disconnected is not None and disconnected <= since_the_last_input:
        return math.inf
    return since_the_last_input
