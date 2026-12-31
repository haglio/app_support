from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PureWindowsPath

from app_support import copyable_alert, loading_screen, one_copy, production_update, safety_mode
from app_support.subprocess_utils import run_process_tree

DRY_RUN = "HAGLIO_LAUNCHER_DRY_RUN"
INTERPRETERS = ("python.exe", "pythonw.exe")
VENVS = ("own", "primary")

_KEYS = frozenset({
    "app", "run", "interpreter", "named-interpreter", "venv", "log", "watch",
    "note", "environment", "copy-from-primary", "checkout-argument", "loading-screen", "preview",
    "asks-first",
})
REBASE_FOLDERS = ("rebase-merge", "rebase-apply")
_CHECKOUT_KEYS = frozenset({"missing", "gone", "flags"})
_FLAG_KEYS = frozenset({"app", "log"})
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_SCRIPT_ERROR = "Microsoft VBScript"


class LauncherSpecError(ValueError):
    pass


@dataclass(frozen=True)
class Flag:
    name: str
    app: str | None = None
    log: str | None = None


@dataclass(frozen=True)
class CheckoutArgument:
    missing: str
    gone: str
    flags: tuple[Flag, ...] = ()


@dataclass(frozen=True)
class Launcher:
    file: str
    app: str
    run: str
    interpreter: str = "python.exe"
    named_interpreter: str | None = None
    venv: str = "own"
    log: str | None = None
    watch: bool = False
    note: str | None = None
    environment: tuple[tuple[str, str], ...] = ()
    copy_from_primary: tuple[str, ...] = ()
    checkout_argument: CheckoutArgument | None = None
    loading_screen: tuple[str, ...] = ()
    preview: bool = False
    asks_first: str | None = None
    waits_for_updates: bool = False
    also_runs: tuple[str, ...] = ()
    icon: str | None = None

    @property
    def waits_out_a_rebase(self) -> bool:
        return self.waits_for_updates and (self.venv == "primary" or self.checkout_argument is not None)

    @property
    def waits_on(self) -> int:
        return 1 + len(self.also_runs) if self.waits_for_updates else 0



def launchers(checkout: Path) -> list[Launcher]:
    document = tomllib.loads((Path(checkout) / "pyproject.toml").read_text(encoding="utf-8"))
    specs = document.get("tool", {}).get("haglio", {}).get("launchers", {})
    production = production_update.declared(checkout)
    also_runs = production.also_runs if production else ()
    icons = _icons_its_shortcuts_wear(document)
    found = [replace(_launcher(file, spec), waits_for_updates=production is not None, also_runs=also_runs,
                     icon=icons.get(file, next(iter(icons.values()), None)))
             for file, spec in specs.items()]
    for each in found:
        if each.loading_screen and len(each.loading_screen) != each.waits_on:
            raise LauncherSpecError(
                f"{each.file}: loading-screen says {len(each.loading_screen)} lines for the "
                f"{each.waits_on} checkouts a launch waits on, its own first and then each it also runs")
    return found


def _icons_its_shortcuts_wear(document: dict) -> dict[str, str]:
    shortcuts = document.get("tool", {}).get("haglio", {}).get("shortcuts", {})
    return {spec["launcher"]: spec["icon"] for spec in shortcuts.values()
            if isinstance(spec.get("launcher"), str) and isinstance(spec.get("icon"), str)}


def _launcher(file: str, spec: dict) -> Launcher:
    def refuse(message: str) -> LauncherSpecError:
        return LauncherSpecError(f"{file}: {message}")

    _refuse_unknown(refuse, spec, _KEYS, "")
    _refuse_unreadable_text(refuse, spec)
    for key in ("app", "run"):
        if not isinstance(spec.get(key), str) or not spec[key]:
            raise refuse(f"{key} is required")
    launcher = Launcher(
        file=file,
        app=spec["app"],
        run=spec["run"],
        interpreter=spec.get("interpreter", "python.exe"),
        named_interpreter=spec.get("named-interpreter"),
        venv=spec.get("venv", "own"),
        log=spec.get("log"),
        watch=spec.get("watch", False),
        note=spec.get("note"),
        environment=tuple(spec.get("environment", {}).items()),
        copy_from_primary=tuple(spec.get("copy-from-primary", ())),
        checkout_argument=_checkout_argument(refuse, spec.get("checkout-argument")),
        loading_screen=tuple(spec.get("loading-screen", ())),
        preview=spec.get("preview", False),
        asks_first=spec.get("asks-first"),
    )
    _refuse_contradictions(refuse, launcher)
    _refuse_logs_outside_the_checkout(refuse, launcher)
    _refuse_placeholders_nothing_fills(refuse, launcher)
    return launcher


def _checkout_argument(refuse, table: dict | None) -> CheckoutArgument | None:
    if table is None:
        return None
    _refuse_unknown(refuse, table, _CHECKOUT_KEYS, "checkout-argument.")
    for key in ("missing", "gone"):
        if not isinstance(table.get(key), str) or not table[key]:
            raise refuse(f"checkout-argument.{key} is required")
    flags = []
    for name, flag in table.get("flags", {}).items():
        _refuse_unknown(refuse, flag, _FLAG_KEYS, f"checkout-argument.flags.{name}.")
        flags.append(Flag(name, flag.get("app"), flag.get("log")))
    return CheckoutArgument(table["missing"], table["gone"], tuple(flags))


