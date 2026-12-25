from __future__ import annotations

import ctypes
import dataclasses
import os
import pathlib
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable
from functools import partial

import pytest
from eventually import eventually
from windows_never_shown import _a_window_never_shown

from app_support.win32 import (
    _PROPERTYKEY,
    _PROPVARIANT,
    _VT_LPWSTR,
    _VTBL_IPS_GET_VALUE,
    JobObject,
    Shortcut,
    TaskbarApp,
    _IID_IPropertyStore,
    _PKEY_AppUserModel_ID,
    _PKEY_AppUserModel_RelaunchCommand,
    _PKEY_AppUserModel_RelaunchDisplayNameResource,
    _PKEY_AppUserModel_RelaunchIconResource,
    _release,
    _vtbl_call,
    a_job_ending_with_this_process,
    busy_seconds_of_the_job_this_process_runs_in,
    busy_seconds_of_thread,
    claimed_app_user_model_id,
    describe_taskbar_app,
    described_taskbar_app,
    dress_window,
    force_foreground_window,
    implicit_app_shortcuts,
    is_mutex_held,
    mutex_name,
    newest_event,
    process_started,
    put_this_process_at,
    read_shortcut,
    release_mutex,
    repoint_shortcuts_whose_icon_is_gone,
    seconds_since_input,
    seconds_since_tick,
    set_app_user_model_id,
    set_shortcut_app_user_model_id,
    share_mutex,
    show_error_popup,
    stack_just_above,
    stamp_pinned_shortcuts,
    take_the_overlay_icon_off,
    taskbar_pins,
    try_acquire_mutex,
    window_exists,
    write_shortcut,
)
from app_support.work_on_this import WorkOnThis

# One real failure code, as Windows hands it over: a signed 32-bit value whose
# documentation is filed under the unsigned spelling of the same bits.
E_INVALIDARG = -2147024809
RPC_E_CHANGED_MODE = -2147417850
S_FALSE = 1
ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000


THIS_PROCESS_PSEUDO_HANDLE = -1


class _FakeFunction:
    def __init__(self, result: object = 0, *, name: str = "", log: list | None = None) -> None:
        self.result = result
        self.argtypes: object = None
        self.restype: object = None
        self.calls: list[tuple] = []
        self._name = name
        self._log = log

    def __call__(self, *args):
        self.calls.append(args)
        if self._log is not None:
            self._log.append(self._name)
        return self.result


class _FakeDll:
    def __init__(self, **functions: _FakeFunction) -> None:
        for name, function in functions.items():
            setattr(self, name, function)


