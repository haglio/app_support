"""The family's Windows launchers, rendered from one template: `app_support.launcher`.

A launcher's text says little about whether it runs: VBScript reports an
undeclared variable only when the line holding it executes.  So what the template
renders is run here under the real console script host -- its decisions through
the dry run, and its launch through a rehearsal that swaps ``WScript.Shell`` for
a stand-in, so every line runs and nothing is started.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from eventually import eventually
from production_machine import IDENTIFIED, git

from app_support import (
    copyable_alert,
    launcher,
    loading_screen,
    one_copy,
    production_update,
    safety_mode,
)
from app_support.launcher import (
    LauncherSpecError,
    ScriptHostRun,
    dry_run,
    launchers,
    run_under_script_host,
)


def _checkout(tmp_path: Path, specs: str, name: str = "example") -> Path:
    checkout = tmp_path / name
    checkout.mkdir(parents=True, exist_ok=True)
    (checkout / "pyproject.toml").write_text(
        '[project]\nname = "example"\n\n' + specs, encoding="utf-8")
    return checkout


MINIMAL = """
[tool.haglio.launchers."launch_example.vbs"]
app = "Example"
run = "-m example"
"""
SCREENED = MINIMAL + """log = 'state\\example.log'
watch = true
loading-screen = ["Updating Example...", "Updating Hosted..."]

[tool.haglio.production]
also-runs = ["hosted"]
"""


class TestTheSpec:
    def test_a_checkout_declares_its_launchers_in_its_pyproject(self, tmp_path: Path):
        (found,) = launchers(_checkout(tmp_path, MINIMAL))

        assert found.file == "launch_example.vbs"
        assert found.app == "Example"
        assert found.run == "-m example"
        assert found.interpreter == "python.exe"
        assert found.venv == "own"
        assert found.log is None

    def test_a_checkout_with_no_launchers_declares_none(self, tmp_path: Path):
        assert launchers(_checkout(tmp_path, "")) == []

    def test_a_misspelled_key_is_refused_rather_than_ignored(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + 'named-interpretor = "Example-Example.exe"\n')

        with pytest.raises(LauncherSpecError, match="named-interpretor"):
            launchers(checkout)

    @pytest.mark.parametrize("missing", ["app", "run"])
    def test_a_launcher_is_refused_without_its_app_or_what_it_runs(
        self, tmp_path: Path, missing: str,
    ):
        spec = "\n".join(line for line in MINIMAL.splitlines() if not line.startswith(missing))

        with pytest.raises(LauncherSpecError, match=missing):
            launchers(_checkout(tmp_path, spec))

    def test_text_the_script_host_would_misread_is_refused(self, tmp_path: Path):
        # wscript reads a launcher in the ANSI code page, so a dash typed as an
        # em dash reaches the dialog as three other characters.
        checkout = _checkout(tmp_path, MINIMAL.replace('"Example"', '"Example — Two"'))

        with pytest.raises(LauncherSpecError, match="ASCII"):
            launchers(checkout)

    def test_a_control_character_in_a_spec_is_refused(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + 'log = "state\\u000Bexample.log"\n')

        with pytest.raises(LauncherSpecError, match="log holds a control character"):
            launchers(checkout)

    def test_watching_a_launch_needs_the_log_it_watches_beside(self, tmp_path: Path):
        with pytest.raises(LauncherSpecError, match="watch"):
            launchers(_checkout(tmp_path, MINIMAL + "watch = true\n"))

    def test_a_launcher_with_no_update_can_still_ask_about_another_copy_first(self, tmp_path: Path):
        [launcher] = launchers(_checkout(tmp_path, MINIMAL + 'asks-first = "-m example.another_copy"\n'))

        assert launcher.asks_first == "-m example.another_copy"

    def test_a_note_needs_the_watch_whose_failure_would_show_it(self, tmp_path: Path):
        with pytest.raises(LauncherSpecError, match="note"):
            launchers(_checkout(tmp_path, NOTED_WITHOUT_WATCH))

    def test_copying_from_the_primary_needs_the_primary_venv(self, tmp_path: Path):
        spec = MINIMAL + 'copy-from-primary = ["content.local.json"]\n'

        with pytest.raises(LauncherSpecError, match="copy-from-primary"):
            launchers(_checkout(tmp_path, spec))

    def test_a_preview_shares_only_the_snapshots_of_a_loading_screen_it_shows(self, tmp_path: Path):
        with pytest.raises(LauncherSpecError, match="preview needs a loading-screen"):
            launchers(_checkout(tmp_path, WORKTREE + "preview = true\n"))

    def test_a_preview_runs_a_branchs_code_on_the_primary_checkouts_venv(self, tmp_path: Path):
        with pytest.raises(LauncherSpecError, match="preview needs venv"):
            launchers(_checkout(tmp_path, LOGGED + PREVIEWS + KEPT))

    def test_a_venv_is_either_this_checkouts_or_the_primarys(self, tmp_path: Path):
        with pytest.raises(LauncherSpecError, match="venv"):
            launchers(_checkout(tmp_path, MINIMAL + 'venv = "shared"\n'))

    def test_a_placeholder_nothing_fills_is_refused(self, tmp_path: Path):
        spec = MINIMAL.replace('"-m example"', '"-m example {checkout}"')

        with pytest.raises(LauncherSpecError, match="checkout"):
            launchers(_checkout(tmp_path, spec))

    def test_the_whole_spec_is_read(self, tmp_path: Path):
        spec = """
[tool.haglio.launchers."launch_branch.vbs"]
app = "Example"
run = '-m example.branch "{checkout}"'
interpreter = "pythonw.exe"
named-interpreter = "Example-Example.exe"
venv = "primary"
log = 'state\\launcher.log'
watch = true
environment = { EXAMPLE_BRANCH = "1" }
copy-from-primary = ["content.local.json"]

[tool.haglio.launchers."launch_branch.vbs".checkout-argument]
missing = "Nothing to run."
gone = "Gone: {checkout}"

