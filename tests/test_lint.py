"""Tests for the lint engine — scenarios B01-B08."""

from __future__ import annotations

from pathlib import Path

import pytest

from mnemosyne.config import generate_config, write_config
from mnemosyne.lint import Severity, lint_root

# -----------------------------------------------------------------------
# B01: Valid home lint
# -----------------------------------------------------------------------


@pytest.fixture()
def home_wiki(tmp_path: Path) -> Path:
    """Create a valid synthetic home wiki."""
    wiki = tmp_path / "home-wiki"
    wiki.mkdir()

    # Config
    config = generate_config("home", "Home Test")
    write_config(config, wiki)

    # Directories
    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "infrastructure").mkdir(parents=True)
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "knowledge" / "agents").mkdir(parents=True)
    (wiki / "knowledge" / "incidents").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "projects" / "archive").mkdir(parents=True)
    (wiki / "raw").mkdir()

    # Empty source registry
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    # A valid knowledge page
    page_content = """---
title: "Test Entity"
type: entity
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: infrastructure
classification: internal
---
This is a test entity page.
"""
    (wiki / "knowledge" / "infrastructure" / "test-entity.md").write_text(page_content)

    # A valid project page
    project_content = """---
title: "Test Project"
type: project
status: active
date_created: "2026-01-01"
date_updated: "2026-01-01"
classification: internal
---
This is a test project.
"""
    (wiki / "projects" / "active" / "test-project.md").write_text(project_content)

    return wiki


def test_valid_home_lint_passes(home_wiki: Path) -> None:
    """B01: Valid home wiki produces no errors."""
    diagnostics = lint_root(home_wiki)
    errors = [d for d in diagnostics if d.severity == Severity.ERROR]
    assert len(errors) == 0


# -----------------------------------------------------------------------
# B02: Work with classification enforcement
# -----------------------------------------------------------------------