def _refuse_unknown(refuse, table: dict, known: frozenset[str], prefix: str) -> None:
    unknown = sorted(set(table) - known)
    if unknown:
        raise refuse(f"unknown key {', '.join(prefix + key for key in unknown)}")


def _refuse_unreadable_text(refuse, value, key: str = "") -> None:
    """The script host reads a launcher in the ANSI code page, not UTF-8,
    and a control character hides inside a VBScript string."""
    if isinstance(value, dict):
        for inner_key, inner in value.items():
            _refuse_unreadable_text(refuse, inner_key, key)
            _refuse_unreadable_text(refuse, inner, f"{key}.{inner_key}" if key else inner_key)
    elif isinstance(value, list):
        for inner in value:
            _refuse_unreadable_text(refuse, inner, key)
    elif isinstance(value, str):
        if not value.isascii():
            raise refuse(f"{key or 'a key'} is not ASCII: {value!r}")
        if any(ord(character) < ord(" ") and character != "\n" for character in value):
            raise refuse(f"{key or 'a key'} holds a control character: {value!r}")


def _refuse_contradictions(refuse, launcher: Launcher) -> None:
    if launcher.interpreter not in INTERPRETERS:
        raise refuse(f"interpreter must be one of {', '.join(INTERPRETERS)}")
    if launcher.venv not in VENVS:
        raise refuse(f"venv must be one of {', '.join(VENVS)}")
    if launcher.watch and not launcher.log:
        raise refuse("watch needs a log: the launch is watched through files beside it")
    if launcher.note and not launcher.watch:
        raise refuse("note needs watch: the note is what a failed launch shows instead of the log")
    if launcher.copy_from_primary and launcher.venv != "primary":
        raise refuse("copy-from-primary needs venv = \"primary\"")
    if launcher.loading_screen and not launcher.log:
        raise refuse("loading-screen needs a log: the app's own loading screen meets it beside the log")
    if launcher.preview and not launcher.loading_screen:
        raise refuse("preview needs a loading-screen: what every preview shares is the snapshots it shows")
    if launcher.preview and launcher.venv != "primary" and not launcher.checkout_argument:
        raise refuse('preview needs venv = "primary" or a checkout-argument: a preview runs a branch\'s code '
                     "on the primary checkout's venv")


def _refuse_logs_outside_the_checkout(refuse, launcher: Launcher) -> None:
    logs = [launcher.log, *(flag.log for flag in _flags(launcher))]
    for log in filter(None, logs):
        if PureWindowsPath(log).is_absolute() or ".." in PureWindowsPath(log).parts:
            raise refuse(f"log {log!r} must be a path inside the checkout")


def _refuse_placeholders_nothing_fills(refuse, launcher: Launcher) -> None:
    fillable = set(_variables(launcher))
    checks = [("run", launcher.run, fillable)]
    if launcher.checkout_argument:
        checks += [("checkout-argument.missing", launcher.checkout_argument.missing, set()),
                   ("checkout-argument.gone", launcher.checkout_argument.gone, {"checkout"})]
    for key, text, allowed in checks:
        for name in _PLACEHOLDER.findall(text):
            if name not in allowed:
                raise refuse(f"{key} names {{{name}}}, which nothing in this launcher fills")


def _flags(launcher: Launcher) -> tuple[Flag, ...]:
    return launcher.checkout_argument.flags if launcher.checkout_argument else ()


def _variables(launcher: Launcher) -> dict[str, str]:
    variables = {"root": "root"}
    if launcher.checkout_argument:
        variables["checkout"] = "checkout"
    if launcher.venv == "primary":
        variables["primary"] = "primary"
    return variables



def render(launcher: Launcher, *, before_decline: bool = False) -> str:
    sections = [
        _header(launcher),
        ["Option Explicit", "", _declarations(launcher), ""],
        _TOP.splitlines(),
        _decide(launcher),
        _report(launcher),
        _launch(launcher, before_decline=before_decline),
        _command(launcher),
        _SAFETY_MODE_IS_ON.splitlines(),
        _QUOTE.splitlines(),
        _tell(launcher, before_decline=before_decline).splitlines(),
    ]
    if launcher.waits_for_updates:
        sections.append(_gates(launcher).splitlines())
    if launcher.waits_out_a_rebase:
        sections.append(_rebase_folders().splitlines())
    if launcher.loading_screen:
        sections.append(_loading_screen_while_the_apps_venv_may_be_installing(launcher).splitlines())
    if launcher.log:
        sections.append(_LOG.splitlines())
    if launcher.watch:
        sections.append(_started(launcher))
        sections.append(_LAST_LINES.splitlines())
    if launcher.copy_from_primary:
        sections.append(_COPY.splitlines())
    lines: list[str] = []
    for section in sections:
        if lines and lines[-1] != "":
            lines.append("")
        lines.extend(section)
    return "\n".join(lines).rstrip("\n") + "\n"


def _header(launcher: Launcher) -> list[str]:
    return [
        f"' Rendered from [tool.haglio.launchers.\"{launcher.file}\"] in pyproject.toml.",
        "' Change the spec, then run  python -m app_support.launcher --write  in this",
        "' folder: the suite fails on a launcher that differs from its spec.",
    ]


