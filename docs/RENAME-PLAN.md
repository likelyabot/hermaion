# Rename and Migration Plan: mnemosyne to hermaion

Status: Approved with amendments
Branch: refactor/rename-to-hermaion
Date: 2026-08-05

## Overview

Rename the Python package, CLI command, configuration directory, and all
references from **mnemosyne** to **hermaion**. The GitHub repository has
already been renamed from likelyabot/mnemosyne to likelyabot/hermaion.

## Resolution Precedence (amended)

### Environment variables
Strict precedence order:
  1. HERMAION_ROOT (primary)
  2. MNEMOSYNE_ROOT (deprecated - emits warning to stderr, then used)
  3. Git --show-toplevel fallback

If both HERMAION_ROOT and MNEMOSYNE_ROOT are set, HERMAION_ROOT wins and
MNEMOSYNE_ROOT is ignored (no warning in this case - user explicitly set
the new var).

Warning message when MNEMOSYNE_ROOT is used:
  Warning: MNEMOSYNE_ROOT is deprecated. Use HERMAION_ROOT instead.
  This fallback will be removed in v0.3.0.

### Runtime directories
Strict precedence order:
  1. .hermaion/ (primary)
  2. .mnemosyne/ (deprecated - used only if .hermaion/ does not exist)

Conflict error when BOTH exist:
  Error: Both .hermaion/ and .mnemosyne/ directories exist in the wiki
  root. Please resolve the conflict by running:
    hermaion migrate --root <path>
  Then retry.

This is a hard error - the operation aborts. The rationale: having both
directories means a partial migration occurred or two installations share
the same wiki root, which would cause undefined locking behavior.

### Config field
Field resolution:
  1. hermaion_version (primary - read and written)
  2. mnemosyne_version (deprecated - read only, never written)

If BOTH fields are present in config.yaml:
  - If values match: use the value, emit deprecation warning
  - If values differ: hard error asking user to resolve

Warning: mnemosyne_version is deprecated. Use hermaion_version.

New instances written by init contain ONLY hermaion_version.

### Legacy directory resolution (all components, not just locking.py)

Every component that accesses the runtime directory must use a shared
resolution function, not ad-hoc path construction. A new utility function
in hermaion/root.py:

  def resolve_runtime_dir(wiki_root: Path) -> Path:
      new_dir = wiki_root / ".hermaion"
      old_dir = wiki_root / ".mnemosyne"
      if new_dir.exists() and old_dir.exists():
          raise LegacyDirectoryConflictError(...)
      if new_dir.exists():
          return new_dir
      if old_dir.exists():
          return old_dir  # legacy
      return new_dir  # will be created

Components using this:
  - locking.py (lock file path)
  - transaction_log.py (if it accesses runtime dir)
  - cli.py init (creates .hermaion/)
  - cli.py doctor (checks for runtime dir)
  - Any future Phase 3 migration command

### Deprecated CLI wrapper (argv-based detection)

In hermaion/__main__.py and hermaion/cli.py, detect if the program was
invoked as "mnemosyne" via sys.argv[0] / sys.program_name:

  import sys
  _prog = os.path.basename(getattr(sys, 'argv', [''])[0] or '')

If the program name is "mnemosyne" or ends with "/mnemosyne":
  - Emit deprecation warning to stderr exactly once per invocation
  - Continue normal operation
  - Do NOT wrap the entire CLI in a separate shim - detection is internal

Warning message:
  Warning: 'mnemosyne' is deprecated. Use 'hermaion' instead.
  This alias will be removed in v0.3.0.

The mnemosyne entry point in pyproject.toml simply points to the same
app: mnemosyne = hermaion.cli:app

### Config migration rules

On init for a new repository:
  - Write hermaion_version only
  - Never write mnemosyne_version

On config load for existing repository:
  - Read hermaion_version if present
  - Fall back to mnemosyne_version if hermaion_version absent (with warning)
  - If both present and equal: use value, warn about mnemosyne_version
  - If both present and different: error, abort

On doctor/lint for existing repository:
  - Detect mnemosyne_version in config.yaml
  - Report as warning: "Config uses deprecated mnemosyne_version field. Run 'hermaion migrate' to update."

