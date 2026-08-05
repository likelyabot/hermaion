# Rename Audit Results (2026-08-05)

## Tracked Source Files — Remaining `mnemosyne`/`Mnemosyne` References

All references classified. **Zero defects found.**

### Required Compatibility (20 refs)

References in the backward-compatibility layer that must be retained:

| File | Line | Reference | Reason |
|------|------|-----------|--------|
| `pyproject.toml` | 35 | `mnemosyne = "hermaion.cli:app"` | CLI entry point alias |
| `.gitignore` | `mnemosyne_demo/` | Example dir name | Intentional example |
| `.gitignore` | `.mnemosyne/` | Deprecated runtime dir | Backward compat gitignore |
| `hermaion/__main__.py` | 9,13 | argv deprecation detection | CLI alias warning |
| `hermaion/errors.py` | 8 | `MnemosyneError` base class | Exception inheritance compat |
| `hermaion/locking.py` | multiple | `.mnemosyne/` legacy dir | Runtime dir fallback |
| `hermaion/locking.py` | 27 | `from errors import MnemosyneError` | Exception inheritance |
| `hermaion/transaction.py` | 26,41 | `MnemosyneError` inheritance | Exception inheritance |
| `hermaion/config.py` | 84,109-133,139,194 | `mnemosyne_version` alias | Config field migration |
| `hermaion/config.py` | 139 | `MnemosyneConfig = HermaionConfig` | Class alias |

### Historical Documentation (8 refs)

`CHANGELOG.md` — all entries retained for migration context. Documents past releases
under the mnemosyne project name. These are historical records, not instructions.

### Test Compatibility (45 refs)

`tests/test_rename_compatibility.py` — 22 tests exercising legacy paths. All
references to `mnemosyne`/`.mnemosyne/`/`mnemosyne_version` are intentional
test assertions against backward-compatibility behavior.

### Plan Documentation (48 refs)

`docs/RENAME-PLAN.md` — describes the rename process. References to both
old and new names are part of the migration specification.

---

## External Hermes Files Requiring Deployment Updates

These files reference `mnemosyne` outside the repository and need manual
updating after the rename is deployed:

### Local Control profile

| File | Action |
|------|--------|
| `~/.hermes/profiles/local-control/skills/software-development/python-path-safety/SKILL.md` | Update mnemosyne CLI/path refs |
| `~/.hermes/profiles/local-control/skills/software-development/python-path-safety/references/mnemosyne-phase1-remediation.md` | Update path references |
| `~/.hermes/profiles/local-control/skills/software-development/python-package-scaffolding/SKILL.md` | Update mnemosyne refs |
| `~/.hermes/profiles/local-control/skills/software-development/code-review-and-static-analysis/SKILL.md` | Update mnemosyne refs |
| `~/.hermes/profiles/local-control/skills/knowledge/legacy-wiki-assessment/SKILL.md` | Update mnemosyne refs |
| `~/.hermes/profiles/local-control/skills/knowledge/legacy-wiki-assessment/references/*.md` | 5 reference files |

### Mission Control / Patch Patrol profiles

No remaining references found — these profiles do not reference mnemosyne.

### Transient state (no action needed)

- `~/.hermes/profiles/local-control/cache/` — delegation cache, transient
- `~/.hermes/profiles/local-control/memories/MEMORY.md` — auto-managed
- `~/.hermes/profiles/mission-control/sessions/` — session logs, transient
