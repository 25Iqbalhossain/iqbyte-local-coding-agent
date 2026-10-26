"""Tests for repository scanning and file search."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.repository.index import CodeSearchIndex
from coder.tools.file_search import find_files


def test_find_files_exact_match(tmp_path: Path):
    """Verify find_files finds explicit files."""
    (tmp_path / "hello.py").write_text("print(1)", encoding="utf-8")
    sub = tmp_path / "pkg"
    sub.mkdir()
    (sub / "util.py").write_text("x = 1", encoding="utf-8")

    matches = find_files("hello.py", project_root=tmp_path)
    assert matches == ["hello.py"]

    pkg_matches = find_files("pkg/util.py", project_root=tmp_path)
    assert pkg_matches == ["pkg/util.py"]


def test_find_files_missing(tmp_path: Path):
    """Verify find_files returns empty list when file does not exist."""
    matches = find_files("missing.py", project_root=tmp_path)
    assert matches == []


def test_find_files_validation(tmp_path: Path):
    """Verify validation of search inputs."""
    with pytest.raises(ValueError):
        find_files("", project_root=tmp_path)

    with pytest.raises(ValueError):
        find_files("a.py", project_root=tmp_path, max_results=0)


def test_ignore_rule_manager(tmp_path: Path):
    """Verify IgnoreRuleManager correctly filters gitignore patterns and secrets."""
    from coder.repository.ignore import IgnoreRuleManager

    (tmp_path / ".gitignore").write_text("*.tmp\nbuild_artifact/\n", encoding="utf-8")
    mgr = IgnoreRuleManager(tmp_path)

    # Builtin ignore directory
    assert mgr.should_ignore(tmp_path / ".git", is_dir=True) is True
    assert mgr.should_ignore(tmp_path / "__pycache__", is_dir=True) is True
    assert mgr.should_ignore(tmp_path / "node_modules", is_dir=True) is True

    # Secret files
    assert mgr.should_ignore(tmp_path / ".env") is True
    assert mgr.should_ignore(tmp_path / "id_rsa") is True
    assert mgr.should_ignore(tmp_path / "api_token.txt") is True

    # Gitignore patterns
    assert mgr.should_ignore(tmp_path / "cache.tmp") is True
    assert mgr.should_ignore(tmp_path / "build_artifact" / "out.txt") is True

    # Regular source file should NOT be ignored
    assert mgr.should_ignore(tmp_path / "main.py") is False


def test_repository_scanner_and_change_detection(tmp_path: Path):
    """Verify RepositoryScanner scans files and detects added/modified/deleted files."""
    from coder.repository.scanner import RepositoryScanner

    file_a = tmp_path / "a.py"
    file_b = tmp_path / "b.py"
    file_a.write_text("x = 1\n", encoding="utf-8")
    file_b.write_text("y = 2\n", encoding="utf-8")

    scanner = RepositoryScanner(tmp_path)
    state_1 = scanner.scan()

    assert "a.py" in state_1
    assert "b.py" in state_1
    assert state_1["a.py"].size > 0

    # Modify file_a, delete file_b, add file_c
    file_a.write_text("x = 100\n", encoding="utf-8")
    file_b.unlink()
    file_c = tmp_path / "c.py"
    file_c.write_text("z = 3\n", encoding="utf-8")

    state_2 = scanner.scan()
    added, modified, deleted = scanner.detect_changes(state_1, state_2)

    assert added == ["c.py"]
    assert modified == ["a.py"]
    assert deleted == ["b.py"]


def test_symbol_extractor_python_ast(tmp_path: Path):
    """Verify SymbolExtractor parses classes, methods, functions, and docstrings."""
    from coder.repository.symbols import SymbolExtractor

    code = '''"""Module docstring."""
import math
from os import path

async def fetch_data(url: str):
    """Fetch URL data."""
    return url

class Calculator:
    """A simple calculator."""
    def add(self, a, b):
        """Add numbers."""
        return a + b
'''
    py_file = tmp_path / "calc.py"
    py_file.write_text(code, encoding="utf-8")

    extractor = SymbolExtractor()
    symbols = extractor.extract_from_file(py_file)

    sym_names = {s.name: s for s in symbols}
    assert "fetch_data" in sym_names
    assert sym_names["fetch_data"].kind == "async_function"
    assert sym_names["fetch_data"].docstring == "Fetch URL data."

    assert "Calculator" in sym_names
    assert sym_names["Calculator"].kind == "class"

    assert "Calculator.add" in sym_names
    assert sym_names["Calculator.add"].kind == "method"

    assert "math" in sym_names
    assert sym_names["math"].kind == "import"


def test_sqlite_fts5_code_search_index(tmp_path: Path):
    """Verify SQLite FTS5 index builds, updates incrementally, and searches code/symbols."""
    # Create fixture files
    (tmp_path / "math_service.py").write_text(
        "def compute_factorial(n):\n    '''Calculate factorial recursively.'''\n    return 1 if n <= 1 else n * compute_factorial(n-1)\n",
        encoding="utf-8",
    )
    (tmp_path / "auth.py").write_text(
        "class Authenticator:\n    '''Authenticate user tokens.'''\n    def verify_token(self, token):\n        return token == 'valid'\n",
        encoding="utf-8",
    )
    # Secret file must never be indexed
    (tmp_path / ".env").write_text("SUPER_SECRET_KEY=12345\n", encoding="utf-8")

    db_path = tmp_path / ".coder" / "test_index.db"
    index = CodeSearchIndex(tmp_path, db_path=db_path)

    # Initial indexing
    stats = index.index_repository()
    assert stats["total_files"] == 2
    assert stats["added"] == 2

    # Verify secret file was NOT indexed into FTS5
    secret_matches = index.search_code("SUPER_SECRET_KEY")
    assert len(secret_matches) == 0

    # Search code
    code_results = index.search_code("compute_factorial")
    assert len(code_results) >= 1
    assert code_results[0]["file"] == "math_service.py"

    # Search symbols
    sym_results = index.search_symbols("Authenticator")
    assert len(sym_results) >= 1
    assert sym_results[0]["name"] == "Authenticator"
    assert sym_results[0]["kind"] == "class"

    # Incremental update: modify math_service.py
    (tmp_path / "math_service.py").write_text(
        "def compute_factorial(n):\n    '''Updated factorial implementation.'''\n    return 42\n",
        encoding="utf-8",
    )
    inc_stats = index.index_repository()
    assert inc_stats["modified"] == 1
    assert inc_stats["added"] == 0

    index.close()


def test_sqlite_fts5_corrupt_index_recovery(tmp_path: Path):
    """Verify that CodeSearchIndex cleanly recovers from a corrupted database file."""
    (tmp_path / "app.py").write_text("def run(): pass\n", encoding="utf-8")
    db_path = tmp_path / "corrupt_index.db"
    db_path.write_bytes(b"corrupted binary garbage that is not sqlite")

    # Should recover, clear the bad DB, and initialize fresh tables without crashing
    index = CodeSearchIndex(tmp_path, db_path=db_path)
    stats = index.update()
    assert stats["total"] >= 1
    index.close()
