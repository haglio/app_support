from pathlib import Path

from app_support.flick_folder import (
    ai_flicks_in,
    audio_in,
    flat_flicks_in,
    flicks_folder_in,
    non_ai_flicks_in,
    trash_folder_beside,
    trash_folder_in,
    vr_flicks_in,
)


def test_the_trash_folder_sits_beside_the_flicks_folder():
    assert trash_folder_beside(Path("C:/videos/genau/flicks")) == Path("C:/videos/genau/trash")


def test_the_trash_folder_is_in_genaus_folder_whether_or_not_its_flicks_are_found():
    assert trash_folder_in(Path("C:/videos/genau")) == Path("C:/videos/genau/trash")


def test_genaus_audio_is_in_genaus_folder_beside_its_flicks():
    assert audio_in(Path("C:/videos/genau")) == Path("C:/videos/genau/audio")


def test_the_flicks_folder_forks_into_the_2d_flicks_and_the_vr_flicks():
    flicks = Path("C:/videos/genau/flicks")

    assert (flat_flicks_in(flicks), vr_flicks_in(flicks)) == (flicks / "2D", flicks / "VR")


def test_the_2d_flicks_fork_into_the_ai_flicks_and_the_ones_genaumacher_cuts():
    flicks = Path("C:/videos/genau/flicks")

    assert (ai_flicks_in(flicks), non_ai_flicks_in(flicks)) == (flicks / "2D" / "AI", flicks / "2D" / "non_AI")


def _genau_holding_flicks_in(root: Path, name: str) -> Path:
    flicks = root / "genau" / name
    trash = trash_folder_beside(flicks)
    for folder in (root / "genau" / "audio", ai_flicks_in(flicks), vr_flicks_in(flicks),
                   flat_flicks_in(trash), vr_flicks_in(trash)):
        folder.mkdir(parents=True)
    return root / "genau"


def test_finds_the_flicks_by_the_layout_of_their_folder_whatever_it_is_called_since_no_tracked_file_may_spell_it(tmp_path):
    assert flicks_folder_in(_genau_holding_flicks_in(tmp_path / "a", "clips")) == tmp_path / "a" / "genau" / "clips"
    assert flicks_folder_in(_genau_holding_flicks_in(tmp_path / "b", "flicks")) == tmp_path / "b" / "genau" / "flicks"


def test_finds_no_flicks_where_genau_has_no_folder_yet(tmp_path):
    assert flicks_folder_in(tmp_path / "genau") is None


def test_finds_no_flicks_where_two_folders_have_their_layout(tmp_path):
    genau = _genau_holding_flicks_in(tmp_path, "clips")
    flat_flicks_in(genau / "flicks").mkdir(parents=True)

    assert flicks_folder_in(genau) is None


def test_the_trash_folder_is_never_taken_for_the_flicks(tmp_path):
    trash = trash_folder_beside(tmp_path / "genau" / "flicks")
    flat_flicks_in(trash).mkdir(parents=True)

    assert flicks_folder_in(tmp_path / "genau") is None


