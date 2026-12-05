from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from app_support import video_probe

PROBE_POINTS = (0.2, 0.5, 0.8)
PROBE_SECONDS = 4.0
FRAMES_MEASURED_PER_SECOND = 2

BLACK_AT_MOST = 24

PICTURE_AT_LEAST = 0.5

Corners = tuple[int, int, int, int]


class Picture(NamedTuple):
    width: int
    height: int
    left: int
    upper: int

    @property
    def as_mpv_crop(self) -> str:
        return f"{self.width}x{self.height}+{self.left}+{self.upper}"

    @property
    def as_ffmpeg_crop(self) -> str:
        return f"crop={self.width}:{self.height}:{self.left}:{self.upper}"


def lit_corners(frames: Iterable[bytes], width: int, height: int) -> Corners | None:
    brightest = None
    for frame in frames:
        if len(frame) != height + width:
            continue
        brightest = frame if brightest is None else bytes(map(max, brightest, frame))
    if brightest is None:
        return None
    lit_rows = [at for at, level in enumerate(brightest[:height]) if level > BLACK_AT_MOST]
    lit_columns = [at for at, level in enumerate(brightest[height:]) if level > BLACK_AT_MOST]
    if not lit_rows or not lit_columns:
        return None
    return lit_columns[0], lit_rows[0], lit_columns[-1] + 1, lit_rows[-1] + 1


def picture_inside(measured: Iterable[Corners | None], width: int, height: int) -> Picture | None:
    corners = [corner for corner in measured if corner is not None]
    if not corners:
        return None
    left = min(corner[0] for corner in corners)
    upper = min(corner[1] for corner in corners)
    right = max(corner[2] for corner in corners)
    lower = max(corner[3] for corner in corners)

    left, upper, picture_width, picture_height = _even_for_ffmpegs_crop(left, upper, right, lower, width, height)

    if picture_width >= width and picture_height >= height:
        return None
    if picture_width < width * PICTURE_AT_LEAST or picture_height < height * PICTURE_AT_LEAST:
        return None
    return Picture(picture_width, picture_height, left, upper)


def _even_for_ffmpegs_crop(left: int, upper: int, right: int, lower: int,
                           width: int, height: int) -> tuple[int, int, int, int]:
    left, upper = max(0, left - left % 2), max(0, upper - upper % 2)
    picture_width = min(width - left, right - left + right % 2)
    picture_height = min(height - upper, lower - upper + lower % 2)
    return left, upper, picture_width - picture_width % 2, picture_height - picture_height % 2


def picture_of(video: Path) -> Picture | None:
    geometry, seconds = video_probe.geometry(video), video_probe.duration_seconds(video)
    if geometry is None or seconds is None or geometry.rotation % 360:
        return None
    return picture_inside([_measure(video, seconds * point, geometry.width, geometry.height) for point in PROBE_POINTS],
                          geometry.width, geometry.height)


def _measure(video: Path, at: float, width: int, height: int) -> Corners | None:
    each_frame_as_its_rows_then_its_columns = (
        f"fps={FRAMES_MEASURED_PER_SECOND},format=gray,split[a][b];"
        f"[a]scale=1:{height}:flags=area,transpose=1[rows];"
        f"[b]scale={width}:1:flags=area[columns];[rows][columns]hstack")
    said = video_probe.run_behind_him([
        "ffmpeg", "-nostats", "-v", "error", "-ss", f"{at:.3f}", "-t", str(PROBE_SECONDS), "-i", str(video),
        "-an", "-filter_complex", each_frame_as_its_rows_then_its_columns, "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    line = height + width
    return lit_corners((said[start:start + line] for start in range(0, len(said), line)), width, height)