[tool.haglio.launchers."launch_branch.vbs".checkout-argument.flags."--two"]
app = "Example Two"
log = 'state\\two_launcher.log'
"""
        (found,) = launchers(_checkout(tmp_path, spec))

        assert found.interpreter == "pythonw.exe"
        assert found.named_interpreter == "Example-Example.exe"
        assert found.venv == "primary"
        assert found.log == "state\\launcher.log"
        assert found.watch is True
        assert found.environment == (("EXAMPLE_BRANCH", "1"),)
        assert found.copy_from_primary == ("content.local.json",)
        assert found.checkout_argument.missing == "Nothing to run."
        assert found.checkout_argument.gone == "Gone: {checkout}"
        (flag,) = found.checkout_argument.flags
        assert (flag.name, flag.app, flag.log) == ("--two", "Example Two", "state\\two_launcher.log")

    def test_a_flag_needs_a_checkout_argument_to_follow(self, tmp_path: Path):
        spec = MINIMAL + '\n[tool.haglio.launchers."launch_example.vbs".flags."--two"]\napp = "Two"\n'

        with pytest.raises(LauncherSpecError, match="flags"):
            launchers(_checkout(tmp_path, spec))

    def test_a_loading_screen_says_a_line_for_each_checkout_the_launch_waits_on(self, tmp_path: Path):
        (found,) = launchers(_checkout(tmp_path, SCREENED))

        assert found.loading_screen == ("Updating Example...", "Updating Hosted...")

    def test_a_loading_screen_short_of_a_line_for_a_checkout_it_waits_on_is_refused(self, tmp_path: Path):
        spec = SCREENED.replace(', "Updating Hosted..."', "")

        with pytest.raises(LauncherSpecError, match="loading-screen"):
            launchers(_checkout(tmp_path, spec))

    def test_a_loading_screen_needs_the_log_it_meets_the_app_beside(self, tmp_path: Path):
        spec = SCREENED.replace("log = 'state\\example.log'\nwatch = true\n", "")

        with pytest.raises(LauncherSpecError, match="loading-screen needs a log"):
            launchers(_checkout(tmp_path, spec))


class TestTheFilesOnDisk:
    def test_a_launcher_rendered_from_its_spec_passes(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)

        assert launcher.differences(checkout) == []
        launcher.assert_launchers_match_their_specs(checkout)

    def test_a_launcher_rendered_before_its_apps_note_was_declined_passes_until_its_app_renders_again(
            self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)
        launcher.write(checkout)
        (spec,) = launcher.launchers(checkout)
        rendered = checkout / spec.file
        rendered.write_text(launcher.render(spec, before_decline=True), encoding="utf-8")
        said = rendered.read_text(encoding="utf-8")
        assert "Decline" not in said
        assert '      Refuse noteText & vbCrLf & "The full log is at:"' in said

        assert launcher.differences(checkout) == []

    def test_a_launcher_whose_error_box_said_copied_for_two_seconds_passes_until_its_app_renders_again(
            self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)
        launcher.write(checkout)
        (spec,) = launcher.launchers(checkout)
        rendered = checkout / spec.file
        said = rendered.read_text(encoding="utf-8")
        new_box = subprocess.list2cmdline(copyable_alert.COMMAND)
        old_box = subprocess.list2cmdline(copyable_alert.command(copyable_alert.script("Copied", 2000)))
        assert new_box in said
        assert old_box != new_box
        rendered.write_text(said.replace(new_box, old_box), encoding="utf-8")

        assert launcher.differences(checkout) == []

    def test_a_launcher_rendered_before_safety_mode_passes_until_its_app_renders_again(self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)
        rendered = _rendered(checkout)
        said = rendered.read_text(encoding="utf-8")
        before = launcher.without_safety_mode(said)
        assert "safety_mode" in said
        assert "SafetyMode" not in before
        assert "safety_mode" not in before
        rendered.write_text(before, encoding="utf-8")

        assert launcher.differences(checkout) == []

    def test_a_launcher_whose_error_box_has_no_copy_is_named(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)
        rendered = checkout / "launch_example.vbs"
        said = rendered.read_text(encoding="ascii")
        copy_starts = said.index("  ElseIf Not ShownWithCopy(message, workOnThis) Then\n")
        copy_ends = said.index("End Function\n", copy_starts) + len("End Function\n")
        windows_own_box = "  Else\n    MsgBox message, vbCritical, app\n  End If\nEnd Sub\n"
        rendered.write_text(said[:copy_starts] + windows_own_box + said[copy_ends:], encoding="ascii")
        assert "ShownWithCopy" not in rendered.read_text(encoding="ascii")

        (problem,) = launcher.differences(checkout)
        assert "launch_example.vbs" in problem

    def test_a_launcher_that_keeps_the_pythonpath_it_was_started_with_is_named(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)
        rendered = checkout / "launch_example.vbs"
        shedding = ('  On Error Resume Next\n  shell.Environment("Process").Remove "PYTHONPATH"\n'
                    "  On Error GoTo 0\n")
        said = rendered.read_text(encoding="ascii")
        assert shedding in said
        rendered.write_text(said.replace(shedding, ""), encoding="ascii")

        (problem,) = launcher.differences(checkout)
        assert "launch_example.vbs" in problem

    def test_a_launcher_whose_error_window_does_not_wear_the_apps_icon_is_named(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + A_SHORTCUT_TO_IT)
        launcher.write(checkout)
        rendered = checkout / "launch_example.vbs"
        said = rendered.read_text(encoding="ascii")
        its_icon = [line for line in said.splitlines(keepends=True)
                    if copyable_alert.APP_ICON in line or copyable_alert.APP_ID in line]
        assert len(its_icon) == 2
        for line in its_icon:
            said = said.replace(line, "")
        rendered.write_text(said, encoding="ascii")

        (problem,) = launcher.differences(checkout)
        assert "launch_example.vbs" in problem

    def test_a_hand_edited_launcher_is_named(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)
        edited = checkout / "launch_example.vbs"
        edited.write_text(edited.read_text(encoding="utf-8") + "' a note\n", encoding="utf-8")

        (problem,) = launcher.differences(checkout)
        assert "launch_example.vbs" in problem
        with pytest.raises(AssertionError, match=r"app_support\.launcher --write"):
            launcher.assert_launchers_match_their_specs(checkout)

    def test_line_endings_git_may_have_changed_are_not_a_difference(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)
        written = checkout / "launch_example.vbs"
        written.write_bytes(written.read_bytes().replace(b"\n", b"\r\n"))

        assert launcher.differences(checkout) == []

    def test_a_spec_whose_launcher_is_missing_is_named(self, tmp_path: Path):
        (problem,) = launcher.differences(_checkout(tmp_path, MINIMAL))

        assert "launch_example.vbs" in problem

    def test_a_launcher_with_no_spec_is_named(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)
        launcher.write(checkout)
        (checkout / "launch_other.vbs").write_text("MsgBox 1\n", encoding="utf-8")

        (problem,) = launcher.differences(checkout)
        assert "launch_other.vbs" in problem

    def test_write_leaves_a_launcher_that_already_matches_untouched(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)

        assert launcher.write(checkout) == ["launch_example.vbs"]
        assert launcher.write(checkout) == []

    def test_the_command_line_reports_and_writes(self, tmp_path: Path, capsys):
        checkout = _checkout(tmp_path, MINIMAL)

        assert launcher.main([str(checkout)]) == 1
        assert "launch_example.vbs" in capsys.readouterr().out
        assert launcher.main([str(checkout), "--write"]) == 0
        assert launcher.main([str(checkout)]) == 0


EVERY_KIND = [
    launcher.Launcher("console.vbs", "Example", "-m example", log="state\\example.log"),
    launcher.Launcher("windowed.vbs", "Example", "-m example", interpreter="pythonw.exe",
                      named_interpreter="Example-Example.exe"),
    launcher.Launcher("watched.vbs", "Example", "-m example", log="state\\example.log", watch=True),
    launcher.Launcher("worktree.vbs", "Example", "-m example", venv="primary", log="example.log",
                      environment=(("EXAMPLE_BRANCH", "1"),),
                      copy_from_primary=("content.local.json",)),
    launcher.Launcher(
        "branch.vbs", "Example", '-m example "{checkout}"', log="state\\example.log", watch=True,
        checkout_argument=launcher.CheckoutArgument(
            "Nothing to run.", "Gone: {checkout}",
            (launcher.Flag("--two", "Example Two", "state\\two.log"),))),
    launcher.Launcher("screened.vbs", "Example", "-m example", log="state\\example.log", watch=True,
                      loading_screen=("Updating Example...",), waits_for_updates=True),
    launcher.Launcher("preview.vbs", "Example", "-m example", venv="primary", log="state\\example.log",
                      loading_screen=("Updating Example...",), preview=True, waits_for_updates=True),
]


@pytest.mark.parametrize("kind", EVERY_KIND, ids=lambda kind: kind.file)
class TestTheRendering:
    def test_every_variable_is_declared_before_the_first_statement(self, kind):
        code = [line for line in launcher.render(kind).splitlines()
                if line and not line.startswith("'")]

        assert code[0] == "Option Explicit"

    def test_nothing_goes_on_pythonpath_and_no_python_on_path_is_used_so_the_siblings_come_from_the_venv(
            self, kind):
        text = launcher.render(kind)

        # CPython imports a repo folder on PYTHONPATH as a namespace package that shadows the venv's editable installs,
        # and a python found on PATH has none of the venv's siblings, so it dies importing before it can log a word.
        assert not re.search(r'PYTHONPATH"?\)?\s*=', text)
        assert "where " not in text
        assert "py -3" not in text

    def test_the_launcher_names_its_spec_and_how_to_render_it_again(self, kind):
        header = launcher.render(kind).splitlines()[:3]

        assert f'"{kind.file}"' in header[0]
        assert "python -m app_support.launcher --write" in header[1]

    def test_the_launcher_is_plain_ascii(self, kind):
        assert launcher.render(kind).isascii()


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the Windows script host")

LOGGED = MINIMAL + "log = 'state\\example.log'\n"
WATCHED = LOGGED + "watch = true\n"
NOTED = WATCHED + "note = 'out_of_date.txt'\n"
NOTED_WITHOUT_WATCH = LOGGED + "note = 'out_of_date.txt'\n"
WINDOWED = MINIMAL + 'interpreter = "pythonw.exe"\n'
WORKTREE = MINIMAL + """venv = "primary"
log = 'state\\example.log'
environment = { EXAMPLE_BRANCH = "1" }
copy-from-primary = ["content.local.json"]
"""
PREVIEWS = 'loading-screen = ["Updating Example..."]\npreview = true\n'
BRANCH = '''
[tool.haglio.launchers."launch_example.vbs"]
app = "Example"
run = '-m example.branch "{checkout}"'
log = 'state\\launcher.log'
watch = true

[tool.haglio.launchers."launch_example.vbs".checkout-argument]
missing = "There is nothing to run here on its own."
gone = """That checkout is gone:
{checkout}"""

[tool.haglio.launchers."launch_example.vbs".checkout-argument.flags."--two"]
app = "Example Two"
log = 'state\\two_launcher.log'
'''


def _rendered(checkout: Path) -> Path:
    launcher.write(checkout)
    return checkout / "launch_example.vbs"


def _venv(folder: Path, *interpreters: str) -> Path:
    scripts = folder / ".venv" / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in interpreters:
        (scripts / name).write_bytes(b"")
    return scripts


def _worktree(tmp_path: Path, specs: str) -> tuple[Path, Path]:
    primary = tmp_path / "primary"
    return primary, _checkout(primary / ".claude" / "worktrees", specs, name="branch")


@windows_only
class TestADryRun:
    def test_it_reports_what_it_would_run_and_where(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)

        report = dry_run(_rendered(checkout))

        interpreter = checkout / ".venv" / "Scripts" / "python.exe"
        assert report.value("app") == "Example"
        assert report.value("interpreter") == str(interpreter)
        assert report.value("directory") == str(checkout)
        assert report.value("arguments") == "-m example"
        assert report.value("command") == f'"{interpreter}" -m example'

    def test_a_watched_launch_can_name_a_note_to_show_in_place_of_the_log(self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)

        report = dry_run(_rendered(checkout))

        assert report.value("note") == str(checkout / "state" / "out_of_date.txt")

    def test_it_takes_the_copy_named_for_the_app_when_one_is_there(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + 'named-interpreter = "Example-Example.exe"\n')
        scripts = _venv(checkout, "python.exe", "Example-Example.exe")

        report = dry_run(_rendered(checkout))

        assert report.value("interpreter") == str(scripts / "Example-Example.exe")

    def test_until_a_run_has_made_that_copy_it_takes_the_plain_interpreter(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + 'named-interpreter = "Example-Example.exe"\n')
        scripts = _venv(checkout, "python.exe")

        report = dry_run(_rendered(checkout))

        assert report.value("interpreter") == str(scripts / "python.exe")

    def test_a_console_launch_appends_everything_the_app_prints_to_its_log(self, tmp_path: Path):
        checkout = _checkout(tmp_path, LOGGED)

        report = dry_run(_rendered(checkout))

        log = checkout / "state" / "example.log"
        interpreter = checkout / ".venv" / "Scripts" / "python.exe"
        assert report.value("log") == str(log)
        assert report.value("command") == (
            f'cmd /c cd /d "{checkout}" && "{interpreter}" -m example >> "{log}" 2>&1')

    def test_a_windowed_launch_runs_the_interpreter_it_names(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED)

        report = dry_run(_rendered(checkout))

        assert report.value("interpreter") == str(checkout / ".venv" / "Scripts" / "pythonw.exe")
        assert report.values("log") == []

    def test_a_worktree_launcher_takes_the_primary_checkouts_venv(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)

        report = dry_run(_rendered(worktree))

        assert report.value("primary") == str(primary)
        assert report.value("interpreter") == str(primary / ".venv" / "Scripts" / "python.exe")
        assert report.value("directory") == str(worktree)
        assert report.value("log") == str(worktree / "state" / "example.log")

    def test_it_reports_what_it_would_set_and_what_it_would_bring_across(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)

        report = dry_run(_rendered(worktree))

        assert report.value("environment") == "EXAMPLE_BRANCH=1"
        assert report.value("copy") == (
            f"{primary / 'content.local.json'} > {worktree / 'content.local.json'}")

    def test_it_changes_nothing_on_disk(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE + "watch = true\n")
        (primary / "content.local.json").write_text("{}", encoding="utf-8")
        script = _rendered(worktree)
        before = sorted(worktree.rglob("*"))

        dry_run(script)

        assert sorted(worktree.rglob("*")) == before

    def test_a_folder_named_in_what_it_runs_is_filled_in(self, tmp_path: Path):
        spec = MINIMAL.replace('"-m example"', "'-m example --config \"{root}\\example.json\"'")
        checkout = _checkout(tmp_path, spec)

        report = dry_run(_rendered(checkout))

        assert report.value("arguments") == f'-m example --config "{checkout}\\example.json"'

    def test_quotes_in_a_spec_reach_the_launcher_intact(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL.replace('"Example"', "'Say \"Example\"'"))

        report = dry_run(_rendered(checkout))

        assert report.value("app") == 'Say "Example"'


@windows_only
class TestACheckoutArgument:
    def test_with_no_checkout_it_warns_there_is_nothing_to_run_here(self, tmp_path: Path):
        run = run_under_script_host(_rendered(_checkout(tmp_path, BRANCH, name="primary")))

        assert run.returncode == 1
        assert "warning: There is nothing to run here on its own." in run.output
        assert run.values("command") == []

    def test_a_checkout_that_is_gone_is_named_in_a_warning(self, tmp_path: Path):
        gone = tmp_path / "gone"

        run = run_under_script_host(_rendered(_checkout(tmp_path, BRANCH, name="primary")), str(gone))

        assert run.returncode == 1
        assert f"warning: That checkout is gone:\n{gone}" in run.output

    def test_a_checkout_on_its_own_is_its_own_label(self, tmp_path: Path):
        # VBScript's And evaluates both sides, so a launcher that guards reading a
        # second argument with a count check still reads it, and dies when it is
        # not there.
        checkout = _checkout(tmp_path, "", name="worktree")

        report = dry_run(_rendered(_checkout(tmp_path, BRANCH, name="primary")), str(checkout))

        assert report.value("label") == str(checkout)

    def test_the_second_argument_labels_the_launch(self, tmp_path: Path):
        checkout = _checkout(tmp_path, "", name="worktree")

        report = dry_run(_rendered(_checkout(tmp_path, BRANCH, name="primary")),
                         str(checkout), "my-branch")

        assert report.value("label") == "my-branch"

    def test_the_checkout_holds_the_log_and_the_files_the_launch_is_watched_through(
        self, tmp_path: Path,
    ):
        primary = _checkout(tmp_path, BRANCH, name="primary")
        checkout = _checkout(tmp_path, "", name="worktree")

        report = dry_run(_rendered(primary), str(checkout))

        assert report.value("log") == str(checkout / "state" / "launcher.log")
        assert report.value("ready") == str(checkout / "state" / "launcher.ready")
        assert report.value("exited") == str(checkout / "state" / "launcher.exited")
        assert report.value("interpreter") == str(primary / ".venv" / "Scripts" / "python.exe")
        assert report.value("arguments") == f'-m example.branch "{checkout}"'

    def test_a_flag_switches_the_app_its_log_and_its_watched_files_and_is_passed_on(
        self, tmp_path: Path,
    ):
        checkout = _checkout(tmp_path, "", name="worktree")

        report = dry_run(_rendered(_checkout(tmp_path, BRANCH, name="primary")),
                         str(checkout), "my-branch", "--two")

        assert report.value("app") == "Example Two"
        assert report.value("label") == "my-branch"
        assert report.value("log") == str(checkout / "state" / "two_launcher.log")
        assert report.value("ready") == str(checkout / "state" / "two_launcher.ready")
        assert report.value("exited") == str(checkout / "state" / "two_launcher.exited")
        assert report.value("arguments") == f'-m example.branch "{checkout}" --two'

    def test_a_preview_handed_its_checkout_shares_its_snapshots_beside_the_launcher(self, tmp_path: Path):
        primary = _checkout(tmp_path, BRANCH.replace("watch = true\n", "watch = true\n" + PREVIEWS) + KEPT,
                            name="primary")
        checkout = _checkout(tmp_path, "", name="worktree")
        script = _rendered(primary)

        report = dry_run(script, str(checkout))
        two = dry_run(script, str(checkout), "--two")

        assert report.value("images") == str(primary / "state" / "launcher.screen" / "preview")
        assert two.value("images") == str(primary / "state" / "two_launcher.screen" / "preview")

    def test_a_flag_where_the_label_would_be_leaves_the_checkout_as_the_label(
        self, tmp_path: Path,
    ):
        checkout = _checkout(tmp_path, "", name="worktree")

        report = dry_run(_rendered(_checkout(tmp_path, BRANCH, name="primary")),
                         str(checkout), "--two")

        assert report.value("label") == str(checkout)
        assert report.value("app") == "Example Two"


_REHEARSAL = """\
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = New RehearsalShell
root = fso.GetParentFolderName(WScript.ScriptFullName)
Decide
Launch
WScript.Echo "rehearsal: finished"
WScript.Quit 0

