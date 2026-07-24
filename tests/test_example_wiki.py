"""Integration test: lint the committed example wiki and verify fixture integrity."""

from __future__ import annotations

import hashlib

import yaml
from typer.testing import CliRunner

from mnemosyne.cli import app

EXAMPLE_WIKI_ROOT = (
    __import__("pathlib").Path(__file__).resolve().parent.parent / "examples" / "home-lab-demo"
)


class TestExampleWiki:
    """The committed example wiki must pass lint and doctor."""

    def test_example_lint_passes(self) -> None:
        runner = CliRunner()
        result = runner.invoke(app, ["lint", "--root", str(EXAMPLE_WIKI_ROOT)])
        assert result.exit_code == 0, f"Example wiki lint failed: {result.output}"

    def test_example_doctor_passes(self) -> None:
        runner = CliRunner()
        result = runner.invoke(app, ["doctor", "--root", str(EXAMPLE_WIKI_ROOT)])
        assert result.exit_code == 0, f"Example wiki doctor failed: {result.output}"


class TestFixtureIntegrity:
    """Every registered fixture file must match its recorded SHA-256 hash."""

    def test_fixture_hashes_match(self) -> None:
        """sha256(actual bytes) == registry sha256 for every registered fixture."""
        sources_path = EXAMPLE_WIKI_ROOT / "raw" / "_sources.yaml"
        raw = yaml.safe_load(sources_path.read_text(encoding="utf-8"))

        for src in raw.get("sources", []):
            file_path = EXAMPLE_WIKI_ROOT / src["path"]
            actual_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
            assert actual_hash == src["sha256"], (
                f"Hash mismatch for '{src['source_id']}': expected {src['sha256']}, got {actual_hash}"
            )

    def test_no_md5_values_in_registry(self) -> None:
        """Ensure no 32-character MD5 values leak into the registry as SHA-256."""
        sources_path = EXAMPLE_WIKI_ROOT / "raw" / "_sources.yaml"
        raw = yaml.safe_load(sources_path.read_text(encoding="utf-8"))

        for src in raw.get("sources", []):
            h = src["sha256"]
            assert len(h) == 64, (
                f"SHA-256 hash must be 64 hex chars, got {len(h)} for {src['source_id']}"
            )
            assert h == h.lower(), f"SHA-256 must be lowercase for {src['source_id']}"
