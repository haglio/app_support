from __future__ import annotations

import json
import os
import threading
import time
from unittest.mock import patch

import pytest

from app_support.drive_testing import files_flushed_to_the_disk
from app_support.json_store import STALE_S, WAIT_S, locked_update, read_json, read_json_or_empty


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_a_document_that_is_not_there_reads_as_an_empty_one(tmp_path):
    assert read_json(tmp_path / "absent.json") == {}


def test_a_document_read_while_it_is_being_replaced_reads_whole(tmp_path, being_replaced):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    with being_replaced(path):
        assert read_json(path) == {"video": {"act": "alpha"}}


@pytest.mark.parametrize("left_by_a_crash", [b"\x00" * 3045, b""], ids=["zeros", "nothing"])
def test_a_document_a_crash_left_with_no_record_in_it_reads_as_an_empty_one(tmp_path, left_by_a_crash):
    path = tmp_path / "production_update.json"
    path.write_bytes(left_by_a_crash)

    assert read_json(path) == {}


def test_a_document_that_will_not_parse_raises_rather_than_reading_as_empty(tmp_path):
    path = tmp_path / "torn.json"
    path.write_text('{"video": {"act"', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        read_json(path)


def test_a_document_that_is_not_an_object_raises_rather_than_reading_as_empty(tmp_path):
    path = tmp_path / "list.json"
    _write(path, ["alpha", "beta"])
    with pytest.raises(ValueError, match="holds list, not a JSON object"):
        read_json(path)


def test_an_update_writes_the_document_the_change_hands_back(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    def name_the_act(payload):
        payload["video"]["act"] = "beta"
        return payload

    assert locked_update(path, name_the_act) == {"video": {"act": "beta"}}
    assert read_json(path) == {"video": {"act": "beta"}}


def test_a_change_that_hands_back_nothing_leaves_the_document_alone(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    assert locked_update(path, lambda payload: None) is None
    assert json.loads(path.read_text(encoding="utf-8")) == {"video": {"act": "alpha"}}
    assert list(tmp_path.iterdir()) == [path]


def test_a_second_writer_waits_rather_than_writing_over_the_first(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {})
    inside = threading.Event()
    may_finish = threading.Event()

    def add_alpha(payload):
        inside.set()
        assert may_finish.wait(5)
        payload["alpha"] = 1
        return payload

    def add_beta(payload):
        payload["beta"] = 2
        return payload

    first = threading.Thread(target=locked_update, args=(path, add_alpha))
    first.start()
    assert inside.wait(5)
    second = threading.Thread(target=locked_update, args=(path, add_beta))
    second.start()
    long_enough_to_have_read_the_document_had_the_lock_let_it_in = 0.3
    second.join(long_enough_to_have_read_the_document_had_the_lock_let_it_in)
    may_finish.set()
    first.join(5)
    second.join(5)

    assert read_json(path) == {"alpha": 1, "beta": 2}


def test_a_lock_a_dead_process_left_behind_is_taken_over_once_stale_far_past_the_wait_since_taking_a_live_holders_is_the_lost_update(
        tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})
    lock = tmp_path / "clip.json.lock"
    lock.touch()
    long_ago = time.time() - STALE_S - 1
    os.utime(lock, (long_ago, long_ago))

    written = locked_update(path, lambda payload: {**payload, "beta": 2},
                            wait_s=0.05)

    assert written == {"video": {"act": "alpha"}, "beta": 2}
    assert not lock.exists()


def test_a_lock_its_holder_still_owns_is_waited_for_and_then_refused_aloud_since_a_lost_update_is_silent(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})
    (tmp_path / "clip.json.lock").touch()

    with pytest.raises(TimeoutError):
        locked_update(path, lambda payload: {**payload, "beta": 2}, wait_s=0.05)

    assert read_json(path) == {"video": {"act": "alpha"}}


def test_a_writer_refused_the_lock_while_its_last_holder_is_still_deleting_it_waits(
    tmp_path, monkeypatch
):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})
    real_open = os.open
    refusals = iter([PermissionError(13, "Permission denied")])

    def open_while_the_delete_is_pending(*args, **kwargs):
        refusal = next(refusals, None)
        if refusal is not None:
            raise refusal
        return real_open(*args, **kwargs)

    monkeypatch.setattr(os, "open", open_while_the_delete_is_pending)

    written = locked_update(path, lambda payload: {**payload, "beta": 2})

    assert written == {"video": {"act": "alpha"}, "beta": 2}


