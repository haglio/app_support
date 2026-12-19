from __future__ import annotations

from pathlib import Path

import pytest

from app_support import site_chrome
from app_support.testing import keep_the_sites_chrome_in


def test_the_profile_is_kept_with_what_every_app_shares(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(site_chrome, "the_computers_haglio_folder", lambda: tmp_path)

    assert site_chrome.profile() == tmp_path / "site_chrome"


def test_a_second_claim_is_refused_while_the_first_is_held(tmp_path: Path):
    claim_file = tmp_path / "site_chrome.claim"

    with site_chrome.Claim(claim_file).taken(), pytest.raises(site_chrome.InUse):
        site_chrome.Claim(claim_file).take()


def test_a_claim_let_go_can_be_taken_again(tmp_path: Path):
    claim_file = tmp_path / "site_chrome.claim"
    first = site_chrome.Claim(claim_file)
    first.take()
    first.let_go()

    with site_chrome.Claim(claim_file).taken():
        pass


def test_a_claim_waits_for_the_holder_to_let_go(tmp_path: Path):
    claim_file = tmp_path / "site_chrome.claim"
    holder = site_chrome.Claim(claim_file)
    holder.take()
    waited: list[float] = []

    def let_go_while_waiting(delay_s: float) -> None:
        waited.append(delay_s)
        holder.let_go()

    waiter = site_chrome.Claim(claim_file, sleep=let_go_while_waiting)
    waiter.wait_to_take()
    waiter.let_go()

    assert waited


def test_letting_go_of_a_claim_never_taken_does_nothing(tmp_path: Path):
    site_chrome.Claim(tmp_path / "site_chrome.claim").let_go()


def test_the_claim_file_sits_beside_the_profile(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(site_chrome, "the_computers_haglio_folder", lambda: tmp_path)

    with site_chrome.Claim().taken(), pytest.raises(site_chrome.InUse):
        site_chrome.Claim(tmp_path / "site_chrome.claim").take()


def test_a_test_keeps_the_sites_chrome_in_a_folder_of_its_own(monkeypatch, tmp_path):
    assert keep_the_sites_chrome_in(tmp_path, monkeypatch) == tmp_path / "site_chrome"
    assert site_chrome.profile() == tmp_path / "site_chrome"