## Scope Inventory

43 files with mnemosyne reference:
  - 32 Python files (135 import lines)
  - 7 documentation files (.md)
  - 4 config files (.toml, .yml, .gitignore)

## Implementation Phases

### R1: Package rename (core)
1. git mv mnemosyne/ hermaion/
2. Update pyproject.toml: name, include, entry points (hermaion + mnemosyne alias)
3. Update hermaion/cli.py: app name, help text, version output
4. Update hermaion/__main__.py: import, prog_name, deprecation detection
5. Batch-update all intra-package imports (from hermaion.xxx)

### R2: Runtime and config
6. Add resolve_runtime_dir() in hermaion/root.py
7. Update locking.py to use resolve_runtime_dir()
8. Update cli.py init to create .hermaion/
9. Add .hermaion/ to .gitignore (keep .mnemosyne/ for compat)
10. Update root.py: HERMAION_ROOT with MNEMOSYNE_ROOT fallback
11. Update config.py: hermaion_version field, mnemosyne_version alias
12. Update git identity: hermaion-agent/hermaion@local
13. Update secret scan prefix: hermaion_scan_

### R3: Tests
14. Update all test imports (from hermaion.xxx)
15. Update CLI subprocess invocations (hermaion)
16. Update env var in tests (HERMAION_ROOT)
17. Update config version refs
18. Update .mnemosyne/ refs in test fixtures to .hermaion/

### R4: Documentation
19. README.md
20. CHANGELOG.md (add rename entry)
21. CONTRIBUTING.md
22. SECURITY.md
23. integrations/hermes/SKILL.md
24. examples/home-lab-demo/
25. .github/workflows/ci.yml

### R5: External references (deployment checklist)
See External References section below.

### R6: Verification
26. Full test suite
27. Lint, format, types
28. Smoke tests (hermaion + mnemosyne alias)
29. End-to-end workflow
30. Grep audit
31. Compatibility tests (see below)

## Test Suite Additions

### Compatibility tests (new test file: tests/test_compat.py)

1. test_cli_deprecation_warning: Invoke via sys.argv[0] spoof as "mnemosyne",
   verify stderr contains deprecation warning, verify exit code 0 for --help.

2. test_env_var_precedence: Set HERMAION_ROOT and MNEMOSYNE_ROOT, verify
   HERMAION_ROOT wins. Set only MNEMOSYNE_ROOT, verify fallback works with
   warning.

3. test_runtime_dir_new: Init a new wiki, verify .hermaion/ exists, verify
   .mnemosyne/ does NOT exist.

4. test_runtime_dir_legacy: Create wiki with .mnemosyne/ only (simulate
   pre-rename repo), verify resolve_runtime_dir returns .mnemosyne/ path.

5. test_runtime_dir_conflict: Create wiki with BOTH .hermaion/ and
   .mnemosyne/, verify hard error with correct message.

6. test_config_field_new: Init new wiki, verify config.yaml has
   hermaion_version, does NOT have mnemosyne_version.

7. test_config_field_legacy: Create config with mnemosyne_version only,
   verify it loads successfully with deprecation.

8. test_config_field_conflict: Create config with BOTH fields having
   different values, verify hard error.

9. test_config_field_both_equal: Create config with BOTH fields having
   same value, verify loads with warning.

10. test_mnemosyne_cli_alias: Verify mnemosyne --help succeeds (via
    pyproject.toml entry point or subprocess).

11. test_git_history_preserved: Verify existing commits retain original
    author names (mnemosyne-agent) - no rewrite of history.

### Integration tests with legacy repository

12. test_legacy_repository_locking: Create wiki with .mnemosyne/ dir,
    run origin add (single-command), verify lock is acquired in .mnemosyne/
    and operation succeeds.

13. test_legacy_repository_ingest: Same as above but source ingest.

14. test_new_repository_creates_hermaion: Init fresh wiki, verify only
    .hermaion/ is created.

## Verification

