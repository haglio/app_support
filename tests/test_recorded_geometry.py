from __future__ import annotations

import pytest

from app_support.recorded_geometry import RECORDED_GEOMETRY, geometry_recorded_in


@pytest.mark.parametrize("key", ["geometry", "orientation"])
def test_a_records_geometry_is_read_under_either_word_it_was_saved_by(key):
    assert geometry_recorded_in({"video": {key: "portrait"}}) == "portrait"


def test_the_word_records_are_saved_by_is_one_they_are_read_by():
    assert geometry_recorded_in({"video": {RECORDED_GEOMETRY: "landscape"}}) == "landscape"


@pytest.mark.parametrize("record", [{}, {"video": None}, {"video": {}},
                                    {"video": {"geometry": "diagonal"}}, {"video": {"geometry": None}}])
def test_a_record_naming_no_geometry_has_none(record):
    assert geometry_recorded_in(record) == ""
