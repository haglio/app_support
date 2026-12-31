from __future__ import annotations

from app_support import safety_mode


def test_safety_modes_record_is_in_the_haglio_folder_every_app_reads(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert safety_mode.record_file() == tmp_path / ".haglio" / "safety_mode.json"
