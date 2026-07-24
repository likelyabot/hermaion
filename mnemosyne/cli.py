"""Mnemosyne command-line interface."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

import typer

from mnemosyne import __version__
from mnemosyne.config import generate_config, write_config
from mnemosyne.errors import (
    ConfigError,
    LintError,
    RootDiscoveryError,
)
from mnemosyne.lint import Severity, format_diagnostics, lint_root
from mnemosyne.root import discover_root, validate_root

app = typer.Typer(
    name="mnemosyne",
    help="A local-first, Git-native, evidence-backed second brain for Hermes.",
    add_completion=False,
)

# ---------------------------------------------------------------------------
# Version callback
# ---------------------------------------------------------------------------


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"mnemosyne {__version__}")
        raise typer.Exit()


@app.callback()
def _app_callback(
    version: bool = typer.Option(
        False,
        "--version",
        "-v",
        callback=_version_callback,
        is_eager=True,
        expose_value=False,
        help="Show version and exit.",
    ),
) -> None:
    """Mnemosyne — a local-first, Git-native, evidence-backed second brain."""


# ---------------------------------------------------------------------------
# Shared root option
# ---------------------------------------------------------------------------


def _resolve_root(root: str | None) -> Path:
    """Resolve --root or discover automatically."""
    if root:
        return discover_root(Path(root))
    return discover_root()


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


@app.command()
def init(
    path: Path = typer.Argument(..., help="Directory to initialize the Mnemosyne instance in."),
    environment: Literal["home", "work"] = typer.Option(
        "home",
        "--environment",
        "-e",
        help="Instance environment type.",
    ),
    name: str = typer.Option(
        "Mnemosyne",
        "--name",
        "-n",
        help="Human-readable instance name.",
    ),
) -> None:
    """Initialize a new Mnemosyne instance."""
    target = path.resolve()

    # Refuse non-empty destination
    if target.exists():
        if any(target.iterdir()):
            typer.echo(f"Error: {target} exists and is not empty.", err=True)
            raise typer.Exit(1)
        typer.echo(f"Warning: {target} exists but is empty. Proceeding.")

    target.mkdir(parents=True, exist_ok=True)

    # Generate config
    config = generate_config(environment=environment, instance_name=name)
    write_config(config, target)

    # Create directory structure
    dirs = [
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
    ]
    for d in dirs:
        (target / d).mkdir(parents=True, exist_ok=True)

    # .gitkeep files
    (target / "raw" / "inbox" / ".gitkeep").touch()
    (target / "scratch" / ".gitkeep").touch()

    # platform/VERSION
    (target / "platform" / "VERSION").write_text("0.1.0-alpha\n", encoding="utf-8")

    # Empty source registry
    registry_content = 'schema_version: "0.1"\n\norigins: {}\n\nsources: []\n'
    (target / "raw" / "_sources.yaml").write_text(registry_content, encoding="utf-8")

    # .gitattributes
    (target / ".gitattributes").write_text(
        "* text=auto eol=lf\n*.json text eol=lf\n*.yaml text eol=lf\n*.yml text eol=lf\n",
        encoding="utf-8",
    )

    # .gitignore
    (target / ".gitignore").write_text(
        "# Mnemosyne instance ignores\nscratch/\nraw/inbox/\n.mnemosyne/\n",
        encoding="utf-8",
    )

    # README.md
    (target / "README.md").write_text(
        f"# {name}\n\n"
        f"Mnemosyne instance — {environment} environment.\n\n"
        f"## Configuration\n\n"
        f"See `config.yaml` for instance settings.\n",
        encoding="utf-8",
    )

    # AGENTS.md
    (target / "AGENTS.md").write_text(
        "# Mnemosyne Agent Instructions\n\n"
        "This directory is a Mnemosyne instance.\n\n"
        "Use the `mnemosyne` CLI for all operations:\n\n"
        "- ``mnemosyne init`` — initialize a new instance\n"
        "- ``mnemosyne doctor`` — inspect instance health\n"
        "- ``mnemosyne lint`` — validate knowledge and structure\n\n"
        "Do not write knowledge pages directly; use the validated CLI interface.\n"
        "\n"
        "Search and validated write operations are planned for later phases "
        "and are not available in Phase 1.\n",
        encoding="utf-8",
    )

    # Templates
    _write_templates(target / "platform" / "templates", environment)

    # Hermes integration stub
    _write_hermes_skill(target / "integrations" / "hermes")

    # --- Validate before committing ---
    try:
        diagnostics = lint_root(target)
        errors = [d for d in diagnostics if d.severity == Severity.ERROR]
        if errors:
            typer.echo(
                f"Error: Lint found {len(errors)} error(s) in the generated instance. "
                "Initialization aborted.",
                err=True,
            )
            for err in errors:
                typer.echo(f"  {err.message}", err=True)
            typer.echo(
                f"Partial instance left at {target} for inspection. Remove it manually if desired.",
                err=True,
            )
            raise typer.Exit(1)
    except Exception as lint_exc:
        typer.echo(f"Error: Lint failed during initialization: {lint_exc}", err=True)
        typer.echo(
            f"Partial instance left at {target} for inspection. Remove it manually if desired.",
            err=True,
        )
        raise typer.Exit(1)

    # Initialize Git only after validation passes
    git_env = os.environ.copy()
    git_env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    git_env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    git_env["GIT_AUTHOR_NAME"] = "mnemosyne-agent"
    git_env["GIT_AUTHOR_EMAIL"] = "mnemosyne@local"
    git_env["GIT_COMMITTER_NAME"] = "mnemosyne-agent"
    git_env["GIT_COMMITTER_EMAIL"] = "mnemosyne@local"

    try:
        subprocess.run(
            ["git", "init", "-b", "main"], cwd=target, capture_output=True, check=True, env=git_env
        )
        subprocess.run(
            ["git", "add", "."], cwd=target, capture_output=True, check=True, env=git_env
        )
        subprocess.run(
            ["git", "commit", "-m", "chore: initialize Mnemosyne instance"],
            cwd=target,
            capture_output=True,
            check=True,
            env=git_env,
        )
    except subprocess.CalledProcessError as exc:
        typer.echo(f"Error: Failed to initialize Git repository: {exc}", err=True)
        raise typer.Exit(1)

    typer.echo(f"Initialized Mnemosyne instance at {target}")
    typer.echo(f"  Environment: {environment}")
    typer.echo(f"  Name: {name}")
    typer.echo("  Schema: 0.1")
    typer.echo(f"  Lint:   {len(diagnostics)} warning(s), 0 error(s)")


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


@app.command()
def doctor(
    root: str | None = typer.Option(
        None,
        "--root",
        help="Path to the Mnemosyne wiki root.",
    ),
) -> None:
    """Inspect the health of a Mnemosyne instance."""
    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        if exc.missing_markers:
            for m in exc.missing_markers:
                typer.echo(f"  Missing: {m}", err=True)
        raise typer.Exit(1)

    # Version
    version_file = wiki_root / "platform" / "VERSION"
    version = (
        version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "unknown"
    )

    # Config
    try:
        from mnemosyne.config import load_config

        config = load_config(wiki_root)
        config_ok = True
        config_info = f"environment={config.environment}, instance={config.instance_name}"
    except ConfigError as exc:
        config_ok = False
        config_info = f"ERROR: {exc}"

    # Git status
    git_ok = (wiki_root / ".git").exists()
    git_info = "initialized" if git_ok else "not found"

    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=wiki_root,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            dirty = bool(result.stdout.strip())
            git_info += f", {'dirty' if dirty else 'clean'}"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Markers
    missing = validate_root(wiki_root)
    markers_ok = len(missing) == 0

    # Page counts
    knowledge_count = (
        sum(1 for _ in (wiki_root / "knowledge").rglob("*.md"))
        if (wiki_root / "knowledge").is_dir()
        else 0
    )
    project_count = (
        sum(1 for _ in (wiki_root / "projects").rglob("*.md"))
        if (wiki_root / "projects").is_dir()
        else 0
    )

    # Output
    typer.echo(f"Root:       {wiki_root}")
    typer.echo(f"Version:    {version}")
    typer.echo(f"Config:     {'OK' if config_ok else 'FAIL'} — {config_info}")
    typer.echo(f"Markers:    {'OK' if markers_ok else f'MISSING {len(missing)}'}")
    if missing:
        for m in missing:
            typer.echo(f"  Missing: {m}")
    typer.echo(f"Git:        {git_info}")
    typer.echo(f"Pages:      {knowledge_count} knowledge, {project_count} projects")
    typer.echo(f"Python:     {sys.version.split()[0]}")

    if not markers_ok:
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# lint
# ---------------------------------------------------------------------------


@app.command()
def lint(
    root: str | None = typer.Option(
        None,
        "--root",
        help="Path to the Mnemosyne wiki root.",
    ),
    fmt: Literal["text", "json"] = typer.Option(
        "text",
        "--format",
        help="Output format.",
    ),
) -> None:
    """Validate a Mnemosyne instance (read-only)."""
    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    try:
        diagnostics = lint_root(wiki_root)
    except LintError as exc:
        typer.echo(f"Lint execution error: {exc}", err=True)
        raise typer.Exit(2)

    if diagnostics:
        typer.echo(format_diagnostics(diagnostics, fmt=fmt))
    else:
        typer.echo("OK — no issues found.")

    errors = [d for d in diagnostics if d.severity == Severity.ERROR]
    if errors:
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Template writers
# ---------------------------------------------------------------------------


def _write_templates(templates_dir: Path, environment: str) -> None:
    """Write knowledge/project page templates."""
    classification = "confidential" if environment == "work" else "internal"

    templates = {
        "entity.md": {
            "title": "Entity Name",
            "type": "entity",
            "status": "current",
            "verification": "unverified",
            "last_verified": None,
            "date_created": None,
            "date_updated": None,
            "domain": "infrastructure",
            "classification": classification,
        },
        "service.md": {
            "title": "Service Name",
            "type": "service",
            "status": "current",
            "verification": "source-backed",
            "last_verified": None,
            "date_created": None,
            "date_updated": None,
            "domain": "services",
            "classification": classification,
            "sources": [],
        },
        "incident.md": {
            "title": "Incident Title",
            "type": "incident",
            "status": "current",
            "verification": "source-backed",
            "last_verified": None,
            "date_created": None,
            "date_updated": None,
            "domain": "incidents",
            "classification": classification,
            "sources": [],
        },
        "decision.md": {
            "title": "Decision Title",
            "type": "decision",
            "status": "current",
            "verification": "source-backed",
            "last_verified": None,
            "date_created": None,
            "date_updated": None,
            "domain": "incidents",
            "classification": classification,
            "sources": [],
        },
        "runbook.md": {
            "title": "Runbook Title",
            "type": "runbook",
            "status": "current",
            "verification": "source-backed",
            "last_verified": None,
            "date_created": None,
            "date_updated": None,
            "domain": "services",
            "classification": classification,
            "sources": [],
            "last_tested": None,
        },
        "project.md": {
            "title": "Project Name",
            "type": "project",
            "status": "active",
            "date_created": None,
            "date_updated": None,
            "classification": classification,
        },
    }

    for name, frontmatter in templates.items():
        import yaml as _yaml

        body_lines = []
        if name == "entity.md":
            body_lines = ["## Description\n", "", "## Evidence\n", "", "## Open Questions\n"]
        elif name == "service.md":
            body_lines = [
                "## Description\n",
                "",
                "## Configuration\n",
                "",
                "## Evidence\n",
                "",
                "## Open Questions\n",
            ]
        elif name == "incident.md":
            body_lines = [
                "## Timeline\n",
                "",
                "## Root Cause\n",
                "",
                "## Resolution\n",
                "",
                "## Evidence\n",
            ]
        elif name == "decision.md":
            body_lines = [
                "## Decision\n",
                "",
                "## Context\n",
                "",
                "## Consequences\n",
                "",
                "## Evidence\n",
            ]
        elif name == "runbook.md":
            body_lines = ["## Procedure\n", "", "## Verification Steps\n", "", "## Evidence\n"]
        elif name == "project.md":
            body_lines = ["## Goals\n", "", "## Status\n", "", "## Next Steps\n"]

        body_text = "".join(body_lines)
        yaml_block = _yaml.dump(
            frontmatter, default_flow_style=False, sort_keys=False, allow_unicode=True
        )
        content = f"---\n{yaml_block}---\n{body_text}"
        (templates_dir / name).write_text(content, encoding="utf-8")


def _write_hermes_skill(integrations_dir: Path) -> None:
    """Write the Hermes SKILL.md integration contract."""
    skill_content = """# Mnemosyne — Hermes Integration

