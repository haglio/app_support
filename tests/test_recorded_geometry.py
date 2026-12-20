from __future__ import annotations

import pytest

from app_support.recorded_geometry import RECORDED_GEOMETRY, geometry_entries, geometry_recorded_in


def test_a_records_geometry_is_read_under_the_word_geometry():
    assert geometry_recorded_in({"video": {RECORDED_GEOMETRY: "portrait"}}) == "portrait"


@pytest.mark.parametrize("record", [{}, {"video": None}, {"video": {}},
                                    {"video": {"geometry": "diagonal"}}, {"video": {"geometry": None}}])
def test_a_record_naming_no_geometry_has_none(record):
    assert geometry_recorded_in(record) == ""


def test_a_geometry_is_written_under_the_word_geometry_alone():
    assert geometry_entries("portrait") == {"geometry": "portrait"}
