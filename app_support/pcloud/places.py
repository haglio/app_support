from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from app_support.mirrored_tree import below_folder, folder_text, relative_under

LONG_PATH_PREFIX = "\\\\?\\"


def where_pcloud_drive_shows_pcloud() -> tuple[Path, ...]:
    return Path("P:/"), Path.home() / "pCloud Drive"


def on_one_of(folder: Path, drives: Sequence[Path]) -> bool:
    return any(relative_under(folder, drive, ask_the_disk=False) is not None for drive in drives)


def where_its_links_lead(folder: Path, *, stop_at: Sequence[Path]) -> Path:
    if on_one_of(folder, stop_at):
        return folder
    for place in reversed((folder, *folder.parents)):
        if _is_a_link(place):
            target = Path(os.readlink(place).removeprefix(LONG_PATH_PREFIX))
            return where_its_links_lead(target / folder.relative_to(place), stop_at=stop_at)
    return folder


def folders_linked_inside(folder: Path) -> list[Path]:
    linked: list[Path] = []
    for parent, folders, _files in os.walk(folder):
        links = {name for name in folders if _is_a_link(Path(parent, name))}
        linked += [Path(parent, name) for name in sorted(links)]
        folders[:] = sorted(set(folders) - links)
    return linked


def on_the_pcloud_drive(folder: Path, drives: Sequence[Path], *,
                        leads_to: Callable[..., Path] = where_its_links_lead) -> list[Path]:
    def leads_there(place: Path) -> bool:
        return on_one_of(leads_to(place, stop_at=drives), drives)

    return [folder] if leads_there(folder) else [link for link in folders_linked_inside(folder) if leads_there(link)]


def _is_a_link(place: Path) -> bool:
    return os.path.isjunction(place) or os.path.islink(place)


def library_in_pcloud(root: Path, *, pcloud_drives: Sequence[Path] | None = None) -> str:
    for drive in where_pcloud_drive_shows_pcloud() if pcloud_drives is None else pcloud_drives:
        inside = relative_under(root, drive, ask_the_disk=False)
        if inside is not None:
            return "/" + "/".join(inside.parts)
    return "/" + "/".join(root.parts[1:])


def folders_kept_in_pcloud(library_root: Path) -> dict[str, str]:
    return {str(library_root): library_in_pcloud(library_root),
            **{str(drive): "/" for drive in where_pcloud_drive_shows_pcloud()}}


class CloudPlaces:
    def __init__(self, folders: Mapping[Path | str, str]) -> None:
        self._folders = [(Path(local), cloud.rstrip("/")) for local, cloud in folders.items()]
        self._looked_for_in = [(folder_text(local), cloud) for local, cloud in self._folders]

    def cloud_path_of(self, path: Path) -> str | None:
        spelled = folder_text(path)
        for folder, cloud in self._looked_for_in:
            below = below_folder(spelled, folder)
            if below is not None:
                return "/".join([cloud, *below.split(os.sep)]) if below else cloud
        return None

    def local_path_of(self, cloud_path: str) -> Path | None:
        for local, cloud in sorted(self._folders, key=lambda folder: len(folder[1]), reverse=True):
            if cloud_path.startswith(cloud + "/"):
                return local.joinpath(*cloud_path[len(cloud) + 1:].split("/"))
        return None
