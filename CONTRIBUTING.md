# Contributing to Mnemosyne

Thank you for your interest in contributing to Mnemosyne!

## License

Mnemosyne is licensed under the MIT License (Copyright (c) 2026 Mnemosyne Project). By submitting a contribution (pull request, issue, documentation, or any other form of input), you agree that your contribution is provided under the project's MIT License.

**No Contributor License Agreement (CLA) is required.**

## How to contribute

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run the quality gates locally:

```bash
python -m pip install -e ".[dev]"
python -m pytest
ruff check .
ruff format --check .
mypy mnemosyne
mnemosyne --help
```

5. Submit a pull request with a clear description of the change

## Guidelines

- Follow the existing code style (enforced by Ruff)
- Add tests for new functionality
- Update documentation as needed
- Do not include real personal information, credentials, or client data
- Use synthetic fixtures for tests
- Commit messages should follow conventional commit format

## Scope

Mnemosyne is built and officially supported primarily for **Hermes**. Contributions that improve Hermes integration are the highest priority. Compatibility with other agents is best-effort, community-supported, or available through forks.
