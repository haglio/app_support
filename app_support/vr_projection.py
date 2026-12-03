from __future__ import annotations

from enum import StrEnum


class Projection(StrEnum):
    FLAT = "flat"
    EQUIRECT_180_SBS = "equirect_180_sbs"
    FISHEYE_180_SBS = "fisheye_180_sbs"
    FISHEYE_190_SBS = "fisheye_190_sbs"
    MKX200_SBS = "mkx200_sbs"
    FISHEYE_220_SBS = "fisheye_220_sbs"
    FISHEYE_200_STEREOGRAPHIC_SBS = "fisheye_200_stereographic_sbs"
    FISHEYE_200_EQUISOLID_SBS = "fisheye_200_equisolid_sbs"
    RECTILINEAR_SBS = "rectilinear_sbs"
    EQUIRECT_360 = "equirect_360"


OF_VR_VIDEOS: tuple[Projection, ...] = (
    Projection.EQUIRECT_180_SBS,
    Projection.FISHEYE_180_SBS,
    Projection.FISHEYE_200_STEREOGRAPHIC_SBS,
    Projection.FISHEYE_200_EQUISOLID_SBS,
    Projection.RECTILINEAR_SBS,
    Projection.EQUIRECT_360,
    Projection.FISHEYE_190_SBS,
    Projection.MKX200_SBS,
    Projection.FISHEYE_220_SBS,
)

HINTS_IN_A_FILE_NAME: tuple[tuple[str, Projection], ...] = (
    ("mkx200", Projection.MKX200_SBS),
    ("fisheye", Projection.FISHEYE_190_SBS),
    ("rf52", Projection.FISHEYE_190_SBS),
    ("_360", Projection.EQUIRECT_360),
    ("_180", Projection.EQUIRECT_180_SBS),
    ("180_", Projection.EQUIRECT_180_SBS),
)


def named_in(file_name: str) -> Projection | None:
    lowered = file_name.lower()
    return next((projection for hint, projection in HINTS_IN_A_FILE_NAME if hint in lowered), None)


def of_a_vr_video(file_name: str) -> Projection:
    return named_in(file_name) or Projection.EQUIRECT_180_SBS