def test_a_refusal_that_outlasts_the_wait_is_raised_as_itself_not_as_a_held_lock(
    tmp_path, monkeypatch
):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    def refuse(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "open", refuse)

    with pytest.raises(PermissionError):
        locked_update(path, lambda payload: {**payload, "beta": 2}, wait_s=0.05)


def test_a_change_that_raises_still_gives_the_lock_back(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    def give_up(payload):
        raise RuntimeError("nothing to record")

    with pytest.raises(RuntimeError):
        locked_update(path, give_up)

    assert list(tmp_path.iterdir()) == [path]
    assert locked_update(path, lambda payload: {**payload, "beta": 2})


def test_a_document_that_will_not_parse_stops_the_update_before_it_writes(tmp_path):
    path = tmp_path / "clip.json"
    path.write_text('{"video": {"act"', encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        locked_update(path, lambda payload: {**payload, "beta": 2})

    assert path.read_text(encoding="utf-8") == '{"video": {"act"'
    assert list(tmp_path.iterdir()) == [path]


def test_an_update_is_on_the_disk_before_it_takes_the_old_documents_place(tmp_path):
    document = tmp_path / "record.json"

    with files_flushed_to_the_disk() as flushed:
        locked_update(document, lambda _held: {"act": "alpha"})

    assert flushed == [document.stat().st_ino]


def test_an_update_leaves_the_document_and_nothing_beside_it(tmp_path):
    path = tmp_path / "mirrored" / "tree" / "clip.json"

    locked_update(path, lambda payload: {**payload, "alpha": 1})

    assert read_json(path) == {"alpha": 1}
    assert list(path.parent.iterdir()) == [path]


def test_an_update_outlasts_another_program_holding_the_document_for_as_long_as_a_writer_waits_for_the_lock(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"alpha": 1})
    real_replace = os.replace
    holds_left = [int(WAIT_S / 0.005) - 1]

    def held_for_a_while(src, dst):
        if holds_left[0]:
            holds_left[0] -= 1
            raise PermissionError(32, "The process cannot access the file")
        real_replace(src, dst)

    with (patch("app_support.file_channel.os.replace", held_for_a_while),
          patch("app_support.file_channel.time.sleep")):
        locked_update(path, lambda payload: {**payload, "beta": 2})

    assert read_json(path) == {"alpha": 1, "beta": 2}


def test_a_document_read_or_empty_reads_back_what_was_written(tmp_path):
    path = tmp_path / "clip.json"
    _write(path, {"video": {"act": "alpha"}})

    assert read_json_or_empty(path) == {"video": {"act": "alpha"}}


@pytest.mark.parametrize("written", [None, '{"video": {"act"', '["alpha", "beta"]'],
                         ids=["not there", "will not parse", "not an object"])
def test_a_document_read_or_empty_that_cannot_be_read_as_one_is_empty(tmp_path, written):
    path = tmp_path / "clip.json"
    if written is not None:
        path.write_text(written, encoding="utf-8")

    assert read_json_or_empty(path) == {}


def test_an_update_spelled_in_other_capitals_keeps_the_name_the_folder_has_for_the_document(tmp_path):
    kept = tmp_path / "Scene One.json"
    _write(kept, {"alpha": 1})

    locked_update(tmp_path / "scene one.json", lambda payload: {**payload, "beta": 2})

    assert [entry.name for entry in tmp_path.iterdir()] == ["Scene One.json"]
    assert read_json(kept) == {"alpha": 1, "beta": 2}