class TestPutThisProcessAt:
    def _kernel32(self, *, found: int = subprocess.NORMAL_PRIORITY_CLASS, allowed: int = 1) -> _FakeDll:
        return _FakeDll(GetPriorityClass=_FakeFunction(found), SetPriorityClass=_FakeFunction(allowed))

    def test_it_says_the_class_the_process_was_at_so_it_can_be_put_back(self):
        kernel32 = self._kernel32(found=subprocess.BELOW_NORMAL_PRIORITY_CLASS)

        found = put_this_process_at(subprocess.ABOVE_NORMAL_PRIORITY_CLASS, kernel32=lambda: kernel32)

        assert found == subprocess.BELOW_NORMAL_PRIORITY_CLASS
        assert kernel32.SetPriorityClass.calls == [(THIS_PROCESS_PSEUDO_HANDLE,
                                                    subprocess.ABOVE_NORMAL_PRIORITY_CLASS)]

    def test_a_class_windows_refuses_is_said_as_nothing(self):
        kernel32 = self._kernel32(allowed=0)

        assert put_this_process_at(subprocess.ABOVE_NORMAL_PRIORITY_CLASS, kernel32=lambda: kernel32) is None

    @pytest.mark.skipif(sys.platform != "win32", reason="a process's priority: only Windows can say")
    def test_on_windows_the_class_is_set_and_put_back(self):
        found = put_this_process_at(subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        try:
            now_at = put_this_process_at(subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        finally:
            put_this_process_at(found)
        assert now_at == subprocess.BELOW_NORMAL_PRIORITY_CLASS


_SAYS_WHAT_IT_CLAIMED = """
import sys
from app_support.win32 import claimed_app_user_model_id, set_app_user_model_id
print(claimed_app_user_model_id())
if len(sys.argv) > 1:
    set_app_user_model_id(sys.argv[1])
    print(claimed_app_user_model_id())
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a taskbar identity: only Windows can say")
class TestTheClaimedAppUserModelId:
    def _said(self, *claimed: str) -> list[str]:
        ran = subprocess.run([sys.executable, "-c", _SAYS_WHAT_IT_CLAIMED, *claimed], capture_output=True,
                             text=True, check=True, env={**os.environ, "PYTHONPATH": str(pathlib.Path(__file__).parents[1])})
        return ran.stdout.splitlines()

    def test_a_process_that_claimed_none_has_none(self):
        assert self._said() == ["None"]

    def test_a_process_reads_back_the_identity_it_claimed(self):
        assert self._said("Example.App") == ["None", "Example.App"]


def test_a_refusal_to_say_the_claimed_identity_reads_as_none_claimed():
    shell32 = _FakeDll(GetCurrentProcessExplicitAppUserModelID=_FakeFunction(E_INVALIDARG))

    assert claimed_app_user_model_id(shell32=lambda: shell32) is None


class TestSetAppUserModelId:
    def test_it_hands_the_id_to_the_shell(self):
        set_id = _FakeFunction()
        shell32 = _FakeDll(SetCurrentProcessExplicitAppUserModelID=set_id)

        set_app_user_model_id("Example.App", shell32=lambda: shell32)

        assert set_id.calls == [("Example.App",)]
        assert set_id.argtypes == [ctypes.c_wchar_p]
        assert set_id.restype is ctypes.c_long

    def test_a_refusal_reaches_the_caller(self):
        shell32 = _FakeDll(
            SetCurrentProcessExplicitAppUserModelID=_FakeFunction(E_INVALIDARG))

        with pytest.raises(OSError, match="SetCurrentProcessExplicitAppUserModelID failed"):
            set_app_user_model_id("Example.App", shell32=lambda: shell32)

    def test_the_refusal_names_the_call_and_a_number_that_can_be_looked_up(self):
        shell32 = _FakeDll(
            SetCurrentProcessExplicitAppUserModelID=_FakeFunction(E_INVALIDARG))

        with pytest.raises(OSError,
                           match="SetCurrentProcessExplicitAppUserModelID failed: HRESULT 0x80070057"):
            set_app_user_model_id("Example.App", shell32=lambda: shell32)


def _read_back_through_uuid_not_our_own_packing(guid) -> uuid.UUID:
    return uuid.UUID(fields=(
        guid.Data1, guid.Data2, guid.Data3,
        guid.Data4[0], guid.Data4[1],
        int.from_bytes(bytes(guid.Data4[2:8]), "big"),
    ))


class TestTheShortcutProperty:
    def test_it_is_the_property_the_taskbar_reads(self):
        # The one failure in this module with no HRESULT backing it: a wrong
        # property key writes a real value into the shortcut, reports success,
        # and leaves the second taskbar button this whole module exists to
        # prevent. The key is System.AppUserModel.ID, documented as
        # {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5.
        assert _read_back_through_uuid_not_our_own_packing(_PKEY_AppUserModel_ID.fmtid) == uuid.UUID(
            "9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3")
        assert _PKEY_AppUserModel_ID.pid == 5


class _FakeOle32:
    def __init__(self, *, init: int = 0, create: int = E_INVALIDARG) -> None:
        self.CoInitializeEx = _FakeFunction(init)
        self.CoUninitialize = _FakeFunction(None)
        self.CoCreateInstance = _FakeFunction(create)


class TestSetShortcutAppUserModelId:
    def test_an_apartment_it_never_opened_is_not_given_back(self):
        # COM: RPC_E_CHANGED_MODE means somebody else holds this thread's apartment; uninitializing would close it under them.
        ole32 = _FakeOle32(init=RPC_E_CHANGED_MODE)

        with pytest.raises(OSError, match="CoInitializeEx failed: HRESULT 0x80010106"):
            set_shortcut_app_user_model_id("C:/pins/Example.lnk", "Example.App",
                                           ole32=lambda: ole32)

        assert ole32.CoUninitialize.calls == []
        assert ole32.CoCreateInstance.calls == []

    def test_an_apartment_it_opened_is_given_back_even_when_the_stamp_fails(self):
        ole32 = _FakeOle32(init=0, create=E_INVALIDARG)

        with pytest.raises(OSError, match=r"CoCreateInstance\(ShellLink\) failed"):
            set_shortcut_app_user_model_id("C:/pins/Example.lnk", "Example.App",
                                           ole32=lambda: ole32)

        assert len(ole32.CoUninitialize.calls) == 1

    def test_an_apartment_the_thread_already_had_is_still_given_back(self):
        # COM: S_FALSE is a success that still took a reference this thread owes back.
        ole32 = _FakeOle32(init=S_FALSE, create=E_INVALIDARG)

        with pytest.raises(OSError, match=r"CoCreateInstance\(ShellLink\) failed"):
            set_shortcut_app_user_model_id("C:/pins/Example.lnk", "Example.App",
                                           ole32=lambda: ole32)

        assert len(ole32.CoCreateInstance.calls) == 1
        assert len(ole32.CoUninitialize.calls) == 1


class TestReadShortcut:
    def test_an_apartment_it_never_opened_is_not_given_back(self):
        ole32 = _FakeOle32(init=RPC_E_CHANGED_MODE)

        with pytest.raises(OSError, match="CoInitializeEx failed"):
            read_shortcut("C:/pins/Example.lnk", ole32=lambda: ole32)

        assert ole32.CoUninitialize.calls == []
        assert ole32.CoCreateInstance.calls == []

    def test_an_apartment_it_opened_is_given_back_even_when_the_read_fails(self):
        ole32 = _FakeOle32(init=0, create=E_INVALIDARG)

        with pytest.raises(OSError, match=r"CoCreateInstance\(ShellLink\) failed"):
            read_shortcut("C:/pins/Example.lnk", ole32=lambda: ole32)

        assert len(ole32.CoUninitialize.calls) == 1


def _through_the_script_host_paths_in_the_environment_never_in_the_script(tmp_path: pathlib.Path, script: str, **env: str) -> str:
    path = tmp_path / f"probe-{uuid.uuid4().hex}.vbs"
    path.write_text(script, encoding="ascii")
    host = pathlib.Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "cscript.exe"
    finished = subprocess.run([str(host), "//Nologo", str(path)], check=True,
                              capture_output=True, text=True, env={**os.environ, **env})
    assert "Microsoft VBScript" not in finished.stdout + finished.stderr, finished.stdout
    return finished.stdout


def _a_shortcut(tmp_path: pathlib.Path) -> pathlib.Path:
    lnk = tmp_path / "Example.lnk"
    _through_the_script_host_paths_in_the_environment_never_in_the_script(
        tmp_path,
        'Set shell = CreateObject("WScript.Shell")\n'
        'Set link = shell.CreateShortcut(shell.Environment("Process")("LNK_PATH"))\n'
        'link.TargetPath = shell.Environment("Process")("LNK_TARGET")\n'
        "link.Save\n",
        LNK_PATH=str(lnk), LNK_TARGET=os.environ.get("COMSPEC", "cmd.exe"))
    assert lnk.is_file()
    return lnk


def _what_the_shell_reads_off(tmp_path: pathlib.Path, lnk: pathlib.Path) -> dict[str, str]:
    output = _through_the_script_host_paths_in_the_environment_never_in_the_script(
        tmp_path,
        'Set shell = CreateObject("WScript.Shell")\n'
        'Set link = shell.CreateShortcut(shell.Environment("Process")("LNK_PATH"))\n'
        'WScript.Echo "target=" & link.TargetPath\n'
        'WScript.Echo "arguments=" & link.Arguments\n'
        'WScript.Echo "directory=" & link.WorkingDirectory\n'
        'WScript.Echo "icon=" & link.IconLocation\n'
        'WScript.Echo "window=" & link.WindowStyle\n',
        LNK_PATH=str(lnk))
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="COM: only Windows can say")
class TestTheStampOnARealShortcut:
    def test_a_shortcut_the_shell_wrote_carries_no_identity(self, tmp_path: pathlib.Path):
        assert read_shortcut(str(_a_shortcut(tmp_path))).app_id is None

    def test_what_was_stamped_is_what_reads_back(self, tmp_path: pathlib.Path):
        lnk = _a_shortcut(tmp_path)

        set_shortcut_app_user_model_id(str(lnk), "Example.App")

        assert read_shortcut(str(lnk)).app_id == "Example.App"

    def test_a_second_stamp_replaces_the_first(self, tmp_path: pathlib.Path):
        lnk = _a_shortcut(tmp_path)
        set_shortcut_app_user_model_id(str(lnk), "Example.App")

        set_shortcut_app_user_model_id(str(lnk), "Example.Other")

        assert read_shortcut(str(lnk)).app_id == "Example.Other"


class TestStampPinnedShortcuts:
    def _pins(self, tmp_path: pathlib.Path, *names: str) -> pathlib.Path:
        pins = tmp_path / "TaskBar"
        pins.mkdir()
        for name in names:
            (pins / name).write_bytes(b"")
        return pins

    def test_a_pin_by_one_of_the_names_is_stamped_whatever_its_case(self, tmp_path: pathlib.Path):
        pins = self._pins(tmp_path, "example app.lnk")
        stamped: list[tuple[str, str]] = []

        result = stamp_pinned_shortcuts("Example.App", ["Example App"], pins=pins,
                                        stamp=lambda path, app_id: stamped.append((path, app_id)))

        assert stamped == [(str(pins / "example app.lnk"), "Example.App")]
        assert result == {pins / "example app.lnk": None}

    def test_a_pin_whose_name_only_begins_the_same_is_left_alone_as_a_retired_pin_beside_the_live_one_would_be(
            self, tmp_path: pathlib.Path):
        pins = self._pins(tmp_path, "Example App VR.lnk", "Other.lnk", "Example App.txt")
        stamped: list[str] = []

        result = stamp_pinned_shortcuts("Example.App", ["Example App"], pins=pins,
                                        stamp=lambda path, app_id: stamped.append(path))

        assert stamped == []
        assert result == {}

    def test_a_refusal_is_held_against_its_own_shortcut_and_the_rest_are_still_stamped_whether_it_matters_is_the_apps(
        self, tmp_path: pathlib.Path,
    ):
        pins = self._pins(tmp_path, "Example.lnk", "Example Too.lnk")
        refusal = OSError("IPersistFile::Save failed: HRESULT 0x80070005")

        def stamp(path: str, app_id: str) -> None:
            if path.endswith("Example.lnk"):
                raise refusal

        result = stamp_pinned_shortcuts("Example.App", ["Example", "Example Too"], pins=pins,
                                        stamp=stamp)

        assert result == {pins / "Example.lnk": refusal, pins / "Example Too.lnk": None}

    def test_a_machine_with_no_pin_folder_has_nothing_to_stamp(self, tmp_path: pathlib.Path):
        assert stamp_pinned_shortcuts("Example.App", ["Example"], pins=tmp_path / "absent",
                                      stamp=lambda path, app_id: None) == {}

    def test_the_pins_are_where_the_taskbar_keeps_them(self, monkeypatch, tmp_path: pathlib.Path):
        monkeypatch.setenv("APPDATA", str(tmp_path))

        assert taskbar_pins() == (tmp_path / "Microsoft" / "Internet Explorer" / "Quick Launch"
                                  / "User Pinned" / "TaskBar")


class TestWriteShortcut:
    def test_an_apartment_it_never_opened_is_not_given_back(self):
        ole32 = _FakeOle32(init=RPC_E_CHANGED_MODE)

        with pytest.raises(OSError, match="CoInitializeEx failed"):
            write_shortcut("C:/example/Example.lnk", Shortcut(target="C:/example/pythonw.exe"), ole32=lambda: ole32)

        assert ole32.CoUninitialize.calls == []
        assert ole32.CoCreateInstance.calls == []

    def test_an_apartment_it_opened_is_given_back_even_when_the_write_fails(self):
        ole32 = _FakeOle32(init=0, create=E_INVALIDARG)

        with pytest.raises(OSError, match=r"CoCreateInstance\(ShellLink\) failed"):
            write_shortcut("C:/example/Example.lnk", Shortcut(target="C:/example/pythonw.exe"), ole32=lambda: ole32)

        assert len(ole32.CoUninitialize.calls) == 1


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="COM: only Windows can say")
class TestAShortcutWrittenOnWindows:
    def test_the_shell_reads_back_what_was_written(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"
        target = pathlib.Path(os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"))

        write_shortcut(str(lnk), Shortcut(target=str(target), arguments='-m example --flag "a b"', working_directory=str(tmp_path), icon=str(target)))

        read = _what_the_shell_reads_off(tmp_path, lnk)
        # The Windows shell hands a path back in the case the file system spells it.
        icon, _, index = read["icon"].rpartition(",")
        assert pathlib.PureWindowsPath(read["target"]) == pathlib.PureWindowsPath(target)
        assert read["arguments"] == '-m example --flag "a b"'
        assert pathlib.PureWindowsPath(read["directory"]) == pathlib.PureWindowsPath(tmp_path)
        assert (pathlib.PureWindowsPath(icon), index) == (pathlib.PureWindowsPath(target), "0")

    def test_the_identity_it_was_given_reads_back(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe"), app_id="Example.App"))

        assert read_shortcut(str(lnk)).app_id == "Example.App"

    def test_one_written_without_an_identity_carries_none(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe")))

        assert read_shortcut(str(lnk)).app_id is None

    def test_writing_over_a_shortcut_replaces_it(self, tmp_path: pathlib.Path):
        lnk = _a_shortcut(tmp_path)

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe"), arguments="/c exit", app_id="Example.App"))

        assert _what_the_shell_reads_off(tmp_path, lnk)["arguments"] == "/c exit"
        assert read_shortcut(str(lnk)).app_id == "Example.App"

    def test_writing_over_a_shortcut_keeps_what_it_was_not_told(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"
        _through_the_script_host_paths_in_the_environment_never_in_the_script(
            tmp_path,
            'Set shell = CreateObject("WScript.Shell")\n'
            'Set link = shell.CreateShortcut(shell.Environment("Process")("LNK_PATH"))\n'
            'link.TargetPath = shell.Environment("Process")("LNK_TARGET")\n'
            "link.WindowStyle = 7\n"
            "link.Save\n",
            LNK_PATH=str(lnk), LNK_TARGET=os.environ.get("COMSPEC", "cmd.exe"))

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe"), arguments="/c exit"))

        assert _what_the_shell_reads_off(tmp_path, lnk)["window"] == "7"

    def test_an_identity_left_out_of_a_rewrite_is_taken_off(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"
        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe"), app_id="Example.App"))

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe")))

        assert read_shortcut(str(lnk)).app_id is None

    def test_a_file_windows_cannot_read_as_a_shortcut_is_written_over(
        self, tmp_path: pathlib.Path,
    ):
        lnk = tmp_path / "Example.lnk"
        lnk.write_bytes(b"not a shortcut")

        write_shortcut(str(lnk), Shortcut(target=os.environ.get("COMSPEC", "cmd.exe"), arguments="/c exit"))

        assert read_shortcut(str(lnk)).arguments == "/c exit"

    def test_everything_written_reads_back(self, tmp_path: pathlib.Path):
        lnk = tmp_path / "Example.lnk"
        target = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")

        write_shortcut(str(lnk), Shortcut(target=target, arguments='"C:\\an example\\launch.vbs" --flag', working_directory=str(tmp_path), icon=target, icon_index=2, description="Example, written by a test", app_id="Example.App"))

        read = read_shortcut(str(lnk))
        assert pathlib.PureWindowsPath(read.target) == pathlib.PureWindowsPath(target)
        assert read.arguments == '"C:\\an example\\launch.vbs" --flag'
        assert pathlib.PureWindowsPath(read.working_directory) == pathlib.PureWindowsPath(tmp_path)
        assert pathlib.PureWindowsPath(read.icon) == pathlib.PureWindowsPath(target)
        assert read.icon_index == 2
        assert read.description == "Example, written by a test"
        assert read.app_id == "Example.App"


_EXAMPLE_APP = TaskbarApp(name="Example - preview of a feature",
                          icon=pathlib.Path(r"C:\example\preview.ico"),
                          relaunch=r'wscript.exe "C:\example\launch.vbs"')


def _what_the_taskbar_reads_off(hwnd) -> dict[str, str | None]:
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    get_store = shell32.SHGetPropertyStoreForWindow
    get_store.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    get_store.restype = ctypes.HRESULT
    store = ctypes.c_void_p()
    get_store(hwnd, ctypes.byref(_IID_IPropertyStore), ctypes.byref(store))
    get_value = _vtbl_call(store.value, _VTBL_IPS_GET_VALUE, ctypes.HRESULT,
                           ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))
    read = {}
    try:
        for name, key in (("id", _PKEY_AppUserModel_ID),
                          ("relaunch", _PKEY_AppUserModel_RelaunchCommand),
                          ("name", _PKEY_AppUserModel_RelaunchDisplayNameResource),
                          ("icon", _PKEY_AppUserModel_RelaunchIconResource)):
            value = _PROPVARIANT()
            get_value(store.value, ctypes.byref(key), ctypes.byref(value))
            read[name] = value.pwszVal if value.vt == _VT_LPWSTR else None
            ole32.PropVariantClear(ctypes.byref(value))
    finally:
        _release(store.value)
    return read


class TestDressWindow:
    def test_a_window_the_shell_will_not_open_is_named_in_the_refusal(self):
        shell32 = _FakeDll(SHGetPropertyStoreForWindow=_FakeFunction(E_INVALIDARG))

        with pytest.raises(OSError, match="SHGetPropertyStoreForWindow failed: HRESULT 0x80070057"):
            dress_window(0x1234, "Example.App", _EXAMPLE_APP, shell32=lambda: shell32)


class TestAnOverlayIconTakenOff:
    def test_a_taskbar_list_windows_will_not_make_is_named_in_the_refusal(self):
        ole32 = _FakeOle32(init=0, create=E_INVALIDARG)

        with pytest.raises(OSError, match=r"CoCreateInstance\(TaskbarList\) failed: HRESULT 0x80070057"):
            take_the_overlay_icon_off(0x1234, ole32=lambda: ole32)

        assert len(ole32.CoUninitialize.calls) == 1


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="the taskbar: only Windows can say")
class TestAnOverlayIconTakenOffOnWindows:
    def test_the_taskbar_accepts_it_for_a_window_that_wears_no_overlay_icon(self):
        hwnd, destroy = _a_window_never_shown()
        try:
            take_the_overlay_icon_off(hwnd)
        finally:
            destroy()


class _FakeRegistry:
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self) -> None:
        self.keys: dict[tuple[str, str], dict[str, str]] = {}

    def CreateKey(self, root, path):  # noqa: N802 -- winreg's spelling
        return _FakeKey(self.keys.setdefault((root, path), {}))

    def OpenKey(self, root, path):  # noqa: N802
        if (root, path) not in self.keys:
            raise FileNotFoundError(path)
        return _FakeKey(self.keys[(root, path)])

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        assert kind == self.REG_SZ
        key.values[name] = value

    def QueryValueEx(self, key, name):  # noqa: N802
        return key.values[name], self.REG_SZ


class _FakeKey:
    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TestATaskbarAppDescribed:
    def test_a_window_of_another_process_finds_the_app_under_its_identity(self):
        registry = _FakeRegistry()

        describe_taskbar_app("Example.App.Preview", _EXAMPLE_APP, registry=lambda: registry)

        assert described_taskbar_app("Example.App.Preview",
                                     registry=lambda: registry) == _EXAMPLE_APP

    def test_an_identity_nobody_described_has_none(self):
        assert described_taskbar_app("Example.App", registry=_FakeRegistry) is None

    @pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="the registry: only Windows can say")
    def test_the_registry_hands_back_what_was_described(self):
        winreg = pytest.importorskip("winreg")
        app_id = f"Example.Test.{uuid.uuid4().hex}"
        try:
            describe_taskbar_app(app_id, _EXAMPLE_APP)

            assert described_taskbar_app(app_id) == _EXAMPLE_APP
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"Software\Haglio\TaskbarApps\{app_id}")


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="a window: only Windows can say")
class TestAWindowDressedOnWindows:
    def test_it_carries_the_identity_and_the_app_its_button_shows(self):
        hwnd, destroy = _a_window_never_shown()
        try:
            dress_window(hwnd, "Example.App.Preview", _EXAMPLE_APP)

            assert _what_the_taskbar_reads_off(hwnd) == {
                "id": "Example.App.Preview",
                "relaunch": r'wscript.exe "C:\example\launch.vbs"',
                "name": "Example - preview of a feature",
                "icon": r"C:\example\preview.ico,0",
            }
        finally:
            destroy()

    def test_its_apps_shortcut_left_by_a_preview_since_deleted_is_repointed_first(
            self, monkeypatch, tmp_path: pathlib.Path):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        lnk = implicit_app_shortcuts() / "a26a46c5240960c0" / "Example.lnk"
        lnk.parent.mkdir(parents=True)
        write_shortcut(str(lnk), Shortcut(target=r"C:\Windows\System32\wscript.exe",
                                          icon=str(tmp_path / "gone.ico"),
                                          app_id="Example.App.Preview"))
        hwnd, destroy = _a_window_never_shown()
        try:
            dress_window(hwnd, "Example.App.Preview", _EXAMPLE_APP)
        finally:
            destroy()

        assert pathlib.Path(read_shortcut(str(lnk)).icon) == _EXAMPLE_APP.icon

    def test_dressed_again_without_an_app_it_keeps_only_the_new_identity(self):
        hwnd, destroy = _a_window_never_shown()
        try:
            dress_window(hwnd, "Example.App.Preview", _EXAMPLE_APP)

            dress_window(hwnd, "Example.Host")

            assert _what_the_taskbar_reads_off(hwnd) == {
                "id": "Example.Host", "relaunch": None, "name": None, "icon": None}
        finally:
            destroy()


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="COM: only Windows can say")
class TestShortcutsWhoseIconIsGone:
    def _the_shortcut_windows_kept(self, folder: pathlib.Path, name: str, app_id: str,
                                   icon: pathlib.Path) -> pathlib.Path:
        lnk = folder / "a26a46c5240960c0" / f"{name}.lnk"
        lnk.parent.mkdir(parents=True, exist_ok=True)
        write_shortcut(str(lnk), Shortcut(target=r"C:\Windows\System32\wscript.exe",
                                          arguments=f'"{icon.parent / "start.vbs"}"',
                                          icon=str(icon), app_id=app_id))
        return lnk

    def _the_app(self, tmp_path: pathlib.Path) -> TaskbarApp:
        icon = tmp_path / "today" / "preview.ico"
        icon.parent.mkdir()
        icon.write_bytes(b"")
        return TaskbarApp(name="Example - preview of today's feature", icon=icon,
                          relaunch=f'wscript.exe "{tmp_path / "today" / "start.vbs"}"')

    def test_one_left_by_a_preview_since_deleted_wears_todays_icon_and_relaunches_today(
            self, tmp_path: pathlib.Path):
        folder = tmp_path / "ImplicitAppShortcuts"
        lnk = self._the_shortcut_windows_kept(folder, "Example - preview of an old feature",
                                              "Example.App.Preview", tmp_path / "gone" / "preview.ico")
        app = self._the_app(tmp_path)

        repoint_shortcuts_whose_icon_is_gone("Example.App.Preview", app, folder=folder)

        read = read_shortcut(str(lnk))
        assert pathlib.Path(read.icon) == app.icon
        assert pathlib.Path(read.target).name.lower() == "wscript.exe"
        assert read.arguments == f'"{tmp_path / "today" / "start.vbs"}"'
        assert read.app_id == "Example.App.Preview"

    def test_one_of_another_identity_or_whose_icon_is_still_there_is_left_as_it_was(
            self, tmp_path: pathlib.Path):
        folder = tmp_path / "ImplicitAppShortcuts"
        other = self._the_shortcut_windows_kept(folder, "Other", "Other.App",
                                                tmp_path / "gone" / "preview.ico")
        kept_icon = tmp_path / "kept" / "preview.ico"
        kept_icon.parent.mkdir()
        kept_icon.write_bytes(b"")
        kept = self._the_shortcut_windows_kept(folder, "Kept", "Example.App.Preview", kept_icon)
        before = {lnk: lnk.read_bytes() for lnk in (other, kept)}

        repoint_shortcuts_whose_icon_is_gone("Example.App.Preview", self._the_app(tmp_path),
                                             folder=folder)

        assert {lnk: lnk.read_bytes() for lnk in (other, kept)} == before

    def test_a_shortcut_that_cannot_be_read_does_not_stop_the_rest(self, tmp_path: pathlib.Path):
        folder = tmp_path / "ImplicitAppShortcuts"
        (folder / "broken").mkdir(parents=True)
        (folder / "broken" / "Broken.lnk").write_bytes(b"not a shortcut")
        lnk = self._the_shortcut_windows_kept(folder, "Old", "Example.App.Preview",
                                              tmp_path / "gone" / "preview.ico")
        app = self._the_app(tmp_path)

        repoint_shortcuts_whose_icon_is_gone("Example.App.Preview", app, folder=folder)

        assert pathlib.Path(read_shortcut(str(lnk)).icon) == app.icon

    def test_the_shortcuts_are_where_windows_keeps_one_per_identity(self, monkeypatch,
                                                                    tmp_path: pathlib.Path):
        monkeypatch.setenv("APPDATA", str(tmp_path))

        assert implicit_app_shortcuts() == (tmp_path / "Microsoft" / "Internet Explorer"
                                            / "Quick Launch" / "User Pinned"
                                            / "ImplicitAppShortcuts")


class TestMutexName:
    def test_the_name_is_the_base_and_a_digest_of_the_identity(self):
        assert mutex_name("Global\\ExampleApp", "C:/Example App/example_config.json") \
            == "Global\\ExampleApp.dce3a7c5ad9e"

    def test_a_different_identity_gets_a_different_mutex_so_a_suites_own_instance_is_not_refused_by_the_live_one(self):
        first = mutex_name("Global\\ExampleApp", "C:/Example App/example_config.json")
        second = mutex_name("Global\\ExampleApp", "C:/Example App/other_config.json")

        assert first != second
        assert second == "Global\\ExampleApp.55654890faf8"

    def test_an_identity_that_is_a_path_spells_the_same_name_twice(self):
        config = pathlib.Path("C:/Example App/example_config.json")

        assert mutex_name("Global\\ExampleApp", config) \
            == mutex_name("Global\\ExampleApp", config)


class _FakeKernel32:
    def __init__(self, *, handle: int = 0, opened: int = 0,
                 log: list | None = None) -> None:
        self.CreateMutexW = _FakeFunction(handle, name="CreateMutexW", log=log)
        self.OpenMutexW = _FakeFunction(opened, name="OpenMutexW", log=log)
        self.CloseHandle = _FakeFunction(1, name="CloseHandle", log=log)


# A handle wider than the 32 bits an undeclared ctypes return would carry it
# back in. Windows hands out low values most of the time, which is why the
# three copies this replaces got away with saying nothing.
WIDE_HANDLE = 0x0000_0002_0000_00A4
# GetCurrentProcess's answer: not a handle Windows opened, a stand-in that always means the caller.
THIS_PROCESS = 0xFFFF_FFFF_FFFF_FFFF


class TestTryAcquireMutex:
    def test_the_handle_comes_back_so_the_caller_can_hold_it(self):
        kernel32 = _FakeKernel32(handle=WIDE_HANDLE)

        held = try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                                 kernel32=lambda: kernel32, last_error=lambda: 0)

        assert held == WIDE_HANDLE
        assert kernel32.CreateMutexW.calls == [
            (None, False, "Global\\ExampleApp.dce3a7c5ad9e")]

    def test_the_handle_is_not_closed_out_from_under_the_caller(self):
        kernel32 = _FakeKernel32(handle=WIDE_HANDLE)

        try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                          kernel32=lambda: kernel32, last_error=lambda: 0)

        assert kernel32.CloseHandle.calls == []

    def test_the_handle_is_declared_wide_enough_to_come_back_whole(self):
        # An undeclared ctypes return is c_int: a 64-bit handle arrives
        # truncated, CloseHandle then fails to close it, and a handle whose low
        # 32 bits are zero reads as "another instance holds it".
        kernel32 = _FakeKernel32(handle=WIDE_HANDLE)

        try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                          kernel32=lambda: kernel32, last_error=lambda: 0)

        assert kernel32.CreateMutexW.restype is ctypes.c_void_p

    def test_a_mutex_someone_else_holds_is_given_back_rather_than_leaked(self):
        # Win32 CreateMutexW succeeds either way; only ERROR_ALREADY_EXISTS tells the two apart.
        kernel32 = _FakeKernel32(handle=WIDE_HANDLE)

        held = try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                                 kernel32=lambda: kernel32,
                                 last_error=lambda: ERROR_ALREADY_EXISTS)

        assert held is None
        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]

    def test_nothing_runs_between_the_claim_and_the_answer_to_it(self):
        # ERROR_ALREADY_EXISTS is the only thing that tells "I made this mutex"
        # from "I opened somebody else's", and it survives exactly as long as
        # the next call through this handle. use_last_error keeps Python's own
        # runtime out of that gap; keeping this module's other Win32 calls out
        # of it is this module's own job. Declaring a prototype in the gap is
        # safe and this does not claim otherwise -- a lookup writes the thread's
        # error code, never the private one ctypes saved for us -- but a second
        # call does clobber it, and one is a plausible edit away.
        log: list[str] = []
        kernel32 = _FakeKernel32(handle=WIDE_HANDLE, log=log)

        try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                          kernel32=lambda: kernel32,
                          last_error=lambda: log.append("read the error") or 0)

        assert log == ["CreateMutexW", "read the error"]

    def test_a_refusal_to_make_the_mutex_at_all_is_not_a_second_instance(self):
        kernel32 = _FakeKernel32(handle=0)

        assert try_acquire_mutex("Global\\ExampleApp.dce3a7c5ad9e",
                                 kernel32=lambda: kernel32, last_error=lambda: 0) is None
        assert kernel32.CloseHandle.calls == []


class TestReleaseMutex:
    def test_letting_go_closes_the_handle_that_held_it(self):
        kernel32 = _FakeKernel32()

        release_mutex(WIDE_HANDLE, kernel32=lambda: kernel32)

        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]
        assert kernel32.CloseHandle.argtypes == [ctypes.c_void_p]


class TestIsMutexHeld:
    def test_a_held_mutex_is_opened_and_let_go_again(self):
        kernel32 = _FakeKernel32(opened=WIDE_HANDLE)

        assert is_mutex_held("Global\\ExampleApp.dce3a7c5ad9e",
                             kernel32=lambda: kernel32) is True
        assert kernel32.OpenMutexW.calls == [
            (SYNCHRONIZE, False, "Global\\ExampleApp.dce3a7c5ad9e")]
        assert kernel32.CreateMutexW.calls == []
        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]

    def test_a_free_name_is_left_exactly_as_it_was_found(self):
        kernel32 = _FakeKernel32(opened=0)

        assert is_mutex_held("Global\\ExampleApp.dce3a7c5ad9e",
                             kernel32=lambda: kernel32) is False
        assert kernel32.CreateMutexW.calls == []
        assert kernel32.CloseHandle.calls == []


# The four Win32 MessageBox flags, from the documentation rather than from the module under test.
MB_OK = 0x0
MB_ICONERROR = 0x10
MB_SETFOREGROUND = 0x00010000
MB_TOPMOST = 0x00040000


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="a named mutex: only Windows can say")
class TestANamedMutexOnWindows:
    def test_a_name_nobody_holds_reads_as_free(self):
        assert not is_mutex_held(f"Local\\app-support-test-{uuid.uuid4().hex}")

    def test_a_held_name_reads_as_held_until_its_handle_closes(self):
        name = f"Local\\app-support-test-{uuid.uuid4().hex}"
        handle = try_acquire_mutex(name)
        assert handle is not None
        try:
            assert is_mutex_held(name)
            assert try_acquire_mutex(name) is None
        finally:
            release_mutex(handle)
        assert not is_mutex_held(name)

    def test_a_shared_name_reads_as_held_until_its_last_holder_lets_go(self):
        name = f"Local\\app-support-test-{uuid.uuid4().hex}"
        first, second = share_mutex(name), share_mutex(name)

        release_mutex(first)
        held_by_the_second_alone = is_mutex_held(name)
        release_mutex(second)

        assert (held_by_the_second_alone, is_mutex_held(name)) == (True, False)

    def test_probing_a_free_name_does_not_claim_it(self):
        name = f"Local\\app-support-test-{uuid.uuid4().hex}"

        is_mutex_held(name)

        handle = try_acquire_mutex(name)
        assert handle is not None
        release_mutex(handle)


def _opened(pid: int) -> int:
    return 0x7000 + pid


_PROCESS_ID_LIST, _ACCOUNTING = 3, 1
_AFFINITY_LIMIT = 0x10


@dataclasses.dataclass(frozen=True)
class _JobAnswers:
    job: int = WIDE_HANDLE
    limited: int = 1
    assigned: int = 1
    holding: tuple[int, ...] = ()
    left_since: tuple[int, ...] = ()
    listed: int = 1
    spent: tuple[int, int] | None = (0, 0)


def _a_job_kernel32(**answers) -> _FakeDll:
    said = _JobAnswers(**answers)
    job, limited, assigned, holding = said.job, said.limited, said.assigned, said.holding
    left_since, listed, spent = said.left_since, said.listed, said.spent
    log: list[str] = []

    def query(*asked):
        answer = asked[2]._obj
        if asked[1] == _ACCOUNTING and spent is not None:
            answer.user, answer.kernel = spent
            return 1
        if asked[1] == _PROCESS_ID_LIST and listed:
            answer.assigned = answer.listed = len(holding)
            for index, pid in enumerate(holding):
                answer.ids[index] = pid
            return 1
        return 0

    def still_in_it(*asked):
        asked[2]._obj.value = asked[0] - _opened(0) not in left_since
        return 1

    return _FakeDll(log=log, CreateJobObjectW=_FakeFunction(job), SetInformationJobObject=_FakeFunction(limited),
                    AssignProcessToJobObject=_FakeFunction(assigned),
                    TerminateJobObject=_FakeFunction(1, name="TerminateJobObject", log=log),
                    WaitForMultipleObjects=_FakeFunction(0, name="WaitForMultipleObjects", log=log),
                    CloseHandle=_FakeFunction(1), OpenProcess=lambda *asked: _opened(asked[-1]),
                    QueryInformationJobObject=query, IsProcessInJob=still_in_it,
                    GetCurrentProcess=_FakeFunction(THIS_PROCESS))


A_PROCESS = 0x1F4


def _a_job(kernel32: _FakeDll, *process: int, **asked) -> JobObject:
    ctypes.set_last_error(ERROR_ACCESS_DENIED)
    return JobObject(*process, kernel32=lambda: kernel32, **asked)


class TestAJobObject:
    def test_its_processes_are_kept_to_the_processors_it_is_told_and_can_be_let_out_again(self):
        kernel32 = _a_job_kernel32()
        told = []
        kernel32.SetInformationJobObject = lambda _job, _kind, limits, _size: told.append(
            (limits._obj.basic.flags, limits._obj.basic.affinity)) or 1
        job = _a_job(kernel32, A_PROCESS)

        job.keep_to_processors(0xF000)
        job.keep_to_processors(0xFFFF)

        assert told == [(_AFFINITY_LIMIT, 0xF000), (_AFFINITY_LIMIT, 0xFFFF)]

    def test_processors_windows_will_not_keep_it_to_are_a_refusal(self):
        job = _a_job(_a_job_kernel32(limited=0), A_PROCESS)

        with pytest.raises(OSError, match="SetInformationJobObject"):
            job.keep_to_processors(0xF000)

    def test_the_process_goes_into_the_job_made_for_it(self):
        kernel32 = _a_job_kernel32()

        _a_job(kernel32, A_PROCESS)

        assert kernel32.AssignProcessToJobObject.calls == [(WIDE_HANDLE, A_PROCESS)]

    def test_a_process_given_after_the_job_was_made_goes_into_it(self):
        kernel32 = _a_job_kernel32()
        job = _a_job(kernel32)

        job.hold(A_PROCESS)

        assert kernel32.AssignProcessToJobObject.calls == [(WIDE_HANDLE, A_PROCESS)]

    def test_the_processes_in_it_are_the_ones_windows_lists(self):
        kernel32 = _a_job_kernel32(holding=(0x101, 0x102))

        assert _a_job(kernel32).process_ids() == [0x101, 0x102]

    def test_as_many_processes_as_a_whole_test_run_keeps_going_are_listed(self):
        a_thousand = tuple(range(0x1000, 0x1000 + 1000))
        kernel32 = _a_job_kernel32(holding=a_thousand)

        assert _a_job(kernel32).process_ids() == list(a_thousand)

    def test_processes_windows_will_not_list_are_a_refusal(self):
        kernel32 = _a_job_kernel32(listed=0)

        with pytest.raises(OSError, match="QueryInformationJobObject"):
            _a_job(kernel32).process_ids()

    def test_its_busy_seconds_are_the_user_and_kernel_time_its_processes_spent(self):
        kernel32 = _a_job_kernel32(spent=(30_000_000, 12_500_000))

        assert _a_job(kernel32).busy_seconds() == 4.25

    def test_busy_seconds_windows_will_not_count_are_a_refusal(self):
        kernel32 = _a_job_kernel32(spent=None)

        with pytest.raises(OSError, match="QueryInformationJobObject"):
            _a_job(kernel32).busy_seconds()

    def test_a_job_whose_processes_windows_will_not_list_is_still_ended(self):
        kernel32 = _a_job_kernel32(listed=0)

        _a_job(kernel32).end_all()

        assert kernel32.TerminateJobObject.calls == [(WIDE_HANDLE, 1)]

    def test_a_process_that_will_not_go_into_a_job_already_made_leaves_the_job_to_its_holder(self):
        kernel32 = _a_job_kernel32(assigned=0)
        job = _a_job(kernel32)

        with pytest.raises(OSError, match="AssignProcessToJobObject"):
            job.hold(A_PROCESS)

        assert kernel32.CloseHandle.calls == []

    def test_the_job_is_declared_wide_enough_to_come_back_whole(self):
        kernel32 = _a_job_kernel32()

        _a_job(kernel32, A_PROCESS)

        assert kernel32.CreateJobObjectW.restype is ctypes.c_void_p

    def test_ending_all_ends_every_process_in_it_and_leaving_lets_it_go(self):
        kernel32 = _a_job_kernel32()

        with _a_job(kernel32, A_PROCESS) as job:
            job.end_all()

        assert kernel32.TerminateJobObject.calls == [(WIDE_HANDLE, 1)]
        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]

    def test_ending_all_returns_only_once_every_process_in_it_has_ended(self):
        kernel32 = _a_job_kernel32(holding=(0x101, 0x102))

        with _a_job(kernel32, A_PROCESS) as job:
            job.end_all()

        ((count, waited_on, every_one, _within),) = kernel32.WaitForMultipleObjects.calls
        assert kernel32.log == ["TerminateJobObject", "WaitForMultipleObjects"]
        assert (list(waited_on[:count]), every_one) == ([_opened(0x101), _opened(0x102)], True)
        assert {(_opened(0x101),), (_opened(0x102),)} <= set(kernel32.CloseHandle.calls)

    def test_a_process_number_that_has_left_it_since_it_was_listed_is_not_waited_on(self):
        kernel32 = _a_job_kernel32(holding=(0x101, 0x102), left_since=(0x101,))

        with _a_job(kernel32, A_PROCESS) as job:
            job.end_all()

        ((count, waited_on, _every_one, _within),) = kernel32.WaitForMultipleObjects.calls
        assert list(waited_on[:count]) == [_opened(0x102)]
        assert (_opened(0x101),) in kernel32.CloseHandle.calls

    def test_a_job_windows_will_not_make_is_a_refusal(self):
        kernel32 = _a_job_kernel32(job=0)

        with pytest.raises(OSError, match="CreateJobObjectW"):
            _a_job(kernel32, A_PROCESS)

        assert kernel32.AssignProcessToJobObject.calls == []

    def test_a_job_the_process_will_not_go_into_is_let_go_rather_than_leaked(self):
        kernel32 = _a_job_kernel32(assigned=0)

        with pytest.raises(OSError, match="AssignProcessToJobObject"):
            _a_job(kernel32, A_PROCESS)

        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]

    def test_a_refusal_names_the_reason_windows_gave_for_it(self):
        kernel32 = _a_job_kernel32(assigned=0)

        with pytest.raises(OSError, match=f"AssignProcessToJobObject failed: Win32 error {ERROR_ACCESS_DENIED}$"):
            _a_job(kernel32, A_PROCESS)

    def test_a_job_windows_will_not_limit_is_let_go_before_anything_goes_into_it(self):
        kernel32 = _a_job_kernel32(limited=0)

        with pytest.raises(OSError, match="SetInformationJobObject"):
            _a_job(kernel32, A_PROCESS, processes_end_with_it=True)

        assert kernel32.AssignProcessToJobObject.calls == []
        assert kernel32.CloseHandle.calls == [(WIDE_HANDLE,)]

    def test_a_job_windows_will_not_let_go_of_its_processes_says_so(self):
        kernel32 = _a_job_kernel32()
        job = _a_job(kernel32, A_PROCESS, processes_end_with_it=True)
        kernel32.SetInformationJobObject.result = 0

        with pytest.raises(OSError, match="SetInformationJobObject"):
            job.let_its_processes_outlive_it()


def _this_process_s_kernel32(*, job_spent: tuple[int, int] | None, own_kernel: int = 0,
                             own_user: int = 0) -> _FakeDll:
    asked_of: list = []

    def query(*asked):
        asked_of.append(asked[0])
        if job_spent is None:
            return 0
        asked[2]._obj.user, asked[2]._obj.kernel = job_spent
        return 1

    def times(*asked):
        if asked[0] == THIS_PROCESS:
            for filetime, ticks in ((asked[3]._obj, own_kernel), (asked[4]._obj, own_user)):
                filetime.dwLowDateTime, filetime.dwHighDateTime = ticks & 0xFFFF_FFFF, ticks >> 32
        return 1

    return _FakeDll(asked_of=asked_of, QueryInformationJobObject=query, GetProcessTimes=times,
                    GetCurrentProcess=_FakeFunction(THIS_PROCESS))


class TestAJobEndingWithThisProcess:
    def test_given_no_process_it_holds_this_one(self):
        kernel32 = _a_job_kernel32()

        a_job_ending_with_this_process(kernel32=lambda: kernel32)

        assert kernel32.AssignProcessToJobObject.calls == [(WIDE_HANDLE, THIS_PROCESS)]


class TestTheBusySecondsOfTheJobThisProcessRunsIn:
    def test_they_are_asked_of_the_job_this_process_runs_in(self):
        kernel32 = _this_process_s_kernel32(job_spent=(20_000_000, 5_000_000))

        assert busy_seconds_of_the_job_this_process_runs_in(kernel32=lambda: kernel32) == 2.5
        assert kernel32.asked_of == [None]

    def test_outside_a_job_they_are_this_process_s_own(self):
        kernel32 = _this_process_s_kernel32(job_spent=None, own_kernel=15_000_000, own_user=5 << 32)

        assert busy_seconds_of_the_job_this_process_runs_in(kernel32=lambda: kernel32) \
            == pytest.approx(1.5 + (5 << 32) / 10_000_000)


def _running(script: str) -> subprocess.Popen:
    return subprocess.Popen([sys._base_executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, creationflags=subprocess.CREATE_NO_WINDOW)


def _go_on(child: subprocess.Popen) -> None:
    child.stdin.write("go on\n")
    child.stdin.flush()


_WAITS_TO_BE_TOLD = "import sys; sys.stdin.readline()"
_SAYS_IT_IS_STILL_THERE_WHEN_TOLD = "import sys; sys.stdin.readline(); print('still here', flush=True)"

_STARTS_ONE_THAT_BREAKS_AWAY = """
import subprocess, sys
sys.stdin.readline()
print(subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline()"], stdin=sys.stdin,
                       creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NO_WINDOW).pid,
      flush=True)
sys.stdin.readline()
"""

_RAISES_ITSELF_AND_SAYS_WHERE_IT_ENDED_UP = """
import ctypes, subprocess, sys
sys.stdin.readline()
kernel32 = ctypes.WinDLL("kernel32")
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
kernel32.GetPriorityClass.argtypes = [ctypes.c_void_p]
kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
print(kernel32.GetPriorityClass(kernel32.GetCurrentProcess()), flush=True)
"""

_HOLDS_ITSELF_AND_LEAVES_ONE_RUNNING = """
import subprocess, sys
from app_support.win32 import a_job_ending_with_this_process
a_job_ending_with_this_process()
print(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                       creationflags=subprocess.CREATE_NO_WINDOW).pid, flush=True)
sys.stdin.readline()
"""

_SPINS_FOR_A_THIRD_OF_A_SECOND = """
import sys, time
sys.stdin.readline()
started = time.process_time()
while time.process_time() - started < 0.3:
    pass
