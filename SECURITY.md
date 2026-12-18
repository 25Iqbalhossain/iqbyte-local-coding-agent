# Security Policy

## Supported Versions

Only the latest code on the default branch (`main`) and the most recent tagged release receive security updates.

| Version | Supported          |
| :------ | :----------------- |
| 0.1.x   | :white_check_mark: |
| < 0.1.0 | :x:                |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues, discussions, or pull requests.**

Instead, please report them privately using one of the following methods:

1. **GitHub Private Vulnerability Reporting (Preferred):**
   Navigate to the repository's **Security** tab → **Advisories** → **Report a vulnerability**.
2. **Direct Contact:**
   If private vulnerability reporting is not yet enabled, open a minimal issue asking the maintainers for a private contact channel without disclosing any vulnerability details, exploit steps, or sensitive data.

### What to Include in a Report

- A clear description of the vulnerability and its potential impact.
- Step-by-step reproduction instructions or a minimal proof of concept.
- Affected files, modules, or CLI commands (if known).
- Any suggested remediation or workaround.

### Response Expectations

- **Initial acknowledgment:** Within 3 business days.
- **Triage & status update:** Within 7 business days.
- **Fix & coordinated disclosure:** Once a fix is verified via Pull Request and CI, maintainers will coordinate a public advisory and credit the reporter (unless anonymity is requested).

## Security Design Overview

Iqbyte is engineered for local-first developer security:

- All model inference runs against a configured local endpoint (default `http://127.0.0.1:1234/v1`).
- Secret files (`.env`, private keys, tokens, credentials) are excluded from context building, search indexing, and model prompts.
- Filesystem operations enforce repository-root boundaries and reject path traversals and symlink escapes.
- Shell command execution avoids `shell=True` and restricts commands through an explicit allowlist.

For full architectural details, see [docs/security.md](docs/security.md).