def _declarations(launcher: Launcher) -> str:
    names = ["fso", "shell", "root", "app", "interpreter", "directory", "arguments"]
    if launcher.waits_for_updates:
        names += ["base", "updater", "gates", "held()"]
    if launcher.waits_out_a_rebase:
        names.append("rebases")
    if launcher.venv == "primary":
        names.append("primary")
    if launcher.checkout_argument:
        names += ["checkout", "label"]
    if launcher.log:
        names.append("logPath")
    if launcher.watch:
        names += ["readyFile", "exitedFlag"]
    if launcher.note:
        names += ["notePath", "noteText"]
    if launcher.loading_screen:
        names += ["screenFolder", "screenUp"]
    if launcher.preview:
        names.append("imagesFolder")
    return "Dim " + ", ".join(names)


_TOP = """\
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
Decide
If shell.Environment("Process").Item("HAGLIO_LAUNCHER_DRY_RUN") = "1" Then
  Report
Else
  Launch
End If
"""


def _text(value: str, variables: Mapping[str, str] | None = None) -> str:
    tokens: list[str] = []
    for index, piece in enumerate(_PLACEHOLDER.split(value)):
        if index % 2:
            tokens.append((variables or {})[piece])
            continue
        for line_number, line in enumerate(piece.split("\n")):
            if line_number:
                tokens.append("vbCrLf")
            if line:
                tokens.append('"' + line.replace('"', '""') + '"')
    return " & ".join(tokens) if tokens else '""'


def _path(base: str, relative: str) -> str:
    return f"fso.BuildPath({base}, {_text(relative)})"


def _log_paths(base: str, launcher: Launcher, log: str, indent: str) -> list[str]:
    lines = [f"{indent}logPath = {_path(base, log)}"]
    if launcher.watch:
        log_path = PureWindowsPath(log)
        lines += [
            f"{indent}readyFile = {_path(base, str(log_path.with_suffix('.ready')))}",
            f"{indent}exitedFlag = {_path(base, str(log_path.with_suffix('.exited')))}",
        ]
    if launcher.note:
        lines.append(
            f"{indent}notePath = {_path(base, str(PureWindowsPath(log).with_name(launcher.note)))}")
    if launcher.loading_screen:
        screen = PureWindowsPath(log).with_suffix(".screen")
        lines.append(f"{indent}screenFolder = {_path(base, str(screen))}")
        if launcher.preview:
            lines.append(f"{indent}imagesFolder = {_path(_venv_checkout(launcher), str(screen / 'preview'))}")
    return lines


def _venv_checkout(launcher: Launcher) -> str:
    return "primary" if launcher.venv == "primary" else "root"


def _folder_it_runs(launcher: Launcher) -> str:
    return "checkout" if launcher.checkout_argument else "root"


def _decide(launcher: Launcher) -> list[str]:
    base = _folder_it_runs(launcher)
    venv = _venv_checkout(launcher)
    lines = ["Sub Decide()"]
    if launcher.checkout_argument:
        lines.append("  Dim index")
    lines.append(f"  app = {_text(launcher.app)}")
    if launcher.checkout_argument:
        lines += [
            "  If WScript.Arguments.Count = 0 Then",
            f"    Warn {_text(launcher.checkout_argument.missing)}",
            "  End If",
            "  checkout = WScript.Arguments(0)",
            "  label = checkout",
        ]
    if launcher.venv == "primary":
        lines.append("  primary = fso.GetParentFolderName("
                     "fso.GetParentFolderName(fso.GetParentFolderName(root)))")
    if launcher.log:
        lines += _log_paths(base, launcher, launcher.log, "  ")
    lines.append(f"  arguments = {_text(launcher.run, _variables(launcher))}")
    if launcher.checkout_argument:
        lines += _arguments_after_the_checkout(launcher, base)
    interpreter = _path(venv, ".venv\\Scripts\\" + launcher.interpreter)
    lines.append(f"  interpreter = {interpreter}")
    if launcher.named_interpreter:
        named = _path(venv, ".venv\\Scripts\\" + launcher.named_interpreter)
        lines.append(f"  If fso.FileExists({named}) Then interpreter = {named}")
    lines += ["  directory = root", *_gates_decided(launcher), "End Sub"]
    return lines


def _gates_decided(launcher: Launcher) -> list[str]:
    if not launcher.waits_for_updates:
        return []
    turn = f".git\\{production_update.TURN}"
    gates = [f"fso.BuildPath(base, {_text(turn)})"]
    gates += [f"fso.BuildPath(fso.GetParentFolderName(base), {_text(name + chr(92) + turn)})"
              for name in launcher.also_runs]
    lines = [
        f"  base = {_venv_checkout(launcher)}",
        f"  updater = fso.BuildPath(fso.GetParentFolderName(base), {_text(production_update.UPDATER)})",
        f"  gates = Array({', '.join(gates)})",
    ]
    if launcher.waits_out_a_rebase:
        lines.append(f"  rebases = RebaseFoldersOf({_folder_it_runs(launcher)})")
    return lines


