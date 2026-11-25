from __future__ import annotations

import ctypes


def _a_window_never_shown(*, ex_style: int = 0, owner: int | None = None):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [
        ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    hwnd = user32.CreateWindowExW(ex_style, "STATIC", "Example", 0, 0, 0, 1, 1,
                                  owner, None, None, None)
    assert hwnd, ctypes.get_last_error()
    return hwnd, lambda: user32.DestroyWindow(hwnd)
