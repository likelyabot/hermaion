# Changelog

All notable changes to Mnemosyne will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Phase 2A: Source registry and immutable evidence domain layer
- Phase 2B: Transaction engine — BEGIN/COMMIT/ROLLBACK with file-based locking,
  append-only transaction log, and journal-based rollback. Production ingestion
  no longer requires ``--dry-run``; the CLI now supports both single-command
  (``mnemosyne source ingest <file> --origin <id>``) and two-phase workflows
  (``mnemosyne source ingest --dry-run --format json > plan.json`` followed by
  ``mnemosyne apply plan.json``).
- Repository locking: File-based lock in ``.mnemosyne/transaction.lock`` with
  timeout, stale-lock detection (default 1-hour threshold), and context manager.
  Prevents concurrent transactions from corrupting the repository.
- Transaction log: Append-only ``raw/.transactions.yaml`` audit trail recording
  transaction ID, timestamps, actions, and registry hashes before/after.
  Provides idempotency — re-applying a committed transaction is a no-op.
- Transaction engine (``mnemosyne.transaction``): ``plan_and_apply()`` for single-command
  ingestion and ``apply_plan()`` for explicit two-phase application. Implements
  v4.1.1 transaction safety: clean Git index requirement, stale plan detection
  via registry hash, proposed registry validation, backup-and-rollback on failure,
  and Git-based audit commits.
- CLI: Lifted ``--dry-run`` gates on ``origin add`` and ``source ingest`` commands.
  Added ``mnemosyne apply <plan.json>`` for explicit plan approval workflows.
- 37 new tests covering locking (10 tests), transaction log (10 tests), and
  transaction engine (17 tests). Total test count: 361 passing.
- ``.mnemosyne/`` added to ``.gitignore`` to prevent lock files from polluting Git.

- Source registry repository: load, validate, and serialize ``raw/_sources.yaml``
  deterministically; reject malformed YAML, duplicate IDs, invalid references,
  and unsafe paths.
- Origin service: opaque ``origin-<UUIDv4>`` identity, sanitized locators
  (credentials stripped), provisional origins with ``review_required``, no
  fuzzy matching or auto-merge.
- Identifier generation: ``origin-``, ``src-``, ``txn-`` IDs with injectable
  clock/random/UUID providers for deterministic tests.
- Exact-byte source inspection: binary-mode reading, SHA-256, text/binary
  classification, directory/missing-file rejection.
- Portable raw destination planning: deterministic paths under ``raw/<category>/``,
  collision-resistant filenames, traversal and Windows-name rejection.
- Immutable ingestion planning (``IngestionPlan``): domain-decision to staging
  without live mutation. Covers create-origin, create-source, append-observation,
  and no-op/rejected actions.
- Staging layer: writes only to an explicitly supplied isolated directory;
  verifies staged SHA-256 hashes; never touches live registry or raw tree.
- Deduplication: same origin + same SHA-256 appends observation; different
  bytes or different origins create new source records.
- A → B → A content reversion: original records preserved, observations
  appended, current-state resolves correctly.
- Current-content resolution: deterministic ordering by ``observed_at``,
  ``recorded_at``, ``transaction_id``, ``source_id`` (descending lexical).
- Secret preflight scanning: integrates ``detect-secrets`` (optional dependency).
  Text-like content scanned, binary skipped, findings report category/file/line
  without exposing secret values. High-confidence findings reject the plan.
- CLI commands: ``mnemosyne source inspect``, ``source verify``,
  ``source ingest``, ``origin add``, ``apply``.
  Production ingestion uses the transaction engine (Phase 2B).
- 159 new tests covering scenarios C01–C08 and Phase 2A safety edge cases:
  staging isolation, stale plan detection, collision handling, timezone
  ordering, locator sanitization, secret scanner failure modes, and path
  safety.
- Stale plan detection: SHA-256-based registry comparison prevents applying
  plans generated against outdated registries.
- Staging isolation hardening: 8 diagnostic codes for path escape, symlink
  escape, target collision, and wiki-root misuse. Exclusive staging mode
  with SHA-256 verification and automatic cleanup.
- Bounded collision handling: Source ID and raw path collision retry with
  configurable limits and deterministic fallback.
- Extended locator sanitization: Structured URL parsing for all credential
  patterns (userinfo, query params, headers, fragments), case-insensitive
  key matching, and percent-encoded value detection.
- Plan invariants: Rejected plans must have rejection_reason; accepted plans
  require valid source_action, raw_file_created requires destination.
- Secret scanning as optional dependency: ``[secret-scanning]`` extra with
  ``detect-secrets>=1.5``; scanner failures reject plans rather than
  silently passing.
- Timezone-aware current-state resolution: RFC 3339 timestamp ordering
  handles cross-timezone observations correctly.

## [0.1.0a1] — 2026-07-23

### Added

- Package scaffold and Python 3.11+ packaging
- CLI with `init`, `doctor`, and `lint` commands
- Deterministic wiki-root discovery (`--root`, `MNEMOSYNE_ROOT`, Git)
- Instance marker validation
- Configuration model with Pydantic validation (home and work presets)
- Knowledge page model (entity, service, incident, decision, runbook)
- Project page model (active, blocked, completed, abandoned)
- Source-registry structural models (Origin, SourceRecord, Observation)
- Markdown frontmatter parser
- Read-only lint engine with structured diagnostics
- Synthetic example wiki (`examples/home-lab-demo/`)
- Hermes integration skill contract (`integrations/hermes/SKILL.md`)
- Unit and integration tests for Phase 1 scenarios (A01–A05, B01–B08)
- Linux CI workflow (GitHub Actions)
- Ruff, mypy, and pytest configuration
- MIT License (Copyright (c) 2026 Mnemosyne Project)
