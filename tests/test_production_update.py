from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path, PureWindowsPath

import pytest
from eventually import eventually
from process_trees import PROMPTLY_S, TO_START_S, ALauncherAndItsChild, within
from production_machine import Machine, a_process, before_launch, bring_up, git, keep_up, pins, spec

from app_support import json_store, launcher, processes, production_update, windows_settings
from app_support.production_update import Outcome

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Win32's file sharing and processes")
GENERIC_READ = 0x80000000
SHARED_FOR_READING_AND_WRITING = 0x3
OPEN_ALWAYS = 4


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path)


class TestBringingOneCheckoutUp:
    def test_a_checkout_behind_origin_is_moved_up_to_it(self, machine):
        checkout = machine.checkout()
        before = machine.head(checkout)
        target = machine.ship(checkout, {"feature.txt": "new\n"})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == target
        assert outcome.said == f"moved from {before[:8]} to {target[:8]}"
        assert [step for step in machine.ran if step[0] == "pip"] == []

    def test_a_shipped_change_that_moves_a_pin_installs_the_library_before_the_code(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(app_support="0.1.375")})
        machine.install(checkout, "app_support", "0.1.375")
        machine.ship(checkout, {"pyproject.toml": pins(app_support="0.1.376")})

        machine.bring_up(checkout)

        assert machine.ran == [
            ("pip", "install", spec("app_support", "0.1.376")),
            ("merge",),
            ("pip", "install", "-e", str(checkout), "--config-settings", "editable_mode=compat"),
        ]
        assert machine.head(checkout) == machine.origin_head(checkout)

    def test_a_checkout_whose_tests_run_from_its_venv_is_installed_with_its_test_tools(self, machine):
        declares = "\n[tool.haglio.production]\ntests-run-from-its-venv = true\n"
        checkout = machine.checkout(files={"pyproject.toml": pins() + declares})
        machine.ship(checkout, {"pyproject.toml": pins() + declares + "# a change\n"})

        machine.bring_up(checkout)

        assert machine.ran[-1] == ("pip", "install", "-e", f"{checkout}[dev]", "--config-settings", "editable_mode=compat")

    def test_a_checkout_moved_without_its_libraries_gets_them(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(shared_ui="0.1.200")})
        machine.install(checkout, "shared_ui", "0.1.199")

        outcome = machine.bring_up(checkout)

        assert machine.ran == [
            ("pip", "install", spec("shared_ui", "0.1.200")),
            ("pip", "install", "-e", str(checkout), "--config-settings", "editable_mode=compat"),
        ]
        assert "shared-ui v0.1.200" in outcome.said

    def test_a_library_newer_than_its_pin_is_put_back_since_older_code_may_not_start_under_it(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(funestra="0.1.498")})
        machine.install(checkout, "funestra", "0.1.507")

        outcome = machine.bring_up(checkout)

        assert machine.ran == [
            ("pip", "install", spec("funestra", "0.1.498")),
            ("pip", "install", "-e", str(checkout), "--config-settings", "editable_mode=compat"),
        ]
        assert "funestra v0.1.498" in outcome.said

    def test_a_shipped_change_to_what_the_checkout_installs_reinstalls_it(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"pyproject.toml": pins() + '\n[project.scripts]\nexample = "example:main"\n'})

        machine.bring_up(checkout)

        assert machine.ran == [
            ("merge",),
            ("pip", "install", "-e", str(checkout), "--config-settings", "editable_mode=compat"),
        ]

    def test_a_checkout_with_no_venv_is_only_moved(self, machine):
        checkout = machine.checkout(venv=False)
        machine.ship(checkout, {"pyproject.toml": pins(app_support="0.1.376")})

        machine.bring_up(checkout)

        assert machine.ran == [("merge",)]

    def test_nothing_changes_while_something_of_his_runs_out_of_its_venv(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(app_support="0.1.375")})
        machine.install(checkout, "app_support", "0.1.375")
        machine.ship(checkout, {"pyproject.toml": pins(app_support="0.1.376")})
        before = machine.head(checkout)
        asked = []

        outcome = machine.bring_up(checkout, in_use=lambda venvs: asked.append(venvs) or [
            a_process("Example-Example.exe")])

        assert machine.ran == []
        assert machine.head(checkout) == before
        assert outcome.said == "waiting for Example-Example.exe to close"
        assert [checkout / ".venv"] == asked[0]

    def test_an_update_waiting_for_his_programs_leaves_word_in_the_checkout(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})

        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])

        assert production_update.waits_for_programs_to_close(checkout)

    def test_the_word_goes_once_the_update_is_made(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])

        machine.bring_up(checkout)

        assert machine.head(checkout) == machine.origin_head(checkout)
        assert not production_update.waits_for_programs_to_close(checkout)

    def test_the_word_goes_once_there_is_nothing_left_to_update(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])
        git("merge", "-q", "--ff-only", "origin/main", cwd=checkout)

        outcome = machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])

        assert outcome.said.startswith("up to date")
        assert not production_update.waits_for_programs_to_close(checkout)

    def test_a_checkout_another_app_runs_programs_out_of_waits_for_that_app_too(self, machine):
        hosted = machine.checkout("hosted")
        host = machine.checkout("host", files={
            "pyproject.toml": pins() + '\n[tool.haglio.production]\nalso-runs = ["hosted"]\n'})
        machine.ship(hosted, {"feature.txt": "new\n"})
        asked = []

        machine.bring_up(hosted, in_use=lambda venvs: asked.append(venvs) or [])

        assert asked == [[hosted / ".venv", host / ".venv"]]

    def test_a_checkout_with_changes_nobody_committed_is_left_where_it_is(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        (checkout / "pyproject.toml").write_text(pins() + "# an edit\n", encoding="utf-8")
        before = machine.head(checkout)

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said == "has uncommitted changes; left where it is"

    def test_a_checkout_off_its_branch_is_left_where_it_is(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        git("checkout", "-q", "--detach", cwd=checkout)

        outcome = machine.bring_up(checkout)

        assert outcome.said == "is on no branch, not main; left where it is"
        assert machine.ran == []

    def test_a_checkout_that_went_its_own_way_is_left_where_it_is(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        (checkout / "local.txt").write_text("local\n", encoding="utf-8")
        git("add", "-A", cwd=checkout)
        git("commit", "-q", "-m", "local only", cwd=checkout)
        before = machine.head(checkout)

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said.startswith("has commits origin/main does not")

    def test_a_failed_install_leaves_the_code_where_it_was_and_says_so(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(app_support="0.1.375")})
        machine.install(checkout, "app_support", "0.1.375")
        target = machine.ship(checkout, {"pyproject.toml": pins(app_support="0.1.376")})
        before = machine.head(checkout)

        def no_network(arguments, **kwargs):
            if "pip" in arguments:
                raise production_update.StepFailed("pip install said: could not reach github.com")
            return machine.run(arguments, **kwargs)

        outcome = bring_up(checkout, workspace=machine.workspace, run=no_network,
                                             in_use=lambda venvs: [], wait_s=5.0)

        assert machine.head(checkout) == before
        assert outcome.failed
        assert outcome.target == target
        assert "could not reach github.com" in outcome.said

    def test_a_target_that_failed_a_moment_ago_is_not_tried_again_yet(self, machine):
        checkout = machine.checkout()
        target = machine.ship(checkout, {"feature.txt": "new\n"})
        failed = Outcome("failed: pip install said: no", at=1000.0, failed=True, target=target)

        outcome = machine.bring_up(checkout, previous=failed,
                                   now=lambda: 1000.0 + production_update.RETRY_FAILED_AFTER_S - 1)

        assert outcome == failed
        assert machine.ran == []

    def test_code_that_ran_ahead_of_its_libraries_gets_them_even_right_after_a_failure_or_the_app_stays_dead(
            self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(app_support="0.1.376")})
        machine.install(checkout, "app_support", "0.1.375")
        failed = Outcome("failed: pip install said: no", at=1000.0, failed=True, target=machine.head(checkout))

        machine.bring_up(checkout, previous=failed, now=lambda: 1001.0)

        assert ("pip", "install", spec("app_support", "0.1.376")) in machine.ran

    def test_a_target_that_failed_long_enough_ago_is_tried_again(self, machine):
        checkout = machine.checkout()
        target = machine.ship(checkout, {"feature.txt": "new\n"})
        failed = Outcome("failed: pip install said: no", at=1000.0, failed=True, target=target)

        machine.bring_up(checkout, previous=failed,
                         now=lambda: 1000.0 + production_update.RETRY_FAILED_AFTER_S + 1)

        assert machine.head(checkout) == target


class TestAMacApp:
    DECLARED = pins() + ('\n[tool.haglio.production]\n'
                         'mac-app = { path = "~/Applications/Example.app", installed-by = "install_mac.sh" }\n')

    def test_a_shipped_change_is_built_into_the_mac_app_after_the_code_moves(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        before = machine.head(checkout)
        target = machine.ship(checkout, {"feature.txt": "new\n"})

        outcome = machine.bring_up(checkout, platform="darwin")

        assert machine.ran == [("merge",),
                               ("install", "install_mac.sh", checkout.name, {production_update.UPKEEP_MARK: "1"})]
        assert outcome.said == f"moved from {before[:8]} to {target[:8]}; installed its Mac app"

    def test_nothing_changes_while_the_mac_app_runs(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        before = machine.head(checkout)
        machine.ship(checkout, {"feature.txt": "new\n"})
        asked = []

        outcome = machine.bring_up(checkout, platform="darwin",
                                   in_use=lambda places: asked.append(places) or [a_process("Example")])

        assert machine.ran == []
        assert machine.head(checkout) == before
        assert outcome.said == "waiting for Example to close"
        assert Path("~/Applications/Example.app").expanduser() in asked[0]

    def test_a_mac_app_not_yet_built_from_the_checkouts_commit_is_built_once(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})

        first = machine.bring_up(checkout, platform="darwin")
        second = machine.bring_up(checkout, platform="darwin")

        assert machine.ran == [("install", "install_mac.sh", checkout.name, {production_update.UPKEEP_MARK: "1"})]
        assert first.said == "installed its Mac app"
        assert second.said == f"up to date at {machine.head(checkout)[:8]}"

    def test_a_mac_app_whose_build_failed_is_built_again_on_a_later_pass(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        machine.ship(checkout, {"feature.txt": "new\n"})
        machine.installs_fail = True
        failed = machine.bring_up(checkout, platform="darwin")
        machine.installs_fail = False

        again = machine.bring_up(checkout, platform="darwin")

        assert failed.failed
        assert "xcodebuild failed" in failed.said
        assert machine.head(checkout) == machine.origin_head(checkout)
        assert again.said == "installed its Mac app"

    def test_off_a_mac_the_checkout_is_only_moved(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        machine.ship(checkout, {"feature.txt": "new\n"})

        machine.bring_up(checkout, platform="win32")

        assert machine.ran == [("merge",)]


class TestAnIphoneApp:
    DECLARED = TestAMacApp.DECLARED + 'iphone-app = { installed-by = "install.sh" }\n'

    def test_a_shipped_change_is_installed_onto_the_iphone_after_the_mac_app(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        before = machine.head(checkout)
        target = machine.ship(checkout, {"feature.txt": "new\n"})

        outcome = machine.bring_up(checkout, platform="darwin")

        assert machine.ran == [("merge",), ("install", "install_mac.sh", checkout.name, {production_update.UPKEEP_MARK: "1"}),
                               ("install", "install.sh", checkout.name, {production_update.UPKEEP_MARK: "1"})]
        assert outcome.said == (f"moved from {before[:8]} to {target[:8]}; installed its Mac app; "
                                "installed its iPhone app")

    def test_an_install_that_asks_to_be_tried_later_is_no_failure_and_is_tried_on_the_next_pass(self, machine):
        checkout = machine.checkout(venv=False, files={"pyproject.toml": self.DECLARED})
        machine.ship(checkout, {"feature.txt": "new\n"})
        machine.installs_put_off = "The iPhone is locked."
        put_off = machine.bring_up(checkout, platform="darwin")
        machine.installs_put_off = None
        machine.ran.clear()

        again = machine.bring_up(checkout, platform="darwin")

        assert not put_off.failed
        assert put_off.said.endswith("; its iPhone app waits for a later pass: install.sh said: The iPhone is locked.")
        assert machine.ran == [("install", "install.sh", checkout.name, {production_update.UPKEEP_MARK: "1"})]
        assert again.said == "installed its iPhone app"


class TestSayingHowFarAnUpdateHasGot:
    @staticmethod
    def watched(machine, checkout, seen):
        def run(arguments, **kwargs):
            if "pip" in arguments or arguments[1:2] == ["merge"]:
                seen.append(production_update.progress_of(checkout))
            return machine.run(arguments, **kwargs)
        return run

    def test_each_step_of_an_update_is_written_in_the_checkout_while_it_runs(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(app_support="0.1.375")})
        machine.install(checkout, "app_support", "0.1.375")
        machine.ship(checkout, {"pyproject.toml": pins(app_support="0.1.376")})
        seen = []

        bring_up(checkout, workspace=machine.workspace, run=self.watched(machine, checkout, seen),
                                   in_use=lambda venvs: [], wait_s=5.0)

        assert [progress.step for progress in seen] == [0, 1, 2]
        assert {len(progress.steps) for progress in seen} == {3}
        assert production_update.progress_of(checkout) is None

    @staticmethod
    def under_way(step: int, since: float = 1000.0) -> production_update.UpdateProgress:
        return production_update.UpdateProgress(steps=(("installing its libraries", 10.0), ("moving its code", 30.0)),
                                                step=step, since=since, pid=1, started=1)

    def test_an_update_has_got_as_far_as_the_steps_it_has_finished(self):
        assert self.under_way(0).fraction(now=1000.0) == 0.0
        assert self.under_way(1).fraction(now=1000.0) == 0.25

    def test_the_step_under_way_moves_on_with_time_and_never_past_its_end(self):
        progress = self.under_way(0)
        moments = [progress.fraction(now=1000.0 + seconds) for seconds in (1, 5, 10, 100, 10_000)]

        assert moments == sorted(set(moments))
        assert moments[-1] <= 0.25

    @windows_only
    def test_word_left_by_an_update_that_ended_mid_way_is_no_update(self, tmp_path):
        ended = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True,
                               text=True, check=True)
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / production_update.PROGRESS).write_text(json.dumps(
            {"steps": [["moving its code", 2.0]], "step": 0, "since": time.time(),
             "pid": int(ended.stdout), "started": 1}), encoding="utf-8")

        assert production_update.progress_of(tmp_path) is None


class TestACheckoutThatMovesOnlyToWhatPassed:
    DECLARED = pins() + '\n[tool.haglio.production]\ncommit-file = "state/passed.txt"\n'

    def test_it_moves_to_the_commit_its_file_names_and_not_past_it(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": self.DECLARED})
        passed = machine.ship(checkout, {"one.txt": "1\n"})
        machine.ship(checkout, {"two.txt": "2\n"})
        (checkout / "state").mkdir()
        (checkout / "state" / "passed.txt").write_text(passed + "\n", encoding="utf-8")
        git("fetch", "-q", "origin", cwd=checkout)

        machine.bring_up(checkout)

        assert machine.head(checkout) == passed

    def test_it_stays_where_it_is_until_the_file_names_a_commit(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": self.DECLARED})
        before = machine.head(checkout)
        machine.ship(checkout, {"one.txt": "1\n"})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said == "nothing has passed yet: state/passed.txt names no commit"

    def test_a_checkout_left_where_it_is_waits_for_no_program(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": self.DECLARED})
        passed = machine.ship(checkout, {"one.txt": "1\n"})
        (checkout / "state").mkdir()
        (checkout / "state" / "passed.txt").write_text(passed + "\n", encoding="utf-8")
        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])
        (checkout / "state" / "passed.txt").write_text("", encoding="utf-8")

        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])

        assert not production_update.waits_for_programs_to_close(checkout)

    def test_a_commit_file_that_has_shipped_holds_a_checkout_that_does_not_declare_it_yet(self, machine):
        checkout = machine.checkout()
        before = machine.head(checkout)
        machine.ship(checkout, {"pyproject.toml": self.DECLARED})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said == "nothing has passed yet: state/passed.txt names no commit"

    def test_it_never_moves_back_to_an_older_passed_commit(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": self.DECLARED})
        older = machine.head(checkout)
        machine.ship(checkout, {"one.txt": "1\n"})
        git("merge", "-q", "--ff-only", "origin/main", cwd=checkout)
        (checkout / "state").mkdir()
        (checkout / "state" / "passed.txt").write_text(older, encoding="utf-8")

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == machine.origin_head(checkout)
        assert outcome.said.startswith("up to date")


class TestAVersionThatOpensOnlyWithEveryKeyOfItsExample:
    OPENS_ONLY_WITH = '\n[tool.haglio.opens-only-with]\nevery-key-of = "content.example.json"\nin = "content.local.json"\n'

    def declaring(self, machine, *, overlay: dict) -> Path:
        checkout = machine.checkout(files={"pyproject.toml": pins() + self.OPENS_ONLY_WITH,
                                           "content.example.json": json.dumps({"_comment": "its layout", "alpha": []})})
        (checkout / "content.local.json").write_text(json.dumps(overlay), encoding="utf-8")
        return checkout

    def test_a_checkout_whose_overlay_lacks_a_key_the_shipped_version_needs_is_left_where_it_is(self, machine):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        before = machine.head(checkout)
        machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome == Outcome("content.local.json lacks beta, which origin/main needs; left where it is",
                                  outcome.at, False, machine.origin_head(checkout))
        assert machine.ran == []

    def test_it_moves_on_the_first_pass_once_the_overlay_has_that_key(self, machine):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        target = machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})
        machine.bring_up(checkout)
        (checkout / "content.local.json").write_text(json.dumps({"alpha": ["mine"], "beta": {}}), encoding="utf-8")

        machine.bring_up(checkout)

        assert machine.head(checkout) == target

    def test_it_is_the_version_it_would_move_to_that_says_what_it_opens_only_with(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(),
                                           "content.example.json": json.dumps({"alpha": []})})
        (checkout / "content.local.json").write_text(json.dumps({"alpha": ["mine"]}), encoding="utf-8")
        before = machine.head(checkout)
        machine.ship(checkout, {"pyproject.toml": pins() + self.OPENS_ONLY_WITH,
                                "content.example.json": json.dumps({"alpha": [], "beta": {}})})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said.startswith("content.local.json lacks beta")

    def test_a_version_that_says_nothing_of_what_it_opens_with_is_moved_to_whatever_the_overlay_lacks(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": pins(),
                                           "content.example.json": json.dumps({"alpha": []})})
        (checkout / "content.local.json").write_text("{}", encoding="utf-8")
        target = machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})

        machine.bring_up(checkout)

        assert machine.head(checkout) == target

    def test_a_checkout_with_no_overlay_of_its_own_runs_on_the_example_so_it_is_moved(self, machine):
        checkout = self.declaring(machine, overlay={})
        (checkout / "content.local.json").unlink()
        target = machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})

        machine.bring_up(checkout)

        assert machine.head(checkout) == target

    def test_a_checkout_held_off_what_shipped_is_headed_nowhere_else(self, machine):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})

        assert production_update.heading_for(checkout, run=machine.run) == machine.head(checkout)

    def test_before_a_launch_the_app_it_runs_is_held_and_the_launch_goes_on(self, machine):
        hosted = self.declaring(machine, overlay={"alpha": ["mine"]})
        host = machine.checkout("host", files={
            "pyproject.toml": pins() + '\n[tool.haglio.production]\nalso-runs = ["example"]\n'})
        before = machine.head(hosted)
        for checkout in (host, hosted):
            machine.ship(checkout, {"feature.txt": "new\n"})
        machine.ship(hosted, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})

        outcomes = before_launch(host, machine.workspace, machine.base / "state", run=machine.run,
                                                   in_use=lambda venvs: [])

        assert machine.head(host) == machine.origin_head(host)
        assert machine.head(hosted) == before
        assert outcomes["example"].said.startswith("content.local.json lacks beta")

    @pytest.mark.parametrize("table", [
        'every-key-of = "content.example.json"',
        'every-key-of = "../content.example.json"\nin = "content.local.json"',
        'every-key-of = "content.example.json"\nin = "C:/elsewhere/content.local.json"',
        'every-key-of = "content.example.json"\nin = "content.local.json"\nfrom = "origin"',
    ], ids=["one file", "a file above the checkout", "a file elsewhere", "a key it does not know"])
    def test_what_it_opens_only_with_has_to_be_two_files_inside_the_checkout(self, table):
        with pytest.raises(production_update.ProductionSpecError, match="opens-only-with"):
            production_update.opens_only_with(pins() + f"\n[tool.haglio.opens-only-with]\n{table}\n")

    def test_a_version_that_names_what_it_opens_with_wrongly_fails_and_is_not_moved_to(self, machine):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        before = machine.head(checkout)
        machine.ship(checkout, {"pyproject.toml": pins() + self.OPENS_ONLY_WITH.replace(
            '"content.example.json"', '"../content.example.json"')})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.failed
        assert "opens-only-with" in outcome.said

    @pytest.mark.parametrize("unreadable", ['{"alpha": [', "3", None],
                             ids=["half written", "not an object", "a folder where the file should be"])
    def test_an_overlay_that_cannot_be_read_holds_the_checkout_rather_than_ending_the_pass(self, machine, unreadable):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        before = machine.head(checkout)
        machine.ship(checkout, {"content.example.json": json.dumps({"alpha": [], "beta": {}})})
        local = checkout / "content.local.json"
        if unreadable is None:
            local.unlink()
            local.mkdir()
        else:
            local.write_text(unreadable, encoding="utf-8")

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.said.startswith("content.local.json could not be read")
        assert outcome.said.endswith("; left where it is")
        assert not outcome.failed

    @pytest.mark.parametrize(("example", "shipped"), [
        ("content.example.json", {"content.example.json": '{"alpha": ['}),
        ("elsewhere.json", {"pyproject.toml": pins() + OPENS_ONLY_WITH.replace("content.example.json",
                                                                               "elsewhere.json")}),
    ], ids=["half written", "a file the version does not carry"])
    def test_a_version_whose_example_cannot_be_read_fails_and_is_not_moved_to(self, machine, example, shipped):
        checkout = self.declaring(machine, overlay={"alpha": ["mine"]})
        before = machine.head(checkout)
        machine.ship(checkout, shipped)

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == before
        assert outcome.failed
        assert example in outcome.said