Class RehearsalShell
  Private variables

  Private Sub Class_Initialize()
    Set variables = CreateObject("Scripting.Dictionary")
  End Sub

  Public Function Environment(kind)
    Set Environment = Me
  End Function

  Public Default Property Get Item(name)
    Item = ""
    If variables.Exists(name) Then Item = variables(name)
  End Property

  Public Property Let Item(name, value)
    variables(name) = value
    WScript.Echo "rehearsal: environment " & name & "=" & value
  End Property

  Public Sub Remove(name)
    WScript.Echo "rehearsal: environment without " & name
  End Sub

  Public Property Let CurrentDirectory(value)
    WScript.Echo "rehearsal: directory " & value
  End Property

  Public Function Run(command, style, wait)
    Dim stream
    WScript.Echo "rehearsal: run " & command & " (style " & style & ", wait " & wait & ")"
    If InStr(command, "example.another_copy") > 0 Then
      Run = {answer}
      Exit Function
    ElseIf InStr(command, "app_support.loading_screen") > 0 Then
{screen}
    ElseIf InStr(command, "app_support.production_update") > 0 Then
      If InStr(command, "type nul") > 0 Then fso.CreateTextFile(fso.BuildPath(screenFolder, "updated"), True).Close
    Else
      fso.CreateTextFile(fso.BuildPath(root, "rehearsal.ran"), True).Close
{child}
    End If
    Run = 0
  End Function
