"""Path-safety validation, symlink-escape prevention, and security regression tests.

Tests cover:
- Static path validation (empty, absolute, Windows, UNC, backslashes, .., ., empty segments)
- Related-path symlink escapes (intermediate directory symlinks)
- Raw-source symlink escapes (final + intermediate)
- Missing evidence errors (source-backed / live-verified with nonexistent sources)
- Identifier date validation (source IDs, transaction IDs)
- Prefix-based containment edge cases (e.g. /repo vs /repo-other)
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from mnemosyne.config import generate_config, write_config
from mnemosyne.lint import Severity, lint_root
from mnemosyne.models import (
    _validate_source_id,
    _validate_transaction_id,
)
from mnemosyne.path_safety import PathSafetyError, validate_repo_relative_path

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_wiki(tmp_path: Path) -> Path:
    """Scaffold a minimal wiki directory."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    config = generate_config("home", "Test")
    write_config(config, wiki)
    (wiki / "platform" / "templates").mkdir(parents=True)
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "knowledge" / "infrastructure").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw" / "local").mkdir(parents=True)
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )
    return wiki


# ---------------------------------------------------------------------------
# Static path validation
# ---------------------------------------------------------------------------


class TestStaticPathValidation:
    """Static checks that don't require filesystem access."""

    def test_empty_path(self) -> None:
        with pytest.raises(PathSafetyError, match="must not be empty"):
            validate_repo_relative_path("", root=Path("/tmp"))

    def test_absolute_posix_path(self) -> None:
        with pytest.raises(PathSafetyError, match="must not be absolute"):
            validate_repo_relative_path("/etc/passwd", root=Path("/tmp"))

    def test_windows_drive_path(self) -> None:
        r"""Windows absolute path C:\... is caught by backslash check."""
        with pytest.raises(PathSafetyError, match="backslashes"):
            validate_repo_relative_path("C:\\Windows\\system32", root=Path("/tmp"))

    def test_windows_drive_path_forward_slash(self) -> None:
        """C:/... without backslashes is caught by Windows absolute check."""
        with pytest.raises(PathSafetyError, match="Windows absolute"):
            validate_repo_relative_path("C:/Windows/system32", root=Path("/tmp"))

    def test_unc_path(self) -> None:
        r"""UNC path \\server\share caught by backslash check."""
        with pytest.raises(PathSafetyError, match="backslashes"):
            validate_repo_relative_path("\\\\server\\share\\file.md", root=Path("/tmp"))

    def test_backslash_in_path(self) -> None:
        with pytest.raises(PathSafetyError, match="backslashes"):
            validate_repo_relative_path("knowledge\\services\\test.md", root=Path("/tmp"))

    def test_dot_dot_traversal(self) -> None:
        with pytest.raises(PathSafetyError, match="must not contain '\\.\\.'"):
            validate_repo_relative_path("../outside.md", root=Path("/tmp"))

    def test_dot_dot_mid_path(self) -> None:
        with pytest.raises(PathSafetyError, match="must not contain '\\.\\.'"):
            validate_repo_relative_path("knowledge/../outside.md", root=Path("/tmp"))

    def test_leading_dot_slash(self) -> None:
        with pytest.raises(PathSafetyError, match="must not start with '\\./'"):
            validate_repo_relative_path("./knowledge/services/test.md", root=Path("/tmp"))

    def test_dot_segment(self) -> None:
        with pytest.raises(PathSafetyError, match="must not contain '\\.' segments"):
            validate_repo_relative_path("knowledge/./services/test.md", root=Path("/tmp"))

    def test_empty_segment_double_slash(self) -> None:
        with pytest.raises(PathSafetyError, match="empty segments"):
            validate_repo_relative_path("knowledge//services/test.md", root=Path("/tmp"))


# ---------------------------------------------------------------------------
# Related-path symlink escapes
# ---------------------------------------------------------------------------


