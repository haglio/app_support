from __future__ import annotations

import os

from app_support.file_stamp import stamp_of


def test_a_file_is_stamped_with_its_size_and_modified_time_and_a_gone_one_with_none(tmp_path):
    there = tmp_path / "alpha.mp4"
    there.write_bytes(b"12345")
    os.utime(there, ns=(7_000_000_000, 9_000_000_000))

    assert (stamp_of(there), stamp_of(tmp_path / "gone.mp4")) == ([5, 9_000_000_000], None)


def test_a_file_windows_will_not_open_is_stamped_from_its_folders_listing(tmp_path, monkeypatch):
    there = tmp_path / "alpha.mp4"
    there.write_bytes(b"12345")
    os.utime(there, ns=(7_000_000_000, 9_000_000_000))

    def never_opened(*_args, **_kwargs):
        raise AssertionError("asking Windows to open a file a stalled drive holds waits forever")

    monkeypatch.setattr(os, "stat", never_opened)
    monkeypatch.setattr(type(there), "stat", never_opened)

    assert stamp_of(there) == [5, 9_000_000_000]
