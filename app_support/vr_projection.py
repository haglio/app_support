from __future__ import annotations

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

OF_VR_VIDEOS: tuple[str, ...] = (
    EQUIRECT_180_SBS,
    FISHEYE_180_SBS,
    FISHEYE_200_STEREOGRAPHIC_SBS,
    FISHEYE_200_EQUISOLID_SBS,
    RECTILINEAR_SBS,
    EQUIRECT_360,
    FISHEYE_190_SBS,
    MKX200_SBS,
    FISHEYE_220_SBS,
)

_HINTS_IN_A_FILE_NAME: tuple[tuple[str, str], ...] = (
    ("mkx200", MKX200_SBS),
    ("fisheye", FISHEYE_190_SBS),
    ("rf52", FISHEYE_190_SBS),
    ("_360", EQUIRECT_360),
    ("_180", EQUIRECT_180_SBS),
    ("180_", EQUIRECT_180_SBS),
)


def named_in(file_name: str) -> str | None:
    lowered = file_name.lower()
    return next((projection for hint, projection in _HINTS_IN_A_FILE_NAME if hint in lowered), None)


def of_a_vr_video(file_name: str) -> str:
    return named_in(file_name) or EQUIRECT_180_SBS
