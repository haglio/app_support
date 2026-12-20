from __future__ import annotations

import logging
import os
import re
import string
import subprocess
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from app_support import haglio_settings
from app_support.library_layout import GENAUMACHER, LANDSCAPE, ORIGENERATOR
from app_support.subprocess_utils import hidden_subprocess_kwargs, run_process_tree

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    name: str
    version: str
    filter_complex: str
    videoai_tag: str
    keep_audio: bool = False
    frame: tuple[int, int] | None = None
    long_edge: int | None = None
    quality: int = 31


AI_UPSCALE = Settings(
    name="ai_upscale",
    version="v003",
    filter_complex=(
        "tvai_fi=model=apo-8:slowmo=1:fps=60:rdt=0.01:device=0:vram=1:instances=1,"
        "tvai_up=model=gcg-5:scale=4:device=0:vram=1:instances=1"
    ),
    videoai_tag=("Processed using apo-8 for 60 fps interpolation and gcg-5 for 4x upscale, "
                 "keeping the sound"),
    keep_audio=True,
)
AI_UPSCALE_T2V = Settings(
    name="ai_upscale_t2v",
    version="v003",
    filter_complex=(
        "tvai_fi=model=apo-8:slowmo=1:fps=60:rdt=0.01:device=0:vram=1:instances=1,"
        "tvai_up=model=prob-4:scale=4:preblur=0:noise=0.33:details=0.33:"
        "halo=0:blur=0.67:compression=0:estimate=20:device=0:vram=1:instances=1"
    ),
    videoai_tag=("Processed using apo-8 for 60 fps interpolation and prob-4 for 4x upscale, "
                 "keeping the sound (t2v provider)"),
    keep_audio=True,
)
# What the non-AI videos upscaled by hand in Topaz's own window carry in their videoai tags. Where the AI
# settings ask Topaz for vram=1 and instances=1, an unattended encode of hours beside whatever else runs takes
# vram=0.5 and instances=0: slower, and far harder to push the computer out of memory.
NON_AI_UPSCALE = Settings(
    name="non_ai_upscale",
    version="v002",
    filter_complex=(
        "tvai_fi=model=apo-8:slowmo=1:fps=60:rdt=0.01:device=0:vram=0.5:instances=0,"
        "tvai_up=model=iris-2:scale=0:w={width}:h={height}:preblur=0:noise=0:details=0:"
        "halo=0:blur=0:compression=0:estimate=20:blend=1:device=0:vram=0.5:instances=0"
    ),
    videoai_tag=("Processed using apo-8 for 60 fps interpolation and iris-2 in auto mode "
                 "with recover original detail at 100 for upscale toward 4K"),
    keep_audio=True,
    frame=(3840, 2160),
)

# download=0: otherwise Topaz stops to fetch model files it does not need, which on a slow connection has outlasted the stage's run budget.
AI_UPSCALE_ORIGENERATOR = Settings(
    name="ai_upscale_origenerator",
    version="v002",
    filter_complex=(
        "select='not(mod(n,{every}))',fps={kept_fps},"
        "tvai_up=model=rxl-1:scale=4:estimate=20:preblur=-0.4:noise=0:details=0.7:halo=0:"
        "blur=0.8:compression=0.8:blend=0:download=0:device=0:vram=1:instances=1,"
        "tvai_fi=model=apo-8:slowmo=1:fps=60:rdt=0.01:download=0:device=0:vram=1:instances=1"
    ),
    videoai_tag=("Processed using rxl-1 for 4x upscale of the generated frames and apo-8 "
                 "for 60 fps interpolation, keeping the sound"),
    keep_audio=True,
)

GENAU_FLICK_UPSCALE = Settings(
    name="genau_flick_upscale",
    version="v002",
    filter_complex=(
        "tvai_up=model=iris-2:scale=0:w={width}:h={height}:preblur=0:noise=0:details=0:"
        "halo=0:blur=0:compression=0:estimate=20:blend=1:download=0:device=0:vram=1:instances=1,"
        "scale=w={width}:h={height}:flags=lanczos"
    ),
    videoai_tag=("Processed using iris-2 in auto mode with recover original detail at 100 "
                 "for upscale toward a 2560 long edge, keeping every frame"),
    keep_audio=True,
    long_edge=2560,
)

