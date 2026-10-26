"""Unit tests for SafeEditor and GitCheckpointManager."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.exceptions import PatchError
from coder.safety.editor import (
    SafeEditor,
    parse_and_apply_unified_diff,
    validate_python_syntax,
)


@pytest.fixture
def test_project(tmp_path: Path) -> Path:
    """Create a temporary sandbox project."""
    (tmp_path / "hello.py").write_text("def hello():\n    return 'hello world'\n", encoding="utf-8")
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n", encoding="utf-8")
    (tmp_path / "data.txt").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    return tmp_path


def test_validate_python_syntax():
    valid, err = validate_python_syntax("def foo():\n    return 42\n")
    assert valid is True
    assert err is None

    invalid, err = validate_python_syntax("def foo(:\n    return")
    assert invalid is False
    assert err is not None
    assert "SyntaxError" in err


def test_parse_and_apply_unified_diff():
    original = "line 1\nline 2\nline 3\n"
    diff = (
        "--- a/file.txt\n"
        "+++ b/file.txt\n"
        "@@ -1,3 +1,3 @@\n"
        " line 1\n"
        "-line 2\n"
        "+line two\n"
        " line 3\n"
    )
    result = parse_and_apply_unified_diff(original, diff)
    assert "line two" in result
    assert "line 2" not in result


def test_snippet_replacement(test_project: Path):
    editor = SafeEditor(test_project)
    res = editor.apply_snippet_edit("hello.py", "'hello world'", "'hi there'")
    assert "Successfully applied" in res
    assert (test_project / "hello.py").read_text(encoding="utf-8") == "def hello():\n    return 'hi there'\n"


def test_snippet_replacement_not_found(test_project: Path):
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="Target snippet not found"):
        editor.apply_snippet_edit("hello.py", "nonexistent", "replacement")


def test_snippet_replacement_multiple_matches(test_project: Path):
    (test_project / "dup.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="matches 2 locations"):
        editor.apply_snippet_edit("dup.py", "x = 1", "x = 2")


def test_snippet_replacement_syntax_error_rejected(test_project: Path):
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="syntax error"):
        editor.apply_snippet_edit("hello.py", "return 'hello world'", "return def broken(:")


def test_line_replacement(test_project: Path):
    editor = SafeEditor(test_project)
    res = editor.apply_line_edit("calc.py", start_line=4, end_line=5, replacement="def sub(a, b):\n    return a - b - 1\n")
    assert "Successfully applied" in res
    content = (test_project / "calc.py").read_text(encoding="utf-8")
    assert "return a - b - 1" in content


def test_line_replacement_invalid_bounds(test_project: Path):
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="Invalid start_line"):
        editor.apply_line_edit("calc.py", start_line=999, end_line=1000, replacement="foo")


def test_unified_diff_application(test_project: Path):
    editor = SafeEditor(test_project)
    diff = (
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1,3 +1,3 @@\n"
        " def add(a, b):\n"
        "-    return a + b\n"
        "+    return (a + b) * 2\n"
        " \n"
    )
    res = editor.apply_unified_diff("calc.py", diff)
    assert "Successfully applied" in res
    assert "return (a + b) * 2" in (test_project / "calc.py").read_text(encoding="utf-8")


def test_create_file_and_rollback(test_project: Path):
    editor = SafeEditor(test_project)
    editor.apply_write_file("new_module.py", "def new_fn():\n    return 100\n")
    new_f = test_project / "new_module.py"
    assert new_f.exists()

    # Roll back
    editor.rollback_latest()
    assert not new_f.exists()


def test_create_file_rejects_invalid_python_and_json_action(test_project: Path):
    editor = SafeEditor(test_project)
    action_payload = '{"thought":"write","tool":"write_file","arguments":{}}'

    with pytest.raises(PatchError, match="Python content has syntax error"):
        editor.apply_write_file("invalid.py", "def broken(:\n    pass\n")
    with pytest.raises(PatchError, match="JSON tool action payload"):
        editor.apply_write_file("action.py", action_payload)

    malformed_action = '''{
        "thought": "write a file",
        "tool": "write_file",
        "arguments": {"path": "graph.py", "content": """def bfs(graph, start): pass""", "overwrite": true}
    }'''
    with pytest.raises(PatchError, match="JSON tool action payload"):
        editor.apply_write_file("malformed_action.py", malformed_action)

    assert not (test_project / "invalid.py").exists()
    assert not (test_project / "action.py").exists()
    assert not (test_project / "malformed_action.py").exists()


def test_path_traversal_prevention(test_project: Path):
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="outside"):
        editor.apply_snippet_edit("../outside.py", "a", "b")


def test_secret_file_protection(test_project: Path):
    (test_project / ".env").write_text("SECRET=123\n", encoding="utf-8")
    editor = SafeEditor(test_project)
    with pytest.raises(PatchError, match="classified as a secret"):
        editor.apply_snippet_edit(".env", "SECRET=123", "SECRET=456")
