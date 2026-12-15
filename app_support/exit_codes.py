from __future__ import annotations

_ENDINGS = {
    1: "the code pytest-timeout ends a worker with after reporting the timeout, and the one "
       "another program's TerminateProcess or taskkill gives it",
    0xC0000005: "an access violation",
    0xC0000017: "no memory left to give it",
    0xC00000FD: "a stack overflow",
    0xC000012D: "the computer's commit limit reached",
    0xC0000374: "a corrupted heap",
    0xC0000409: "a fail-fast: the C runtime's abort ends a program this way, and with it Qt's qFatal "
                "and a C++ exception nothing caught, running out of memory among them",
}

_LARGEST_WRITTEN_PLAIN = 255


def exit_code_said(code: int) -> str:
    code &= 0xFFFFFFFF
    said = f"exit code {code if code <= _LARGEST_WRITTEN_PLAIN else hex(code).upper().replace('X', 'x')}"
    return f"{said}, {_ENDINGS[code]}" if code in _ENDINGS else said
