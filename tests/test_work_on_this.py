from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app_support import work_on_this


def test_a_new_session_link_opens_claude_desktop_in_the_folder_with_the_brief_typed_in():
    link = work_on_this.new_session_link("C:/made up/place", "Fix it & say so")

    assert link == "claude://code/new?folder=C%3A%2Fmade%20up%2Fplace&q=Fix%20it%20%26%20say%20so"


def _asked(link: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlsplit(link).query).items()}


def test_work_on_this_opens_a_session_in_the_apps_checkout_told_what_the_window_said():
    asked = _asked(work_on_this.WorkOnThis("Example App", Path("C:/made up/example")).link(
        "Example App stopped", "Video one has no script."))

    assert asked["folder"] == str(Path("C:/made up/example"))
    assert 'an error window of Example App, titled "Example App stopped"' in asked["q"]
    assert "Video one has no script." in asked["q"]


def test_work_on_this_sends_the_session_to_the_debugging_skill_to_find_the_session_that_caused_it():
    brief = _asked(work_on_this.WorkOnThis("Example App", Path("C:/made up")).link("Title", "Body"))["q"]

    assert "Load the debugging skill first." in brief
    assert "which Claude session" in brief
    assert "Fix the cause in Example App's code only when no session did it" in brief


def test_work_on_this_looks_in_the_apps_log_unless_the_app_names_more_places():
    plain = _asked(work_on_this.WorkOnThis("Example App", Path("C:/made up")).link("Title", "Body"))["q"]
    named = _asked(work_on_this.WorkOnThis("Example App", Path("C:/made up"), "Example App's log, its history")
                   .link("Title", "Body"))["q"]

    assert "from Example App's log, the file times on disk" in plain
    assert "from Example App's log, its history, the file times on disk" in named
