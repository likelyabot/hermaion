"""Tests for `mnemosyne init` — scenario A02."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_init_creates_all_required_files(tmp_path: Path) -> None:
    """A02: All required files and directories are created."""
    wiki = tmp_path / "demo"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
        check=True,
    )

    # Check all required directories
    for d in [
        "knowledge/infrastructure",
        "knowledge/services",
        "knowledge/agents",
        "knowledge/incidents",
        "projects/active",
        "projects/archive",
        "raw/inbox",
        "raw/api",
        "raw/ops",
        "raw/web",
        "raw/local",
        "raw/documents",
        "platform/templates",
        "integrations/hermes",
        "scratch",
    ]:
        assert (wiki / d).is_dir(), f"Missing directory: {d}"

    # Check required files
    for f in [
        "config.yaml",
        "platform/VERSION",
        "raw/_sources.yaml",
        ".gitattributes",
        ".gitignore",
        "README.md",
        "AGENTS.md",
    ]:
        assert (wiki / f).exists(), f"Missing file: {f}"

    # Check .gitkeep in ignored dirs
    assert (wiki / "raw" / "inbox" / ".gitkeep").exists()

    # Check templates
    for tpl in [
        "entity.md",
        "service.md",
        "incident.md",
        "decision.md",
        "runbook.md",
        "project.md",
    ]:
        assert (wiki / "platform" / "templates" / tpl).exists(), f"Missing template: {tpl}"

    # Check Hermes SKILL.md
    assert (wiki / "integrations" / "hermes" / "SKILL.md").exists()


def test_init_version_file(tmp_path: Path) -> None:
    """A02: platform/VERSION is set correctly."""
    wiki = tmp_path / "demo"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
        check=True,
    )
    version = (wiki / "platform" / "VERSION").read_text().strip()
    assert version == "0.1.0-alpha"


def test_init_config_environment(tmp_path: Path) -> None:
    """A02: Config reflects the chosen environment."""
    wiki = tmp_path / "demo"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki), "-e", "work"],
        capture_output=True,
        text=True,
        check=True,
    )
    config = (wiki / "config.yaml").read_text()
    assert "work" in config


def test_init_rerun_refuses(tmp_path: Path) -> None:
    """A02: Re-running init on an existing wiki refuses safely."""
    wiki = tmp_path / "demo"
    subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
        check=True,
    )
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne", "init", str(wiki)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
