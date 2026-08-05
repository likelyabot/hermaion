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
    ValidationError,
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
# Phase 2A — Source inspection (read-only)
# ---------------------------------------------------------------------------


@app.command("source")
def source_main() -> None:
    """Source inspection and verification (read-only)."""
    pass


# Source subcommand group
source_app = typer.Typer(
    help="Source inspection and verification (read-only).",
    add_completion=False,
)
app.add_typer(source_app, name="source")


# Origin management (dry-run only during Phase 2A)
origin_app = typer.Typer(
    help="Manage source origins (--dry-run only).",
    add_completion=False,
)
app.add_typer(origin_app, name="origin")


@origin_app.command("add")
def origin_add(
    source_type: str = typer.Option(
        ...,
        "--source-type",
        help="Source type (e.g. live-api, web-capture).",
    ),
    system: str | None = typer.Option(
        None,
        "--system",
        help="System name (optional).",
    ),
    locator: str | None = typer.Option(
        None,
        "--locator",
        help="Source locator URL.",
    ),
    note: str | None = typer.Option(
        None,
        "--note",
        help="Human-readable note.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Preview the plan without applying it.",
    ),
    provisional: bool = typer.Option(
        False,
        "--provisional",
        help="Mark as provisional origin (review_required: true).",
    ),
    root: str | None = typer.Option(
        None,
        "--root",
        help="Path to the Mnemosyne wiki root.",
    ),
) -> None:
    """Plan or apply adding a new origin.

    Without --dry-run, applies the origin creation to the live wiki
    using the transaction engine (lock, backup, commit, rollback).
    """
    from mnemosyne.origins import OriginService
    from mnemosyne.plans import IngestionPlan, SourceAction
    from mnemosyne.registry import compute_registry_sha256, load_registry, serialize_registry
    from mnemosyne.transaction import apply_plan

    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    # Load current registry
    registry_path = wiki_root / "raw" / "_sources.yaml"
    try:
        registry = load_registry(registry_path)
    except Exception as exc:
        typer.echo(f"Error loading registry: {exc}", err=True)
        raise typer.Exit(2)

    service = OriginService(registry)
    starting_hash = compute_registry_sha256(registry)

    if provisional:
        plan_obj = service.plan_add_provisional_origin(
            source_type=source_type,
            locator=locator,
            system=system,
            note=note,
        )
    else:
        plan_obj = service.plan_add_origin(
            source_type=source_type,
            locator=locator,
            system=system,
            note=note,
        )

    # Build proposed registry for hash computation
    proposed_registry = registry.model_copy(deep=True)
    proposed_registry.origins[plan_obj.origin_id] = plan_obj.origin
    resulting_hash = compute_registry_sha256(proposed_registry)

    ingestion_plan = IngestionPlan(
        transaction_id=f"txn-origin-{plan_obj.origin_id}",
        starting_registry_hash=starting_hash,
        origin_id=plan_obj.origin_id,
        origin_action="create-origin",
        source_action=SourceAction(action="no-op"),
        proposed_registry_yaml=serialize_registry(proposed_registry),
        resulting_registry_sha256=resulting_hash,
    )

    if dry_run:
        typer.echo("=== Origin Plan (dry-run) ===")
        typer.echo(f"Origin ID:         {plan_obj.origin_id}")
        typer.echo(f"Action:            {plan_obj.action}")
        typer.echo(f"Source type:       {plan_obj.origin.source_type}")
        typer.echo(f"System:            {plan_obj.origin.system or '(not set)'}")
        typer.echo(f"Locator:           {plan_obj.origin.locator or '(not set)'}")
        typer.echo(f"Note:              {plan_obj.origin.note or '(not set)'}")
        typer.echo(f"Review required:   {plan_obj.origin.review_required}")
        typer.echo(f"Starting hash:     {starting_hash}")
        typer.echo(f"Resulting hash:    {resulting_hash}")
        return

    # Apply with transaction safety
    try:
        result = apply_plan(ingestion_plan, wiki_root)
        if result.success:
            typer.echo(f"Origin added: {plan_obj.origin_id}")
            typer.echo(f"  Source type: {plan_obj.origin.source_type}")
            typer.echo(f"  Transaction: {result.transaction_id}")
            for action in result.actions_applied:
                typer.echo(f"  Action: {action}")
        else:
            typer.echo(f"Error: Transaction failed: {result.error}", err=True)
            raise typer.Exit(1)
    except Exception as exc:
        typer.echo(f"Error applying origin: {exc}", err=True)
        raise typer.Exit(1)


