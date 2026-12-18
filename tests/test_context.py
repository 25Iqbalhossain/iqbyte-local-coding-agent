"""Tests for project context collection, safety, and bounding."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.agent.context import (
    ProjectContextBuilder,
    ProjectContextError,
    is_binary_file,
    is_secret_file,
)


def test_is_secret_file():
    """Verify that secret and credential files are recognized."""
    assert is_secret_file(".env")
    assert is_secret_file(".env.local")
    assert is_secret_file(".env.production")
    assert is_secret_file(".env_backup")
    assert is_secret_file("credentials.json")
    assert is_secret_file("token.json")
    assert is_secret_file("secrets.json")
    assert is_secret_file("id_rsa")
    assert is_secret_file("id_ed25519")
    assert is_secret_file("server.key")
    assert is_secret_file("cert.pem")
    assert is_secret_file("cert.pfx")
    assert is_secret_file("keystore.p12")
    assert is_secret_file("db_password.txt")
    assert is_secret_file("api_secret.txt")

    assert not is_secret_file("hello.py")
    assert not is_secret_file("README.md")
    assert not is_secret_file("pyproject.toml")
    assert not is_secret_file("src/coder/cli.py")


def test_is_binary_file(tmp_path: Path):
    """Verify binary file detection."""
    bin_file = tmp_path / "compiled.pyc"
    bin_file.write_bytes(b"\x00\x01\x02")
    assert is_binary_file(bin_file)

    txt_file = tmp_path / "text.txt"
    txt_file.write_text("Hello world", encoding="utf-8")
    assert not is_binary_file(txt_file)

    null_file = tmp_path / "data.dat"
    null_file.write_bytes(b"hello\x00world")
    assert is_binary_file(null_file)


def test_context_builder_root_validation(tmp_path: Path):
    """Verify project root validation and error handling."""
    with pytest.raises(ProjectContextError):
        ProjectContextBuilder(tmp_path / "nonexistent_dir")

    file_root = tmp_path / "regular_file.txt"
    file_root.write_text("content", encoding="utf-8")
    with pytest.raises(ProjectContextError):
        ProjectContextBuilder(file_root)

    with pytest.raises(ValueError):
        ProjectContextBuilder(tmp_path, max_files=0)

    with pytest.raises(ValueError):
        ProjectContextBuilder(tmp_path, max_context_chars=0)


def test_file_discovery_and_secret_exclusion(tmp_path: Path):
    """Verify file discovery excludes secrets and ignored directories."""
    # Create valid files
    (tmp_path / "README.md").write_text("# Test Project", encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text("print('hello')", encoding="utf-8")

    # Create secret files
    (tmp_path / ".env").write_text("SECRET=12345", encoding="utf-8")
    (tmp_path / ".env.local").write_text("SECRET=67890", encoding="utf-8")
    (tmp_path / "id_rsa").write_text("PRIVATE KEY", encoding="utf-8")
    (tmp_path / "secret_tokens.json").write_text("{}", encoding="utf-8")

    # Create ignored directories
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref", encoding="utf-8")

    venv_dir = tmp_path / "venv"
    venv_dir.mkdir()
    (venv_dir / "activate.py").write_text("# venv", encoding="utf-8")

    cache_dir = tmp_path / "__pycache__"
    cache_dir.mkdir()
    (cache_dir / "app.cpython-313.pyc").write_bytes(b"\x00\x01")

    builder = ProjectContextBuilder(tmp_path)
    files, truncated = builder.list_files()

    assert not truncated
    assert "README.md" in files
    assert "src/app.py" in files

    # Ensure no secrets or ignored dirs in file list
    for f in files:
        assert not f.startswith(".git")
        assert not f.startswith("venv")
        assert not f.startswith("__pycache__")
        assert not is_secret_file(f)


def test_path_traversal_and_symlink_protection(tmp_path: Path):
    """Verify symlinks are skipped and outside paths cannot be read."""
    (tmp_path / "doc.md").write_text("Doc content", encoding="utf-8")

    outside_dir = tmp_path.parent / "outside_dir_test"
    outside_dir.mkdir(exist_ok=True)
    outside_file = outside_dir / "secret_outside.txt"
    outside_file.write_text("outside secret", encoding="utf-8")

    # Symlink to outside file
    symlink_file = tmp_path / "symlink_file.txt"
    try:
        symlink_file.symlink_to(outside_file)
        has_symlinks = True
    except (OSError, NotImplementedError):
        has_symlinks = False

    builder = ProjectContextBuilder(tmp_path)
    files, _ = builder.list_files()

    if has_symlinks:
        assert "symlink_file.txt" not in files

    # Attempt path traversal in read
    assert builder._read_selected_file("../secret_outside.txt") is None
    assert builder._read_selected_file("/etc/passwd") is None
    assert builder._read_selected_file("C:/Windows/win.ini") is None


def test_context_limits_and_truncation(tmp_path: Path):
    """Verify per-file and total context limits are enforced and marked."""
    # Write files that exceed limits
    (tmp_path / "README.md").write_text("A" * 2000, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("B" * 2000, encoding="utf-8")

    builder = ProjectContextBuilder(
        tmp_path,
        max_file_chars=300,
        max_context_chars=1000,
    )
    context = builder.build()

    assert context.truncated
    prompt = context.to_prompt_context()
    assert len(prompt) <= 1200
    assert (
        "[File content truncated...]" in prompt
        or "[Context truncated" in prompt
        or "truncated" in prompt.lower()
    )


def test_diagnostics_when_no_files_found(tmp_path: Path):
    """Verify helpful diagnostics when scanning an empty directory."""
    builder = ProjectContextBuilder(tmp_path)
    context = builder.build()

    assert not context.file_tree
    assert not context.file_contents
    assert context.diagnostics is not None
    assert "No readable project files found" in context.diagnostics


def test_architecture_focus_prioritizes_architecture_modules(tmp_path: Path):
    """Verify architecture focus prioritizes architecture-related files."""
    coder = tmp_path / "src" / "coder" / "agent"
    coder.mkdir(parents=True)
    (coder / "orchestrator.py").write_text("class AgentOrchestrator: pass", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Project", encoding="utf-8")

    builder = ProjectContextBuilder(tmp_path)
    ctx_arch = builder.build(focus="architecture")
    included_files = [path for path, _ in ctx_arch.file_contents]

    assert "src/coder/agent/orchestrator.py" in included_files


def test_invalid_utf8_and_missing_files_handled_safely(tmp_path: Path):
    """Verify unreadable, invalid UTF-8, and nonexistent files are handled safely."""
    # Write invalid UTF-8 bytes to a file
    bad_file = tmp_path / "corrupt.py"
    bad_file.write_bytes(b"\x80\x81\xff\xfe")

    builder = ProjectContextBuilder(tmp_path)
    content = builder._read_selected_file("corrupt.py")
    assert content is None

    # Reading nonexistent file returns None
    assert builder._read_selected_file("does_not_exist.py") is None


def test_secret_directories_excluded(tmp_path: Path):
    """Verify directories like secrets/, .ssh/, and .aws/ are excluded."""
    secrets_dir = tmp_path / "secrets"
    secrets_dir.mkdir()
    (secrets_dir / "keys.txt").write_text("topsecret", encoding="utf-8")

    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "id_rsa").write_text("privatekey", encoding="utf-8")

    (tmp_path / "main.py").write_text("print('hello')", encoding="utf-8")

    builder = ProjectContextBuilder(tmp_path)
    files, _ = builder.list_files()

    assert "main.py" in files
    assert not any("secrets" in f for f in files)
    assert not any(".ssh" in f for f in files)
