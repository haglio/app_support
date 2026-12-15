from __future__ import annotations

from app_support.file_size import size_if_still_there


def test_a_file_that_is_gone_has_no_size(tmp_path):
    there = tmp_path / "alpha.mp4"
    there.write_bytes(b"12345")

    assert (size_if_still_there(there), size_if_still_there(tmp_path / "gone.mp4")) == (5, 0)