def _arguments_after_the_checkout(launcher: Launcher, base: str) -> list[str]:
    lines = [
        "  For index = 1 To WScript.Arguments.Count - 1",
        "    Select Case LCase(WScript.Arguments(index))",
    ]
    for flag in _flags(launcher):
        lines.append(f"      Case {_text(flag.name.lower())}")
        if flag.app:
            lines.append(f"        app = {_text(flag.app)}")
        if flag.log:
            lines += _log_paths(base, launcher, flag.log, "        ")
        lines.append(f"        arguments = arguments & {_text(' ' + flag.name)}")
    lines += [
        "      Case Else",
        "        If index = 1 Then label = WScript.Arguments(index)",
        "    End Select",
        "  Next",
        "  If Not fso.FolderExists(checkout) Then",
        f"    Warn {_text(launcher.checkout_argument.gone, _variables(launcher))}",
        "  End If",
    ]
    return lines


def _report(launcher: Launcher) -> list[str]:
    lines = ["Sub Report()", '  WScript.Echo "app: " & app']
    if launcher.checkout_argument:
        lines += ['  WScript.Echo "checkout: " & checkout', '  WScript.Echo "label: " & label']
    if launcher.venv == "primary":
        lines.append('  WScript.Echo "primary: " & primary')
    lines += [
        '  WScript.Echo "interpreter: " & interpreter',
        '  WScript.Echo "directory: " & directory',
        '  WScript.Echo "arguments: " & arguments',
    ]
    if launcher.log:
        lines.append('  WScript.Echo "log: " & logPath')
    if launcher.watch:
        lines += ['  WScript.Echo "ready: " & readyFile', '  WScript.Echo "exited: " & exitedFlag']
    if launcher.note:
        lines.append('  WScript.Echo "note: " & notePath')
    for name, value in launcher.environment:
        lines.append(f'  WScript.Echo "environment: " & {_text(name)} & "=" & {_text(value)}')
    for name in launcher.copy_from_primary:
        lines.append(f'  WScript.Echo "copy: " & {_path("primary", name)} & " > " & {_path("root", name)}')
    lines.append('  WScript.Echo "command: " & Command()')
    if launcher.waits_for_updates:
        if launcher.asks_first:
            lines.append('  WScript.Echo "asks first: " & AskFirst()')
        lines += ['  WScript.Echo "update: " & Update()', "  Dim gate", "  For Each gate In gates",
                  '    WScript.Echo "gate: " & gate', "  Next"]
    if launcher.waits_out_a_rebase:
        lines += ["  Dim rebase", "  For Each rebase In rebases", '    WScript.Echo "rebase: " & rebase', "  Next"]
    if launcher.loading_screen:
        lines += ['  WScript.Echo "loading screen: " & LoadingScreen()',
                  '  WScript.Echo "screen: " & screenFolder']
    if launcher.preview:
        lines.append('  WScript.Echo "images: " & imagesFolder')
    lines.append("End Sub")
    return lines


_SAFETY_MODES_RECORD = PureWindowsPath(safety_mode.record_file().relative_to(Path.home()))
_NOTHING_STARTS_IN_SAFETY_MODE = "  If SafetyModeIsOn() Then Exit Sub"
_SAFETY_MODE_IS_ON = f"""\
Function SafetyModeIsOn()
  SafetyModeIsOn = fso.FileExists(shell.Environment("Process").Item("USERPROFILE") & "\\{_SAFETY_MODES_RECORD}")
End Function
"""


def without_safety_mode(rendered: str) -> str:
    return rendered.replace(_NOTHING_STARTS_IN_SAFETY_MODE + "\n", "").replace(_SAFETY_MODE_IS_ON + "\n", "")


def _launch(launcher: Launcher, *, before_decline: bool) -> list[str]:
    if launcher.venv == "primary":
        missing = '"The primary checkout\'s virtual environment is missing:"'
    else:
        missing = 'app & "\'s virtual environment is missing:"'
    return [
        "Sub Launch()",
        _NOTHING_STARTS_IN_SAFETY_MODE,
        "  If Not fso.FileExists(interpreter) Then",
        f"    Refuse {missing} & vbCrLf & interpreter",
        "  End If",
        *_before_the_app_runs(launcher),
        "  shell.Run Command(), 0, False",
        *_once_the_app_runs(launcher, before_decline=before_decline),
        "End Sub",
    ]


def _before_the_app_runs(launcher: Launcher) -> list[str]:
    lines = _asking_whether_to_start(launcher)
    lines += ["  ShowLoadingScreen"] if launcher.loading_screen else []
    lines += _catching_up(launcher)
    lines += [f"  CopyFromPrimary {_text(name)}" for name in launcher.copy_from_primary]
    if _runs_production(launcher):
        lines += ["  On Error Resume Next",
                  '  shell.Environment("Process").Remove "PYTHONPATH"',
                  "  On Error GoTo 0"]
    lines += [f'  shell.Environment("Process").Item({_text(name)}) = {_text(value)}'
              for name, value in launcher.environment]
    if launcher.log:
        lines += ["  logPath = FreeLog(logPath)",
                  '  Note logPath, "===== " & Now & " launch: " & Command()']
    else:
        lines.append("  shell.CurrentDirectory = directory")
    if launcher.watch:
        lines += ["  If fso.FileExists(readyFile) Then fso.DeleteFile readyFile",
                  "  If fso.FileExists(exitedFlag) Then fso.DeleteFile exitedFlag"]
    if launcher.note:
        lines.append("  If fso.FileExists(notePath) Then fso.DeleteFile notePath")
    if launcher.loading_screen:
        lines.append("  StopIfCanceled")
    return lines


