# Mnemosyne v0.1 — Phase 1 Implementation Backlog

> Phase 1 delivers an installable package, a clear instance layout, root discovery, configuration and page models, deterministic linting, a synthetic example, and a usable quick start.
>
> **Release target:** `v0.1.0-alpha`  
> **License:** MIT — Copyright (c) 2026 Mnemosyne Project  
> It does **not** implement source ingestion, write transactions, recovery, search, freshness reports, or autonomous Hermes updates.

---

## 1. Phase objective

A new user should be able to:

```bash
python -m pip install -e .
mnemosyne init ./demo-wiki
mnemosyne doctor --root ./demo-wiki
mnemosyne lint --root ./demo-wiki
python -m pytest
```

At the end of Phase 1:

- The package installs cleanly on Python 3.11+.
- The CLI initializes a valid synthetic Mnemosyne instance.
- Root discovery is deterministic and marker-validated.
- Config, knowledge pages, project pages, origins, and source records have executable models.
- Lint reports structured errors and warnings without changing files.
- The Hermes integration exists as documentation and an initial skill contract only.
- Non-Hermes integrations are not part of the supported Phase 1 scope.
- The repository is ready for Phase 2 source-registry behavior.

---

## 2. Scope boundaries

### Included

- Public repository scaffolding
- Python packaging
- CLI shell
- `init`, `doctor`, and `lint`
- Root discovery
- Instance marker validation
- Configuration model
- Knowledge and project models
- Source-registry structural models
- Frontmatter parser
- Portable filename checks
- Cross-reference linting
- Classification linting
- Verification/date linting
- Synthetic example wiki
- Hermes integration stub and skill contract
- Unit and integration tests for Phase 1 scenarios
- README quick start
- Basic CI configuration

### Explicitly excluded

- Source capture or `ingest`
- Origin creation commands
- Raw deduplication
- Transaction locks and journals
- Automated Git commits
- Crash recovery
- Secret scanning integration
- Search
- Freshness calculations
- Generated index/activity reports
- Project promotion automation
- Live-system verification
- Schema migrations
- Publishing to PyPI

No excluded feature should be partially implemented behind an undocumented flag.

---

## 3. Target repository structure

```text
mnemosyne/
├── README.md
├── LICENSE                 # Standard MIT License text
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── pyproject.toml
├── .gitignore
├── .gitattributes
├── docs/
│   ├── architecture.md
│   ├── concepts.md
│   ├── agent-integration.md
│   └── design-history/
│
├── mnemosyne/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── root.py
│   ├── config.py
│   ├── models.py
│   ├── frontmatter.py
│   ├── lint.py
│   └── errors.py
│
├── platform/
│   └── templates/
│       ├── README.md
│       ├── AGENTS.md
│       ├── config.yaml
│       ├── entity.md
│       ├── service.md
│       ├── incident.md
│       ├── decision.md
│       ├── runbook.md
│       └── project.md
│
├── integrations/
│   └── hermes/
│       └── SKILL.md
│
├── examples/
│   └── home-lab-demo/
│
└── tests/
    ├── fixtures/
    ├── test_cli.py
    ├── test_root.py
    ├── test_config.py
    ├── test_models.py
    ├── test_frontmatter.py
    ├── test_lint.py
    └── test_init.py
```

The installable package is `mnemosyne`. The console command is `mnemosyne`.

---

## 4. Technical choices

### Runtime and platform support

- Python 3.11 or newer
- Linux is the reference and release-blocking platform
- Windows and macOS are best-effort in v0.1; portability should be preserved where practical
- Pydantic 2 for executable models
- PyYAML for YAML
- Typer for CLI

Phase 1 does not need `portalocker` or `detect-secrets`; add them in the phase that uses them rather than declaring unused dependencies.

### Development tooling

Recommended:

- pytest
- pytest-cov
- ruff
- mypy

### Packaging

Suggested `pyproject.toml` shape:

```toml
[build-system]
requires = ["setuptools>=77.0.3"]
build-backend = "setuptools.build_meta"

[project]
name = "mnemosyne"
version = "0.1.0a1"
description = "A local-first, Git-native, evidence-backed second brain for Hermes"
readme = "README.md"
requires-python = ">=3.11"
license = "MIT"
license-files = ["LICENSE"]
dependencies = [
  "pydantic>=2.8,<3",
  "PyYAML>=6,<7",
  "typer>=0.12,<1",
]

[project.scripts]
mnemosyne = "mnemosyne.cli:app"
```

The repository, distribution, import package, and CLI are all named `mnemosyne`. Registry-name availability must be confirmed before publishing to PyPI; any unavoidable distribution-name change must not change the import package or CLI.

---

## 5. Work packages

## P1.1 — Repository and package scaffold

### Tasks

- [ ] Create the target repository tree.
- [ ] Add `pyproject.toml` and console entry point.
- [ ] Add package version in `mnemosyne/__init__.py`.
- [ ] Add `python -m mnemosyne` support through `__main__.py`.
- [ ] Add typed exception hierarchy in `errors.py`.
- [ ] Add the standard MIT `LICENSE` text with `Copyright (c) 2026 Mnemosyne Project`.
- [ ] Add root README, changelog, contributing, and security stubs.
- [ ] State in `CONTRIBUTING.md` that no CLA is required and contributions are submitted under the MIT License.
- [ ] Add `.gitignore` and `.gitattributes`.
- [ ] Configure pytest, ruff, and mypy.
- [ ] Add a Linux CI workflow for supported Python versions.
- [ ] Add non-blocking Windows and macOS smoke jobs when practical.

### Acceptance criteria

```bash
python -m pip install -e .
mnemosyne --help
python -m mnemosyne --help
python -m pytest
```

All commands succeed in a clean environment.

### Suggested commit

```text
build: scaffold Mnemosyne Python package and CLI
```

---

## P1.2 — Root discovery and instance markers

### Tasks

- [ ] Implement `discover_root(explicit_root: Path | None) -> Path`.
- [ ] Apply precedence: explicit `--root`, `MNEMOSYNE_ROOT`, Git root, error.
- [ ] Validate required markers.
- [ ] Do not fall back after an explicit or environment-supplied candidate fails validation.
- [ ] Return structured errors containing missing marker paths.
- [ ] Normalize paths without following repository-escaping symlinks unexpectedly.
- [ ] Implement `mnemosyne doctor` to print root, version, marker status, Git status availability, and Python version.

### Required markers

```text
config.yaml
platform/VERSION
platform/templates/
knowledge/
projects/
raw/_sources.yaml
```

### Tests

Cover scenarios A03–A05 plus:

- Explicit valid root
- Environment valid root
- Nested path inside valid Git repository
- Missing Git executable produces a clear discovery error when no explicit root exists

### Acceptance criteria

```bash
mnemosyne doctor --root examples/home-lab-demo
```

prints a successful diagnostic report and exits 0.

### Suggested commit

```text
feat: add Mnemosyne root discovery and doctor command
```

---

## P1.3 — Configuration model

### Tasks

- [ ] Implement Pydantic models for configuration sections.
- [ ] Validate environment (`home` or `work`).
- [ ] Validate classification and approval values.
- [ ] Validate positive freshness windows and lock timeout.
- [ ] Support loading `config.yaml` from a discovered root.
- [ ] Reject unknown top-level keys by default, or document a deliberate compatibility policy.
- [ ] Provide user-readable validation paths such as `freshness.service_days`.

### Model outline

```text
MnemosyneConfig
├── versions
├── environment / instance_name
├── freshness
├── classification
├── approvals
├── transactions
├── search
├── security
└── git
```

### Tests

- Valid home config
- Valid work config
- Missing required section
- Invalid enum
- Non-positive day values
- Unknown key behavior
- Helpful validation output

### Suggested commit

```text
feat: add validated Mnemosyne configuration model
```

---

## P1.4 — Frontmatter and page models

### Tasks

- [ ] Implement a safe Markdown frontmatter parser.
- [ ] Preserve body text exactly when reading.
- [ ] Implement `KnowledgePage` and `ProjectPage` Pydantic models.
- [ ] Implement type/status/verification enums.
- [ ] Implement conditional validation rules.
- [ ] Implement classification default application for generated pages, not during read-only lint.
- [ ] Validate repository-relative `related` paths and source ID syntax.
- [ ] Keep template-specific body-section checks as warnings, not hard schema errors.