"""


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="a job object: only Windows can say")
class TestAJobObjectOnWindows:
    def test_letting_go_of_a_job_its_processes_end_with_ends_them(self):
        with _running(_WAITS_TO_BE_TOLD) as child:
            with JobObject(int(child._handle), processes_end_with_it=True):
                pass

            assert eventually(lambda: child.poll() is not None, within_s=10)

    def test_a_job_told_to_let_its_processes_outlive_it_leaves_them_running_when_let_go(self):
        with _running(_SAYS_IT_IS_STILL_THERE_WHEN_TOLD) as child:
            with JobObject(int(child._handle), processes_end_with_it=True) as job:
                job.let_its_processes_outlive_it()

            _go_on(child)
            assert child.stdout.readline() == "still here\n"

    def test_a_process_that_breaks_away_from_a_job_that_lets_it_outlives_the_job(self):
        with _running(_STARTS_ONE_THAT_BREAKS_AWAY) as child:
            with JobObject(int(child._handle), processes_end_with_it=True, processes_may_break_away=True):
                _go_on(child)
                broke_away = int(child.stdout.readline())

            assert eventually(lambda: child.poll() is not None, within_s=10)
            assert process_started(broke_away) is not None

    def test_a_process_in_a_job_held_to_a_priority_class_cannot_raise_itself_out_of_it(self):
        with (_running(_RAISES_ITSELF_AND_SAYS_WHERE_IT_ENDED_UP) as child,
              JobObject(int(child._handle), priority_class=subprocess.BELOW_NORMAL_PRIORITY_CLASS)):
            _go_on(child)

            assert int(child.stdout.readline()) == subprocess.BELOW_NORMAL_PRIORITY_CLASS

    def test_what_a_process_in_a_job_ending_with_it_leaves_running_ends_with_it(self):
        with _running(_HOLDS_ITSELF_AND_LEAVES_ONE_RUNNING) as holder:
            left = int(holder.stdout.readline())
            assert process_started(left) is not None

            holder.stdin.close()

        assert eventually(lambda: process_started(left) is None, within_s=10)

    def test_a_job_counts_the_processor_time_its_processes_spent(self):
        with _running(_SPINS_FOR_A_THIRD_OF_A_SECOND) as worker, JobObject(int(worker._handle)) as job:
            worker.communicate("spin\n", timeout=120)

            assert job.busy_seconds() >= 0.25


def _did_not_come_up(_title: str, _message: str, **_how) -> bool:
    return False


class TestShowErrorPopup:
    def test_the_window_with_a_copy_button_comes_up_in_place_of_the_plain_one(self):
        user32 = _FakeDll(MessageBoxW=_FakeFunction(1))
        shown = []

        show_error_popup("Example App", "The scene file could not be read.", user32=lambda: user32,
                         copyable=lambda title, message, **_how: shown.append((title, message)) or True)

        assert shown == [("Example App", "The scene file could not be read.")]
        assert user32.MessageBoxW.calls == []

    def test_the_window_with_a_copy_button_wears_the_apps_icon(self):
        user32 = _FakeDll(MessageBoxW=_FakeFunction(1))
        worn = []

        show_error_popup("Example App", "The scene file could not be read.", app_icon=pathlib.Path("C:/example/app.ico"),
                         user32=lambda: user32, copyable=lambda _title, _message, app_icon, **_how: worn.append(app_icon) or True)

        assert worn == [pathlib.Path("C:/example/app.ico")]

    def test_the_window_with_a_copy_button_offers_work_on_this_when_told_how(self):
        user32 = _FakeDll(MessageBoxW=_FakeFunction(1))
        work_on_this = WorkOnThis("Example App", pathlib.Path("C:/made up/example"))
        told = []

        show_error_popup("Example App", "The scene file could not be read.", work_on_this=work_on_this,
                         user32=lambda: user32,
                         copyable=lambda _title, _message, work_on_this, **_how: told.append(work_on_this) or True)

        assert told == [work_on_this]

    def test_the_dialog_comes_up_in_front_of_whatever_is_there(self):
        user32 = _FakeDll(MessageBoxW=_FakeFunction(1))

        show_error_popup("Example App", "The scene file could not be read.",
                         user32=lambda: user32, copyable=_did_not_come_up)

        (_, _, _, flags), = user32.MessageBoxW.calls
        assert flags == MB_OK | MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST

    def test_the_message_goes_in_the_body_and_the_title_on_the_bar(self):
        # Win32 MessageBoxW takes the body first and the caption second.
        user32 = _FakeDll(MessageBoxW=_FakeFunction(1))

        show_error_popup("Example App", "The scene file could not be read.",
                         user32=lambda: user32, copyable=_did_not_come_up)

        (hwnd, body, caption, _), = user32.MessageBoxW.calls
        assert hwnd is None
        assert body == "The scene file could not be read."
        assert caption == "Example App"

    def test_a_dialog_that_will_not_open_is_not_raised_over(self):
        user32 = _FakeDll(MessageBoxW=_FakeFunction(0))

        assert show_error_popup("Example App", "The scene file could not be read.",
                                user32=lambda: user32, copyable=_did_not_come_up) is None


class _Answers(_FakeFunction):
    def __init__(self, *answers: object, name: str = "", log: list | None = None) -> None:
        super().__init__(name=name, log=log)
        self._answers = list(answers)

    def __call__(self, *args):
        super().__call__(*args)
        return self._answers.pop(0)


THIS_THREAD = 7002
FOREGROUND_THREAD = 7001


def _a_desktop(*, foreground_before: int, foreground_after: int, log: list) -> tuple:
    user32 = _FakeDll(
        IsWindow=_FakeFunction(1),
        GetForegroundWindow=_Answers(foreground_before, foreground_after),
        GetWindowThreadProcessId=_FakeFunction(FOREGROUND_THREAD),
        AttachThreadInput=_FakeFunction(1, name="AttachThreadInput", log=log),
        BringWindowToTop=_FakeFunction(1, name="BringWindowToTop", log=log),
        SetForegroundWindow=_FakeFunction(1, name="SetForegroundWindow", log=log),
        SetActiveWindow=_FakeFunction(0, name="SetActiveWindow", log=log),
    )
    kernel32 = _FakeDll(GetCurrentThreadId=_FakeFunction(THIS_THREAD))
    return user32, kernel32


class TestForceForegroundWindow:
    def test_it_borrows_the_foreground_s_input_queue_for_the_activation_and_gives_it_back(self):
        # Windows refuses SetForegroundWindow, silently, to a process that neither
        # owns the foreground nor received the last input.  A thread attached to
        # the foreground thread's input queue is one the rule accepts.
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=111, log=log)

        assert force_foreground_window(
            111, user32=lambda: user32, kernel32=lambda: kernel32) is True

        assert log == ["AttachThreadInput", "BringWindowToTop", "SetForegroundWindow",
                       "AttachThreadInput"]
        assert user32.AttachThreadInput.calls == [
            (FOREGROUND_THREAD, THIS_THREAD, True), (FOREGROUND_THREAD, THIS_THREAD, False)]
        assert user32.SetForegroundWindow.calls == [(111,)]

    def test_a_window_that_is_gone_is_not_brought_forward_and_nothing_is_attached(self):
        # A handle outlives the window it named: closing the window leaves the
        # number, and Windows may hand it to another window later.
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=111, log=log)
        user32.IsWindow.result = 0

        assert force_foreground_window(
            111, user32=lambda: user32, kernel32=lambda: kernel32) is False

        assert log == []

    def test_with_nothing_in_front_the_window_s_own_queue_takes_the_activation(self):
        # Win32: with no foreground window there is no queue to borrow, and SetForegroundWindow alone delivers no WM_ACTIVATE.
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=0, foreground_after=0, log=log)
        window_thread = 7003

        class _OwnerOf(_FakeFunction):
            def __call__(self, hwnd, _pid):
                super().__call__(hwnd, _pid)
                return {111: window_thread}[hwnd]

        user32.GetWindowThreadProcessId = _OwnerOf()

        force_foreground_window(111, user32=lambda: user32, kernel32=lambda: kernel32)

        assert log == ["AttachThreadInput", "BringWindowToTop", "SetForegroundWindow",
                       "SetActiveWindow", "AttachThreadInput"]
        assert user32.AttachThreadInput.calls == [
            (window_thread, THIS_THREAD, True), (window_thread, THIS_THREAD, False)]
        assert user32.SetActiveWindow.calls == [(111,)]

    def test_a_queue_this_thread_already_reads_is_not_attached_to_itself(self):
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=111, log=log)
        user32.GetWindowThreadProcessId.result = THIS_THREAD

        assert force_foreground_window(
            111, user32=lambda: user32, kernel32=lambda: kernel32) is True

        assert user32.AttachThreadInput.calls == []

    def test_it_says_when_the_window_did_not_end_up_in_front(self):
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=999, log=log)

        assert force_foreground_window(
            111, user32=lambda: user32, kernel32=lambda: kernel32) is False

    def test_the_queues_are_parted_even_when_the_activation_fails(self):
        # Win32: threads left attached share one input state for good.
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=111, log=log)

        class _Refused(_FakeFunction):
            def __call__(self, *args):
                super().__call__(*args)
                raise OSError("refused")

        user32.SetForegroundWindow = _Refused()

        with pytest.raises(OSError, match="refused"):
            force_foreground_window(111, user32=lambda: user32, kernel32=lambda: kernel32)

        assert user32.AttachThreadInput.calls[-1] == (FOREGROUND_THREAD, THIS_THREAD, False)

    def test_a_handle_is_passed_and_read_as_a_handle(self):
        log: list = []
        user32, kernel32 = _a_desktop(foreground_before=999, foreground_after=111, log=log)

        force_foreground_window(111, user32=lambda: user32, kernel32=lambda: kernel32)

        assert user32.GetForegroundWindow.restype is ctypes.wintypes.HWND
        assert user32.SetForegroundWindow.argtypes == [ctypes.wintypes.HWND]
        assert user32.BringWindowToTop.argtypes == [ctypes.wintypes.HWND]


class TestWindowExists:
    def test_zero_is_never_a_window_and_windows_is_not_asked(self):
        is_window = _FakeFunction(1)

        assert window_exists(0, user32=lambda: _FakeDll(IsWindow=is_window)) is False

        assert is_window.calls == []

    @pytest.mark.parametrize(("answer", "exists"), [(0, False), (1, True)])
    def test_it_answers_what_windows_says(self, answer, exists):
        user32 = _FakeDll(IsWindow=_FakeFunction(answer))

        assert window_exists(4321, user32=lambda: user32) is exists


class _LastInputAt(_FakeFunction):
    def __init__(self, tick: int, *, answer: int = 1) -> None:
        super().__init__(answer)
        self._tick = tick

    def __call__(self, info):
        super().__call__(info)
        info.contents.dwTime = self._tick
        return self.result


def _a_session(*, last_input_tick: int, now_tick: int, answer: int = 1) -> tuple:
    user32 = _FakeDll(GetLastInputInfo=_LastInputAt(last_input_tick, answer=answer))
    kernel32 = _FakeDll(GetTickCount=_FakeFunction(now_tick))
    return user32, kernel32


class TestSecondsSinceTick:
    def test_it_is_the_time_since_windows_stamped_that_tick(self):
        kernel32 = _FakeDll(GetTickCount=_FakeFunction(12_500))

        assert seconds_since_tick(5_000, kernel32=lambda: kernel32) == 7.5

    def test_a_tick_count_that_wrapped_since_the_stamp_still_reads_the_time_between(self):
        kernel32 = _FakeDll(GetTickCount=_FakeFunction(2_000))

        assert seconds_since_tick(2**32 - 1_000, kernel32=lambda: kernel32) == 3.0


class TestSecondsSinceInput:
    def test_it_is_the_time_since_the_mouse_or_keyboard_was_last_touched(self):
        user32, kernel32 = _a_session(last_input_tick=5_000, now_tick=12_500)

        assert seconds_since_input(user32=lambda: user32, kernel32=lambda: kernel32) == 7.5

    def test_windows_is_told_how_big_the_record_it_fills_in_is(self):
        user32, kernel32 = _a_session(last_input_tick=0, now_tick=0)

        seconds_since_input(user32=lambda: user32, kernel32=lambda: kernel32)

        (info,) = user32.GetLastInputInfo.calls[0]
        assert info.contents.cbSize == ctypes.sizeof(info.contents)

    def test_a_refusal_reaches_the_caller(self):
        user32, kernel32 = _a_session(last_input_tick=0, now_tick=0, answer=0)

        with pytest.raises(OSError, match="GetLastInputInfo"):
            seconds_since_input(user32=lambda: user32, kernel32=lambda: kernel32)


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="the input clock: only Windows can say")
def test_the_session_s_own_last_input_is_never_in_the_future():
    assert seconds_since_input() >= 0


class TestNewestEvent:
    @staticmethod
    def _asked(last_error: int = 0, **answers: int) -> str | None:
        given = {"EvtQuery": 7, "EvtNext": 1, "EvtRender": 1, "EvtClose": 1, **answers}
        api = _FakeDll(**{name: _FakeFunction(answer) for name, answer in given.items()})
        return newest_event("Application", "*", wevtapi=lambda: api, last_error=lambda: last_error)

    def test_a_log_holding_no_such_event_has_no_newest_one(self):
        assert self._asked(EvtNext=0, last_error=259) is None

    @pytest.mark.parametrize("refused", ["EvtQuery", "EvtNext", "EvtRender"])
    def test_a_refusal_names_the_call_windows_refused(self, refused):
        with pytest.raises(OSError, match=f"{refused} failed: 5"):
            self._asked(**{refused: 0}, last_error=5)


@pytest.mark.skipif(not hasattr(ctypes, "windll"), reason="Windows' own event log: only Windows keeps one")
def test_the_newest_event_comes_back_as_windows_wrote_it():
    assert "<TimeCreated SystemTime='" in newest_event("System", "*")


class _WindowsKeepingTheWindowInFrontOnTop:
    _IN_FRONT, _OURS = 20, 10

    def __init__(self) -> None:
        self.stack = [self._IN_FRONT, self._OURS]
        self.topmost: set[int] = set()
        self.IsWindow = partial(self._is_window)
        self.GetWindowThreadProcessId = partial(self._owner)
        self.GetWindowLongPtrW = partial(self._extended_style)
        self.GetWindow = partial(self._beside)
        self.SetWindowPos = partial(self._place)

    def _is_window(self, hwnd) -> bool:
        return hwnd in self.stack

    def _owner(self, _hwnd, pid) -> int:
        pid._obj.value = os.getpid()
        return 1

    def _extended_style(self, hwnd, _index) -> int:
        return 0x8 if hwnd in self.topmost else 0

    def _beside(self, hwnd, which) -> int | None:
        place = self.stack.index(hwnd) + (1 if which == 2 else -1)
        return self.stack[place] if 0 <= place < len(self.stack) else None

    def _place(self, hwnd, after, *_rest) -> bool:
        if after == 0:
            return True
        self.topmost = self.topmost | {hwnd} if after == -1 else self.topmost - {hwnd}
        self.stack.remove(hwnd)
        self.stack.insert(0, hwnd)
        return True


class _Stacking:
    def __init__(self, on_its_own_desktop) -> None:
        self.on_its_own_desktop = on_its_own_desktop
        self.user32 = ctypes.WinDLL("user32")
        self.user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.user32.GetWindow.restype = ctypes.c_void_p
        self.user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                             ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        self.user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        self.user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]

    def a_window_shown(self) -> tuple[int, Callable[[], None]]:
        hwnd, destroy = self.on_its_own_desktop(_a_window_never_shown)
        self.on_its_own_desktop(self.user32.ShowWindow, hwnd, 4)
        return hwnd, lambda: self.on_its_own_desktop(destroy)

    def stack_just_above(self, own, beneath) -> bool:
        return self.on_its_own_desktop(stack_just_above, own, beneath)

    def sitting_on(self, hwnd) -> int:
        return self.on_its_own_desktop(self.user32.GetWindow, hwnd, 3) or 0

    def on_top(self, hwnd, topmost: bool) -> None:
        self.on_its_own_desktop(self.user32.SetWindowPos, hwnd, -1 if topmost else -2, 0, 0, 0, 0, 0x0013)

    def topmost(self, hwnd) -> bool:
        return bool(self.on_its_own_desktop(self.user32.GetWindowLongPtrW, hwnd, -20) & 0x8)


@pytest.fixture
def stacking(desktop_of_its_own):
    with desktop_of_its_own.a_thread_on_it() as on_it:
        yield _Stacking(on_it)


@pytest.fixture
def three_windows(stacking):
    made = [stacking.a_window_shown() for _ in range(3)]
    yield [hwnd for hwnd, _ in made]
    for _, destroy in made:
        destroy()


class TestStackJustAbove:
    def test_a_window_lower_down_comes_up_to_sit_directly_on_the_one_beneath(self, stacking, three_windows):
        lowest, middle, _top = three_windows

        assert stacking.stack_just_above(lowest, middle) is True

        assert stacking.sitting_on(middle) == lowest

    def test_a_window_comes_up_onto_the_top_window_without_rising_past_it(self, stacking, three_windows):
        lowest, _middle, top = three_windows

        assert stacking.stack_just_above(lowest, top) is True

        assert stacking.sitting_on(top) == lowest

    def test_it_comes_up_onto_the_window_in_front_which_windows_lets_no_other_program_s_window_past(self):
        windows = _WindowsKeepingTheWindowInFrontOnTop()

        assert stack_just_above(10, 20, user32=lambda: windows) is True

        assert (windows.stack, windows.topmost) == ([10, 20], set())

    def test_over_a_window_kept_on_top_it_is_kept_on_top_too_and_sits_directly_on_it(
            self, stacking, three_windows):
        lowest, middle, _top = three_windows
        stacking.on_top(middle, True)

        assert stacking.stack_just_above(lowest, middle) is True

        assert (stacking.topmost(lowest), stacking.sitting_on(middle)) == (True, lowest)

    def test_over_a_window_no_longer_on_top_it_comes_off_the_top_too(self, stacking, three_windows):
        lowest, middle, _top = three_windows
        stacking.on_top(lowest, True)

        assert stacking.stack_just_above(lowest, middle) is True

        assert (stacking.topmost(lowest), stacking.sitting_on(middle)) == (False, lowest)

    def test_a_window_of_another_program_is_never_moved(self, stacking, three_windows):
        assert stacking.stack_just_above(ctypes.windll.user32.GetDesktopWindow(), three_windows[0]) is False

    def test_nothing_is_moved_onto_a_window_that_is_gone(self, stacking, three_windows):
        assert stacking.stack_just_above(three_windows[0], 0x7FFFFFF0) is False


class TestTheBusySecondsOfAThread:
    def test_a_thread_that_works_has_its_busy_seconds_rise(self):
        done = threading.Event()

        def spin() -> None:
            while not done.is_set():
                sum(range(1000))

        busy = threading.Thread(target=spin, daemon=True)
        busy.start()
        before = busy_seconds_of_thread(busy.native_id)
        while busy_seconds_of_thread(busy.native_id) <= before:
            pass
        done.set()
        busy.join()

    def test_a_thread_that_has_ended_has_none(self):
        gone = threading.Thread(target=lambda: None)
        gone.start()
        gone.join()

        assert busy_seconds_of_thread(gone.native_id) is None