class TestAHotfix:
    def test_a_checkout_moves_to_the_hotfix_asked_for(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})

        machine.bring_up(checkout)

        assert machine.head(checkout) == hotfix

    def test_a_hotfix_the_checkout_runs_is_asked_for_no_longer(self, machine):
        checkout = machine.checkout()
        machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)

        machine.bring_up(checkout)

        assert machine.hotfix_asked_for(checkout) is None

    def test_a_hotfix_made_on_a_commit_the_checkout_has_moved_past_is_left_out(self, machine):
        checkout = machine.checkout()
        machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        shipped = machine.ship(checkout, {"feature.txt": "new\n"})
        git("merge", "-q", "--ff-only", shipped, cwd=checkout)

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == shipped
        assert machine.hotfix_asked_for(checkout) is None
        assert outcome.said.startswith("up to date")

    def test_a_checkout_runs_its_hotfix_until_the_same_fix_ships_the_usual_way(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)
        machine.ship(checkout, {"feature.txt": "new\n"})

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == hotfix
        assert outcome.said == 'kept at its hotfix "the hotfix" until that fix ships the usual way'
        assert not outcome.failed

    def test_a_checkout_leaves_its_hotfix_for_what_shipped_once_that_fix_has_shipped(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"},
                                stands_for=(("someone@example.com", 1_700_000_100),))
        machine.bring_up(checkout)
        shipped = machine.ship(checkout, {"fix.txt": "fixed\n"}, authored=1_700_000_100)

        outcome = machine.bring_up(checkout)

        assert machine.head(checkout) == shipped
        assert outcome.said == f"moved from {hotfix[:8]} to {shipped[:8]}"

    def test_a_fix_taken_back_out_after_it_shipped_leaves_the_checkout_on_its_hotfix(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"},
                                stands_for=(("someone@example.com", 1_700_000_100),))
        machine.bring_up(checkout)
        shipped = machine.ship(checkout, {"fix.txt": "fixed\n"}, authored=1_700_000_100)
        machine.take_back(checkout, shipped)

        machine.bring_up(checkout)

        assert machine.head(checkout) == hotfix

    def test_a_fix_taken_back_out_and_shipped_again_lets_the_checkout_leave_its_hotfix(self, machine):
        checkout = machine.checkout()
        machine.hotfix(checkout, {"fix.txt": "fixed\n"}, stands_for=(("someone@example.com", 1_700_000_100),))
        machine.bring_up(checkout)
        shipped = machine.ship(checkout, {"fix.txt": "fixed\n"}, authored=1_700_000_100)
        again = machine.take_back(checkout, machine.take_back(checkout, shipped))

        machine.bring_up(checkout)

        assert machine.head(checkout) == again

    def test_a_hotfix_still_unshipped_a_day_after_it_was_made_is_a_failure(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)
        made = int(git("log", "-1", "--format=%ct", hotfix, cwd=checkout))

        outcome = machine.bring_up(checkout, now=lambda: made + production_update.HOTFIX_SHIPS_WITHIN_S + 1)

        assert machine.head(checkout) == hotfix
        assert outcome.failed
        assert outcome.said == 'failed: kept at its hotfix "the hotfix" for a day, and that fix has not shipped the usual way'

    def test_a_checkout_that_moves_only_to_what_passed_leaves_its_hotfix_once_what_passed_has_the_fix(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": TestACheckoutThatMovesOnlyToWhatPassed.DECLARED})
        (checkout / "state").mkdir()
        (checkout / "state" / "passed.txt").write_text(machine.head(checkout), encoding="utf-8")
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"}, stands_for=(("someone@example.com", 1_700_000_100),))
        machine.bring_up(checkout)
        machine.ship(checkout, {"fix.txt": "fixed\n"}, authored=1_700_000_100)
        untested = machine.ship(checkout, {"feature.txt": "new\n"})

        machine.bring_up(checkout)
        stayed = machine.head(checkout)
        (checkout / "state" / "passed.txt").write_text(untested, encoding="utf-8")
        machine.bring_up(checkout)

        assert stayed == hotfix
        assert machine.head(checkout) == untested

    def test_a_hotfix_made_on_what_the_checkout_leaves_its_shipped_hotfix_for_is_taken(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": TestACheckoutThatMovesOnlyToWhatPassed.DECLARED})
        (checkout / "state").mkdir()
        (checkout / "state" / "passed.txt").write_text(machine.head(checkout), encoding="utf-8")
        machine.hotfix(checkout, {"fix.txt": "fixed\n"}, stands_for=(("someone@example.com", 1_700_000_100),))
        machine.bring_up(checkout)
        shipped = machine.ship(checkout, {"fix.txt": "fixed\n"}, authored=1_700_000_100)
        (checkout / "state" / "passed.txt").write_text(shipped, encoding="utf-8")
        second = machine.hotfix(checkout, {"two.txt": "fixed\n"}, on=shipped)

        machine.bring_up(checkout)

        assert machine.head(checkout) == second


class TestTakingAHotfixBack:
    def test_a_checkout_whose_hotfix_is_taken_back_goes_back_to_what_shipped(self, machine):
        checkout = machine.checkout()
        shipped = machine.head(checkout)
        machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)

        production_update.take_back(checkout, run=machine.run)
        machine.bring_up(checkout)

        assert machine.head(checkout) == shipped
        assert not (checkout / "fix.txt").exists()

    def test_a_hotfix_taken_back_before_the_checkout_took_it_is_never_taken(self, machine):
        checkout = machine.checkout()
        shipped = machine.head(checkout)
        machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout, in_use=lambda venvs: [a_process("Example-Example.exe")])

        production_update.take_back(checkout, run=machine.run)
        machine.bring_up(checkout)

        assert machine.head(checkout) == shipped
        assert machine.hotfix_asked_for(checkout) is None

    def test_a_hotfix_that_failed_to_ship_in_a_day_goes_at_once_when_taken_back(self, machine):
        checkout = machine.checkout()
        shipped = machine.head(checkout)
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)
        a_day_on = int(git("log", "-1", "--format=%ct", hotfix, cwd=checkout)) + production_update.HOTFIX_SHIPS_WITHIN_S + 1
        failed = machine.bring_up(checkout, now=lambda: a_day_on)

        production_update.take_back(checkout, run=machine.run)
        machine.bring_up(checkout, previous=failed, now=lambda: a_day_on + 60)

        assert machine.head(checkout) == shipped

    def test_a_hotfix_made_after_a_take_back_is_taken(self, machine):
        checkout = machine.checkout()
        shipped = machine.head(checkout)
        machine.hotfix(checkout, {"one.txt": "fixed\n"})
        machine.bring_up(checkout)
        production_update.take_back(checkout, run=machine.run)
        second = machine.hotfix(checkout, {"two.txt": "fixed\n"}, on=shipped)

        machine.bring_up(checkout)

        assert machine.head(checkout) == second
        assert not (checkout / "one.txt").exists()

    def test_a_taken_back_hotfix_of_the_shared_code_puts_back_the_version_production_follows(self, machine):
        _, checkout, _ = TestAHotfixOfTheSharedCode.a_library_and_an_app(machine)
        machine.install(checkout, "funestra", "0.1.1.1")
        machine.ran.clear()

        production_update.take_back(checkout, run=machine.run)
        machine.bring_up(checkout)

        assert ("pip", "install", spec("funestra", "0.1.1")) in machine.ran


