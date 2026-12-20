from __future__ import annotations

import pytest

from app_support.recorded_geometry import (
    RECORDED_GEOMETRY,
    geometry_entries,
    geometry_recorded_in,
    said_with_the_word_geometry,
)


@pytest.mark.parametrize("key", ["geometry", "orientation"])
def test_a_records_geometry_is_read_under_either_word_it_was_saved_by(key):
    assert geometry_recorded_in({"video": {key: "portrait"}}) == "portrait"


def test_a_record_saying_both_is_read_by_the_word_records_are_saved_by():
    assert geometry_recorded_in({"video": {"orientation": "portrait", RECORDED_GEOMETRY: "landscape"}}) == "landscape"


@pytest.mark.parametrize("record", [{}, {"video": None}, {"video": {}},
                                    {"video": {"geometry": "diagonal"}}, {"video": {"geometry": None}}])
def test_a_record_naming_no_geometry_has_none(record):
    assert geometry_recorded_in(record) == ""


def test_a_geometry_is_written_under_the_word_geometry_alone():
    assert geometry_entries("portrait") == {"geometry": "portrait"}


def test_a_record_saved_under_the_old_word_is_said_with_the_word_geometry():
    record = {"video": {"orientation": "portrait", "type": "excerpt"}, "watch": {"skips": 1}}

    assert said_with_the_word_geometry(record) == {
        "video": {"geometry": "portrait", "type": "excerpt"}, "watch": {"skips": 1}}


def test_a_record_saying_both_words_keeps_its_geometry_and_loses_the_old_word():
    record = {"video": {"orientation": "portrait", "geometry": "landscape"}}

    assert said_with_the_word_geometry(record) == {"video": {"geometry": "landscape"}}


@pytest.mark.parametrize("record", [{}, {"video": None}, {"video": {"geometry": "portrait"}}])
def test_a_record_without_the_old_word_is_left_as_it_is(record):
    assert said_with_the_word_geometry(record) == record