@pytest.fixture()
def work_wiki(tmp_path: Path) -> Path:
    """Create a valid work wiki with classification enforcement."""
    wiki = tmp_path / "work-wiki"
    wiki.mkdir()

    config = generate_config("work", "Work Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    # Page WITH classification (should pass)
    page_content = """---
title: "Classified Service"
type: service
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: services
classification: confidential
---
Classified service page.
"""
    (wiki / "knowledge" / "services" / "classified-service.md").write_text(page_content)

    return wiki


def test_work_lint_with_classification(work_wiki: Path) -> None:
    """B02: Every page has classification and lint passes."""
    diagnostics = lint_root(work_wiki)
    errors = [d for d in diagnostics if d.severity == Severity.ERROR]
    assert len(errors) == 0


def test_work_lint_missing_classification(tmp_path: Path) -> None:
    """B02: Missing classification with enforcement=error produces error."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("work", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    # Page WITHOUT classification
    page_content = """---
title: "Unclassified Service"
type: service
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: services
---
No classification here.
"""
    (wiki / "knowledge" / "services" / "unclassified.md").write_text(page_content)

    diagnostics = lint_root(wiki)
    errors = [d for d in diagnostics if d.severity == Severity.ERROR and "CLASSIFICATION" in d.code]
    assert len(errors) >= 1


# -----------------------------------------------------------------------
# B06: Source and related-reference resolution
# -----------------------------------------------------------------------


def test_source_not_in_registry(tmp_path: Path) -> None:
    """B06: Page cites source not in registry — ERROR (missing evidence)."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("home", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    page_content = """---
title: "Service with Unknown Source"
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
    assert len(source_errors) >= 1


def test_related_path_not_found(tmp_path: Path) -> None:
    """B06: Related path doesn't exist — warning."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("home", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    page_content = """---
title: "Test"
type: entity
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: services
related:
  - knowledge/services/nonexistent.md
---
Content.
"""
    (wiki / "knowledge" / "services" / "test.md").write_text(page_content)

    diagnostics = lint_root(wiki)
    related_warnings = [d for d in diagnostics if "RELATED_NOT_FOUND" in d.code]
    assert len(related_warnings) >= 1


# -----------------------------------------------------------------------
# B07: Portable naming
# -----------------------------------------------------------------------


def test_portable_filenames(home_wiki: Path) -> None:
    """B07: Portable filenames pass naming check."""
    diagnostics = lint_root(home_wiki)
    naming_errors = [d for d in diagnostics if "NON_PORTABLE_NAME" in d.code]
    # Should have no naming issues for properly named files
    assert len(naming_errors) == 0


def test_platform_files_pass_naming(home_wiki: Path) -> None:
    """B07: Platform files like AGENTS.md are allowed."""
    (home_wiki / "AGENTS.md").write_text("# Agents\n")
    diagnostics = lint_root(home_wiki)
    agents_errors = [d for d in diagnostics if "AGENTS.md" in d.path and "NON_PORTABLE" in d.code]
    assert len(agents_errors) == 0


# -----------------------------------------------------------------------
# B08: Malformed content diagnostics
# -----------------------------------------------------------------------


def test_malformed_yaml(home_wiki: Path) -> None:
    """B08: Malformed YAML frontmatter is reported."""
    bad_page = """---
title: Bad Page
type: service
status: current
invalid: yaml: [
---
Body.
"""
    (home_wiki / "knowledge" / "services" / "bad-page.md").write_text(bad_page)

    diagnostics = lint_root(home_wiki)
    errors = [d for d in diagnostics if d.severity == Severity.ERROR]
    assert len(errors) >= 1


def test_invalid_enum(tmp_path: Path) -> None:
    """B08: Invalid enum values are reported."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("home", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    page_content = """---
title: "Bad Type"
type: invalid_type
status: current
verification: unverified
last_verified: null
date_created: "2026-01-01"
date_updated: "2026-01-01"
domain: services
---
Content.
"""
    (wiki / "knowledge" / "services" / "bad-type.md").write_text(page_content)

    diagnostics = lint_root(wiki)
    errors = [d for d in diagnostics if d.severity == Severity.ERROR]
    assert len(errors) >= 1


def test_missing_frontmatter(tmp_path: Path) -> None:
    """B08: Missing frontmatter is reported."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("home", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()
    (wiki / "raw" / "_sources.yaml").write_text(
        'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    )

    (wiki / "knowledge" / "services" / "no-frontmatter.md").write_text("Just plain text.")

    diagnostics = lint_root(wiki)
    errors = [d for d in diagnostics if "FRONTMATTER_MISSING" in d.code]
    assert len(errors) >= 1


def test_duplicate_source_id_in_registry(tmp_path: Path) -> None:
    """B08: Duplicate source IDs in registry are reported."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()

    config = generate_config("home", "Test")
    write_config(config, wiki)

    (wiki / "platform").mkdir()
    (wiki / "platform" / "VERSION").write_text("0.1.0-alpha\n")
    (wiki / "platform" / "templates").mkdir()
    (wiki / "knowledge" / "services").mkdir(parents=True)
    (wiki / "projects" / "active").mkdir(parents=True)
    (wiki / "raw").mkdir()

    registry_content = """schema_version: "0.1"

origins:
  origin-550e8400-e29b-41d4-a716-446655440000:
    source_type: test

sources:
  - source_id: src-20260723-abcdef01
    origin_id: origin-550e8400-e29b-41d4-a716-446655440000
    path: raw/api/test1.json
    sha256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
  - source_id: src-20260723-abcdef01
    origin_id: origin-550e8400-e29b-41d4-a716-446655440000
    path: raw/api/test2.json
    sha256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
"""
    (wiki / "raw" / "_sources.yaml").write_text(registry_content)

    diagnostics = lint_root(wiki)
    errors = [d for d in diagnostics if "DUPLICATE" in d.code or "duplicate" in d.message.lower()]
    assert len(errors) >= 1


def test_lint_is_readonly(home_wiki: Path) -> None:
    """Lint never modifies files."""
    import hashlib

    def hash_all(p: Path) -> dict[str, str]:
        hashes: dict[str, str] = {}
        for f in p.rglob("*"):
            if f.is_file():
                h = hashlib.sha256(f.read_bytes()).hexdigest()
                hashes[str(f.relative_to(p))] = h
        return hashes

    before = hash_all(home_wiki)
    lint_root(home_wiki)
    after = hash_all(home_wiki)
    assert before == after