class TestAHotfixOfTheSharedCode:
    FIX = ("someone@example.com", 1_700_000_200, "funestra")

    @staticmethod
    def a_library_and_an_app(machine):
        library = machine.checkout("funestra", venv=False)
        machine.release(library, "v0.1.1")
        machine.release(library, "v0.1.1.1", machine.ship(library, {"engine.txt": "hotfixed\n"}, authored=1_700_000_300))
        checkout = machine.checkout(files={"pyproject.toml": pins(funestra="0.1.1")})
        hotfix = machine.hotfix(checkout, {"pyproject.toml": pins(funestra="0.1.1.1")},
                                stands_for=(TestAHotfixOfTheSharedCode.FIX,))
        machine.bring_up(checkout)
        return library, checkout, hotfix

    def test_a_checkout_leaves_it_once_what_it_follows_pins_a_release_with_the_fix(self, machine):
        library, checkout, _ = self.a_library_and_an_app(machine)
        machine.release(library, "v0.1.2", machine.ship(library, {"engine.txt": "fixed\n"}, authored=1_700_000_200))
        shipped = machine.ship(checkout, {"pyproject.toml": pins(funestra="0.1.2")})

        machine.bring_up(checkout)

        assert machine.head(checkout) == shipped

    def test_a_checkout_keeps_it_while_what_it_follows_pins_a_release_without_the_fix(self, machine):
        library, checkout, hotfix = self.a_library_and_an_app(machine)
        machine.release(library, "v0.1.2", machine.ship(library, {"other.txt": "new\n"}))
        machine.ship(checkout, {"pyproject.toml": pins(funestra="0.1.2")})

        machine.bring_up(checkout)

        assert machine.head(checkout) == hotfix


