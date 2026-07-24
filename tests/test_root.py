"""Tests for root discovery — scenarios A03, A04, A05."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from mnemosyne.root import discover_root, validate_root


@pytest.fixture()
def valid_wiki(tmp_path: Path) -> Path:
    """Create a minimal valid Mnemosyne wiki."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "config.yaml").write_text('mnemosyne_version: "0.1.0-alpha"\n')
    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge").mkdir()
    (wiki / "projects").mkdir()
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text('schema_version: "0.1"\n')
    return wiki


def test_explicit_valid_root(valid_wiki: Path) -> None:
    """A03: Explicit --root with valid wiki succeeds."""
    root = discover_root(valid_wiki)
    assert root == valid_wiki.resolve()


def test_env_valid_root(valid_wiki: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A03: MNEMOSYNE_ROOT with valid wiki succeeds."""
    monkeypatch.setenv("MNEMOSYNE_ROOT", str(valid_wiki))
    root = discover_root()
    assert root == valid_wiki.resolve()


def test_explicit_invalid_root_no_fallback(valid_wiki: Path, tmp_path: Path) -> None:
    """A04: Explicit invalid root fails without falling back."""
    invalid = tmp_path / "invalid"
    invalid.mkdir()
    with pytest.raises(Exception) as exc_info:
        discover_root(invalid)
    # Should raise immediately, not fall back to valid_wiki
    assert "invalid" in str(exc_info.value).lower()


def test_unrelated_git_repo(tmp_path: Path) -> None:
    """A05: Running inside an unrelated Git repository fails."""
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=unrelated, capture_output=True, check=True)
    (unrelated / "some_file.txt").write_text("data")
    subprocess.run(["git", "add", "."], cwd=unrelated, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=unrelated,
        capture_output=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@test.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@test.com",
        },
    )
    with pytest.raises(Exception):
        discover_root()


def test_validate_root_missing_markers(valid_wiki: Path) -> None:
    """Validate root reports missing markers."""
    missing = validate_root(valid_wiki)
    assert len(missing) == 0

    # Remove a marker
    (valid_wiki / "config.yaml").unlink()
    missing = validate_root(valid_wiki)
    assert len(missing) == 1
    assert "config.yaml" in str(missing[0])


def test_no_root_discovery(tmp_path: Path) -> None:
    """No valid root anywhere raises error."""
    with pytest.raises(Exception):
        discover_root(tmp_path / "nonexistent")