End Class
"""

CHILD_COMES_UP = "    fso.CreateTextFile(readyFile, True).Close"
CHILD_DIES = """\
    Set stream = fso.OpenTextFile(logPath, 8, True)
    stream.WriteLine "Traceback: the example app could not start"
    stream.Close
    fso.CreateTextFile(exitedFlag, True).Close"""
CHILD_DIES_LEAVING_BLANK_LINES = """\
    Set stream = fso.OpenTextFile(logPath, 2, True)
    stream.Write vbCrLf & vbCrLf
    stream.Close
    fso.CreateTextFile(exitedFlag, True).Close"""
CHILD_DIES_LEAVING_A_NOTE = """\
    Set stream = fso.OpenTextFile(logPath, 8, True)
    stream.WriteLine "Traceback: the example app could not start"
    stream.Close
    Set stream = fso.CreateTextFile(notePath, True)
    stream.WriteLine "This copy is 12 commits older than the Example you run."
    stream.Close
    fso.CreateTextFile(exitedFlag, True).Close"""


def _rehearsal_filled(child: str = "", screen: str = "", answer: int = 0) -> str:
    return _REHEARSAL.replace("{child}", child).replace("{screen}", screen).replace("{answer}", str(answer))


def _rehearsal_of(script: Path, child: str = "", screen: str = "", answer: int = 0) -> Path:
    text = script.read_text(encoding="utf-8")
    first_statement = 'Set fso = CreateObject("Scripting.FileSystemObject")\n'
    assert text.count(first_statement) == 1
    script.write_text(text.replace(first_statement, _rehearsal_filled(child, screen, answer)), encoding="utf-8")
    return script


def _rehearse(script: Path, *arguments: str, child: str = "", screen: str = "",
              answer: int = 0) -> ScriptHostRun:
    return run_under_script_host(_rehearsal_of(script, child, screen, answer), *arguments, dry_run=False)


def _start_rehearsal(script: Path) -> subprocess.Popen:
    host = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "cscript.exe"
    return subprocess.Popen([str(host), "//Nologo", str(script)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


@contextlib.contextmanager
def _rehearsing(script: Path) -> Iterator[subprocess.Popen]:
    with _start_rehearsal(script) as rehearsal:
        try:
            yield rehearsal
        finally:
            rehearsal.kill()


def _rehearsed_to_the_end(run: ScriptHostRun) -> ScriptHostRun:
    __tracebackhide__ = True
    assert run.returncode == 0, run.output
    assert "Microsoft VBScript" not in run.output, run.output
    assert "rehearsal: finished" in run.output, run.output
    return run


def _line_index(run: ScriptHostRun, start: str) -> int:
    return next(index for index, line in enumerate(run.output.splitlines())
                if line.startswith(start))


_FOR_WRITING, _SHARED_WITH_NOBODY, _MADE_IF_MISSING = 0x40000000, 0, 4


@windows_only
class TestALaunch:
    def test_a_missing_venv_is_refused_before_anything_is_touched(self, tmp_path: Path):
        checkout = _checkout(tmp_path, LOGGED)

        run = run_under_script_host(_rendered(checkout), dry_run=False)

        assert run.returncode == 1
        interpreter = checkout / ".venv" / "Scripts" / "python.exe"
        assert f"dialog: Example's virtual environment is missing:\n{interpreter}" in run.output
        assert not (checkout / "state").exists()

    def test_nothing_is_said_or_started_while_safety_mode_is_on(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        safety_mode.record_file().parent.mkdir()
        safety_mode.record_file().write_text("{}", encoding="utf-8")
        checkout = _checkout(tmp_path, SCREENED)

        run = run_under_script_host(_rendered(checkout), dry_run=False)

        assert (run.returncode, run.output) == (0, "")
        assert not (checkout / "state").exists()

    @pytest.mark.timeout(120)
    def test_a_refusal_comes_up_in_a_window_with_copy_when_he_clicked_the_launcher(
            self, tmp_path: Path, desktop_of_its_own):
        checkout = _checkout(tmp_path, MINIMAL)
        host = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "wscript.exe"

        pid = desktop_of_its_own.start([str(host), str(_rendered(checkout))])
        shown = desktop_of_its_own.window_titled("Example")
        desktop_of_its_own.press("Example", "OK")

        assert any("virtual environment is missing" in said for said in shown)
        assert copyable_alert.COPY in shown
        assert desktop_of_its_own.ended_within(pid, 30)

    def test_a_worktree_launcher_says_it_is_the_primarys_venv_that_is_missing(self, tmp_path: Path):
        _, worktree = _worktree(tmp_path, WORKTREE)

        run = run_under_script_host(_rendered(worktree), dry_run=False)

        assert run.returncode == 1
        assert "dialog: The primary checkout's virtual environment is missing:" in run.output

    def test_a_console_launch_runs_the_app_through_cmd_into_its_log_under_a_banner(
        self, tmp_path: Path,
    ):
        checkout = _checkout(tmp_path, LOGGED)
        interpreter = _venv(checkout, "python.exe") / "python.exe"

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        log = checkout / "state" / "example.log"
        command = f'cmd /c cd /d "{checkout}" && "{interpreter}" -m example >> "{log}" 2>&1'
        assert f"rehearsal: run {command} (style 0, wait False)" in run.output
        assert f" launch: {command}" in log.read_text(encoding="utf-8")

    def test_a_held_log_costs_its_name_and_not_the_launch(self, tmp_path: Path, held_open):
        # Windows cmd cannot redirect into a log that a child of an earlier session still holds.
        checkout = _checkout(tmp_path, LOGGED)
        _venv(checkout, "python.exe")
        inherited = checkout / "state" / "example.log"
        inherited.parent.mkdir()

        with held_open(inherited, access=_FOR_WRITING, share=_SHARED_WITH_NOBODY,
                       disposition=_MADE_IF_MISSING):
            run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        second = checkout / "state" / "example-2.log"
        assert f'>> "{second}" 2>&1' in run.output
        assert " launch: " in second.read_text(encoding="utf-8")

    def test_a_log_grown_past_a_megabyte_is_rolled_aside_first(self, tmp_path: Path):
        checkout = _checkout(tmp_path, LOGGED)
        _venv(checkout, "python.exe")
        log = checkout / "state" / "example.log"
        log.parent.mkdir()
        log.write_bytes(b"x" * 1_100_000)

        _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        assert (checkout / "state" / "example.log.1").stat().st_size == 1_100_000
        assert log.read_text(encoding="utf-8").startswith("===== ")

    def test_a_windowed_launch_moves_into_the_checkout_and_runs_the_interpreter(
        self, tmp_path: Path,
    ):
        checkout = _checkout(tmp_path, WINDOWED)
        interpreter = _venv(checkout, "pythonw.exe") / "pythonw.exe"

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        assert f"rehearsal: directory {checkout}" in run.output
        assert f'rehearsal: run "{interpreter}" -m example (style 0, wait False)' in run.output
        assert _line_index(run, "rehearsal: directory") < _line_index(run, "rehearsal: run")

    def test_a_production_app_runs_on_its_own_venv_whatever_pythonpath_started_the_launcher(
            self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED)
        _venv(checkout, "pythonw.exe")

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        assert _line_index(run, "rehearsal: environment without PYTHONPATH") < _line_index(
            run, "rehearsal: run")

    def test_a_preview_keeps_the_pythonpath_that_names_its_branchs_shared_code(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)
        _venv(primary, "python.exe")

        run = _rehearsed_to_the_end(_rehearse(_rendered(worktree)))

        assert "rehearsal: environment without PYTHONPATH" not in run.output

    def test_the_environment_is_in_place_before_the_app_runs(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)
        _venv(primary, "python.exe")

        run = _rehearsed_to_the_end(_rehearse(_rendered(worktree)))

        assert _line_index(run, "rehearsal: environment EXAMPLE_BRANCH=1") < _line_index(
            run, "rehearsal: run")

    def test_a_worktree_launch_brings_the_primarys_overlay_across_first(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)
        _venv(primary, "python.exe")
        (primary / "content.local.json").write_text('{"example": 1}', encoding="utf-8")

        _rehearsed_to_the_end(_rehearse(_rendered(worktree)))

        assert (worktree / "content.local.json").read_text(encoding="utf-8") == '{"example": 1}'

    def test_an_overlay_the_primary_does_not_have_is_not_needed(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE)
        _venv(primary, "python.exe")

        _rehearsed_to_the_end(_rehearse(_rendered(worktree)))

        assert not (worktree / "content.local.json").exists()

    def test_a_watched_launch_that_comes_up_says_nothing(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WATCHED)
        _venv(checkout, "python.exe")

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        exited = checkout / "state" / "example.exited"
        assert f'2>&1 & type nul > "{exited}"' in run.output
        assert "dialog:" not in run.output

    def test_a_launch_that_takes_a_moment_to_come_up_is_waited_for_once_the_last_launchs_exit_stamp_is_gone_or_it_would_read_as_this_one_dying(
            self, tmp_path: Path):
        checkout = _checkout(tmp_path, WATCHED)
        _venv(checkout, "python.exe")
        (checkout / "state").mkdir()
        (checkout / "state" / "example.exited").write_bytes(b"")
        script = _rehearsal_of(_rendered(checkout))

        with _start_rehearsal(script) as rehearsal:
            eventually((checkout / "rehearsal.ran").exists, within_s=30)
            time.sleep(0.6)
            (checkout / "state" / "example.ready").write_text("ready\n", encoding="utf-8")
            output, _ = rehearsal.communicate(timeout=30)

        _rehearsed_to_the_end(ScriptHostRun(rehearsal.returncode, output))
        assert "dialog:" not in output

    def test_what_an_earlier_launch_left_cannot_vouch_for_this_one(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WATCHED)
        _venv(checkout, "python.exe")
        (checkout / "state").mkdir()
        (checkout / "state" / "example.ready").write_text("ready\n", encoding="utf-8")

        run = _rehearse(_rendered(checkout), child=CHILD_DIES)

        assert run.returncode == 1
        assert "dialog: Example failed to start." in run.output

    def test_a_watched_launch_that_dies_shows_the_end_of_its_log(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WATCHED)
        _venv(checkout, "python.exe")

        run = _rehearse(_rendered(checkout), child=CHILD_DIES)

        log = checkout / "state" / "example.log"
        assert run.returncode == 1
        assert "Microsoft VBScript" not in run.output
        assert f"dialog: Example failed to start.\n\nSee the full log at:\n{log}" in run.output
        assert "Last lines of the log:" in run.output
        assert "Traceback: the example app could not start" in run.output

    def test_a_log_holding_only_blank_lines_still_reaches_the_dialog(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WATCHED)
        _venv(checkout, "python.exe")

        run = _rehearse(_rendered(checkout), child=CHILD_DIES_LEAVING_BLANK_LINES)

        assert run.returncode == 1
        assert "Microsoft VBScript" not in run.output
        assert "dialog: Example failed to start." in run.output
        assert "Last lines of the log:" not in run.output

    def test_a_launch_that_leaves_a_note_shows_it_in_place_of_the_log_tail(self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)
        _venv(checkout, "python.exe")

        run = _rehearse(_rendered(checkout), child=CHILD_DIES_LEAVING_A_NOTE)

        assert run.returncode == 1
        assert "Microsoft VBScript" not in run.output
        assert "This copy is 12 commits older than the Example you run." in run.output
        assert "Last lines of the log:" not in run.output
        assert str(checkout / "state" / "example.log") in run.output

    def test_a_note_from_an_earlier_launch_never_explains_this_one(self, tmp_path: Path):
        checkout = _checkout(tmp_path, NOTED)
        _venv(checkout, "python.exe")
        (checkout / "state").mkdir(exist_ok=True)
        (checkout / "state" / "out_of_date.txt").write_text(
            "the launch before this one was the stale copy", encoding="utf-8")

        run = _rehearse(_rendered(checkout), child=CHILD_DIES)

        assert run.returncode == 1
        assert "the launch before this one was the stale copy" not in run.output
        assert "Last lines of the log:" in run.output

    def test_a_launch_from_a_shortcut_that_dies_says_which_branch_it_was(self, tmp_path: Path):
        primary = _checkout(tmp_path, BRANCH, name="primary")
        _venv(primary, "python.exe")
        checkout = _checkout(tmp_path, "", name="worktree")

        run = _rehearse(_rendered(primary), str(checkout), "my-branch", child=CHILD_DIES)

        assert run.returncode == 1
        assert "dialog: Example failed to start on my-branch." in run.output


A_SHORTCUT_TO_IT = """
[tool.haglio.shortcuts."Example"]
launcher = "launch_example.vbs"
icon = "example.ico"
app-id = "Example"
places = ["checkout"]
"""
ANOTHER_LAUNCHER = """
[tool.haglio.launchers."launch_example_quietly.vbs"]
app = "Example (quietly)"
run = "-m example"
"""


def _told_to_its_error_window(script: Path) -> dict[str, str]:
    text = script.read_text(encoding="utf-8")
    first_statement = 'Set fso = CreateObject("Scripting.FileSystemObject")\n'
    rehearsal = _rehearsal_filled()
    shell_class = rehearsal[rehearsal.index("Class RehearsalShell"):]
    script.write_text(text.replace(first_statement, f"""\
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = New RehearsalShell
root = fso.GetParentFolderName(WScript.ScriptFullName)
app = "Example"
ShownWithCopy "The scene file could not be read.", True
WScript.Quit 0