@source_app.command()
def inspect(
    file_path: Path = typer.Argument(..., help="Path to the source file to inspect."),
    root: str | None = typer.Option(
        None,
        "--root",
        help="Path to the Mnemosyne wiki root (for path validation).",
    ),
    fmt: Literal["text", "json"] = typer.Option(
        "text",
        "--format",
        help="Output format.",
    ),
) -> None:
    """Inspect a source file (read-only).

    Shows file size, SHA-256 hash, and binary/text classification.
    Does not modify the repository.
    """
    from mnemosyne.source_inspection import inspect_source

    wiki_root: Path | None = None
    if root:
        try:
            wiki_root = discover_root(Path(root))
        except RootDiscoveryError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(1)

    try:
        inspection = inspect_source(file_path, wiki_root=wiki_root)
    except FileNotFoundError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    except IsADirectoryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    if fmt == "json":
        import json as _json

        typer.echo(
            _json.dumps(
                {
                    "path": str(inspection.path),
                    "sha256": inspection.sha256,
                    "size": inspection.size,
                    "is_binary": inspection.is_binary,
                    "is_text": inspection.is_text,
                    "media_type_hint": inspection.media_type_hint,
                }
            )
        )
    else:
        typer.echo(f"Path:          {inspection.path}")
        typer.echo(f"SHA-256:       {inspection.sha256}")
        typer.echo(f"Size:          {inspection.size} bytes")
        typer.echo(f"Binary:        {inspection.is_binary}")
        typer.echo(f"Text:          {inspection.is_text}")
        typer.echo(f"Media hint:    {inspection.media_type_hint}")