ALL_SETTINGS = (AI_UPSCALE, AI_UPSCALE_T2V, NON_AI_UPSCALE, AI_UPSCALE_ORIGENERATOR, GENAU_FLICK_UPSCALE)

RETIRED_SETTINGS = (
    replace(AI_UPSCALE, version="v001", keep_audio=False, quality=17,
            videoai_tag="Processed using apo-8 for 60 fps interpolation and gcg-5 for 4x upscale"),
    replace(AI_UPSCALE_T2V, version="v001", keep_audio=False, quality=17,
            videoai_tag=("Processed using apo-8 for 60 fps interpolation and prob-4 for 4x "
                         "upscale (t2v provider)")),
    replace(NON_AI_UPSCALE, version="v001", quality=17),
    replace(GENAU_FLICK_UPSCALE, version="v001", quality=17),
    replace(AI_UPSCALE, version="v002", quality=17),
    replace(AI_UPSCALE_T2V, version="v002", quality=17),
    replace(AI_UPSCALE_ORIGENERATOR, version="v001", quality=17),
)

_REWORDED_CLOSING_PARENTHETICAL = re.compile(r"\s*\([^()]*\)\s*$")
_REWORDED_KEEPING_CLAUSE = re.compile(r", keeping .*$")

# Topaz's ffmpeg prints these at its verbose log level only, once the sign-in the Topaz Video app saved for it has
# run out; the last says renewing it failed and Topaz will watermark everything it makes.
_EXPIRED_SIGN_IN_MESSAGES = (
    "Authentication token expired",
    "Authentication Failure",
    "Watermark will be enabled",
)
_SIGN_IN_CHECK_TIMEOUT_SECONDS = 90


def _as_worded_in_any_era(note: str) -> str:
    return _REWORDED_KEEPING_CLAUSE.sub(", keeping", _REWORDED_CLOSING_PARENTHETICAL.sub("", note))


def settings_noted(note: str) -> Settings | None:
    said = _as_worded_in_any_era(note)
    return next((settings for settings in (*ALL_SETTINGS, *RETIRED_SETTINGS)
                 if _as_worded_in_any_era(settings.videoai_tag) == said), None)


def framed(settings: Settings, geometry: str, video_fps: Fraction | None = None,
           generated_fps: Fraction | None = None,
           video_size: tuple[int, int] | None = None) -> Settings:
    every = _generated_frame_spacing(video_fps, generated_fps)
    settled = {"every": every, "kept_fps": video_fps / every if video_fps else "source_fps"}
    if settings.frame is not None:
        long_edge, short_edge = settings.frame
        settled["width"], settled["height"] = ((long_edge, short_edge)
                                               if geometry == LANDSCAPE
                                               else (short_edge, long_edge))
    if settings.long_edge is not None and video_size is not None:
        settled["width"], settled["height"] = _grown_to_the_long_edge(video_size, settings.long_edge)
    return replace(settings, filter_complex=settings.filter_complex.format_map(_Unsettled(settled)))


class _Unsettled(dict):
    def __missing__(self, name: str) -> str:
        return f"{{{name}}}"


def _grown_to_the_long_edge(size: tuple[int, int], long_edge: int) -> tuple[int, int]:
    width, height = size
    growth = max(Fraction(long_edge, max(width, height)), Fraction(1))
    return _even(width * growth), _even(height * growth)


def _even(length: Fraction) -> int:
    return int(length) // 2 * 2


def _generated_frame_spacing(video_fps: Fraction | None, generated_fps: Fraction | None) -> int:
    multiple = video_fps / generated_fps if video_fps and generated_fps else Fraction(1)
    return multiple.numerator if multiple.denominator == 1 else 1


def environment() -> dict:
    return {
        **os.environ,
        "TVAI_MODEL_DIR": str(model_folder()),
        "TVAI_MODEL_DATA_DIR": str(model_folder()),
    }