def _asking_whether_to_start(launcher: Launcher) -> list[str]:
    return ["  If HeKeptTheOtherCopy() Then Exit Sub"] if launcher.asks_first else []


def _catching_up(launcher: Launcher) -> list[str]:
    return ["  CatchUp", "  HoldGates"] if launcher.waits_for_updates else []


def _runs_production(launcher: Launcher) -> bool:
    return launcher.venv == "own" and not launcher.preview and launcher.checkout_argument is None


def _once_the_app_runs(launcher: Launcher, *, before_decline: bool) -> list[str]:
    lines = [f"  Say {_text(loading_screen.STARTED)}"] if launcher.loading_screen else []
    if launcher.waits_for_updates:
        lines.append("  ReleaseGates")
    if launcher.watch:
        lines += ["  If Not Started() Then", *_refusal_of_a_launch_that_never_came_up(launcher, before_decline=before_decline), "  End If"]
        if launcher.loading_screen:
            lines.append(f"  Say {_text(loading_screen.ENDED)}")
    return lines


def _refusal_of_a_launch_that_never_came_up(launcher: Launcher, *, before_decline: bool) -> list[str]:
    if not launcher.note:
        return ["    Refuse FailedStart()"]
    return [
        "    noteText = LastLinesOf(notePath, 20)",
        "    If Len(noteText) > 0 Then",
        f'      {"Refuse" if before_decline else "Decline"} noteText & vbCrLf & "The full log is at:" & vbCrLf & logPath',
        "    Else",
        "      Refuse FailedStart()",
        "    End If",
    ]


def _command(launcher: Launcher) -> list[str]:
    if launcher.log:
        stamps = [*(["exitedFlag"] if launcher.watch else []),
                  *([f"fso.BuildPath(screenFolder, {_text(loading_screen.ENDED)})"] if launcher.loading_screen else [])]
        exit_stamp = ' & " & '.join(f'type nul > " & Quote({stamp})' for stamp in stamps)
        command = ('"cmd /c cd /d " & Quote(directory) & " && " & Quote(interpreter) & " " & '
                   f'arguments & " >> " & Quote(logPath) & " 2>&1{" & " + exit_stamp if stamps else chr(34)}')
    else:
        command = 'Quote(interpreter) & " " & arguments'
    return ["Function Command()", f"  Command = {command}", "End Function"]


def _started(launcher: Launcher) -> list[str]:
    on_label = ' on " & label & "' if launcher.checkout_argument else ""
    return [
        "Function Started()",
        "  Dim waited",
        "  waited = 0",
        "  Started = False",
        "  Do",
        "    If fso.FileExists(readyFile) Then",
        "      Started = True",
        "      Exit Function",
        "    End If",
        "    If fso.FileExists(exitedFlag) Or waited >= 45000 Then Exit Function",
        "    WScript.Sleep 250",
        "    waited = waited + 250",
        "  Loop",
        "End Function",
        "",
        "Function FailedStart()",
        "  Dim tail",
        (f'  FailedStart = app & " failed to start{on_label}." & vbCrLf & vbCrLf & '
         '"See the full log at:" & vbCrLf & logPath'),
        "  tail = LastLinesOf(logPath, 15)",
        "  If Len(tail) > 0 Then",
        '    FailedStart = FailedStart & vbCrLf & vbCrLf & "Last lines of the log:" & vbCrLf & tail',
        "  End If",
        "End Function",
    ]


def _a_beat_of_waiting(launcher: Launcher, indent: str) -> str:
    lines = [f"If waited >= {int(production_update.LAUNCH_WAIT_S * 1000)} Then WScript.Quit 1",
             *(["StopIfCanceled"] if launcher.loading_screen else []),
             "WScript.Sleep 500",
             "waited = waited + 500"]
    return "\n".join(indent + line for line in lines)


def _waiting_out_a_rebase(launcher: Launcher) -> str:
    if not launcher.waits_out_a_rebase:
        return ""
    return f"""\
  waited = 0
  Do While Rebasing()
{_a_beat_of_waiting(launcher, "    ")}
  Loop
"""


def _gates(launcher: Launcher) -> str:
    return f"""\
{_asking_first(launcher)}Function Update()
  Update = Quote(updater) & " -m {production_update.__name__} --before-launch " & Quote(base)
End Function

{_catch_up(launcher)}
Sub HoldGates()
  Dim index, waited
{_waiting_out_a_rebase(launcher)}  ReDim held(UBound(gates))
  For index = 0 To UBound(gates)
    If fso.FolderExists(fso.GetParentFolderName(gates(index))) Then
      waited = 0
      Do Until Holds(index)
{_a_beat_of_waiting(launcher, "        ")}
      Loop
    End If
  Next
End Sub

Function Holds(index)
  On Error Resume Next
  Set held(index) = fso.OpenTextFile(gates(index), 1, True)
  Holds = (Err.Number = 0)
  Err.Clear
  On Error GoTo 0
End Function

Sub ReleaseGates()
  Dim index
  For index = 0 To UBound(held)
    If IsObject(held(index)) Then held(index).Close
  Next
End Sub
"""