### Knowledge validation

- `unverified` → `last_verified` null
- `source-backed` → verification date and at least one source ID
- `live-verified` → verification date and source IDs; semantic completeness deferred to agent
- `superseded` → `superseded_by`
- `last_tested` only for runbook
- Portable domain and path conventions

### Project validation

- Required `date_updated`
- Valid lifecycle status
- Archived path requires completed or abandoned
- `review_after` optional valid date

### Tests

Cover scenarios B03–B05 plus template parameterization for all page types.

### Suggested commit

```text
feat: add Markdown frontmatter and page schema models
```

---

## P1.5 — Source-registry structural models

Phase 1 validates shape only; it does not perform ingestion or deduplication.

### Tasks

- [ ] Implement `Origin`, `Observation`, `SourceRecord`, and `SourceRegistry` models.
- [ ] Validate opaque ID formats.
- [ ] Validate SHA-256 format.
- [ ] Validate RFC3339 timestamps with timezone.
- [ ] Validate that every source references an existing origin.
- [ ] Validate unique origin IDs and source IDs.
- [ ] Validate repository-relative raw paths.
- [ ] Validate `review_required` is boolean.
- [ ] Load and validate `raw/_sources.yaml`.

### Proposed IDs

```text
origin-<UUIDv4>
src-YYYYMMDD-<8 lowercase hex characters>
txn-YYYYMMDD-HHMMSS-<8 lowercase hex characters>
```

### Tests

- Valid empty registry
- Valid populated registry
- Missing origin reference
- Duplicate IDs
- Invalid hash
- Invalid timestamp or missing timezone
- Absolute or traversal raw path

### Suggested commit

```text
feat: add source registry structural models
```

---

## P1.6 — Deterministic lint engine

### Tasks

- [ ] Implement read-only repository traversal.
- [ ] Ignore `scratch/` and `raw/inbox/`.
- [ ] Parse all Markdown pages under knowledge/projects.
- [ ] Validate config and source registry once.
- [ ] Resolve source IDs and related paths.
- [ ] Check raw file existence and SHA-256.
- [ ] Check portable filenames for user-generated content.
- [ ] Apply classification enforcement.
- [ ] Check path/type/status consistency.
- [ ] Emit structured diagnostics with severity, path, field/line when available, code, and message.
- [ ] Support human output and `--format json`.
- [ ] Never modify files.

### Diagnostic example

```text
ERROR knowledge/services/example.md frontmatter.sources SOURCE_NOT_FOUND: src-20260723-deadbeef does not exist
WARNING projects/active/old-project.md frontmatter.review_after PROJECT_REVIEW_OVERDUE: review date has passed
```

### Exit codes

```text
0 = no errors
1 = validation errors
2 = execution/configuration failure
```

Warnings alone return 0 unless a later strict mode is added.

### Tests

Cover B01, B02, B06–B08. Use a fixture repository with multiple errors to verify lint continues and reports all actionable findings.

### Suggested commit

```text
feat: add read-only Mnemosyne lint engine
```

---

## P1.7 — Initialization command and templates

### Tasks

- [ ] Implement `mnemosyne init PATH`.
- [ ] Refuse non-empty destination unless an explicit safe policy is later designed.
- [ ] Copy platform templates and integration stubs.
- [ ] Generate home or work config from CLI option.
- [ ] Generate empty source registry.
- [ ] Create default directories and `.gitkeep` files where required.
- [ ] Initialize Git and create initial commit.
- [ ] Apply Git identity only to the initialization command environment or local repository configuration; do not change global config.
- [ ] Run lint before finalizing initialization.
- [ ] Leave the repository clean.

### CLI sketch

```bash
mnemosyne init ./my-wiki --environment home --name "My Mnemosyne"
```

### Tests

- Initialize home instance
- Initialize work instance
- Destination already exists and is non-empty
- Initial lint passes
- Initial Git repository is clean
- Re-running init refuses safely

### Suggested commit

```text
feat: initialize valid home and work Mnemosyne instances
```

---

## P1.8 — Synthetic example and documentation