@source_app.command()
def verify(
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
    """Verify source file hashes against the registry (read-only).

    Checks that every source record's SHA-256 matches the actual file
    on disk.  Does not modify the repository.
    """
    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    registry_path = wiki_root / "raw" / "_sources.yaml"
    try:
        from mnemosyne.registry import load_registry

        registry = load_registry(registry_path)
    except Exception as exc:
        typer.echo(f"Error loading registry: {exc}", err=True)
        raise typer.Exit(2)

    results: list[dict] = []
    for src in registry.sources:
        # Validate path safety before joining
        from mnemosyne.path_safety import PathSafetyError, validate_repo_relative_path

        try:
            resolved_path = validate_repo_relative_path(
                src.path,
                root=wiki_root,
                required_prefix="raw",
                allow_symlinks=False,
                label="source registry path",
            )
        except PathSafetyError as exc:
            results.append(
                {
                    "source_id": src.source_id,
                    "path": src.path,
                    "status": "error",
                    "error": f"Path safety: {exc}",
                }
            )
            continue

        if not resolved_path.exists():
            results.append(
                {
                    "source_id": src.source_id,
                    "path": src.path,
                    "status": "missing",
                    "expected_sha256": src.sha256,
                }
            )
            continue

        try:
            from mnemosyne.registry import verify_source_hash

            actual_hash = verify_source_hash(resolved_path)
            match = actual_hash == src.sha256
            results.append(
                {
                    "source_id": src.source_id,
                    "path": src.path,
                    "status": "ok" if match else "mismatch",
                    "expected_sha256": src.sha256,
                    "actual_sha256": actual_hash,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "source_id": src.source_id,
                    "path": src.path,
                    "status": "error",
                    "error": str(exc),
                }
            )

    if fmt == "json":
        import json as _json

        typer.echo(_json.dumps(results, indent=2))
    else:
        for r in results:
            status_icon = {"ok": "✓", "missing": "✗", "mismatch": "✗", "error": "✗"}.get(
                r["status"], "?"
            )
            typer.echo(f"  {status_icon} {r['source_id']} [{r['status']}] {r['path']}")
            if r["status"] == "mismatch":
                typer.echo(f"      Expected: {r['expected_sha256']}")
                typer.echo(f"      Actual:   {r['actual_sha256']}")
            elif r["status"] == "error":
                typer.echo(f"      {r['error']}")

    errors = [r for r in results if r["status"] != "ok"]
    if errors:
        typer.echo(f"\n{len(errors)} source(s) failed verification.", err=True)
        raise typer.Exit(1)

    if not results:
        typer.echo("No source records to verify.")
    else:
        typer.echo(f"\nAll {len(results)} source(s) verified OK.")


# ---------------------------------------------------------------------------
# Phase 2A — Ingestion planning (--dry-run only)
# ---------------------------------------------------------------------------


@source_app.command("ingest")
def ingest(
    file_path: Path = typer.Argument(..., help="Path to the source file to ingest."),
    origin_id: str = typer.Option(..., "--origin", help="Origin ID to associate with this source."),
    source_type: str = typer.Option(
        "live-api", "--source-type", help="Source type (e.g. live-api, web-capture)."
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Preview the plan without applying it.",
    ),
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
    """Plan or apply source ingestion.

    Inspects the source file, builds a validated ingestion plan, and
    reports what would happen.  Without --dry-run, applies the plan
    to the live repository using the transaction engine.
    """
    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    # Load registry
    registry_path = wiki_root / "raw" / "_sources.yaml"
    try:
        from mnemosyne.registry import load_registry

        registry = load_registry(registry_path)
    except Exception as exc:
        typer.echo(f"Error loading registry: {exc}", err=True)
        raise typer.Exit(2)

    # Validate origin exists
    from mnemosyne.identifiers import validate_origin_id

    try:
        validate_origin_id(origin_id)
    except ValueError as exc:
        typer.echo(f"Error: Invalid origin ID: {exc}", err=True)
        raise typer.Exit(1)

    # Mandatory secret scan
    from mnemosyne.secret_scan import scan_content

    try:
        raw_content = file_path.read_bytes()
        is_binary = b"\x00" in raw_content[:8192]
        scan_result = scan_content(raw_content, is_binary=is_binary, filename=file_path.name)
    except ValidationError as scan_err:
        typer.echo(f"Error: Secret scan failed: {scan_err}", err=True)
        raise typer.Exit(1)

    # Build planner
    from mnemosyne.identifiers import SystemClock, SystemRandom
    from mnemosyne.ingestion import IngestionPlanner
    from mnemosyne.transaction import plan_and_apply

    clock = SystemClock()
    random = SystemRandom()
    planner = IngestionPlanner(registry, wiki_root, _clock=clock, _random=random)

    # Inspect and plan
    try:
        plan = planner.plan_ingest(
            source_path=file_path,
            origin_id=origin_id,
            source_type=source_type,
            secret_scan_result=scan_result,
        )
    except Exception as exc:
        typer.echo(f"Error planning ingestion: {exc}", err=True)
        raise typer.Exit(1)

    if plan.rejected:
        typer.echo(f"Error: Plan rejected: {plan.rejection_reason}", err=True)
        raise typer.Exit(1)

    if dry_run:
        if fmt == "json":
            import json as _json

            typer.echo(_json.dumps(plan.to_dict(), indent=2))
        else:
            typer.echo("=== Ingestion Plan (dry-run) ===")
            typer.echo(f"Transaction ID:     {plan.transaction_id}")
            typer.echo(f"Origin:            {plan.origin_id}")
            typer.echo(f"Origin action:     {plan.origin_action}")
            typer.echo(f"Source action:     {plan.source_action.action}")
            if plan.source_id:
                typer.echo(f"Source ID:         {plan.source_id}")
            typer.echo(f"SHA-256:           {plan.input_sha256}")
            typer.echo(f"Size:              {plan.input_size} bytes")
            typer.echo(f"Raw file created:  {plan.raw_file_created}")
            if plan.planned_raw_destination:
                typer.echo(f"Raw destination:   {plan.planned_raw_destination}")
            typer.echo(f"Observation:       {plan.observation_appended}")
            typer.echo(f"Rejected:          {plan.rejected}")
            if plan.rejection_reason:
                typer.echo(f"Reason:            {plan.rejection_reason}")
            if plan.warnings:
                for w in plan.warnings:
                    typer.echo(f"Warning:           [{w.code}] {w.message}")
        return

    # Apply with transaction safety
    try:
        result = plan_and_apply(
            source_path=file_path,
            wiki_root=wiki_root,
            origin_id=origin_id,
            source_type=source_type,
            secret_scan_result=scan_result,
        )
        if result.success:
            typer.echo("=== Ingestion Applied ===")
            typer.echo(f"Transaction ID:     {result.transaction_id}")
            typer.echo(f"Source action:      {plan.source_action.action}")
            if plan.source_id:
                typer.echo(f"Source ID:          {plan.source_id}")
            for action in result.actions_applied:
                typer.echo(f"Action:             {action}")
            for raw in result.raw_files_created:
                typer.echo(f"Raw file created:   {raw}")
        else:
            typer.echo(f"Error: Transaction failed: {result.error}", err=True)
            raise typer.Exit(1)
    except Exception as exc:
        typer.echo(f"Error applying ingestion: {exc}", err=True)
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Phase 2B — Transaction apply
# ---------------------------------------------------------------------------


@app.command("apply")
def apply_plan_cmd(
    plan_file: Path = typer.Argument(..., help="Path to the plan JSON file to apply."),
    root: str | None = typer.Option(
        None,
        "--root",
        help="Path to the Mnemosyne wiki root.",
    ),
) -> None:
    """Apply a saved ingestion plan to the live wiki.

    Loads a plan file (from --dry-run --format json), verifies it against
    the current state, and applies it with transaction safety.

    The plan file is created by running:
        mnemosyne source ingest <file> --origin <id> --dry-run --format json > plan.json

    Or by the planner API directly.
    """
    from mnemosyne.plans import IngestionPlan
    from mnemosyne.transaction import apply_plan

    try:
        wiki_root = _resolve_root(root)
    except RootDiscoveryError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    # Load and reconstruct the plan
    try:
        plan_data = plan_file.read_text(encoding="utf-8")
        import json as _json

        plan_dict = _json.loads(plan_data)
        plan = IngestionPlan.from_dict(plan_dict)
    except Exception as exc:
        typer.echo(f"Error loading plan file: {exc}", err=True)
        raise typer.Exit(1)

    if plan.rejected:
        typer.echo(f"Error: Plan is rejected: {plan.rejection_reason}", err=True)
        raise typer.Exit(1)

    # Apply with transaction safety
    try:
        result = apply_plan(plan, wiki_root)
        if result.success:
            typer.echo("=== Plan Applied Successfully ===")
            typer.echo(f"Transaction ID:     {result.transaction_id}")
            for action in result.actions_applied:
                typer.echo(f"Action:             {action}")
            typer.echo(f"Registry hash:      {result.registry_hash_after}")
        else:
            typer.echo(f"Error: Transaction failed: {result.error}", err=True)
            raise typer.Exit(1)
    except Exception as exc:
        typer.echo(f"Error applying plan: {exc}", err=True)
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