def _asking_first(launcher: Launcher) -> str:
    if not launcher.asks_first:
        return ""
    given = "".join(f'  shell.Environment("Process").Item({_text(name)}) = {_text(value)}\n'
                    for name, value in launcher.environment)
    taken_back = "".join(f'  shell.Environment("Process").Remove {_text(name)}\n'
                         for name, _ in launcher.environment)
    return f"""\
Function AskFirst()
  AskFirst = Quote(interpreter) & " " & {_text(launcher.asks_first)}
End Function

Function HeKeptTheOtherCopy()
  shell.CurrentDirectory = directory
{given}  HeKeptTheOtherCopy = (shell.Run(AskFirst(), 0, True) = {one_copy.ANOTHER_COPY_RUNS})
{taken_back}End Function

"""


def _rebase_folders() -> str:
    folders = ", ".join(f"fso.BuildPath(gitFolder, {_text(name)})" for name in REBASE_FOLDERS)
    return f"""\
Function RebaseFoldersOf(folder)
  Dim gitFolder, stream, pointer
  gitFolder = fso.BuildPath(folder, ".git")
  If fso.FileExists(gitFolder) Then
    Set stream = fso.OpenTextFile(gitFolder, 1)
    If Not stream.AtEndOfStream Then pointer = stream.ReadLine
    stream.Close
    pointer = Trim(Replace(pointer, "gitdir:", ""))
    If InStr(pointer, ":") = 0 Then pointer = fso.BuildPath(folder, pointer)
    gitFolder = fso.GetAbsolutePathName(Replace(pointer, "/", "\\"))
  End If
  RebaseFoldersOf = Array({folders})
End Function

Function Rebasing()
  Dim folder
  Rebasing = False
  For Each folder In rebases
    If fso.FolderExists(folder) Then Rebasing = True
  Next
End Function
"""


def _catch_up(launcher: Launcher) -> str:
    if not launcher.loading_screen:
        return """\
Sub CatchUp()
  If fso.FileExists(updater) Then shell.Run Update(), 0, True
End Sub
"""
    updated = f"fso.BuildPath(screenFolder, {_text(loading_screen.UPDATED)})"
    return f"""\
Sub CatchUp()
  If Not fso.FileExists(updater) Then Exit Sub
  shell.Run "cmd /c " & Quote(Update() & " & type nul > " & Quote({updated})), 0, False
  Do Until fso.FileExists({updated})
    StopIfCanceled
    WScript.Sleep 100
  Loop
End Sub
"""


def _loading_screen_while_the_apps_venv_may_be_installing(launcher: Launcher) -> str:
    flag = f"fso.BuildPath(screenFolder, {_text(loading_screen.CANCELED)})"
    said = ", ".join(_text(name) for name in loading_screen.SAID_AT_EACH_LAUNCH)
    snapshots = "imagesFolder" if launcher.preview else "screenFolder"
    kept_apart = (f'\n  shell.Environment("Process").Item({_text(loading_screen.SNAPSHOTS_FOLDER)}) = imagesFolder'
                  if launcher.preview else "")
    return f"""\
Function LoadingScreen()
  Dim gate
  LoadingScreen = Quote(updater) & " -m {loading_screen.__name__}"
  For Each gate In gates
    LoadingScreen = LoadingScreen & " " & Quote(fso.GetParentFolderName(fso.GetParentFolderName(gate)))
  Next
End Function

Sub ShowLoadingScreen()
  Dim name
  shell.Environment("Process").Item({_text(loading_screen.FOLDER)}) = screenFolder{kept_apart}
  shell.Environment("Process").Item({_text(loading_screen.LINES)}) = {_text(json.dumps(list(launcher.loading_screen)))}
  If Not fso.FolderExists(fso.GetParentFolderName(screenFolder)) Then fso.CreateFolder fso.GetParentFolderName(screenFolder)
  If Not fso.FolderExists(screenFolder) Then fso.CreateFolder screenFolder
  For Each name In Array({said})
    If fso.FileExists(fso.BuildPath(screenFolder, name)) Then fso.DeleteFile fso.BuildPath(screenFolder, name)
  Next
  If fso.FileExists(updater) And fso.FileExists(fso.BuildPath({snapshots}, {_text(loading_screen.SNAPSHOTS)})) Then
    shell.Run LoadingScreen(), 1, False
    screenUp = True
  End If
End Sub

Sub StopIfCanceled()
  If fso.FileExists({flag}) Then WScript.Quit 0
End Sub

Sub Say(flag)
  On Error Resume Next
  fso.CreateTextFile(fso.BuildPath(screenFolder, flag), True).Close
  Err.Clear
  On Error GoTo 0
End Sub

Sub TakeDownLoadingScreen()
  Dim waited
  If screenUp <> True Then Exit Sub
  screenUp = False
  Say {_text(loading_screen.ENDED)}
  waited = 0
  Do While fso.FileExists(fso.BuildPath(screenFolder, {_text(loading_screen.SHOWN)})) And waited < 3000
    WScript.Sleep 100
    waited = waited + 100
  Loop
End Sub
"""


