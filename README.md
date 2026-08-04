# Mnemosyne

> A local-first, Git-native, evidence-backed second brain for Hermes.

**Status:** Public alpha (`v0.1.0-alpha`) — Phase 2B complete  \
**Primary integration:** Hermes  \
**License:** [MIT](LICENSE) — Copyright (c) 2026 Mnemosyne Project

## What is Mnemosyne?

Mnemosyne gives an AI agent durable operational memory without turning the knowledge base into a proprietary database or hosted service. It stores:

- Durable knowledge in readable Markdown
- Ongoing work in project pages
- Immutable supporting evidence under `raw/`
- Source provenance in a YAML registry
- Change history, authorship, and rollback in Git

Mnemosyne is designed, implemented, and tested primarily for **Hermes**. Its Markdown, YAML, Git, and CLI interfaces remain portable, so other agents may be adapted by the community, but compatibility with non-Hermes agents is best-effort and is not a v0.1 support commitment.

## Quick start

```bash
# Install
git clone https://github.com/mnemosyne-project/mnemosyne.git
cd mnemosyne
python -m pip install -e .[secret-scanning]

# Initialize a new instance
mnemosyne init ./my-wiki --environment home --name "My Mnemosyne"

# Inspect instance health
mnemosyne doctor --root ./my-wiki

# Validate knowledge and structure
mnemosyne lint --root ./my-wiki

# Register an origin
mnemosyne origin add --source-type live-api --system my-api --url https://api.example.com

# Ingest a source (applies with transaction safety)
mnemosyne source ingest ./data/api_response.json --origin <origin-id>

# Plan only (dry-run preview)
mnemosyne source ingest ./data/api_response.json --origin <origin-id> --dry-run

# Apply a saved plan (two-phase workflow)
mnemosyne apply ./plan.json
```

## Trust model

- **What is running now?** — Live systems are authoritative. Mnemosyne records intended state and compares.
- **What should be configured?** — Verified Mnemosyne pages are authoritative for intended state, rationale, and evidence.
- **What happened historically?** — Incident/project pages, raw evidence, and Git history provide provenance.
- **Freshness:** Knowledge pages carry a `last_verified` date and a `verification` level. Overdue pages are not assumed false — they need re-checking before being used as current state.

## Instance isolation

Every Mnemosyne installation is a separate Git repository. Home and work instances use separate repositories, configuration, sources, indexes, and Git history. They must never share content implicitly.

## Why Git?

Git provides:
- Complete change history with authorship
- Atomic commits for every logical update
- Branching and rollback capability
- Distributed operation without a central server
- Standard tooling for inspection, diffing, and recovery

Even though most content is knowledge and not code, Git's capabilities make it the right choice for durable, auditable memory.

## Integration

### Hermes (official)

Mnemosyne is a Hermes-first project. The supported integration uses the public CLI and on-disk formats rather than bypassing validation. See `integrations/hermes/SKILL.md` for the integration contract.

### Other agents

Integrations for other agents are community-supported, best-effort, and outside the v0.1 compatibility guarantee.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). No Contributor License Agreement is required — submitted contributions are provided under the project's MIT License.

## Security

See [SECURITY.md](SECURITY.md) for responsible disclosure.

## License

MIT License — Copyright (c) 2026 Mnemosyne Project. See [LICENSE](LICENSE).
