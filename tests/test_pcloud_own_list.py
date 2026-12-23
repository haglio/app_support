from __future__ import annotations

import sqlite3

import pytest
from pclouds_list import a_list_whose_changes_stand_at

from app_support.pcloud import own_list
from app_support.pcloud.own_list import Changes, changes_on


def test_the_changes_on_pclouds_list_are_counted_by_how_far_each_has_got(tmp_path):
    database = a_list_whose_changes_stand_at(tmp_path / "data.db", 0, 0, 0, 1, 2, own_list.GAVE_UP)

    assert changes_on(database) == Changes(listed=6, in_progress=2, given_up=1)


def test_pcloud_keeps_its_list_among_the_users_own_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert own_list.where_pcloud_keeps_it() == tmp_path / "pCloud" / "data.db"


def test_a_list_that_is_not_there_is_refused_rather_than_made(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        changes_on(tmp_path / "data.db")

    assert list(tmp_path.iterdir()) == []