{shell_class}"""), encoding="utf-8")
    run = run_under_script_host(script, dry_run=False)
    assert run.returncode == 0, run.output
    told = [line.removeprefix("rehearsal: environment ") for line in run.output.splitlines()
            if line.startswith("rehearsal: environment ")]
    return dict(line.split("=", 1) for line in told)


@windows_only
class TestTheErrorWindowsIcon:
    def test_a_launcher_a_shortcut_starts_gives_its_error_window_the_shortcuts_icon(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + A_SHORTCUT_TO_IT)

        told = _told_to_its_error_window(_rendered(checkout))

        assert told[copyable_alert.APP_ICON] == str(checkout / "example.ico")
        assert told[copyable_alert.APP_ID] == copyable_alert.taskbar_identity("Example")

    def test_a_launcher_no_shortcut_starts_gives_its_error_window_its_apps_icon(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + ANOTHER_LAUNCHER + A_SHORTCUT_TO_IT)
        launcher.write(checkout)

        told = _told_to_its_error_window(checkout / "launch_example_quietly.vbs")

        assert told[copyable_alert.APP_ICON] == str(checkout / "example.ico")
        assert told[copyable_alert.APP_ID] == copyable_alert.taskbar_identity("Example (quietly)")

    def test_a_checkout_with_no_shortcut_gives_its_error_window_no_icon(self, tmp_path: Path):
        told = _told_to_its_error_window(_rendered(_checkout(tmp_path, MINIMAL)))

        assert copyable_alert.APP_ICON not in told
        assert told[copyable_alert.TITLE] == "Example"


@windows_only
def test_a_launchers_error_window_offers_work_on_this_in_its_checkout(tmp_path: Path):
    checkout = _checkout(tmp_path, MINIMAL)

    told = _told_to_its_error_window(_rendered(checkout))

    assert told[copyable_alert.WORK_ON_THIS_LINK] == copyable_alert.link_filled_in_by_the_window("Example")
    assert told[copyable_alert.WORK_ON_THIS_FOLDER] == str(checkout)


def _shown_in_its_error_window(script: Path) -> Path:
    text = script.read_text(encoding="utf-8")
    on_the_command_line = 'OnTheCommandLine = LCase(fso.GetFileName(WScript.FullName)) = "cscript.exe"'
    assert text.count(on_the_command_line) == 1
    script.write_text(text.replace(on_the_command_line, "OnTheCommandLine = False"), encoding="utf-8")
    return script


def _work_on_this_offered(run: ScriptHostRun) -> str:
    offered = f"rehearsal: environment {copyable_alert.WORK_ON_THIS_LINK}="
    return next(line.removeprefix(offered) for line in run.output.splitlines()
                if line.startswith(offered))


@windows_only
def test_a_launch_that_dies_offers_work_on_this_beside_its_log(tmp_path: Path):
    checkout = _checkout(tmp_path, NOTED)
    _venv(checkout, "python.exe")

    run = _rehearse(_shown_in_its_error_window(_rendered(checkout)), child=CHILD_DIES)

    assert _work_on_this_offered(run) == copyable_alert.link_filled_in_by_the_window("Example")


@windows_only
def test_a_note_the_app_left_to_say_what_to_do_offers_no_work_on_this(tmp_path: Path):
    checkout = _checkout(tmp_path, NOTED)
    _venv(checkout, "python.exe")

    run = _rehearse(_shown_in_its_error_window(_rendered(checkout)), child=CHILD_DIES_LEAVING_A_NOTE)

    assert "This copy is 12 commits older than the Example you run." in run.output
    assert _work_on_this_offered(run) == ""


@windows_only
class TestTheChecksBite:
    def test_a_misspelled_variable_in_the_launch_does_not_rehearse_cleanly(self, tmp_path: Path):
        checkout = _checkout(tmp_path, LOGGED)
        _venv(checkout, "python.exe")
        script = _rendered(checkout)
        script.write_text(script.read_text(encoding="utf-8").replace(
            "logPath = FreeLog(logPath)", "logPath = FreeLog(logPth)"), encoding="utf-8")

        run = _rehearse(script)

        assert "Variable is undefined: 'logPth'" in run.output
        with pytest.raises(AssertionError):
            _rehearsed_to_the_end(run)

    def test_a_misspelled_variable_in_the_decisions_fails_the_dry_run(self, tmp_path: Path):
        script = _rendered(_checkout(tmp_path, MINIMAL))
        script.write_text(script.read_text(encoding="utf-8").replace(
            "  directory = root", "  directory = rot"), encoding="utf-8")

        with pytest.raises(AssertionError, match="Variable is undefined: 'rot'"):
            dry_run(script)


UPDATER = Path("app_support") / ".venv" / "Scripts" / "pythonw.exe"
KEPT = "\n[tool.haglio.production]\n"
ASKS_FIRST = 'asks-first = "-m example.another_copy"\n'
HOSTING = MINIMAL + KEPT + 'also-runs = ["hosted"]\n'


def _updater_beside(checkout: Path) -> Path:
    updater = checkout.parent / UPDATER
    updater.parent.mkdir(parents=True, exist_ok=True)
    updater.write_bytes(b"")
    return updater


def _update_of(checkout: Path) -> str:
    return (f'"{checkout.parent / UPDATER}" -m app_support.production_update '
            f'--before-launch "{checkout}"')


def _gate_of(checkout: Path) -> str:
    return str(checkout / ".git" / production_update.TURN)


@windows_only
class TestTheUpdateBeforeALaunch:
    def test_a_checkout_that_declares_nothing_for_the_updater_starts_its_app_at_once(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL)

        report = dry_run(_rendered(checkout))

        assert report.values("update") == []
        assert report.values("gate") == []
        assert "production-update" not in (checkout / "launch_example.vbs").read_text(encoding="utf-8")

    def test_a_dry_run_names_the_update_it_runs_first_and_the_gate_it_holds(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + KEPT)

        report = dry_run(_rendered(checkout))

        assert report.value("update") == _update_of(checkout)
        assert report.values("gate") == [_gate_of(checkout)]

    def test_a_worktree_launcher_brings_up_and_waits_on_the_primary_it_runs_from(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, WORKTREE + KEPT)

        report = dry_run(_rendered(worktree))

        assert report.value("update") == _update_of(primary)
        assert report.values("gate") == [_gate_of(primary)]

    def test_an_app_that_starts_programs_from_another_checkout_waits_on_its_update_too(
        self, tmp_path: Path,
    ):
        checkout = _checkout(tmp_path, HOSTING)

        report = dry_run(_rendered(checkout))

        assert report.values("gate") == [_gate_of(checkout), _gate_of(tmp_path / "hosted")]

    def test_the_update_runs_hidden_and_to_its_end_before_the_app_starts(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + KEPT)
        _venv(checkout, "pythonw.exe")
        _updater_beside(checkout)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        update = f"rehearsal: run {_update_of(checkout)} (style 0, wait True)"
        app = f'rehearsal: run "{checkout / ".venv" / "Scripts" / "pythonw.exe"}" -m example'
        assert update in run.output
        assert _line_index(run, update) < _line_index(run, app)

    def test_with_no_updater_on_this_machine_the_app_starts_at_once(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + KEPT)
        _venv(checkout, "pythonw.exe")

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        assert "production_update" not in run.output

    def test_the_updates_own_runs_never_carry_what_the_app_is_given(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + f'environment = {{ {production_update.UPKEEP_MARK} = "1" }}\n' + KEPT)
        _venv(checkout, "pythonw.exe")
        _updater_beside(checkout)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        assert _line_index(run, "rehearsal: run " + _update_of(checkout)) < _line_index(
            run, f"rehearsal: environment {production_update.UPKEEP_MARK}=1")

    def test_once_he_leaves_the_other_copy_running_nothing_updates_or_starts(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + ASKS_FIRST + KEPT)
        interpreter = _venv(checkout, "pythonw.exe") / "pythonw.exe"
        _updater_beside(checkout)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), answer=one_copy.ANOTHER_COPY_RUNS))

        assert f'rehearsal: run "{interpreter}" -m example.another_copy (style 0, wait True)' in run.output
        assert "production_update" not in run.output
        assert f'rehearsal: run "{interpreter}" -m example (' not in run.output

    def test_with_no_other_copy_running_the_update_runs_first_as_ever(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + ASKS_FIRST + KEPT)
        interpreter = _venv(checkout, "pythonw.exe") / "pythonw.exe"
        _updater_beside(checkout)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        asked = _line_index(run, f'rehearsal: run "{interpreter}" -m example.another_copy')
        assert asked < _line_index(run, "rehearsal: run " + _update_of(checkout))

    def test_the_ask_carries_what_the_app_is_given_and_the_update_never_does(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + ASKS_FIRST + 'environment = { EXAMPLE_BRANCH = "1" }\n' + KEPT)
        interpreter = _venv(checkout, "pythonw.exe") / "pythonw.exe"
        _updater_beside(checkout)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout)))

        given = _line_index(run, "rehearsal: environment EXAMPLE_BRANCH=1")
        asked = _line_index(run, f'rehearsal: run "{interpreter}" -m example.another_copy')
        taken_back = _line_index(run, "rehearsal: environment without EXAMPLE_BRANCH")
        updated = _line_index(run, "rehearsal: run " + _update_of(checkout))
        assert given < asked < taken_back < updated

    def test_a_launch_waits_out_an_update_under_way_and_starts_when_it_ends(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + KEPT)
        _venv(checkout, "pythonw.exe")
        (checkout / ".git").mkdir()
        script = _rehearsal_of(_rendered(checkout))

        with production_update.the_turn(checkout, wait_s=5):
            rehearsal = _start_rehearsal(script)
            time.sleep(2)
            started_during_the_update = (checkout / "rehearsal.ran").exists()
        output, _ = rehearsal.communicate(timeout=30)

        assert not started_during_the_update
        _rehearsed_to_the_end(ScriptHostRun(rehearsal.returncode, output))

    def test_an_update_waits_out_a_launch_until_the_app_has_started(self, tmp_path: Path):
        checkout = _checkout(tmp_path, WINDOWED + KEPT)
        _venv(checkout, "pythonw.exe")
        (checkout / ".git").mkdir()
        script = _rehearsal_of(_rendered(checkout), child="    WScript.Sleep 3000")

        with _start_rehearsal(script) as rehearsal:
            eventually((checkout / "rehearsal.ran").exists, within_s=30)
            with pytest.raises(production_update.Busy), production_update.the_turn(checkout, wait_s=0.5):
                pass
            output, _ = rehearsal.communicate(timeout=30)

        _rehearsed_to_the_end(ScriptHostRun(rehearsal.returncode, output))
        with production_update.the_turn(checkout, wait_s=0.5):
            pass


def _screened(tmp_path: Path, *, snapshots: bool = True, also: str = "") -> Path:
    checkout = _checkout(tmp_path, SCREENED.replace("watch = true\n", "watch = true\n" + also))
    _venv(checkout, "python.exe")
    _updater_beside(checkout)
    if snapshots:
        loading_screen.MeetingPlace(_screen_of(checkout), ()).leave_snapshots(
            opening=b"", full=b"", updating=[], bar=(0, 0, 1, 1))
    return checkout


def _screen_of(checkout: Path) -> Path:
    return checkout / "state" / "example.screen"


PREVIEW = WORKTREE + PREVIEWS + KEPT


def _snapshots_of_every_preview(primary: Path) -> Path:
    return _screen_of(primary) / "preview"


def _loading_screen_of(checkout: Path) -> str:
    return (f'"{checkout.parent / UPDATER}" -m app_support.loading_screen '
            f'"{checkout}" "{checkout.parent / "hosted"}"')


@windows_only
class TestTheLoadingScreenAtTheClick:
    def test_a_dry_run_names_the_loading_screen_it_shows_first_and_where_it_meets_the_app(self, tmp_path: Path):
        checkout = _screened(tmp_path)

        report = dry_run(_rendered(checkout))

        assert report.value("loading screen") == _loading_screen_of(checkout)
        assert report.value("screen") == str(_screen_of(checkout))

    def test_it_comes_up_before_the_update_and_the_app_both_told_where_to_meet(self, tmp_path: Path):
        checkout = _screened(tmp_path)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        told = _line_index(run, f"rehearsal: environment {loading_screen.FOLDER}={_screen_of(checkout)}")
        lines = _line_index(run, f'rehearsal: environment {loading_screen.LINES}='
                                 '["Updating Example...", "Updating Hosted..."]')
        screen = _line_index(run, f"rehearsal: run {_loading_screen_of(checkout)} (style 1, wait False)")
        update = _line_index(run, f'rehearsal: run cmd /c "{_update_of(checkout)} & type nul > '
                                  f'"{_screen_of(checkout) / loading_screen.UPDATED}"" (style 0, wait False)')
        app = _line_index(run, f'rehearsal: run cmd /c cd /d "{checkout}"')
        assert max(told, lines) < screen < update < app

    def test_the_ask_about_another_copy_comes_before_the_loading_screen(self, tmp_path: Path):
        checkout = _screened(tmp_path, also=ASKS_FIRST)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        asked = _line_index(run, f'rehearsal: run "{checkout / ".venv" / "Scripts" / "python.exe"}" '
                                 '-m example.another_copy')
        assert asked < _line_index(run, f"rehearsal: run {_loading_screen_of(checkout)}")

    def test_once_he_leaves_the_other_copy_running_no_loading_screen_comes_up(self, tmp_path: Path):
        checkout = _screened(tmp_path, also=ASKS_FIRST)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), answer=one_copy.ANOTHER_COPY_RUNS))

        assert "app_support.loading_screen" not in run.output

    def test_a_dry_run_of_a_preview_names_the_snapshots_every_preview_of_the_app_shares(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, PREVIEW)

        report = dry_run(_rendered(worktree))

        assert report.value("screen") == str(_screen_of(worktree))
        assert report.value("images") == str(_snapshots_of_every_preview(primary))

    def test_a_new_previews_first_click_shows_the_snapshots_an_earlier_preview_left(self, tmp_path: Path):
        primary, worktree = _worktree(tmp_path, PREVIEW)
        _venv(primary, "python.exe")
        _updater_beside(primary)
        kept = _snapshots_of_every_preview(primary)
        loading_screen.MeetingPlace(kept, ()).leave_snapshots(
            opening=b"", full=b"", updating=[], bar=(0, 0, 1, 1))

        run = _rehearsed_to_the_end(_rehearse(_rendered(worktree)))

        told = _line_index(run, f"rehearsal: environment {loading_screen.SNAPSHOTS_FOLDER}={kept}")
        screen = _line_index(run, f'rehearsal: run "{tmp_path / UPDATER}" -m app_support.loading_screen '
                                  f'"{primary}" (style 1, wait False)')
        assert told < screen

    def test_before_the_app_has_left_its_snapshots_no_loading_screen_is_started(self, tmp_path: Path):
        checkout = _screened(tmp_path, snapshots=False)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        assert "app_support.loading_screen" not in run.output
        assert f"rehearsal: environment {loading_screen.FOLDER}={_screen_of(checkout)}" in run.output

    def test_the_first_launch_before_the_app_left_snapshots_still_waits_out_its_update(self, tmp_path: Path):
        checkout = _screened(tmp_path, snapshots=False)

        run = _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        assert "app_support.production_update" in run.output

    def test_each_launch_clears_what_the_last_one_said_and_keeps_the_snapshots(self, tmp_path: Path):
        checkout = _screened(tmp_path)
        for said in loading_screen.SAID_AT_EACH_LAUNCH:
            (_screen_of(checkout) / said).write_text("", encoding="utf-8")

        _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        left = {path.name for path in _screen_of(checkout).iterdir()}
        assert left & {loading_screen.SHOWN, loading_screen.TAKEN, loading_screen.CANCELED} == set()
        assert loading_screen.UPDATED in left
        assert loading_screen.SNAPSHOTS in left

    def test_it_is_told_once_the_app_is_started_and_again_once_the_app_is_up(self, tmp_path: Path):
        checkout = _screened(tmp_path)

        _rehearsed_to_the_end(_rehearse(_rendered(checkout), child=CHILD_COMES_UP))

        assert (_screen_of(checkout) / loading_screen.STARTED).exists()
        assert (_screen_of(checkout) / loading_screen.ENDED).exists()

    def test_esc_on_it_while_the_launcher_waits_starts_nothing(self, tmp_path: Path):
        checkout = _screened(tmp_path)
        pressed = f'    fso.CreateTextFile(fso.BuildPath(screenFolder, "{loading_screen.CANCELED}"), True).Close'

        run = _rehearse(_rendered(checkout), screen=pressed)

        assert run.returncode == 0
        assert not (checkout / "rehearsal.ran").exists()

    def test_a_launch_that_fails_takes_it_down_before_saying_so(self, tmp_path: Path):
        checkout = _screened(tmp_path)

        run = _rehearse(_rendered(checkout), child=CHILD_DIES)

        assert "dialog: Example failed to start." in run.output
        assert (_screen_of(checkout) / loading_screen.ENDED).exists()

    def test_a_real_launch_waits_its_update_out_through_cmd_and_starts_the_app(
            self, tmp_path: Path, desktop_of_its_own):
        stands_in = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "whoami.exe"
        checkout = _checkout(tmp_path, SCREENED.replace("watch = true\n", "").replace(
            ', "Updating Hosted..."', "").replace('also-runs = ["hosted"]\n', ""))
        for program in (_venv(checkout) / "python.exe", _updater_beside(checkout)):
            shutil.copyfile(stands_in, program)
        host = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "cscript.exe"

        launch = desktop_of_its_own.start([str(host), "//Nologo", str(_rendered(checkout))])

        assert desktop_of_its_own.ended_within(launch, 30)
        assert eventually((_screen_of(checkout) / loading_screen.ENDED).exists, within_s=30)
        said = {path.name for path in _screen_of(checkout).iterdir()}
        assert {loading_screen.UPDATED, loading_screen.STARTED} <= said

    def test_an_app_that_ends_before_its_own_loading_screen_is_up_takes_it_down(self, tmp_path: Path):
        checkout = _screened(tmp_path)

        report = dry_run(_rendered(checkout))

        assert report.value("command").endswith(
            f' & type nul > "{_screen_of(checkout) / loading_screen.ENDED}"')


def _pointing_at_a_git_folder(tmp_path: Path, worktree: Path, pointer: str | None = None) -> Path:
    folder = tmp_path / "primary" / ".git" / "worktrees" / "branch"
    folder.mkdir(parents=True)
    (worktree / ".git").write_text(f"gitdir: {pointer or folder.as_posix()}\n", encoding="utf-8")
    return folder


def _rebase_folders_in(folder: Path) -> list[str]:
    return [str(folder / "rebase-merge"), str(folder / "rebase-apply")]


def _worktree_stopped_partway_through_a_rebase(tmp_path: Path, how: str) -> tuple[Path, Path]:
    primary = tmp_path / "primary"
    primary.mkdir()
    git("init", "-b", "main", cwd=primary)
    (primary / "a_file.txt").write_text("the first line" + chr(10), encoding="utf-8")
    git("add", "a_file.txt", cwd=primary)
    git(*IDENTIFIED, "commit", "-m", "the first commit", cwd=primary)
    worktree = primary / ".claude" / "worktrees" / "branch"
    git("worktree", "add", str(worktree), "-b", "a-branch", cwd=primary)
    (worktree / "a_file.txt").write_text("the branch's line" + chr(10), encoding="utf-8")
    git(*IDENTIFIED, "commit", "-am", "the branch's commit", cwd=worktree)
    (primary / "a_file.txt").write_text("main's line" + chr(10), encoding="utf-8")
    git(*IDENTIFIED, "commit", "-am", "main's commit", cwd=primary)
    with pytest.raises(subprocess.CalledProcessError):
        git(*IDENTIFIED, "rebase", how, "main", cwd=worktree)
    _checkout(worktree.parent, PREVIEW, name=worktree.name)
    _venv(primary, "python.exe")
    return primary, worktree


def _partway_through_a_rebase(tmp_path: Path, how: str = "rebase-merge") -> tuple[Path, Path]:
    primary, worktree = _worktree(tmp_path, PREVIEW)
    (_pointing_at_a_git_folder(tmp_path, worktree) / how).mkdir()
    _venv(primary, "python.exe")
    return primary, worktree


@windows_only
class TestARebaseOfTheFolderItRuns:
    def test_a_dry_run_of_a_worktree_launcher_names_the_rebase_it_waits_out(self, tmp_path: Path):
        _, worktree = _worktree(tmp_path, PREVIEW)
        folder = _pointing_at_a_git_folder(tmp_path, worktree)

        report = dry_run(_rendered(worktree))

        assert report.values("rebase") == _rebase_folders_in(folder)

    @pytest.mark.parametrize("how", ["--merge", "--apply"])
    def test_a_launch_waits_out_a_real_rebase_and_starts_when_it_ends(self, tmp_path: Path, how: str):
        _, worktree = _worktree_stopped_partway_through_a_rebase(tmp_path, how)

        with _rehearsing(_rehearsal_of(_rendered(worktree))) as rehearsal:
            time.sleep(2)
            started_during_the_rebase = (worktree / "rehearsal.ran").exists()
            git("rebase", "--abort", cwd=worktree)
            output, _ = rehearsal.communicate(timeout=30)

        assert not started_during_the_rebase
        _rehearsed_to_the_end(ScriptHostRun(rehearsal.returncode, output))

    @pytest.mark.parametrize("how", ["rebase-merge", "rebase-apply"])
    def test_a_rebase_that_outlasts_the_wait_starts_nothing(self, tmp_path: Path, how: str):
        _, worktree = _partway_through_a_rebase(tmp_path, how)
        script = _rendered(worktree)
        script.write_text(
            script.read_text(encoding="utf-8").replace(str(int(production_update.LAUNCH_WAIT_S * 1000)), "1000"),
            encoding="utf-8")

        run = _rehearse(script)

        assert run.returncode == 1
        assert not (worktree / "rehearsal.ran").exists()

    def test_an_update_goes_ahead_while_a_launch_waits_out_a_rebase(self, tmp_path: Path):
        primary, worktree = _partway_through_a_rebase(tmp_path)

        with _rehearsing(_rehearsal_of(_rendered(worktree))):
            time.sleep(2)
            with production_update.the_turn(primary, wait_s=0.5):
                pass

    def test_esc_on_the_loading_screen_while_it_waits_starts_nothing(self, tmp_path: Path):
        primary, worktree = _partway_through_a_rebase(tmp_path)
        _updater_beside(primary)
        loading_screen.MeetingPlace(_snapshots_of_every_preview(primary), ()).leave_snapshots(
            opening=b"", full=b"", updating=[], bar=(0, 0, 1, 1))

        with _rehearsing(_rehearsal_of(_rendered(worktree))) as rehearsal:
            eventually((_screen_of(worktree) / loading_screen.UPDATED).exists, within_s=30)
            (_screen_of(worktree) / loading_screen.CANCELED).touch()
            rehearsal.communicate(timeout=30)

        assert rehearsal.returncode == 0
        assert not (worktree / "rehearsal.ran").exists()

    def test_a_launcher_handed_a_checkout_waits_on_that_checkouts_rebase(self, tmp_path: Path):
        checkout = _checkout(tmp_path, BRANCH + KEPT)
        worktree = tmp_path / "a-worktree"
        worktree.mkdir()

        report = dry_run(_rendered(checkout), str(worktree))

        assert report.values("rebase") == _rebase_folders_in(worktree / ".git")

    def test_a_clone_of_its_own_is_rebased_in_the_git_folder_inside_it(self, tmp_path: Path):
        _, worktree = _worktree(tmp_path, PREVIEW)
        (worktree / ".git").mkdir()

        report = dry_run(_rendered(worktree))

        assert report.values("rebase") == _rebase_folders_in(worktree / ".git")

    def test_a_pointer_written_relative_to_the_worktree_is_followed(self, tmp_path: Path):
        _, worktree = _worktree(tmp_path, PREVIEW)
        folder = _pointing_at_a_git_folder(tmp_path, worktree, pointer="../../../.git/worktrees/branch")

        report = dry_run(_rendered(worktree))

        assert report.values("rebase") == _rebase_folders_in(folder)

    def test_a_git_file_a_crash_left_empty_costs_no_launch(self, tmp_path: Path):
        _, worktree = _worktree(tmp_path, PREVIEW)
        (worktree / ".git").write_bytes(b"")

        report = dry_run(_rendered(worktree))

        assert report.values("rebase") == _rebase_folders_in(worktree)

    def test_a_production_launcher_never_looks(self, tmp_path: Path):
        checkout = _checkout(tmp_path, MINIMAL + KEPT)

        report = dry_run(_rendered(checkout))

        assert report.values("rebase") == []
        assert "Rebasing" not in (checkout / "launch_example.vbs").read_text(encoding="utf-8")