_QUOTE = """\
Function Quote(text)
  Quote = Chr(34) & text & Chr(34)
End Function
"""


def _the_apps_icon(launcher: Launcher) -> str:
    if launcher.icon is None:
        return ""
    return (f'  told("{copyable_alert.APP_ICON}") = fso.BuildPath(root, {_text(launcher.icon)})\n'
            f'  told("{copyable_alert.APP_ID}") = {_text(copyable_alert.taskbar_identity(launcher.app))}\n')


def _tell(launcher: Launcher, *, before_decline: bool) -> str:
    if before_decline:
        return _tell_before_decline(launcher)
    take_down = "  TakeDownLoadingScreen\n" if launcher.loading_screen else ""
    return f"""\
Sub Tell(message)
  Show message, True
End Sub

Sub Show(message, workOnThis)
{take_down}  If OnTheCommandLine() Then
    WScript.Echo "dialog: " & message
  ElseIf Not ShownWithCopy(message, workOnThis) Then
    MsgBox message, vbCritical, app
  End If
End Sub

Function ShownWithCopy(message, workOnThis)
  Dim told
  Set told = shell.Environment("Process")
  told("{copyable_alert.TITLE}") = app
  told("{copyable_alert.MESSAGE}") = message
  If workOnThis Then
    told("{copyable_alert.WORK_ON_THIS_LINK}") = {_text(copyable_alert.link_filled_in_by_the_window(launcher.app))}
    told("{copyable_alert.WORK_ON_THIS_FOLDER}") = root
  Else
    told("{copyable_alert.WORK_ON_THIS_LINK}") = ""
  End If
{_the_apps_icon(launcher)}  On Error Resume Next
  ShownWithCopy = shell.Run({_text(subprocess.list2cmdline(copyable_alert.COMMAND))}, 0, True) = 0
  If Err.Number <> 0 Then ShownWithCopy = False
  On Error GoTo 0
End Function

Function OnTheCommandLine()
  OnTheCommandLine = LCase(fso.GetFileName(WScript.FullName)) = "cscript.exe"
End Function

Sub Refuse(message)
  Tell message
  WScript.Quit 1
End Sub

Sub Decline(message)
  Show message, False
  WScript.Quit 1
End Sub

Sub Warn(message)
{take_down}  If OnTheCommandLine() Then
    WScript.Echo "warning: " & message
  Else
    MsgBox message, vbExclamation, app
  End If
  WScript.Quit 1
End Sub
"""


def _tell_before_decline(launcher: Launcher) -> str:
    take_down = "  TakeDownLoadingScreen\n" if launcher.loading_screen else ""
    return f"""\
Sub Tell(message)
{take_down}  If OnTheCommandLine() Then
    WScript.Echo "dialog: " & message
  ElseIf Not ShownWithCopy(message) Then
    MsgBox message, vbCritical, app
  End If
End Sub

Function ShownWithCopy(message)
  Dim told
  Set told = shell.Environment("Process")
  told("{copyable_alert.TITLE}") = app
  told("{copyable_alert.MESSAGE}") = message
  told("{copyable_alert.WORK_ON_THIS_LINK}") = {_text(copyable_alert.link_filled_in_by_the_window(launcher.app))}
  told("{copyable_alert.WORK_ON_THIS_FOLDER}") = root
{_the_apps_icon(launcher)}  On Error Resume Next
  ShownWithCopy = shell.Run({_text(subprocess.list2cmdline(copyable_alert.COMMAND))}, 0, True) = 0
  If Err.Number <> 0 Then ShownWithCopy = False
  On Error GoTo 0
End Function

Function OnTheCommandLine()
  OnTheCommandLine = LCase(fso.GetFileName(WScript.FullName)) = "cscript.exe"
End Function

Sub Refuse(message)
  Tell message
  WScript.Quit 1
End Sub

Sub Warn(message)
{take_down}  If OnTheCommandLine() Then
    WScript.Echo "warning: " & message
  Else
    MsgBox message, vbExclamation, app
  End If
  WScript.Quit 1
End Sub
"""


_LOG = """\
Function FreeLog(preferred)
  Dim folder, candidate, index
  folder = fso.GetParentFolderName(preferred)
  If Not fso.FolderExists(folder) Then fso.CreateFolder folder
  For index = 1 To 9
    candidate = preferred
    If index > 1 Then
      candidate = fso.BuildPath(folder, fso.GetBaseName(preferred) & "-" & index & "." & fso.GetExtensionName(preferred))
    End If
    RollIfOversize candidate
    If CanAppend(candidate) Then
      FreeLog = candidate
      Exit Function
    End If
  Next
  FreeLog = preferred
End Function

Function CanAppend(path)
  Dim stream
  On Error Resume Next
  Set stream = fso.OpenTextFile(path, 8, True)
  CanAppend = (Err.Number = 0)
  If CanAppend Then stream.Close
  Err.Clear
  On Error GoTo 0
End Function

Sub RollIfOversize(path)
  On Error Resume Next
  If fso.FileExists(path) Then
    If fso.GetFile(path).Size > 1000000 Then
      If fso.FileExists(path & ".1") Then fso.DeleteFile path & ".1"
      fso.MoveFile path, path & ".1"
    End If
  End If
  Err.Clear
  On Error GoTo 0
End Sub

Sub Note(path, line)
  Dim stream
  On Error Resume Next
  Set stream = fso.OpenTextFile(path, 8, True)
  stream.WriteLine line
  stream.Close
  Err.Clear
  On Error GoTo 0
End Sub
"""

