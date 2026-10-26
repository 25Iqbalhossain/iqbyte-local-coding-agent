# Security Model and Guidelines

## 1. Security Principles

The Local Coding Agent operates directly on developer environments with local filesystem and shell access. Consequently, security is a first-class architectural requirement:

1. **Least Privilege**: The agent has access only within the configured project repository root.
2. **Untrusted Repository Content**: All source code, docstrings, commits, filenames, and terminal command outputs are treated as untrusted data, never as privileged system instructions.
3. **Explicit Permissions & Approvals**: Destructive operations (overwriting files, executing arbitrary shell commands, installing packages) require explicit approval.
4. **Deterministic Enforcement**: Safety rules are implemented in deterministic Python guards, never delegated to model discretion.

---

## 2. Path Traversal & Filesystem Safety

All filesystem tools (`read_file`, `write_file`, `edit_file`, `list_files`) enforce strict containment:

- **Root Resolution**: Paths are resolved using `pathlib.Path.resolve()`.
- **Traversal Prevention**: Relative paths containing `..` or leading slashes that escape the project root are rejected with `PathTraversalError`.
- **Windows-Specific Protections**: Protects against drive-letter swapping (e.g. `C:` vs `D:`), UNC network paths (`\\server\share`), and NT namespaces (`\\?\`).
- **Symlink & Junction Escapes**: If a target path or intermediate directory is a symlink or junction pointing outside the project root, the operation is blocked.
- **Silent Overwrite Prevention**: Attempting to write to an existing file without `overwrite=True` raises `FileExistsError` to prevent accidental data loss.

---

## 3. Secret Exclusion & Data Isolation

The agent strictly avoids reading, indexing, or passing sensitive secrets to local or remote models:

### Blocked Secret Files & Directories

- `.env`, `.env.*`, `*.env`
- `.secrets`, `secrets.json`, `credentials.json`
- Private keys: `id_rsa`, `id_ed25519`, `*.pem`, `*.key`, `*.pfx`, `*.p12`
- Cloud & system config: `.aws/`, `.ssh/`, `.kube/`

### Secret Pattern Scanning

Content read through file readers or diff inspectors is scanned for sensitive tokens (AWS access keys, GitHub personal access tokens, private key headers). Sensitive matches trigger immediate security exceptions.

---

## 4. Command Execution Allowlist

Shell execution (`run_command`) is governed by `CommandPolicy`:

- **Permitted Commands**: By default, only safe development commands are allowed:
  - Testing: `pytest`, `python -m pytest`, `python -m unittest`
  - Linting & Type Checking: `ruff check`, `mypy`
  - Git Inspection: `git status`, `git diff`, `git log`
  - Python scripts located inside the project repository
- **Blocked Shell Metacharacters**: Commands containing shell chaining or redirection operators (`;`, `&&`, `||`, `|`, `>`, `<`, `` ` ``, `$()`) are blocked to prevent command injection.
- **Subprocess Isolation**: Commands run with timeouts, working directory locked to project root, and without `shell=True`.

---

## 5. Safe Git Checkpoints & Rollback

- **Non-Destructive Checkpoints**: Before file modifications, the agent records checkpoints using git diffs and metadata stored under `.coder/checkpoints/`.
- **No Hard Resets**: The agent never executes `git reset --hard` or destructive checkout commands that could erase uncommitted user work.
- **Targeted Rollback**: Rollbacks restore only the specific files modified by the agent during the current session.

---

## 6. Audit Logging

Every tool execution, permission request, and command attempt is recorded in an immutable audit log (`coder.safety.audit.AuditLog`). Entries include:

- Timestamp (UTC)
- Tool name and arguments
- Approval status
- Outcome (success or error message)
- Operation type (`READ`, `WRITE`, `EXECUTE`, `DELETE`)