> Mnemosyne is a local-first, Git-native, evidence-backed second brain.
> This skill defines the supported Hermes integration contract.

## Overview

Mnemosyne is designed, implemented, and tested primarily for Hermes.
Integrations for other agents are community-supported and best-effort.

## Installation

```bash
python -m pip install -e /path/to/mnemosyne
```

## Usage

### Initialize a new instance

```bash
mnemosyne init ./my-wiki --environment home --name "My Mnemosyne"
```

### Inspect instance health

```bash
mnemosyne doctor --root ./my-wiki
```

### Validate knowledge and structure

```bash
mnemosyne lint --root ./my-wiki
```

## Integration loop

When answering installation-specific questions:

1. **Retrieve** relevant Mnemosyne pages and projects.
2. **Inspect** evidence level and freshness.
3. **Verify** live state when the question depends on current conditions.
4. **Complete** the user task.
5. **Decide** whether the result is durable.
6. **Preserve** useful source evidence.
7. **Update** Mnemosyne through its validated CLI interface.

## Safety rules

- Use the `mnemosyne` CLI for all operations; do not write files directly.
- Read-only commands (`doctor`, `lint`) never modify the repository.
- Automated writes require a clean Git repository.
- Secrets must not enter the repository.
- Classification policy must be respected.
"""
    (integrations_dir / "SKILL.md").write_text(skill_content, encoding="utf-8")
