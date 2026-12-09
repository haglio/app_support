from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from app_support import mac_settings, windows_settings

LAUNCHER_AND_TASK = """
[tool.haglio.launchers."launch_example.vbs"]
app = "Example"
run = "-m example.keeper --quietly"
environment = { HAGLIO_UPKEEP = "1" }

[tool.haglio.scheduled-tasks."Example Keeper"]
launcher = "launch_example.vbs"
every-minutes = 2
"""
ALSO_ON_MACOS = "also-on-macos = true\n"
PYTHON = "/opt/example/bin/python3.14"
SEARCHED = "/opt/example/bin:/usr/bin:/bin"


def _checkout(workspace: Path, *, also_on_macos: bool = True, name: str = "example") -> Path:
    checkout = workspace / name
    checkout.mkdir(parents=True)
    (checkout / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\n' + LAUNCHER_AND_TASK + (ALSO_ON_MACOS if also_on_macos else ""),
        encoding="utf-8")
    return checkout


class TestALaunchAgent:
    def test_a_scheduled_task_also_run_on_macos_runs_its_launchers_command_from_the_checkout(self, tmp_path):
        checkout = _checkout(tmp_path)

        (agent,) = mac_settings.agents_declared(tmp_path, python=PYTHON, path=SEARCHED)

        assert agent == mac_settings.LaunchAgent(
            label="haglio.example-keeper",
            arguments=(PYTHON, "-m", "example.keeper", "--quietly"),
            working_directory=str(checkout),
            environment=(("HAGLIO_UPKEEP", "1"), ("PATH", SEARCHED)),
            every_seconds=120,
            owner="example",
        )

    def test_a_scheduled_task_not_also_run_on_macos_is_no_launch_agent(self, tmp_path):
        _checkout(tmp_path, also_on_macos=False)

        assert mac_settings.agents_declared(tmp_path, python=PYTHON, path=SEARCHED) == []

    def test_the_agent_runs_at_login_and_every_interval_after_in_the_background(self, tmp_path):
        (agent,) = mac_settings.agents_declared(_checkout(tmp_path).parent, python=PYTHON, path=SEARCHED)

        assert plistlib.loads(mac_settings.render(agent)) == {
            "Label": "haglio.example-keeper",
            "ProgramArguments": [PYTHON, "-m", "example.keeper", "--quietly"],
            "WorkingDirectory": str(tmp_path / "example"),
            "EnvironmentVariables": {"HAGLIO_UPKEEP": "1", "PATH": SEARCHED},
            "StartInterval": 120,
            "RunAtLoad": True,
            "ProcessType": "Background",
        }

    def test_the_programs_it_runs_are_searched_for_where_this_machine_keeps_them(self):
        found = {"git": "/opt/ports/bin/git", "gh": "/opt/brew/bin/gh"}

        assert mac_settings.searched_path(which=found.get) == "/opt/ports/bin:/opt/brew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


    def test_the_python_it_runs_is_the_one_this_machine_installed_not_a_virtual_environments(self):
        named = mac_settings.installed_python(bin_folder="/opt/brew/opt/python@3.14/bin", version=(3, 14))

        assert named == "/opt/brew/opt/python@3.14/bin/python3.14"


class Launchctl:
    def __init__(self, *, loaded=(), refuses=()):
        self.loaded = set(loaded)
        self.refuses = set(refuses)
        self.asked: list[tuple[str, ...]] = []

    def __call__(self, *arguments: str) -> int:
        self.asked.append(arguments)
        verb = arguments[0]
        if verb in self.refuses:
            return 5
        if verb == "print":
            return 0 if arguments[1].rpartition("/")[2] in self.loaded else 113
        if verb == "bootstrap":
            self.loaded.add(Path(arguments[2]).stem)
        if verb == "bootout":
            label = arguments[1].rpartition("/")[2]
            if label not in self.loaded:
                return 3
            self.loaded.discard(label)
        return 0


DOMAIN = "gui/501"


@pytest.fixture
def agents(tmp_path):
    return tmp_path / "LaunchAgents"


def _changes(workspace: Path, agents: Path, launchctl: Launchctl) -> list[mac_settings.Change]:
    return mac_settings.changes(workspace, folder=agents, launchctl=launchctl, domain=DOMAIN, python=PYTHON,
                                path=SEARCHED)


