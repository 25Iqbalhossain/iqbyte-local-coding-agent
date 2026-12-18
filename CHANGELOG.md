# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Open-source governance files: `LICENSE` (MIT), `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and `CHANGELOG.md`.
- GitHub repository automation and templates:
  - `.github/workflows/ci.yml` with Python 3.11/3.12 matrix and aggregate `test` status check.
  - `.github/CODEOWNERS` requiring owner review.
  - `.github/dependabot.yml` for `pip` and `github-actions` updates.
  - `.github/ISSUE_TEMPLATE/bug_report.yml` and `feature_request.yml`.
  - `.github/pull_request_template.md`.
- Strict branch protection ruleset specification (`.github/rulesets/protect-main.json`) and documentation (`docs/branch-protection.md`).
- Expanded `.gitignore` rules for secrets, credentials, build artifacts, and IDE temporary files.

## [0.1.0] - 2026-04-01

### Added

- Initial local-first AI coding agent CLI (`iqbyte` / `coder`) built with Typer and Rich.
- Local OpenAI-compatible inference client for `llama.cpp`.
- SQLite FTS5 repository index with Python AST symbol discovery and pure-Python search fallback.
- Deterministic context budget manager and intent classifier.
- Safe editing pipeline (`SafeEditor`) with exact snippet replacement, unified diff application, AST syntax validation, and disk readback verification.
- Non-destructive Git checkpoints (`.coder/checkpoints`) and bounded self-repair verification loop.
- Inference baseline benchmarking and 10-task evaluation suite (`benchmarks/tasks.json`).
