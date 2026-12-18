# Contributing to Iqbyte (`local-coding-agent`)

Thank you for your interest in contributing to Iqbyte!

## Core Repository Policy

> **NOBODY CAN PUSH DIRECTLY TO `main`.**
>
> This rule applies strictly to **everyone** — the repository owner, administrators, maintainers, collaborators, and external contributors. There are no bypass actors. Every change enters `main` through a reviewed, CI-verified Pull Request.

For full details on GitHub branch protection enforcement, see [docs/branch-protection.md](docs/branch-protection.md).

---

## Development Setup

1. Ensure you have Python **3.11** or **3.12+** and Git installed.
2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   ```
   - **Windows (PowerShell):**
     ```powershell
     .\venv\Scripts\Activate.ps1
     ```
   - **Linux / macOS:**
     ```bash
     source venv/bin/activate
     ```
3. Install the package in editable mode with development dependencies:
   ```bash
   pip install -e ".[dev]"
   ```

---

## Branch Naming Convention

Use descriptive, lowercase, hyphen-separated branch names with one of these prefixes:

| Prefix      | Purpose                                              | Example                          |
| :---------- | :--------------------------------------------------- | :------------------------------- |
| `feature/`  | New functionality or user-facing features            | `feature/tree-sitter-parser`     |
| `fix/`      | Bug fixes                                            | `fix/diff-hunk-offset`           |
| `docs/`     | Documentation-only changes                           | `docs/update-install-guide`      |
| `chore/`    | Tooling, CI/CD, dependencies, repository maintenance | `chore/open-source-readiness`    |
| `refactor/` | Code restructuring without behavior changes          | `refactor/budget-estimator`      |

---

## Contribution Workflow

### External Contributors

1. **Fork** the repository on GitHub.
2. **Clone** your fork locally:
   ```bash
   git clone https://github.com/<your-username>/iqbyte-local-coding-agent.git
   cd iqbyte-local-coding-agent
   git remote add upstream https://github.com/25Iqbalhossain/iqbyte-local-coding-agent.git
   ```
3. **Create a branch** from the latest `main`:
   ```bash
   git fetch upstream
   git checkout -b feature/<name> upstream/main
   ```
4. **Make your changes** and write clear, focused commits.
5. **Run local checks** (lint, format check, and tests) before pushing.
6. **Push the branch to your own fork**:
   ```bash
   git push -u origin feature/<name>
   ```
7. **Open a Pull Request** targeting the upstream `main` branch.
8. **Wait for CI checks (`test`) and maintainer/CODEOWNER review.** Address any requested changes and resolve all review conversations.

### Maintainers

1. **Create a feature/fix branch** from the latest `main`:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b fix/<name>
   ```
2. **Make changes** and commit them cleanly.
3. **Push the branch** (never `main`):
   ```bash
   git push -u origin fix/<name>
   ```
4. **Open a Pull Request** targeting `main`.
5. **Wait for CI** (the required aggregate status check `test` must pass).
6. **Review and merge through GitHub** using **Squash and merge** once approvals and conversation resolution requirements are satisfied.

---

## Quality Checks

Run these commands locally before opening or updating a Pull Request:

```bash
# Lint check
ruff check .

# Format check
ruff format --check .

# Test suite
pytest -v
```

CI runs these exact checks on Python **3.11** and **3.12**, and aggregates their result into the required status check named `test`.

---

## Pull Request Standards

- Keep Pull Requests focused on a single concern.
- Include or update tests for behavior changes.
- Update documentation when changing CLI commands, configuration, or architecture.
- Never commit `.env` files, API keys, tokens, private keys, or other credentials.
- Never force-push over shared review history without coordinating with reviewers.
- Ensure all review threads are resolved before merging.
- PRs are merged with **Squash and merge** only to maintain a linear history on `main`.

---

## Code of Conduct

All contributors are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## Security Vulnerabilities

Please report security issues privately as described in [SECURITY.md](SECURITY.md).