After implementation:
  - uv run pytest tests/ -v (all existing + new compat tests)
  - uv run ruff check .
  - uv run ruff format --check .
  - uv run mypy hermaion/
  - hermaion --help, hermaion --version
  - python -m hermaion --help
  - mnemosyne --help (alias, with warning)
  - grep -r mnemosyne hermaion/ tests/ pyproject.toml
    (should only show: aliases, deprecation messages, historical CHANGELOG,
    test expectations for legacy behavior)

## Commit Strategy (10 commits)

1. refactor: rename mnemosyne package to hermaion
   - git mv mnemosyne/ hermaion/
   - pyproject.toml (name, include, entry points with alias)
   - Batch import updates in hermaion/

2. refactor: update CLI app name, help text, and deprecation detection
   - hermaion/cli.py: name=hermaion, help text
   - hermaion/__main__.py: import, prog_name, argv deprecation detection

3. refactor: add resolve_runtime_dir() and update locking
   - hermaion/root.py: new function
   - hermaion/locking.py: use resolve_runtime_dir()
   - .gitignore: .hermaion/

4. refactor: rename env var and config field
   - hermaion/root.py: HERMAION_ROOT with MNEMOSYNE_ROOT fallback
   - hermaion/config.py: hermaion_version, mnemosyne_version alias
   - hermaion/cli.py init: write hermaion_version

5. refactor: update git identity and secret scan prefix
   - hermaion/cli.py, transaction.py: hermaion-agent
   - hermaion/secret_scan.py: hermaion_scan_

6. docs: update all documentation for hermaion rename
   - README, CHANGELOG, CONTRIBUTING, SECURITY, SKILL.md, example wiki

7. ci: update CI workflow for hermaion

8. test: update all test imports and CLI references

9. test: add backward compatibility and migration tests
   - tests/test_compat.py (all compatibility tests listed above)

10. test: add integration tests for legacy repository support
    - Legacy repo locking/ingest tests
    - New repo creates .hermaion test

Each commit passes the full test suite independently.

## External References (deployment checklist)

After the rename is deployed, update these 8 Hermes skill files:

1. ~/.hermes/profiles/local-control/skills/software-development/python-path-safety/references/mnemosyne-phase1-remediation.md
   - Update any mnemosyne CLI or path references

2. ~/.hermes/profiles/local-control/skills/software-development/code-review-and-static-analysis/SKILL.md
   - Update project references

3. ~/.hermes/profiles/local-control/skills/software-development/code-review-and-static-analysis/references/serialization-roundtrip-bug-pattern.md
   - Update project references

4. ~/.hermes/profiles/local-control/skills/software-development/python-package-scaffolding/SKILL.md
   - Update project references

5. ~/.hermes/profiles/local-control/skills/software-development/python-package-scaffolding/references/transaction-engine-pattern.md
   - Update project references

6. ~/.hermes/profiles/local-control/skills/knowledge/legacy-wiki-assessment/SKILL.md
   - Update project references

7. ~/.hermes/profiles/local-control/skills/knowledge/legacy-wiki-assessment/references/agent-wiki-assessment-2026-07-23.md
   - Update project references

8. ~/.hermes/profiles/local-control/skills/knowledge/legacy-wiki-assessment/references/phase2b-transaction-engine.md
   - Update project references

Each file needs:
  - mnemosyne CLI references -> hermaion
  - mnemosyne package references -> hermaion
  - .mnemosyne/ path references -> .hermaion/ (with note about legacy compat)
  - MNEMOSYNE_ROOT -> HERMAION_ROOT

Shared agent wiki:
  - grep -rl mnemosyne ~/.hermes/shared/agent-wiki/ - check for references
  - Update infrastructure/service pages if any exist

## Git History Preservation

The rename MUST preserve existing Git history and authorship:
  - Use git mv for the package directory rename (preserves history)
  - Do NOT amend existing commits or rewrite history
  - Existing commits by mnemosyne-agent retain their author identity
  - New commits use hermaion-agent identity
  - The rename is a forward-looking change only

## Tracked Issue: hermaion apply create-source limitation

Retained as a separately tracked issue (see docs/RENAME-PLAN.md section
above and tracked in the project roadmap). The two-phase apply workflow
cannot apply plans that create raw files because the JSON plan does not
contain source file bytes. Workaround: single-command path works correctly.
Fix options documented in Phase 3 roadmap.