class TestRelatedPathSymlinkEscapes:
    """Lint must detect related paths that escape via symlinks."""

    def test_external_dir_symlink_escape(self, tmp_path: Path) -> None:
        """wiki/knowledge/external -> /tmp/outside, page references knowledge/external/file.md."""
        wiki = _make_wiki(tmp_path)

        # Create an outside directory with a file
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.md").write_text("sensitive data")

        # Create symlink: wiki/knowledge/external -> /tmp/outside
        symlink_dir = wiki / "knowledge" / "external"
        symlink_dir.symlink_to(outside)

        # Create a knowledge page with the related path
        page_content = """\
---
title: "Test Page"
type: entity
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: infrastructure
related:
  - knowledge/external/secret.md
---
Content.
"""
        (wiki / "knowledge" / "infrastructure" / "test-page.md").write_text(page_content)

        diagnostics = lint_root(wiki)
        escapes = [d for d in diagnostics if d.code in ("RELATED_PATH_ESCAPE", "RELATED_NOT_FOUND")]
        assert len(escapes) >= 1, f"Expected escape detection, got: {[d.code for d in diagnostics]}"

    def test_prefix_sharing_symlink_escape(self, tmp_path: Path) -> None:
        """Symlink target shares prefix with repo path — still detected."""
        wiki = _make_wiki(tmp_path)

        # Create /tmp/wiki-other that shares prefix with /tmp/wiki
        wiki_other = tmp_path / "wiki-other"
        wiki_other.mkdir()
        (wiki_other / "fake-page.md").write_text("fake content")

        # Create intermediate symlink inside knowledge/
        external_link = wiki / "knowledge" / "linked"
        external_link.symlink_to(wiki_other)

        page_content = """\
---
title: "Test Page"
type: entity
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: infrastructure
related:
  - knowledge/linked/fake-page.md
---
Content.
"""
        (wiki / "knowledge" / "infrastructure" / "test-page.md").write_text(page_content)

        diagnostics = lint_root(wiki)
        escapes = [d for d in diagnostics if d.code == "RELATED_PATH_ESCAPE"]
        assert len(escapes) >= 1, (
            f"Expected symlink-escape error, got: {[(d.code, d.message) for d in diagnostics]}"
        )


# ---------------------------------------------------------------------------
# Raw-source symlink escapes
# ---------------------------------------------------------------------------


class TestRawSourceSymlinkEscapes:
    """Registry source paths must not contain symlinks."""

    def test_final_symlink_rejected(self, tmp_path: Path) -> None:
        """raw/local/external.bin -> /tmp/outside.bin is rejected."""
        wiki = _make_wiki(tmp_path)

        # Create external file
        outside_file = tmp_path / "outside.bin"
        outside_file.write_bytes(b"external binary data")

        # Create symlink inside raw/
        symlink_file = wiki / "raw" / "local" / "external.bin"
        symlink_file.symlink_to(outside_file)

        # Compute hash of the external file (hash "matches")
        actual_hash = hashlib.sha256(outside_file.read_bytes()).hexdigest()

        registry = f"""\
schema_version: "0.1"

origins:
  origin-550e8400-e29b-41d4-a716-446655440000:
    source_type: test

sources:
  - source_id: src-20260701-a1b2c3d4
    origin_id: origin-550e8400-e29b-41d4-a716-446655440000
    path: raw/local/external.bin
    sha256: {actual_hash}
"""
        (wiki / "raw" / "_sources.yaml").write_text(registry)

        diagnostics = lint_root(wiki)
        symlink_errors = [d for d in diagnostics if d.code == "SOURCE_PATH_SYMLINK"]
        assert len(symlink_errors) >= 1, (
            f"Expected symlink rejection, got: {[(d.code, d.message) for d in diagnostics]}"
        )

    def test_intermediate_dir_symlink_rejected(self, tmp_path: Path) -> None:
        """Intermediate directory symlink in raw/ path is rejected."""
        wiki = _make_wiki(tmp_path)

        # Create external directory
        outside_dir = tmp_path / "outside-raw"
        outside_dir.mkdir()
        (outside_dir / "real-file.bin").write_bytes(b"real data")

        # Create symlink: raw/linked -> outside_dir
        raw_link = wiki / "raw" / "linked"
        raw_link.symlink_to(outside_dir)

        actual_hash = hashlib.sha256((outside_dir / "real-file.bin").read_bytes()).hexdigest()

        registry = f"""\
schema_version: "0.1"

origins:
  origin-550e8400-e29b-41d4-a716-446655440000:
    source_type: test

sources:
  - source_id: src-20260701-a1b2c3d4
    origin_id: origin-550e8400-e29b-41d4-a716-446655440000
    path: raw/linked/real-file.bin
    sha256: {actual_hash}
"""
        (wiki / "raw" / "_sources.yaml").write_text(registry)

        diagnostics = lint_root(wiki)
        symlink_errors = [d for d in diagnostics if d.code == "SOURCE_PATH_SYMLINK"]
        assert len(symlink_errors) >= 1, (
            f"Expected symlink rejection for intermediate dir, got: "
            f"{[(d.code, d.message) for d in diagnostics]}"
        )


