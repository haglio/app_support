from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

NEW_SESSION_IN_CLAUDE_DESKTOP = "claude://code/new"


def new_session_link(folder: Path | str, brief: str) -> str:
    return f"{NEW_SESSION_IN_CLAUDE_DESKTOP}?folder={quote(str(folder), safe='')}&q={quote(brief, safe='')}"


@dataclass(frozen=True)
class WorkOnThis:
    app: str
    checkout: Path
    where_to_look: str = ""

    def link(self, title: str, message: str) -> str:
        where = self.where_to_look or f"{self.app}'s log"
        return new_session_link(self.checkout, "\n".join([
            f'He pressed Work on this on an error window of {self.app}, titled "{title}". It said:',
            "",
            message,
            "",
            (f"Load the debugging skill first. Find out why {self.app} showed it, from "
             f"{where}, the file times on disk and the transcripts of the Claude "
             "sessions at work at that minute: most of these errors come from another session's script, preview or "
             "test run, so find which Claude session changed the thing and tell that session what it broke. Fix the "
             f"cause in {self.app}'s code only when no session did it, or do what the window asks of him wherever a "
             "session can. Tell him in one short message what you did and anything only he can do. Follow every law "
             "in ~/.claude/CLAUDE.md and ~/.claude/engineering.md as any session does."),
        ]))
