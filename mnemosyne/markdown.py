"""Markdown frontmatter parsing for Mnemosyne pages."""

from __future__ import annotations

from typing import Any

import yaml


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter delimited by ``---`` from *text*.

    Returns ``(frontmatter_dict, body_text)``.
    If no valid frontmatter is found, returns ``( {}, text )``.
    """
    text = text.lstrip("\ufeff")  # Strip BOM
    if not text.startswith("---"):
        return {}, text

    # Find the closing delimiter
    lines = text.split("\n")
    if len(lines) < 2:
        return {}, text

    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break

    if end_idx < 0:
        return {}, text

    yaml_block = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :])

    try:
        frontmatter = yaml.safe_load(yaml_block)
    except yaml.YAMLError:
        frontmatter = {}

    if not isinstance(frontmatter, dict):
        frontmatter = {}

    return frontmatter, body


def format_frontmatter(data: dict[str, Any], body: str) -> str:
    """Format *data* as YAML frontmatter with *body* below it."""
    yaml_block = yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return f"---\n{yaml_block}---\n{body.lstrip()}"