TAGGED_FOR_APPLE_PLAYERS = ("-tag:v", "hvc1")
MOVFLAGS_THAT_KEEP_TAGS_AND_COLOR = "use_metadata_tags+write_colr"


def command(in_file: Path, out_file: Path, settings: Settings) -> list[str]:
    left = [name for _, name, _, _ in string.Formatter().parse(settings.filter_complex) if name]
    if left:
        raise ValueError(f"{settings.name} still names {', '.join(left)}: "
                         "turn it to the video with framed()")
    audio_args = ["-c:a", "aac", "-b:a", "192k"] if settings.keep_audio else ["-an"]
    return [
        ffmpeg(),
        "-hide_banner", "-nostdin", "-y",
        "-strict", "2",
        "-hwaccel", "cuda",
        "-i", str(in_file),
        "-sws_flags", "spline+accurate_rnd+full_chroma_int",
        "-filter_complex", settings.filter_complex,
        "-c:v", "hevc_nvenc",
        "-profile:v", "main",
        "-pix_fmt", "yuv420p",
        "-b_ref_mode", "disabled",
        *TAGGED_FOR_APPLE_PLAYERS,
        "-g", "30",
        "-preset", "p7",
        "-tune", "hq",
        "-rc", "constqp",
        "-qp", str(settings.quality),
        "-rc-lookahead", "20",
        "-spatial_aq", "1",
        "-aq-strength", "15",
        "-b:v", "0",
        *audio_args,
        "-map_metadata", "0",
        "-map_metadata:s:v", "0:s:v",
        "-fps_mode:v", "cfr",
        "-movflags", f"frag_keyframe+empty_moov+delay_moov+{MOVFLAGS_THAT_KEEP_TAGS_AND_COLOR}",
        "-bf", "0",
        "-metadata", f"videoai={settings.videoai_tag}",
        "-f", "mp4",
        str(out_file),
    ]


def sign_in_expired() -> bool:
    try:
        check = run_process_tree(_sign_in_check_command(), env=environment(), text=True, errors="replace",
                                 timeout=_SIGN_IN_CHECK_TIMEOUT_SECONDS, **hidden_subprocess_kwargs())
    except (OSError, subprocess.TimeoutExpired):
        log.warning("Could not ask Topaz whether its sign-in has expired.", exc_info=True)
        return False
    return any(message in check.stderr for message in _EXPIRED_SIGN_IN_MESSAGES)


# At the verbose log level Topaz's ffmpeg crashes a few seconds into a real encode, so the sign-in check is a clip of its own.
def _sign_in_check_command() -> list[str]:
    return [
        ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "verbose",
        "-f", "lavfi", "-i", "color=c=gray:s=576x384:r=30:d=0.2",
        "-vf", "tvai_up=model=iris-2:scale=2:device=0:vram=0.5:instances=0",
        "-f", "null", "-",
    ]


# Only Topaz Video's own ffmpeg build has the tvai_* filters, and the Topaz installer puts its models in a different tree from it.
_INSTALLED_TOPAZ_FFMPEG = r"C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe"
_INSTALLED_TOPAZ_MODELS = r"C:\ProgramData\Topaz Labs LLC\Topaz Video\models"


def ffmpeg() -> str:
    return str(Path(haglio_settings.optional("topaz_ffmpeg") or _INSTALLED_TOPAZ_FFMPEG))


def model_folder() -> Path:
    return Path(haglio_settings.optional("topaz_models") or _INSTALLED_TOPAZ_MODELS)


def settings_for(geometry: str, made_by: str, *, made_from_words_alone: bool = False,
                 video_size: tuple[int, int] | None = None, video_fps: Fraction | None = None,
                 generated_fps: Fraction | None = None) -> Settings:
    if made_by == GENAUMACHER:
        return framed(GENAU_FLICK_UPSCALE, geometry, video_size=video_size)
    if made_by == ORIGENERATOR:
        return framed(AI_UPSCALE_ORIGENERATOR, geometry, video_fps=video_fps, generated_fps=generated_fps)
    return AI_UPSCALE_T2V if made_from_words_alone else AI_UPSCALE
