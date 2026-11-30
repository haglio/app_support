from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from app_support.pcloud.api import PCloud, PCloudRefused, read_exact_span
from app_support.pcloud.places import library_in_pcloud
from app_support.pcloud.sign_in import signed_in_pcloud
from app_support.sanitize.guard import ListUnreadable


def the_lists_text(library: Path, where: str) -> str | None:
    try:
        pcloud = signed_in_pcloud()
    except (ValueError, KeyError) as garbled:
        raise ListUnreadable(f"this computer's pCloud login cannot be read ({type(garbled).__name__})") from None
    if pcloud is None:
        return None
    kept = Path.home() / ".haglio" / "blocklist.txt"
    try:
        return _read_from_pcloud(pcloud, f"{library_in_pcloud(library)}/{where}", kept)
    except PCloudRefused as refused:
        if refused.needs_signing_in:
            raise ListUnreadable(f"pCloud refused this computer's login, so it has to sign in to pCloud again "
                                 f"({refused})") from refused
        raise ListUnreadable(f"pCloud refused to hand over the blocklist ({refused})") from refused
    except OSError as unreachable:
        if kept.is_file():
            return kept.read_text(encoding="utf-8")
        raise ListUnreadable(f"pCloud cannot be reached, and this computer has kept no copy of the blocklist "
                             f"({unreachable})") from unreachable


def _read_from_pcloud(pcloud: PCloud, cloud_path: str, kept: Path) -> str:
    folder, _, name = cloud_path.rpartition("/")
    found = pcloud.list_folder(folder).get(name)
    if found is None:
        raise ListUnreadable(f"pCloud holds no blocklist at {cloud_path}")
    version = f"# pCloud's version of this list: {found.hash}\n"
    held = kept.read_text(encoding="utf-8") if kept.is_file() else ""
    if held.startswith(version):
        return held
    try:
        text = version + read_exact_span(pcloud.file_link(found.fileid).url, 0, found.size).decode("utf-8")
    except (OSError, UnicodeDecodeError) as failed:
        raise ListUnreadable(f"pCloud holds a version of the blocklist this computer has not kept, and it could not "
                             f"be read whole ({type(failed).__name__})") from None
    keep(kept, text)
    return text


def keep(kept: Path, text: str, *, replace: Callable[[Path, Path], None] = os.replace) -> None:
    partial = kept.with_name(f"{kept.name}.{os.getpid()}.partial")
    try:
        kept.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(text, encoding="utf-8")
        replace(partial, kept)
    except OSError:
        partial.unlink(missing_ok=True)