class TestWhereACheckoutIsHeaded:
    def test_a_checkout_behind_what_shipped_is_headed_for_it(self, machine):
        checkout = machine.checkout()
        shipped = machine.ship(checkout, {"feature.txt": "new\n"})

        assert production_update.heading_for(checkout, run=machine.run) == shipped

    def test_a_checkout_kept_at_its_hotfix_is_headed_nowhere_else(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})
        machine.bring_up(checkout)
        machine.ship(checkout, {"feature.txt": "new\n"})

        assert production_update.heading_for(checkout, run=machine.run) == hotfix

    def test_a_checkout_asked_for_a_hotfix_is_headed_for_it(self, machine):
        checkout = machine.checkout()
        hotfix = machine.hotfix(checkout, {"fix.txt": "fixed\n"})

        assert production_update.heading_for(checkout, run=machine.run) == hotfix

    def test_a_checkout_left_where_it_is_says_why(self, machine):
        checkout = machine.checkout(files={"pyproject.toml": TestACheckoutThatMovesOnlyToWhatPassed.DECLARED})

        with pytest.raises(production_update.StepFailed, match="nothing has passed yet"):
            production_update.heading_for(checkout, run=machine.run)


class TestTheDeclaration:
    def test_a_checkout_that_declares_nothing_says_nothing(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text(pins(), encoding="utf-8")

        assert production_update.declared(tmp_path) is None

    def test_an_empty_table_follows_origin_and_runs_nothing_else(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text(pins() + "\n[tool.haglio.production]\n", encoding="utf-8")

        assert production_update.declared(tmp_path) == production_update.Declaration()

    def test_a_misspelled_key_is_refused_rather_than_ignored(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text(
            pins() + '\n[tool.haglio.production]\nalso-run = ["hosted"]\n', encoding="utf-8")

        with pytest.raises(production_update.ProductionSpecError, match="also-run"):
            production_update.declared(tmp_path)

    @pytest.mark.parametrize("named", ["C:/elsewhere/passed.txt", "../passed.txt", ""])
    def test_a_commit_file_outside_the_checkout_is_refused(self, tmp_path, named):
        (tmp_path / "pyproject.toml").write_text(
            pins() + f'\n[tool.haglio.production]\ncommit-file = "{named}"\n', encoding="utf-8")

        with pytest.raises(production_update.ProductionSpecError, match="commit-file"):
            production_update.declared(tmp_path)

    @pytest.mark.parametrize("named", ['"hosted"', '["../hosted"]', '[""]'])
    def test_what_it_also_runs_has_to_be_checkouts_beside_it(self, tmp_path, named):
        (tmp_path / "pyproject.toml").write_text(
            pins() + f"\n[tool.haglio.production]\nalso-runs = {named}\n", encoding="utf-8")

        with pytest.raises(production_update.ProductionSpecError, match="also-runs"):
            production_update.declared(tmp_path)

    @pytest.mark.parametrize("named", ['"~/Applications/Example.app"', '{ path = "~/Example.app" }',
                                       '{ path = "~/Example.app", installed-by = "../install.sh" }'])
    def test_a_mac_app_names_where_it_is_and_the_script_in_the_checkout_that_installs_it(self, tmp_path, named):
        (tmp_path / "pyproject.toml").write_text(
            pins() + f"\n[tool.haglio.production]\nmac-app = {named}\n", encoding="utf-8")

        with pytest.raises(production_update.ProductionSpecError, match="mac-app"):
            production_update.declared(tmp_path)

    @pytest.mark.parametrize("named", ['"install.sh"', '{ installed-by = "../install.sh" }',
                                       '{ path = "~/Example.app", installed-by = "install.sh" }'])
    def test_an_iphone_app_names_only_the_script_in_the_checkout_that_installs_it(self, tmp_path, named):
        (tmp_path / "pyproject.toml").write_text(
            pins() + f"\n[tool.haglio.production]\niphone-app = {named}\n", encoding="utf-8")

        with pytest.raises(production_update.ProductionSpecError, match="iphone-app"):
            production_update.declared(tmp_path)

    def test_a_folder_with_no_pyproject_declares_nothing(self, tmp_path):
        assert production_update.declared(tmp_path) is None


class TestTheLibraries:
    def test_a_library_missing_older_or_newer_than_its_pin_is_off_it(self, tmp_path):
        venv = tmp_path / ".venv"
        (venv / "Lib" / "site-packages" / "shared_ui-0.1.199.dist-info").mkdir(parents=True)
        (venv / "Lib" / "site-packages" / "app_support-0.1.210.dist-info").mkdir()
        (venv / "Lib" / "site-packages" / "funestra-0.1.509.dist-info").mkdir()

        off = production_update.libraries_off_their_pins(
            pins(shared_ui="0.1.200", app_support="0.1.201", voice_core="0.1.45", funestra="0.1.509"),
            production_update.installed_versions(venv))

        assert [pin.spec for pin in off] == [spec("shared_ui", "0.1.200"), spec("app_support", "0.1.201"),
                                             spec("voice_core", "0.1.45")]

    def test_a_venv_that_is_not_there_holds_nothing(self, tmp_path):
        assert production_update.installed_versions(tmp_path / ".venv") == {}

    def test_a_library_whose_checkout_here_holds_its_pinned_tag_is_installed_from_it_github_or_no_github(
            self, machine):
        library = machine.checkout("example_library", venv=False)
        git("tag", "v0.1.376", cwd=library)
        checkout = machine.checkout(files={"pyproject.toml": pins(example_library="0.1.376")})
        installs = []

        def run(arguments, *, env=None, **kwargs):
            if "pip" in arguments:
                installs.append(env or {})
            return machine.run(arguments, **kwargs)

        bring_up(checkout, workspace=machine.workspace, run=run, in_use=lambda venvs: [],
                                   wait_s=5.0)

        clone = machine.base / "cloned"
        subprocess.run(["git", "clone", "-q", "https://github.com/haglio/example_library", str(clone)],
                       env={**os.environ, **installs[0], "GIT_TERMINAL_PROMPT": "0"}, check=True)
        assert git("rev-parse", "v0.1.376^{commit}", cwd=clone) == git("rev-parse", "HEAD", cwd=library)


@windows_only
class TestTheTurn:
    def test_a_session_that_finds_another_mid_update_waits_and_then_finds_it_done(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        holding = threading.Event()
        session_finished_its_first_look = threading.Event()

        def the_other_update():
            with production_update.the_turn(checkout, wait_s=5):
                holding.set()
                session_finished_its_first_look.wait(60)
                git("merge", "-q", "--ff-only", "origin/main", cwd=checkout)

        def session_run(arguments, **keywords):
            answer = machine.run(arguments, **keywords)
            if "status" in arguments:
                session_finished_its_first_look.set()
            return answer

        other = threading.Thread(target=the_other_update)
        other.start()
        holding.wait(5)

        outcome = bring_up(checkout, workspace=machine.workspace, run=session_run,
                                             in_use=lambda venvs: [], wait_s=60.0)
        other.join()

        assert outcome.said.startswith("up to date")
        assert machine.ran == []

    def test_a_look_at_a_checkout_leaves_its_index_to_the_update_beside_it(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        later = time.time() + 120
        os.utime(checkout / "pyproject.toml", (later, later))
        index = checkout / ".git" / "index"
        before = (index.read_bytes(), index.stat().st_mtime_ns)

        production_update.heading_for(checkout, run=machine.run)

        assert (index.read_bytes(), index.stat().st_mtime_ns) == before

    def test_a_turn_left_by_a_process_that_died_mid_update_is_taken_over(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        takes_the_turn_and_dies = (
            "import os, sys; from pathlib import Path; from app_support import production_update; "
            "production_update.the_turn(Path(sys.argv[1]), wait_s=5).__enter__(); os._exit(0)")
        subprocess.run([sys.executable, "-c", takes_the_turn_and_dies, str(checkout)], check=True,
                       env={**os.environ, "PYTHONPATH": str(Path(production_update.__file__).parents[1])})

        machine.bring_up(checkout, wait_s=1)

        assert machine.head(checkout) == machine.origin_head(checkout)

    def test_a_turn_held_past_the_wait_is_reported_and_never_broken(self, machine):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        before = machine.head(checkout)

        with production_update.the_turn(checkout, wait_s=5):
            outcome = machine.bring_up(checkout, wait_s=0.3)

        assert machine.head(checkout) == before
        assert outcome.said.startswith("busy:")

    def test_a_launch_in_progress_keeps_an_update_out_until_it_lets_go(self, machine, held_open):
        checkout = machine.checkout()
        machine.ship(checkout, {"feature.txt": "new\n"})
        gate = checkout / ".git" / production_update.TURN

        with held_open(gate, access=GENERIC_READ, share=SHARED_FOR_READING_AND_WRITING,
                       disposition=OPEN_ALWAYS) as let_go:
            held = machine.bring_up(checkout, wait_s=0.3)
            let_go()
            free = machine.bring_up(checkout, wait_s=0.3)

        assert held.said.startswith("busy:")
        assert "moved" in free.said


class TestKeepingTheWorkspaceUp:
    def test_every_checkout_is_fetched_brought_up_and_said_once(self, machine):
        app = machine.checkout("app")
        library = machine.checkout("library", venv=False)
        state = machine.base / "state"
        for checkout in (app, library):
            clone = machine.base / f"pusher-{checkout.name}"
            git("clone", "-q", str(machine.base / "origins" / f"{checkout.name}.git"), str(clone), cwd=machine.base)
            machine._identify(clone)
            (clone / "new.txt").write_text("new\n", encoding="utf-8")
            git("add", "-A", cwd=clone)
            git("commit", "-q", "-m", "shipped", cwd=clone)
            git("push", "-q", "origin", "main", cwd=clone)

        outcomes = keep_up(machine.workspace, state, run=machine.run,
                                             in_use=lambda venvs: [], now=lambda: 5000.0)

        assert sorted(outcomes) == ["app", "library"]
        assert all("moved" in outcome.said for outcome in outcomes.values())
        status = json.loads((state / production_update.STATUS_NAME).read_text(encoding="utf-8"))
        assert status["pass_finished"] == 5000.0
        assert status["checkouts"]["app"]["said"] == outcomes["app"].said

    def test_a_pass_over_checkouts_that_are_up_to_date_asks_git_three_things_of_each(self, machine):
        checkouts = [machine.checkout(name) for name in ("one", "two", "three")]
        asked = []

        def counted(arguments, **settings):
            if arguments[:1] == ["git"]:
                asked.append(Path(settings["cwd"]).name)
            return machine.run(arguments, **settings)

        outcomes = keep_up(machine.workspace, machine.base / "state", run=counted, in_use=lambda venvs: [])

        assert all(outcome.said.startswith("up to date") for outcome in outcomes.values())
        assert {checkout.name: asked.count(checkout.name) for checkout in checkouts} == {
            "one": 3, "two": 3, "three": 3}

    def test_a_pass_asks_github_once_and_fetches_only_what_moved_leaving_github_to_the_agents(self, machine):
        moved = machine.checkout("moved")
        machine.checkout("still")
        machine.ship(moved, {"new.txt": "new\n"}, fetched=False)

        keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                  in_use=lambda venvs: [])

        assert [step for step in machine.ran if step[0] in ("github", "fetch")] == [("github",), ("fetch", "moved")]
        assert machine.head(moved) == machine.origin_head(moved)

    @pytest.mark.parametrize("unanswered", ["GitHub is out of reach", "its origin is not on GitHub"])
    def test_a_checkout_github_does_not_answer_for_is_fetched_once_its_last_fetch_is_old(self, machine, unanswered):
        app = machine.checkout("app")
        if unanswered == "GitHub is out of reach":
            machine.github_down = True
        else:
            git("remote", "set-url", "origin", str(machine.base / "origins" / "app.git"), cwd=app)
        git("fetch", "-q", "origin", cwd=app)
        fetched_at = (app / ".git" / "FETCH_HEAD").stat().st_mtime
        machine.ship(app, {"new.txt": "new\n"}, fetched=False)
        state = machine.base / "state"

        for seconds_later in (60, production_update.FETCH_UNASKED_AFTER_S):
            keep_up(machine.workspace, state, run=machine.run, in_use=lambda venvs: [],
                                      now=lambda seconds_later=seconds_later: fetched_at + seconds_later)

        assert [step for step in machine.ran if step[0] == "fetch"] == [("fetch", "app")]
        assert machine.head(app) == machine.origin_head(app)

    def test_github_going_out_of_reach_and_coming_back_is_each_said_once(self, machine, caplog):
        machine.checkout("app")

        with caplog.at_level("INFO", logger="production_update"):
            for down in (False, True, True, False, False):
                machine.github_down = down
                keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                          in_use=lambda venvs: [])

        out_of_reach = ("GitHub: could not be asked what has shipped, so each checkout is fetched every 30 minutes "
                        "instead: gh api said: could not reach api.github.com")
        back = "GitHub: answers what has shipped again, so only a checkout whose main moved is fetched"
        assert [record.getMessage() for record in caplog.records if "GitHub" in record.getMessage()] == [
            out_of_reach, back]

    def test_github_out_of_reach_for_a_new_reason_is_not_said_again(self, machine, caplog):
        machine.checkout("app")

        with caplog.at_level("INFO", logger="production_update"):
            for down, offline in ((True, False), (False, True)):
                machine.github_down, machine.offline = down, offline
                keep_up(machine.workspace, machine.base / "state", run=machine.run, in_use=lambda venvs: [])

        assert len([record for record in caplog.records if "GitHub" in record.getMessage()]) == 1

    def test_the_computer_being_offline_for_a_while_is_no_warning(self, machine, caplog):
        app = machine.checkout("app")
        git("fetch", "-q", "origin", cwd=app)
        fetched_at = (app / ".git" / "FETCH_HEAD").stat().st_mtime
        machine.offline = True

        with caplog.at_level("INFO", logger="production_update"):
            keep_up(machine.workspace, machine.base / "state", run=machine.run, in_use=lambda venvs: [],
                    now=lambda: fetched_at + production_update.FETCH_UNASKED_AFTER_S)

        assert [record.levelname for record in caplog.records if record.levelno >= logging.WARNING] == []
        assert any("app: could not fetch" in record.getMessage() for record in caplog.records)

    @staticmethod
    def _passes_with_pip(machine, caplog, pip_fails: list[bool]) -> list[logging.LogRecord]:
        app = machine.checkout("app", files={"pyproject.toml": pins(app_support="0.1.375")})
        machine.install(app, "app_support", "0.1.375")
        machine.ship(app, {"pyproject.toml": pins(app_support="0.1.376")})
        clock = [1000.0]

        def pip_as_told(arguments, **kwargs):
            if "pip" in arguments and pip_fails[0]:
                raise production_update.StepFailed("pip install said: fatal: Could not resolve host: github.com")
            return machine.run(arguments, **kwargs)

        with caplog.at_level("INFO", logger="production_update"):
            while pip_fails:
                keep_up(machine.workspace, machine.base / "state", run=pip_as_told, in_use=lambda venvs: [],
                        now=lambda: clock[0])
                pip_fails.pop(0)
                clock[0] += production_update.RETRY_FAILED_AFTER_S + 1
        return [record for record in caplog.records if record.getMessage().startswith("app: failed")]

    def test_an_install_that_goes_through_when_it_is_tried_again_is_no_warning(self, machine, caplog):
        failures = self._passes_with_pip(machine, caplog, [True, False])

        assert [record.levelname for record in failures] == ["INFO"]

    def test_an_install_that_fails_again_when_it_is_tried_again_is_warned_about_once(self, machine, caplog):
        failures = self._passes_with_pip(machine, caplog, [True, True, True])

        assert [record.levelname for record in failures] == ["INFO", "WARNING"]

    def test_a_checkout_that_could_not_fetch_for_a_day_is_warned_about(self, machine, caplog):
        app = machine.checkout("app")
        git("fetch", "-q", "origin", cwd=app)
        fetched_at = (app / ".git" / "FETCH_HEAD").stat().st_mtime
        machine.offline = True

        with caplog.at_level("WARNING", logger="production_update"):
            keep_up(machine.workspace, machine.base / "state", run=machine.run, in_use=lambda venvs: [],
                    now=lambda: fetched_at + production_update.FETCH_OVERDUE_AFTER_S)

        assert [record.getMessage() for record in caplog.records] == [
            "app: has fetched nothing for a day: git fetch said: fatal: Could not read from remote repository."]

    def test_a_pass_leaves_each_checkout_a_rule_that_keeps_the_claude_app_from_moving_its_main(self, machine):
        # Starting a session in a project, the Claude app fast-forwards the project's checked-out
        # main itself, libraries skipped, unless its preflight finds a rule in info/attributes:
        # production Origenerator met its new code without them and would not start (2026-10-17).
        app = machine.checkout("app")
        what_git_said_of_a_file = git("check-attr", "-a", "pyproject.toml", cwd=app)

        keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                  in_use=lambda venvs: [])

        lines = (app / ".git" / "info" / "attributes").read_text(encoding="utf-8").splitlines()
        assert [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
        assert git("check-attr", "-a", "pyproject.toml", cwd=app) == what_git_said_of_a_file

    def test_that_rule_is_written_once_beside_whatever_the_file_already_held(self, machine):
        app = machine.checkout("app")
        attributes = app / ".git" / "info" / "attributes"
        attributes.write_text("*.example binary", encoding="utf-8")

        for _ in range(2):
            keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                      in_use=lambda venvs: [])

        lines = attributes.read_text(encoding="utf-8").splitlines()
        assert lines.count(production_update.HANDS_OFF_RULE) == 1
        assert "*.example binary" in lines

    def test_a_checkout_whose_rule_cannot_be_written_is_said_and_the_pass_goes_on(self, machine, caplog):
        stuck = machine.checkout("stuck")
        (stuck / ".git" / "info" / "attributes").mkdir()
        other = machine.checkout("other")
        machine.ship(other, {"feature.txt": "new\n"})

        with caplog.at_level("WARNING", logger="production_update"):
            outcomes = keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                                 in_use=lambda venvs: [])

        assert sorted(outcomes) == ["other", "stuck"]
        assert machine.head(other) == machine.origin_head(other)
        assert [record.getMessage() for record in caplog.records
                if record.getMessage().startswith("stuck: could not keep the Claude app off")]

    def test_a_folder_that_is_not_a_checkout_is_passed_over(self, machine):
        (machine.workspace / "notes").mkdir()
        machine.checkout("app")

        outcomes = keep_up(machine.workspace, machine.base / "state", run=machine.run,
                                             in_use=lambda venvs: [])

        assert list(outcomes) == ["app"]

    def test_a_wait_already_said_is_not_said_again(self, machine, caplog):
        app = machine.checkout("app")
        machine.ship(app, {"feature.txt": "new\n"})
        state = machine.base / "state"
        busy = [a_process("App-App.exe")]

        with caplog.at_level("INFO", logger="production_update"):
            for _ in range(2):
                keep_up(machine.workspace, state, run=machine.run, fetch=False,
                                          in_use=lambda venvs: busy)

        assert [record.getMessage() for record in caplog.records] == [
            "app: waiting for App-App.exe to close"]

    def test_before_a_launch_the_checkout_and_what_it_runs_are_brought_up_without_a_fetch(self, machine):
        hosted = machine.checkout("hosted")
        host = machine.checkout("host", files={
            "pyproject.toml": pins() + '\n[tool.haglio.production]\nalso-runs = ["hosted"]\n'})
        for checkout in (host, hosted):
            machine.ship(checkout, {"feature.txt": "new\n"})
        state = machine.base / "state"

        outcomes = before_launch(host, machine.workspace, state, run=machine.run,
                                                   in_use=lambda venvs: [])

        assert sorted(outcomes) == ["host", "hosted"]
        assert machine.head(host) == machine.origin_head(host)
        assert machine.head(hosted) == machine.origin_head(hosted)
        assert not [step for step in machine.ran if step[0] in ("fetch", "github")]

    def test_a_launch_still_writes_down_its_update_while_another_holds_the_record_past_the_ordinary_wait(
            self, machine):
        checkout = machine.checkout("app")
        state = machine.base / "state"
        state.mkdir()
        lock = state / (production_update.STATUS_NAME + json_store.LOCK_SUFFIX)
        lock.touch()
        releasing = threading.Timer(json_store.WAIT_S + 0.5, lock.unlink)
        releasing.start()

        try:
            before_launch(checkout, machine.workspace, state, run=machine.run, in_use=lambda venvs: [])
        finally:
            releasing.join()

        assert "app" in json.loads((state / production_update.STATUS_NAME).read_text(encoding="utf-8"))["checkouts"]


class TestFindingWhatRunsFromAVenv:
    @pytest.fixture
    def started(self):
        children = []

        def start(*arguments: str, env: dict[str, str] | None = None) -> subprocess.Popen:
            child = subprocess.Popen([sys._base_executable, "-c", "import time; time.sleep(120)", *arguments],
                                     env=env)
            children.append(child)
            return child

        yield start
        for child in children:
            child.kill()
            child.wait()

    @staticmethod
    def _found(venvs, *, whose=lambda process, among: processes.HIS) -> set[int]:
        deadline = time.monotonic() + 10
        while True:
            found = {process.pid for process in production_update.running_from(venvs, whose=whose)}
            if found or time.monotonic() > deadline:
                return found
            time.sleep(0.05)

    def test_a_program_naming_a_file_in_the_venv_runs_from_it(self, started, tmp_path):
        venv = tmp_path / "app" / ".venv"
        child = started(str(venv / "Scripts" / "python.exe"))

        assert child.pid in self._found([venv])

    def test_a_venv_whose_name_starts_the_same_is_another_venv(self, started, tmp_path):
        started(str(tmp_path / "app" / ".venv2" / "Scripts" / "python.exe"))
        started(str(tmp_path / "app-two" / ".venv" / "Scripts" / "python.exe"))

        assert production_update.running_from([tmp_path / "app" / ".venv"],
                                              whose=lambda process, among: processes.HIS) == []

    def test_the_machines_upkeep_never_holds_an_update_back(self, started, tmp_path):
        venv = tmp_path / "app" / ".venv"
        upkeep = started(str(venv / "Scripts" / "python.exe"),
                         env={**os.environ, production_update.UPKEEP_MARK: "1"})
        time.sleep(0.5)

        assert upkeep.pid not in {process.pid for process in production_update.running_from(
            [venv], whose=lambda process, among: processes.HIS)}

    def test_an_agents_program_never_holds_an_update_back(self, started, tmp_path):
        venv = tmp_path / "app" / ".venv"
        agents = started(str(venv / "Scripts" / "python.exe"), env={**os.environ, processes.SESSION_MARK: "1"})
        time.sleep(0.5)

        assert agents.pid not in {process.pid for process in production_update.running_from([venv])}

    @pytest.mark.skipif(sys.platform != "win32", reason="Git Bash's programs")
    def test_what_an_agents_git_bash_left_running_never_holds_an_update_back(self, started_by_git_bash, tmp_path):
        venv = tmp_path / "app" / ".venv"
        shell, left = started_by_git_bash({**os.environ, processes.SESSION_MARK: "1"},
                                          naming=str(venv / "Scripts" / "python.exe"))
        shell.kill()
        shell.wait()

        assert left.pid not in {process.pid for process in production_update.running_from([venv])}


class TestAFailedStep:
    def test_says_the_line_that_names_why_beside_the_last_one(self):
        printed = ("Cloning https://github.com/haglio/example_library\n"
                   "  error: RPC failed; curl 56 Recv failure: Connection was reset\n"
                   "  fatal: early EOF\n"
                   "  error: subprocess-exited-with-error\n"
                   "  note: This error originates from a subprocess, and is likely not a problem with pip.\n"
                   "ERROR: Failed to build 'example-library' when git clone\n")

        with pytest.raises(production_update.StepFailed) as failed:
            production_update.run([sys.executable, "-c", f"import sys; sys.stderr.write({printed!r}); sys.exit(1)"])

        assert "error: RPC failed; curl 56 Recv failure: Connection was reset" in str(failed.value)
        assert "Failed to build 'example-library'" in str(failed.value)

    @windows_only
    def test_one_out_of_time_fails_at_its_limit_and_leaves_nothing_it_started_running(self):
        launcher = ALauncherAndItsChild()

        failed = within(1 + PROMPTLY_S, lambda: production_update.run(launcher.command, timeout=1, env=launcher.env))

        assert isinstance(failed, production_update.StepFailed)
        assert str(failed).endswith("did not finish in 1 s")
        assert not launcher.left_running()


class TestTheCommandLine:
    def test_a_pass_brings_every_checkout_up_and_writes_down_what_it_did(self, machine):
        app = machine.checkout("app")
        machine.ship(app, {"feature.txt": "new\n"})
        state = machine.base / "state"

        code = production_update.main(["--workspace", str(machine.workspace), "--state", str(state)],
                                      run=machine.run, in_use=lambda venvs: [])

        assert code == 0
        assert machine.head(app) == machine.origin_head(app)
        assert "app: moved" in (state / production_update.LOG_NAME).read_text(encoding="utf-8")

    @windows_only
    def test_a_pass_already_under_way_is_left_to_finish_alone(self, machine, held_open):
        app = machine.checkout("app")
        machine.ship(app, {"feature.txt": "new\n"})
        state = machine.base / "state"
        state.mkdir()

        with held_open(state / production_update.ONE_PASS, access=0xC0000000, share=0,
                       disposition=OPEN_ALWAYS):
            code = production_update.main(["--workspace", str(machine.workspace), "--state", str(state)],
                                          run=machine.run, in_use=lambda venvs: [])

        assert code == 0
        assert machine.ran == []
        assert machine.head(app) != machine.origin_head(app)

    @pytest.mark.parametrize("which", ["keep_up", "before_launch"], ids=["a pass", "an update before a launch"])
    def test_an_update_that_ends_on_an_error_says_what_it_was_in_its_log(self, machine, monkeypatch, which):
        def ends_on_an_error(*args, **kwargs):
            raise ValueError("the record of the last pass could not be read")

        monkeypatch.setattr(production_update, which, ends_on_an_error)
        state = machine.base / "state"
        asked = (["--before-launch", str(machine.checkout("app"))] if which == "before_launch"
                 else ["--workspace", str(machine.workspace)])

        code = production_update.main([*asked, "--state", str(state)], run=machine.run, in_use=lambda venvs: [])

        assert code == 1
        logged = (state / production_update.LOG_NAME).read_text(encoding="utf-8")
        assert "ValueError: the record of the last pass could not be read" in logged

    def test_before_a_launch_only_that_checkout_is_brought_up(self, machine):
        app = machine.checkout("app")
        other = machine.checkout("other")
        for checkout in (app, other):
            machine.ship(checkout, {"feature.txt": "new\n"})

        code = production_update.main(["--before-launch", str(app), "--state", str(machine.base / "state")],
                                      run=machine.run, in_use=lambda venvs: [])

        assert code == 0
        assert machine.head(app) == machine.origin_head(app)
        assert machine.head(other) != machine.origin_head(other)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class TestAnAppThatIsNeverClosed:
    @pytest.fixture
    def checkout(self, tmp_path):
        (tmp_path / ".git").mkdir()
        return tmp_path

    @pytest.fixture
    def clock(self):
        return Clock()

    @staticmethod
    def an_update_waits(checkout):
        (checkout / ".git" / production_update.WAITING).write_text(
            "waiting for App-App.exe to close\n", encoding="utf-8")

    @staticmethod
    def watching(checkout, clock, *, a_good_moment=True):
        started = []
        watch = production_update.UpdateWatch(
            checkout, a_good_moment=lambda: a_good_moment, start_again=lambda: started.append(True),
            logger=logging.getLogger("test.update_watch"), clock=clock)
        return watch, started

    def test_it_starts_again_for_a_waiting_update_at_a_good_moment(self, checkout, clock):
        watch, started = self.watching(checkout, clock)
        self.an_update_waits(checkout)
        clock.now += production_update.UP_BEFORE_AN_UPDATE_S

        watch.tick()

        assert started == [True]

    def test_a_waiting_update_waits_on_for_a_good_moment(self, checkout, clock):
        watch, started = self.watching(checkout, clock, a_good_moment=False)
        self.an_update_waits(checkout)
        clock.now += production_update.UP_BEFORE_AN_UPDATE_S

        watch.tick()

        assert started == []

    def test_an_app_no_update_waits_for_goes_on_as_it_is(self, checkout, clock):
        watch, started = self.watching(checkout, clock)
        clock.now += production_update.UP_BEFORE_AN_UPDATE_S

        watch.tick()

        assert started == []

    def test_an_app_just_started_stays_up_a_while_since_its_own_launch_may_have_left_the_update_waiting(
            self, checkout, clock):
        watch, started = self.watching(checkout, clock)
        self.an_update_waits(checkout)
        clock.now += production_update.UP_BEFORE_AN_UPDATE_S - 1

        watch.tick()

        assert started == []

    def test_the_log_says_why_the_app_started_again(self, checkout, clock, caplog):
        watch, _started = self.watching(checkout, clock)
        self.an_update_waits(checkout)
        clock.now += production_update.UP_BEFORE_AN_UPDATE_S

        with caplog.at_level("INFO", logger="test.update_watch"):
            watch.tick()

        assert [record.getMessage() for record in caplog.records] == [
            f"An update of {checkout} is waiting for this app to close; starting it again to take the update"]


_CHANCE_TO_START_TOO_EARLY_S = 1.0


def _is_running_with(argument: str) -> bool:
    return any(argument in process.cmdline for process in processes.running())


class TestStartingAnAppAgainThroughItsLauncher:
    @windows_only
    def test_the_launcher_runs_once_the_copy_it_waited_for_has_ended(self, tmp_path):
        ran = tmp_path / "launcher.ran"
        launcher = tmp_path / "launch_example.vbs"
        launcher.write_text(
            'CreateObject("Scripting.FileSystemObject").CreateTextFile("' + str(ran) + '", True).Close\n',
            encoding="ascii")
        ending = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline()"], stdin=subprocess.PIPE)
        try:
            production_update.start_again_after(ending.pid, launcher)
            assert eventually(lambda: _is_running_with(str(launcher)), within_s=TO_START_S)
            time.sleep(_CHANCE_TO_START_TOO_EARLY_S)
            started_too_early = ran.exists()
        finally:
            ending.communicate(b"end\n")

        assert not started_too_early
        assert eventually(ran.exists, within_s=TO_START_S)

    @windows_only
    def test_the_wait_runs_on_the_plain_interpreter_never_out_of_the_apps_venv(self, tmp_path):
        started = []

        production_update.start_again_after(1234, tmp_path / "launch_example.vbs",
                                            popen=lambda command, **kwargs: started.append(command))

        assert Path(started[0][0]) == Path(sys._base_executable).with_name("pythonw.exe")
        assert started[0][-2:] == ["1234", str(tmp_path / "launch_example.vbs")]


class TestThisCheckoutRunsTheUpdater:
    CHECKOUT = Path(__file__).resolve().parents[1]

    def test_its_launcher_is_what_its_spec_renders(self):
        launcher.assert_launchers_match_their_specs(self.CHECKOUT)

    def test_a_scheduled_task_starts_a_pass_marked_as_upkeep(self):
        (task,) = windows_settings.declared(self.CHECKOUT).scheduled_tasks
        (started,) = [found for found in launcher.launchers(self.CHECKOUT) if found.file == task.launcher]

        assert started.run == f"-m {production_update.__name__}"
        assert (production_update.UPKEEP_MARK, "1") in started.environment

    def test_a_pass_runs_every_two_minutes_on_windows_and_on_a_mac(self):
        (task,) = windows_settings.declared(self.CHECKOUT).scheduled_tasks

        assert (task.every_minutes, task.also_on_macos) == (2, True)

    def test_every_launcher_finds_the_updater_where_this_checkouts_launcher_runs_it(self):
        (started,) = launcher.launchers(self.CHECKOUT)

        assert started.venv == "own"
        assert (PureWindowsPath("app_support", ".venv", "Scripts", started.interpreter)
                == PureWindowsPath(production_update.UPDATER))
