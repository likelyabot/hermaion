# Changelog

All notable changes to Mnemosyne will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
