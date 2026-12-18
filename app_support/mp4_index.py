from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from app_support import topaz
from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree
from app_support.video_names import partial_path, partial_stem

log = logging.getLogger(__name__)

_REWRITE_TIMEOUT_SECONDS = 3600
_BOXES_LOOKED_AT = 8
_HEADER = 16
_LEAVE_OUT_DATA_STREAMS_LIKE_TIMECODES_THE_MP4_MUXER_REFUSES = ("-map", "-0:d")


def put_the_index_in_front(video: Path, *, run=run_process_tree) -> None:
    if "moof" not in _top_level_boxes(video):
        return
    copy = partial_path(video.parent, partial_stem(video))
    try:
        why_not = _rewrite(video, copy, run)
        if why_not:
            log.warning("Kept %s with its index spread through it: %s", video, why_not)
            return
        copy.replace(video)
    finally:
        copy.unlink(missing_ok=True)


def _rewrite(video: Path, copy: Path, run) -> str:
    try:
        rewrite = run(_rewrite_command(video, copy), text=True, errors="replace",
                      stdin=subprocess.DEVNULL, timeout=_REWRITE_TIMEOUT_SECONDS,
                      **hidden_subprocess_kwargs(creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS))
    except subprocess.TimeoutExpired:
        return f"ffmpeg took longer than {_REWRITE_TIMEOUT_SECONDS} s"
    except OSError as error:
        return f"ffmpeg could not start ({error})"
    if rewrite.returncode != 0:
        return f"ffmpeg exited {rewrite.returncode}: {rewrite.stderr.strip()[-300:]}"
    if not _index_in_front(_top_level_boxes(copy)):
        return "the rewritten copy still has no index in front"
    return ""


def _rewrite_command(video: Path, copy: Path) -> list[str]:
    return [
        topaz.ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(video),
        "-map", "0", *_LEAVE_OUT_DATA_STREAMS_LIKE_TIMECODES_THE_MP4_MUXER_REFUSES,
        "-c", "copy", "-map_metadata", "0",
        "-movflags", f"+faststart+{topaz.MOVFLAGS_THAT_KEEP_TAGS_AND_COLOR}", *topaz.TAGGED_FOR_APPLE_PLAYERS, "-f", "mp4",
        str(copy),
    ]


def _index_in_front(boxes: list[str]) -> bool:
    before_the_frames = boxes[:boxes.index("mdat")] if "mdat" in boxes else boxes
    return "moov" in before_the_frames and "moof" not in boxes


def _top_level_boxes(video: Path) -> list[str]:
    boxes: list[str] = []
    try:
        size_of_video = video.stat().st_size
        with open(video, "rb") as reading:
            at = 0
            while len(boxes) < _BOXES_LOOKED_AT and at < size_of_video:
                reading.seek(at)
                header = reading.read(_HEADER)
                if len(header) < 8:
                    break
                size = int.from_bytes(header[:4], "big")
                if size == 1:
                    size = int.from_bytes(header[8:16], "big")
                if size < 8:
                    break
                boxes.append(header[4:8].decode("latin-1"))
                at += size
    except OSError:
        return []
    return boxes
