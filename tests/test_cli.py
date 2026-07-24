"""Tests for CLI entry points — scenario A01."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_help_command() -> None:
    """A01: mnemosyne --help succeeds."""
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "mnemosyne" in result.stdout.lower() or "second brain" in result.stdout.lower()


def test_version_command() -> None:
    """A01: mnemosyne --version prints version."""
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "--version"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "0.1.0a1" in result.stdout


def test_init_home(tmp_path: Path) -> None:
    """A02: Initialize a home instance."""
    wiki = tmp_path / "home-wiki"
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki), "--environment", "home"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert wiki.exists()
    assert wiki.is_dir()
    # Check required markers
    assert (wiki / "config.yaml").exists()
    assert (wiki / "platform" / "VERSION").exists()
    assert (wiki / "platform" / "templates").is_dir()
    assert (wiki / "knowledge").is_dir()
    assert (wiki / "projects").is_dir()
    assert (wiki / "raw" / "_sources.yaml").exists()
    # Check Git
    assert (wiki / ".git").exists()
    # Check templates exist
    templates = wiki / "platform" / "templates"
    for tpl in (
        "entity.md",
        "service.md",
        "incident.md",
        "decision.md",
        "runbook.md",
        "project.md",
    ):
        assert (templates / tpl).exists()


def test_init_work(tmp_path: Path) -> None:
    """A02: Initialize a work instance."""
    wiki = tmp_path / "work-wiki"
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki), "--environment", "work"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert wiki.exists()
    # Work config should have confidential default
    config_content = (wiki / "config.yaml").read_text()
    assert "confidential" in config_content


def test_init_refuses_nonempty(tmp_path: Path) -> None:
    """A02: Init refuses non-empty destination."""
    wiki = tmp_path / "existing-wiki"
    wiki.mkdir()
    (wiki / "existing_file.txt").write_text("data")
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "not empty" in result.stderr.lower() or "not empty" in result.stdout.lower()


def test_init_git_clean(tmp_path: Path) -> None:
    """A02: Initialized repo is clean."""
    wiki = tmp_path / "clean-wiki"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=wiki,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == ""


def test_doctor_on_initialized_wiki(tmp_path: Path) -> None:
    """A02: doctor works on an initialized wiki."""
    wiki = tmp_path / "wiki"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "doctor", "--root", str(wiki)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "Root:" in result.stdout


def test_lint_on_initialized_wiki(tmp_path: Path) -> None:
    """B01: Lint passes on a valid initialized wiki."""
    wiki = tmp_path / "wiki"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "lint", "--root", str(wiki)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0


def test_doctor_no_root_fails() -> None:
    """A04/A05: doctor fails without a valid root."""
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "doctor"],
        capture_output=True,
        text=True,
        env={"MNEMOSYNE_ROOT": ""},
    )
    # Should fail because no valid root can be discovered
    assert result.returncode != 0