class TestMakingThisMacMatch:
    def test_a_missing_agent_is_written_and_loaded(self, tmp_path, agents):
        workspace = _checkout(tmp_path / "workspace").parent
        launchctl = Launchctl()

        (change,) = _changes(workspace, agents, launchctl)
        change.make()

        written = agents / "haglio.example-keeper.plist"
        assert change.what == f"add {written}"
        assert plistlib.loads(written.read_bytes())["Label"] == "haglio.example-keeper"
        assert launchctl.asked[-1] == ("bootstrap", DOMAIN, str(written))
        assert _changes(workspace, agents, launchctl) == []

    def test_an_agent_that_differs_from_its_declaration_is_rewritten_and_loaded_again(self, tmp_path, agents):
        workspace = _checkout(tmp_path / "workspace").parent
        launchctl = Launchctl()
        _changes(workspace, agents, launchctl)[0].make()
        written = agents / "haglio.example-keeper.plist"
        stale = plistlib.loads(written.read_bytes())
        written.write_bytes(plistlib.dumps({**stale, "StartInterval": 60}))

        (change,) = _changes(workspace, agents, launchctl)
        change.make()

        assert change.what == f"fix {written}: StartInterval 60 instead of 120"
        assert launchctl.asked[-2:] == [("bootout", f"{DOMAIN}/haglio.example-keeper"),
                                        ("bootstrap", DOMAIN, str(written))]
        assert plistlib.loads(written.read_bytes())["StartInterval"] == 120

    def test_an_agent_written_but_not_loaded_is_loaded(self, tmp_path, agents):
        workspace = _checkout(tmp_path / "workspace").parent
        _changes(workspace, agents, Launchctl())[0].make()
        launchctl = Launchctl()

        (change,) = _changes(workspace, agents, launchctl)
        change.make()

        assert change.what == "load haglio.example-keeper"
        assert "haglio.example-keeper" in launchctl.loaded

    def test_an_agent_no_checkout_lists_any_more_is_unloaded_and_removed(self, tmp_path, agents):
        workspace = _checkout(tmp_path / "workspace", also_on_macos=False).parent
        agents.mkdir()
        gone = agents / "haglio.retired-keeper.plist"
        gone.write_bytes(plistlib.dumps({"Label": "haglio.retired-keeper"}))
        (agents / "com.example.other.plist").write_bytes(plistlib.dumps({"Label": "com.example.other"}))
        launchctl = Launchctl(loaded={"haglio.retired-keeper"})

        (change,) = _changes(workspace, agents, launchctl)
        change.make()

        assert change.what == f"remove {gone}: no checkout lists it"
        assert not gone.exists()
        assert launchctl.loaded == set()

    def test_launchd_refusing_an_agent_is_a_failure_named_to_the_person_running_it(self, tmp_path, agents):
        workspace = _checkout(tmp_path / "workspace").parent

        (change,) = _changes(workspace, agents, Launchctl(refuses={"bootstrap"}))

        with pytest.raises(OSError, match="bootstrap"):
            change.make()

    def test_two_checkouts_listing_one_agent_is_refused(self, tmp_path, agents):
        workspace = tmp_path / "workspace"
        _checkout(workspace, name="example")
        _checkout(workspace, name="example_two")

        with pytest.raises(windows_settings.WindowsSettingsError, match="example and example_two"):
            _changes(workspace, agents, Launchctl())


class TestTheCommandLine:
    def test_without_write_it_names_what_differs_and_changes_nothing(self, tmp_path, agents, capsys):
        workspace = _checkout(tmp_path / "workspace").parent

        said = mac_settings.main(["--workspace", str(workspace)], run=Launchctl(), folder=agents, domain=DOMAIN)

        assert said == 1
        assert capsys.readouterr().out == f"add {agents / 'haglio.example-keeper.plist'}\n"
        assert not agents.exists()

    def test_with_write_it_makes_this_mac_match(self, tmp_path, agents, capsys):
        workspace = _checkout(tmp_path / "workspace").parent
        launchctl = Launchctl()

        said = mac_settings.main(["--workspace", str(workspace), "--write"], run=launchctl, folder=agents,
                                 domain=DOMAIN)

        assert said == 0
        assert "haglio.example-keeper" in launchctl.loaded
        assert capsys.readouterr().out == f"done: add {agents / 'haglio.example-keeper.plist'}\n"