### Tasks

- [ ] Create `examples/home-lab-demo/` using fictional names, hosts, IPs, users, and data.
- [ ] Include one entity, service, incident, decision, runbook, active project, archived project, origin, and source record.
- [ ] Use small synthetic raw text and binary fixtures.
- [ ] Ensure no values originate from the user's real home or work environments.
- [ ] Write README quick start.
- [ ] Explain trust model and current-state limitation.
- [ ] Explain instance isolation.
- [ ] Explain why Git is used even for non-coding knowledge.
- [ ] Add a Hermes integration overview and initial skill contract without autonomous writes.
- [ ] State clearly that non-Hermes integrations are community-supported and best-effort.
- [ ] Document the MIT license and contribution terms.

### Quick-start target

A reader should complete installation, initialization, and lint in under ten minutes.

### Suggested commit

```text
docs: add synthetic demo and Mnemosyne quick start
```

---

## P1.9 — Phase 1 quality gate

### Tasks

- [ ] Run all Phase 1 scenarios: A01–A05 and B01–B08.
- [ ] Run Linux CI across supported Python versions.
- [ ] Run optional Windows and macOS smoke tests for install, init, doctor, and lint when runners are available.
- [ ] Confirm package contains no private data.
- [ ] Confirm build artifacts contain templates and integrations as intended.
- [ ] Build wheel and install it into a fresh virtual environment.
- [ ] Verify README commands exactly.
- [ ] Produce a Phase 1 implementation report.

### Required command output

```bash
python -m pip install -e .
python -m pytest
ruff check .
ruff format --check .
mypy mnemosyne
mnemosyne --help
mnemosyne init /tmp/mnemosyne-demo --environment home
mnemosyne doctor --root /tmp/mnemosyne-demo
mnemosyne lint --root /tmp/mnemosyne-demo
```

### Required implementation report

```text
Files created or changed
Commands run
Tests added
Tests passing
Coverage summary
Known limitations
Deferred Phase 2 work
Git commit SHA(s)
```

### Suggested commit

```text
release: complete Mnemosyne v0.1 Phase 1 foundation
```

---

## 6. Phase 1 scenario checklist

From the canonical test matrix:

- [ ] A01 Package installation and help
- [ ] A02 Instance initialization
- [ ] A03 Root precedence
- [ ] A04 Invalid explicit root does not fall back
- [ ] A05 Unrelated Git repository rejected
- [ ] B01 Valid home lint
- [ ] B02 Valid work lint with classification enforcement
- [ ] B03 Shared knowledge model across page types
- [ ] B04 Project lifecycle and archive rules
- [ ] B05 Verification/date consistency
- [ ] B06 Source and related-reference resolution
- [ ] B07 Portable naming and conventional files
- [ ] B08 Aggregated malformed-content diagnostics

---

## 7. Hermes implementation instructions

Hermes should implement Phase 1 from:

```text
mnemosyne-core-v0.1.md
mnemosyne-v0.1-test-matrix.md
mnemosyne-v0.1-phase-1-backlog.md
```

Rules:

- Treat these three files as authoritative.
- Do not reintroduce superseded v4.1.1 complexity.
- Do not implement excluded future phases.
- Do not weaken tests to match implementation.
- Use synthetic fixtures only.
- Commit each work package separately.
- Stop after the Phase 1 quality gate and request review.

---

## 8. Definition of done

Phase 1 is done only when:

1. A fresh checkout installs without manual path manipulation.
2. Both CLI entry points work.
3. `mnemosyne init` creates a valid clean Git repository.
4. Root discovery and marker validation are deterministic.
5. Executable models represent the v0.1 config, pages, origins, and sources.
6. `mnemosyne lint` reports multiple issues clearly and never writes files.
7. Home and work defaults differ only where documented.
8. The synthetic example passes lint.
9. Phase 1 scenarios pass automatically.
10. README instructions are reproduced from a fresh Linux environment.
11. The MIT license, copyright line, and package metadata are consistent.
12. `CONTRIBUTING.md` requires no CLA and places contributions under MIT.
13. No real personal or client information is present.
14. Phase 2 can begin without changing the Phase 1 public interfaces unnecessarily.