# ---------------------------------------------------------------------------
# Missing evidence as ERROR
# ---------------------------------------------------------------------------


class TestMissingEvidence:
    """source-backed / live-verified pages with nonexistent source IDs produce ERRORS."""

    def test_source_backed_missing_source_is_error(self, tmp_path: Path) -> None:
        """source-backed page + nonexistent source ID → lint exit code 1."""
        wiki = _make_wiki(tmp_path)

        page_content = """\
---
title: "Service with Missing Source"
type: service
status: current
verification: source-backed
last_verified: "2026-01-15"
date_created: "2026-01-01"
date_updated: "2026-01-15"
domain: services
sources:
  - src-20260723-deadbeef
---
Content.
"""
        (wiki / "knowledge" / "services" / "test.md").write_text(page_content)

        diagnostics = lint_root(wiki)
        source_errors = [
            d for d in diagnostics if d.code == "SOURCE_NOT_FOUND" and d.severity == Severity.ERROR
        ]
        assert len(source_errors) >= 1, (
            f"Expected ERROR for missing source, got: {[(d.code, d.severity) for d in diagnostics]}"
        )

    def test_live_verified_missing_source_is_error(self, tmp_path: Path) -> None:
        """live-verified page + nonexistent source ID → lint exit code 1."""
        wiki = _make_wiki(tmp_path)

        page_content = """\
---
title: "Live Verified with Missing Source"
type: service
status: current
verification: live-verified
last_verified: "2026-01-15"
date_created: "2026-01-01"
date_updated: "2026-01-15"
domain: services
sources:
  - src-20260723-deadbeef
---
Content.
"""
        (wiki / "knowledge" / "services" / "test.md").write_text(page_content)

        diagnostics = lint_root(wiki)
        source_errors = [
            d for d in diagnostics if d.code == "SOURCE_NOT_FOUND" and d.severity == Severity.ERROR
        ]
        assert len(source_errors) >= 1

    def test_lint_exits_nonzero_on_missing_evidence(self, tmp_path: Path) -> None:
        """Integration: mnemosyne lint exits nonzero when evidence is missing."""
        import subprocess
        import sys

        wiki = _make_wiki(tmp_path)

        page_content = """\
---
title: "Missing Evidence"
type: service
status: current
verification: source-backed
last_verified: "2026-01-15"
date_created: "2026-01-01"
date_updated: "2026-01-15"
domain: services
sources:
  - src-20260723-deadbeef
---
Content.
"""
        (wiki / "knowledge" / "services" / "test.md").write_text(page_content)

        result = subprocess.run(
            [sys.executable, "-m", "mnemosyne", "lint", "--root", str(wiki)],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0, (
            f"Expected nonzero exit code, got {result.returncode}. "
            f"stdout: {result.stdout}, stderr: {result.stderr}"
        )
        assert "SOURCE_NOT_FOUND" in result.stdout


# ---------------------------------------------------------------------------
# Identifier date validation
# ---------------------------------------------------------------------------


class TestSourceIdDateValidation:
    """Source IDs must contain valid calendar dates."""

    def test_valid_date(self) -> None:
        _validate_source_id("src-20260701-a1b2c3d4")  # no exception

    def test_invalid_month_13(self) -> None:
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20261340-deadbeef")

    def test_invalid_day_32(self) -> None:
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20260132-deadbeef")

    def test_feb_30(self) -> None:
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20260230-deadbeef")

    def test_feb_29_leap_year(self) -> None:
        _validate_source_id("src-20240229-deadbeef")  # 2024 is a leap year

    def test_feb_29_non_leap_year(self) -> None:
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20230229-deadbeef")  # 2023 is not a leap year

    def test_april_31(self) -> None:
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20260431-deadbeef")


class TestTransactionIdDateValidation:
    """Transaction IDs must contain valid dates and times."""

    def test_valid_datetime(self) -> None:
        _validate_transaction_id("txn-20260701-120000-a1b2c3d4")  # no exception

    def test_invalid_hour_25(self) -> None:
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260701-250000-a1b2c3d4")

    def test_invalid_minute_61(self) -> None:
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260701-126100-a1b2c3d4")

    def test_invalid_second_61(self) -> None:
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260701-120061-a1b2c3d4")

    def test_invalid_date_in_txn(self) -> None:
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260230-120000-a1b2c3d4")

    def test_combined_invalid_date_and_time(self) -> None:
        """Both date and time invalid."""
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260230-256199-deadbeef")


# ---------------------------------------------------------------------------
# Containment edge cases
# ---------------------------------------------------------------------------


class TestContainmentEdgeCases:
    """Path containment must not use string-prefix comparison."""

    def test_prefix_sharing_detected(self, tmp_path: Path) -> None:
        """/tmp/wiki-other must not be accepted when repo is /tmp/wiki."""
        repo = tmp_path / "wiki"
        repo.mkdir()
        other = tmp_path / "wiki-other"
        other.mkdir()
        (other / "file.md").write_text("data")

        # Symlink from inside repo to the prefix-sharing directory
        link = repo / "escape"
        link.symlink_to(other)

        with pytest.raises(PathSafetyError, match="escapes"):
            validate_repo_relative_path(
                "escape/file.md",
                root=repo,
                allow_symlinks=True,
            )


# ---------------------------------------------------------------------------
# Negative tests (direct API)
# ---------------------------------------------------------------------------


class TestNegativeDirectAPI:
    """Direct API negative tests for path_safety."""

    def test_nested_related_path_symlink_escape_fails(self, tmp_path: Path) -> None:
        """Nested related-path symlink escape fails."""
        wiki = _make_wiki(tmp_path)
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "nested" / "file.md").parent.mkdir(parents=True)
        (outside / "nested" / "file.md").write_text("data")

        # Nested symlink: knowledge/linked/deep -> outside/nested
        (wiki / "knowledge" / "linked").mkdir()
        deep_link = wiki / "knowledge" / "linked" / "deep"
        deep_link.symlink_to(outside / "nested")

        with pytest.raises(PathSafetyError, match="escapes"):
            validate_repo_relative_path(
                "knowledge/linked/deep/file.md",
                root=wiki,
                allow_symlinks=True,
            )

    def test_raw_source_symlink_escape_fails(self, tmp_path: Path) -> None:
        """Raw-source symlink escape fails even with matching hash."""
        wiki = _make_wiki(tmp_path)
        outside = tmp_path / "outside.bin"
        outside.write_bytes(b"outside data")

        link = wiki / "raw" / "local" / "linked.bin"
        link.symlink_to(outside)

        # allow_symlinks=False for raw sources
        with pytest.raises(PathSafetyError, match="symlink"):
            validate_repo_relative_path(
                "raw/local/linked.bin",
                root=wiki,
                required_prefix="raw",
                allow_symlinks=False,
            )

    def test_windows_absolute_path_fails(self) -> None:
        """Windows absolute path with backslashes fails validation."""
        with pytest.raises(PathSafetyError, match="backslashes"):
            validate_repo_relative_path("C:\\Windows\\system32\\file.txt", root=Path("/tmp"))

    def test_windows_absolute_path_forward_slash_fails(self) -> None:
        """Windows absolute path C:/... fails validation."""
        with pytest.raises(PathSafetyError, match="Windows absolute"):
            validate_repo_relative_path("C:/Windows/system32/file.txt", root=Path("/tmp"))

    def test_empty_related_path_fails(self) -> None:
        """Empty related path fails validation."""
        with pytest.raises(PathSafetyError, match="empty"):
            validate_repo_relative_path("", root=Path("/tmp"))

    def test_invalid_source_id_date_fails(self) -> None:
        """Invalid source-ID date fails."""
        with pytest.raises(ValueError, match="not a valid calendar date"):
            _validate_source_id("src-20261340-deadbeef")

    def test_invalid_transaction_date_fails(self) -> None:
        """Invalid transaction date fails."""
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260230-120000-a1b2c3d4")

    def test_invalid_transaction_time_fails(self) -> None:
        """Invalid transaction time fails."""
        with pytest.raises(ValueError, match="Invalid"):
            _validate_transaction_id("txn-20260701-256199-deadbeef")
