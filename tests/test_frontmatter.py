"""Tests for Markdown frontmatter parsing."""

from __future__ import annotations

from mnemosyne.markdown import format_frontmatter, parse_frontmatter


def test_parse_valid_frontmatter() -> None:
    """Parse valid YAML frontmatter."""
    text = """---
title: Test Page
type: service
status: current
sources:
  - src-20260723-abcdef01
---
This is the body text.
"""
    fm, body = parse_frontmatter(text)
    assert fm["title"] == "Test Page"
    assert fm["type"] == "service"
    assert fm["sources"] == ["src-20260723-abcdef01"]
    assert "body text" in body


def test_parse_no_frontmatter() -> None:
    """No frontmatter returns empty dict and full text."""
    text = "Just plain text without frontmatter."
    fm, body = parse_frontmatter(text)
    assert fm == {}
    assert body == text


def test_parse_empty_frontmatter() -> None:
    """Empty frontmatter block."""
    text = """---
---
Body only.
"""
    fm, body = parse_frontmatter(text)
    assert fm == {}
    assert "Body only" in body


def test_parse_with_null_values() -> None:
    """Frontmatter with null values."""
    text = """---
title: Test
last_verified: null
sources: []
---
Body.
"""
    fm, _body = parse_frontmatter(text)
    assert fm["title"] == "Test"
    assert fm["last_verified"] is None
    assert fm["sources"] == []


def test_parse_preserves_body() -> None:
    """Body text is preserved exactly."""
    body_text = "# Header\n\nParagraph with **markdown**.\n\n- list item"
    text = f"---\ntitle: Test\n---\n{body_text}"
    _fm, body = parse_frontmatter(text)
    assert body == body_text


def test_parse_bom() -> None:
    """Strip UTF-8 BOM."""
    text = "\ufeff---\ntitle: Test\n---\nBody"
    fm, _body = parse_frontmatter(text)
    assert fm["title"] == "Test"


def test_format_and_parse_roundtrip() -> None:
    """Format then parse produces equivalent data."""
    original = {
        "title": "Roundtrip",
        "type": "entity",
        "status": "current",
        "sources": ["src-00000001-abcd1234"],
    }
    body = "Some body text."
    formatted = format_frontmatter(original, body)
    fm, parsed_body = parse_frontmatter(formatted)
    assert fm["title"] == original["title"]
    assert fm["type"] == original["type"]
    assert fm["sources"] == original["sources"]
    assert parsed_body == body
