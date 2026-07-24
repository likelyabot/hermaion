"""Tests for page models and source registry models — scenarios B03-B05."""

from __future__ import annotations

from pathlib import Path

import pytest

from mnemosyne.models import (
    KnowledgePage,
    KnowledgeType,
    Observation,
    Origin,
    ProjectPage,
    SourceRecord,
    SourceRegistry,
    validate_project_archive_status,
)

# -----------------------------------------------------------------------
# B03: Knowledge page model
# -----------------------------------------------------------------------


@pytest.mark.parametrize("ptype", ["entity", "service", "incident", "decision", "runbook"])
def test_all_knowledge_types(ptype: KnowledgeType) -> None:
    """B03: All five knowledge types are accepted."""
    page = KnowledgePage(
        title="Test",
        type=ptype,
        status="current",
        verification="unverified",
        last_verified=None,
        date_created="2026-01-01",
        date_updated="2026-01-01",
        domain="services",
    )
    assert page.type == ptype


def test_last_tested_only_for_runbook() -> None:
    """B03: last_tested only allowed for runbook."""
    page = KnowledgePage(
        title="Test Runbook",
        type="runbook",
        date_created="2026-01-01",
        date_updated="2026-01-01",
        domain="services",
        last_tested="2026-01-15",
    )
    assert page.last_tested == "2026-01-15"

    # Should fail for non-runbook
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test Service",
            type="service",
            date_created="2026-01-01",
            date_updated="2026-01-01",
            domain="services",
            last_tested="2026-01-15",
        )


def test_unverified_requires_null_date() -> None:
    """B05: unverified requires last_verified null."""
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test",
            type="service",
            verification="unverified",
            last_verified="2026-01-01",
            date_created="2026-01-01",
            date_updated="2026-01-01",
            domain="services",
        )


def test_source_backed_requires_date_and_sources() -> None:
    """B05: source-backed requires date and sources."""
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test",
            type="service",
            verification="source-backed",
            date_created="2026-01-01",
            date_updated="2026-01-01",
            domain="services",
        )

    # Valid with date and sources
    page = KnowledgePage(
        title="Test",
        type="service",
        verification="source-backed",
        last_verified="2026-01-15",
        date_created="2026-01-01",
        date_updated="2026-01-15",
        domain="services",
        sources=["src-20260115-abcdef01"],
    )
    assert page.verification == "source-backed"


def test_live_verified_requires_date() -> None:
    """B05: live-verified requires date."""
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test",
            type="service",
            verification="live-verified",
            date_created="2026-01-01",
            date_updated="2026-01-01",
            domain="services",
        )


def test_superseded_requires_superseded_by() -> None:
    """B05: superseded requires superseded_by."""
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test",
            type="service",
            status="superseded",
            date_created="2026-01-01",
            date_updated="2026-01-15",
            domain="services",
        )


def test_invalid_date_format() -> None:
    """B05: Invalid date format raises error."""
    with pytest.raises(Exception):
        KnowledgePage(
            title="Test",
            type="service",
            date_created="not-a-date",
            date_updated="2026-01-01",
            domain="services",
        )


# -----------------------------------------------------------------------
# B04: Project page model
# -----------------------------------------------------------------------


def test_project_active_status() -> None:
    """B04: Active project status works."""
    page = ProjectPage(
        title="Test Project",
        status="active",
        date_created="2026-01-01",
        date_updated="2026-01-01",
    )
    assert page.status == "active"


def test_project_archive_status_validation() -> None:
    """B04: Archived projects must be completed or abandoned."""
    # Valid: completed in archive
    validate_project_archive_status("completed", Path("projects/archive/test.md"))
    validate_project_archive_status("abandoned", Path("projects/archive/test.md"))

    # Invalid: active in archive
    with pytest.raises(Exception):
        validate_project_archive_status("active", Path("projects/archive/test.md"))

    # Valid: active in active dir
    validate_project_archive_status("active", Path("projects/active/test.md"))
    validate_project_archive_status("blocked", Path("projects/active/test.md"))

    # Invalid: completed in active dir
    with pytest.raises(Exception):
        validate_project_archive_status("completed", Path("projects/active/test.md"))


# -----------------------------------------------------------------------
# Source registry models
# -----------------------------------------------------------------------


def test_valid_empty_registry() -> None:
    """Valid empty source registry."""
    registry = SourceRegistry()
    assert registry.schema_version == "0.1"
    assert registry.origins == {}
    assert registry.sources == []


def test_valid_populated_registry() -> None:
    """Valid populated source registry."""
    registry = SourceRegistry(
        origins={
            "origin-550e8400-e29b-41d4-a716-446655440000": Origin(
                source_type="live-api",
                system="test-host",
                locator="http://test.example.com/api",
            )
        },
        sources=[
            SourceRecord(
                source_id="src-20260723-abcdef01",
                origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
                path="raw/api/test-response.json",
                sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                observations=[
                    Observation(
                        observed_at="2026-07-23T15:42:18-07:00",
                        recorded_at="2026-07-23T15:42:20-07:00",
                        transaction_id="txn-20260723-154218-abcdef01",
                        uri="http://test.example.com/api",
                    )
                ],
            )
        ],
    )
    assert len(registry.sources) == 1


def test_missing_origin_reference() -> None:
    """Source referencing unknown origin fails."""
    with pytest.raises(Exception):
        SourceRegistry(
            sources=[
                SourceRecord(
                    source_id="src-20260723-abcdef01",
                    origin_id="origin-nonexistent-0000-0000-0000-000000000000",
                    path="raw/api/test.json",
                    sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                )
            ]
        )


def test_duplicate_source_ids() -> None:
    """Duplicate source IDs fail."""
    with pytest.raises(Exception):
        SourceRegistry(
            origins={"origin-550e8400-e29b-41d4-a716-446655440000": Origin(source_type="test")},
            sources=[
                SourceRecord(
                    source_id="src-20260723-abcdef01",
                    origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
                    path="raw/api/test1.json",
                    sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                ),
                SourceRecord(
                    source_id="src-20260723-abcdef01",
                    origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
                    path="raw/api/test2.json",
                    sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                ),
            ],
        )


def test_invalid_sha256() -> None:
    """Invalid SHA-256 format fails."""
    with pytest.raises(Exception):
        SourceRecord(
            source_id="src-20260723-abcdef01",
            origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
            path="raw/api/test.json",
            sha256="not-a-hash",
        )


def test_invalid_timestamp_no_timezone() -> None:
    """Timestamp without timezone fails."""
    with pytest.raises(Exception):
        Observation(
            observed_at="2026-07-23T15:42:18",
            recorded_at="2026-07-23T15:42:20-07:00",
            transaction_id="txn-20260723-154218-abcdef01",
        )


def test_invalid_path_not_under_raw() -> None:
    """Source path not under raw/ fails."""
    with pytest.raises(Exception):
        SourceRecord(
            source_id="src-20260723-abcdef01",
            origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
            path="knowledge/page.md",
            sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )


def test_absolute_path_rejected() -> None:
    """Absolute raw paths are rejected."""
    with pytest.raises(Exception):
        SourceRecord(
            source_id="src-20260723-abcdef01",
            origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
            path="/absolute/path/to/file.json",
            sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )


def test_traversal_path_rejected() -> None:
    """Path traversal in source path is rejected."""
    with pytest.raises(Exception):
        SourceRecord(
            source_id="src-20260723-abcdef01",
            origin_id="origin-550e8400-e29b-41d4-a716-446655440000",
            path="raw/../etc/passwd",
            sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )
