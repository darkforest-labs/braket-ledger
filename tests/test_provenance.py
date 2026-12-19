"""Provenance: which code and which package versions a submission came from."""

from __future__ import annotations

import shutil
import subprocess
import sys
from importlib.metadata import version

import pytest

from braket_ledger import provenance

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        + ["-c", "commit.gpgsign=false", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "--quiet")
    (tmp_path / "scan.py").write_text("shots = 100\n")
    _git(tmp_path, "add", "scan.py")
    _git(tmp_path, "commit", "--quiet", "-m", "first")
    return tmp_path


@needs_git
def test_provenance_records_the_commit_of_a_clean_repository(repo):
    found = provenance(repo)
    assert found["git"] == {"commit": _git(repo, "rev-parse", "HEAD"), "dirty": False}
    assert len(found["git"]["commit"]) == 40


@needs_git
def test_provenance_flags_uncommitted_changes_to_tracked_files(repo):
    (repo / "scan.py").write_text("shots = 1000\n")
    assert provenance(repo)["git"]["dirty"] is True


@needs_git
def test_new_untracked_files_do_not_count_as_dirty(repo):
    # Result files pile up untracked beside the code; they do not change what ran.
    (repo / "results.json").write_text("{}")
    assert provenance(repo)["git"]["dirty"] is False


def test_provenance_outside_a_repository_records_why_and_does_not_raise(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    found = provenance(tmp_path)
    assert "git" not in found and found["git_error"]


def test_provenance_records_python_and_installed_package_versions(tmp_path):
    found = provenance(tmp_path, packages=["braket-ledger", "pytest", "no-such-package-xyz"])
    assert found["python"] == sys.version.split()[0]
    assert found["packages"] == {
        "braket-ledger": version("braket-ledger"),
        "pytest": version("pytest"),
    }
