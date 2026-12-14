from __future__ import annotations

import subprocess

import pytest

from app_support.git_files import files_at, git


def test_a_git_command_that_fails_says_what_git_said(tmp_path):
    with pytest.raises(subprocess.CalledProcessError) as failed:
        git(tmp_path, "fetch", "-q", str(tmp_path / "nowhere"), "+refs/heads/gone:refs/heads/gone")

    said = failed.value.stderr.strip()
    assert said
    assert said in str(failed.value)


def test_the_files_a_revision_holds_are_read_without_checking_it_out(branch_from):
    repo = branch_from({"widgetlib/__init__.py": "", "widgetlib/colors.py": "GRAY = 1\n", "notes.txt": "a note\n"})
    repo.commit({"widgetlib/colors.py": "GRAY = 2\n"})

    assert files_at(repo.path, "main", lambda path: path.startswith("widgetlib/")) == {
        "widgetlib/__init__.py": "", "widgetlib/colors.py": "GRAY = 1\n"}