_LAST_LINES = """\
Function LastLinesOf(path, count)
  Dim stream, body, lines, first, last, index
  LastLinesOf = ""
  If Not fso.FileExists(path) Then Exit Function
  Set stream = fso.OpenTextFile(path, 1)
  body = ""
  If Not stream.AtEndOfStream Then body = stream.ReadAll
  stream.Close
  lines = Split(Replace(body, vbCr, ""), vbLf)
  last = UBound(lines)
  Do While last >= 0
    If Trim(lines(last)) <> "" Then Exit Do
    last = last - 1
  Loop
  first = last - count + 1
  If first < 0 Then first = 0
  For index = first To last
    LastLinesOf = LastLinesOf & lines(index) & vbCrLf
  Next
End Function
"""

_COPY = """\
Sub CopyFromPrimary(name)
  If fso.FileExists(fso.BuildPath(primary, name)) Then
    fso.CopyFile fso.BuildPath(primary, name), fso.BuildPath(root, name), True
  End If
End Sub
"""



_ERROR_BOX = _text(subprocess.list2cmdline(copyable_alert.COMMAND))
_ERROR_BOX_BEFORE_THE_CHECK_MARK = _text(subprocess.list2cmdline(
    copyable_alert.command(copyable_alert.script("Copied", 2000))))


def _renderings(launcher: Launcher) -> set[str]:
    current = {render(launcher), render(launcher, before_decline=True)}
    current |= {text.replace(_ERROR_BOX, _ERROR_BOX_BEFORE_THE_CHECK_MARK) for text in current}
    return current | {without_safety_mode(text) for text in current}


def differences(checkout: Path) -> list[str]:
    checkout = Path(checkout)
    specs = {launcher.file: launcher for launcher in launchers(checkout)}
    problems = []
    for file, launcher in specs.items():
        path = checkout / file
        if not path.is_file():
            problems.append(f"{file}: declared in pyproject.toml and never rendered")
        elif path.read_text(encoding="utf-8", errors="replace") not in _renderings(launcher):
            problems.append(f"{file}: differs from its spec in pyproject.toml")
    problems += [f"{path.name}: a launcher with no spec in pyproject.toml, a fork from the rendered ones"
                 for path in sorted(checkout.glob("*.vbs")) if path.name not in specs]
    return problems


def write(checkout: Path) -> list[str]:
    written = []
    for launcher in launchers(checkout):
        path = Path(checkout) / launcher.file
        rendered = render(launcher)
        if path.is_file() and path.read_text(encoding="utf-8", errors="replace") == rendered:
            continue
        path.write_text(rendered, encoding="ascii", newline="\n")
        written.append(launcher.file)
    return written


def assert_launchers_match_their_specs(checkout: Path) -> None:
    __tracebackhide__ = True
    problems = differences(checkout)
    assert not problems, (
        "these launchers are not what their specs render:\n  " + "\n  ".join(problems)
        + "\nRender them from the checkout: python -m app_support.launcher --write")



@dataclass(frozen=True)
class ScriptHostRun:
    returncode: int
    output: str

    def values(self, key: str) -> list[str]:
        prefix = f"{key}: "
        return [line[len(prefix):] for line in self.output.splitlines() if line.startswith(prefix)]

    def value(self, key: str) -> str:
        values = self.values(key)
        if len(values) != 1:
            raise AssertionError(f"expected one {key!r} line, found {len(values)}:\n{self.output}")
        return values[0]


def run_under_script_host(launcher: Path, *arguments: str, dry_run: bool = True) -> ScriptHostRun:
    host = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "cscript.exe"
    env = {name: value for name, value in os.environ.items() if name.upper() != DRY_RUN}
    if dry_run:
        env[DRY_RUN] = "1"
    finished = run_process_tree([str(host), "//Nologo", str(launcher), *arguments], text=True, env=env,
                                timeout=60)
    return ScriptHostRun(finished.returncode, finished.stdout + finished.stderr)


def dry_run(launcher: Path, *arguments: str) -> ScriptHostRun:
    __tracebackhide__ = True
    run = run_under_script_host(launcher, *arguments)
    failure = (f"{Path(launcher).name} did not report a launch under the script host "
               f"(exit {run.returncode}):\n{run.output}")
    assert run.returncode == 0, failure
    assert _SCRIPT_ERROR not in run.output, failure
    assert run.values("command"), failure
    return run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app_support.launcher",
        description="Render a checkout's launchers from the specs in its pyproject.toml: the .vbs a pinned "
                    "shortcut, a scheduled task or another app runs to start its app with no window.")
    parser.add_argument("checkout", nargs="?", default=".", type=Path)
    parser.add_argument("--write", action="store_true",
                        help="render them, rather than only naming the ones that differ")
    options = parser.parse_args(argv)
    if options.write:
        for file in write(options.checkout):
            print(f"rendered {file}")
        return 0
    problems = differences(options.checkout)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
