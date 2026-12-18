"""Tests for tools, patch operations, search, and registry dispatch."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.exceptions import PatchError
from coder.safety.command_policy import CommandPolicy, CommandPolicyError
from coder.safety.permissions import ApprovalPolicy, PermissionDeniedError
from coder.tools.code_search import search_code
from coder.tools.file_search import find_files
from coder.tools.patch import edit_file, write_file
from coder.tools.registry import ToolRegistry


def test_nested_file_discovery(tmp_path: Path):
    """Verify find_files finds files by partial nested path and basename."""
    nested_dir = tmp_path / "src" / "coder" / "agent"
    nested_dir.mkdir(parents=True)
    target = nested_dir / "orchestrator.py"
    target.write_text("class AgentOrchestrator: pass", encoding="utf-8")

    # Match by partial nested path
    matches_nested = find_files("agent/orchestrator.py", project_root=tmp_path)
    assert matches_nested == ["src/coder/agent/orchestrator.py"]

    # Match by basename
    matches_base = find_files("orchestrator.py", project_root=tmp_path)
    assert matches_base == ["src/coder/agent/orchestrator.py"]


def test_ambiguous_filename_discovery(tmp_path: Path):
    """Verify find_files returns all matches when multiple files share a name."""
    dir1 = tmp_path / "pkg_a"
    dir1.mkdir()
    (dir1 / "util.py").write_text("def util_a(): pass", encoding="utf-8")

    dir2 = tmp_path / "pkg_b"
    dir2.mkdir()
    (dir2 / "util.py").write_text("def util_b(): pass", encoding="utf-8")

    matches = find_files("util.py", project_root=tmp_path)
    assert len(matches) == 2
    assert "pkg_a/util.py" in matches
    assert "pkg_b/util.py" in matches


def test_write_file_creation_and_overwrite(tmp_path: Path):
    """Verify write_file creates file, enforces overwrite flag, and handles dirs."""
    # Create new file
    msg = write_file("new_module.py", "x = 10\n", project_root=tmp_path)
    assert "Successfully wrote" in msg
    assert (tmp_path / "new_module.py").read_text(encoding="utf-8") == "x = 10\n"

    # Refuse overwrite by default
    with pytest.raises(PatchError, match="File already exists"):
        write_file("new_module.py", "x = 20\n", project_root=tmp_path, overwrite=False)

    # Overwrite when explicit
    write_file("new_module.py", "x = 20\n", project_root=tmp_path, overwrite=True)
    assert (tmp_path / "new_module.py").read_text(encoding="utf-8") == "x = 20\n"

    # Create nested parent directories automatically
    write_file("nested/sub/file.py", "y = 5\n", project_root=tmp_path)
    assert (tmp_path / "nested" / "sub" / "file.py").exists()


def test_write_file_security_blocks_secrets_and_traversal(tmp_path: Path):
    """Verify write_file denies writing to secrets or outside project root."""
    with pytest.raises(PatchError, match="classified as a secret"):
        write_file(".env", "SECRET=1", project_root=tmp_path)

    with pytest.raises(PatchError, match="outside the project"):
        write_file("../outside.py", "bad", project_root=tmp_path)


def test_edit_file_targeted_replacement(tmp_path: Path):
    """Verify edit_file safely modifies matching target snippet."""
    file_path = tmp_path / "math.py"
    file_path.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    result = edit_file("math.py", "return a - b", "return a + b", project_root=tmp_path)
    assert "Successfully updated math.py" in result
    assert "return a + b" in file_path.read_text(encoding="utf-8")
    assert "Diff preview" in result


def test_edit_file_fails_on_missing_or_ambiguous_target(tmp_path: Path):
    """Verify edit_file rejects non-matching or ambiguous snippets."""
    file_path = tmp_path / "calc.py"
    file_path.write_text("x = 1\nx = 1\n", encoding="utf-8")

    # Missing target
    with pytest.raises(PatchError, match="Target snippet not found"):
        edit_file("calc.py", "y = 2", "y = 3", project_root=tmp_path)

    # Ambiguous target (occurs twice)
    with pytest.raises(PatchError, match="matches 2 locations"):
        edit_file("calc.py", "x = 1", "x = 2", project_root=tmp_path)


def test_search_code(tmp_path: Path):
    """Verify search_code finds text patterns and line numbers."""
    f1 = tmp_path / "foo.py"
    f1.write_text(
        "def process_data():\n    token_count = 42\n    return token_count\n", encoding="utf-8"
    )

    results = search_code("token_count", project_root=tmp_path)
    assert len(results) == 2
    assert results[0]["file"] == "foo.py"
    assert results[0]["line"] == 2
    assert "token_count = 42" in results[0]["content"]


def test_command_policy_allowlist_and_injection_prevention(tmp_path: Path):
    """Verify CommandPolicy allows safe commands and blocks dangerous ones."""
    policy = CommandPolicy(project_root=tmp_path)

    # Valid command tokens
    tokens = policy.validate_command("pytest -q")
    assert tokens == ["pytest", "-q"]

    # Blocked shell injection
    with pytest.raises(CommandPolicyError, match="prohibited shell character"):
        policy.validate_command("pytest; rm -rf /")

    with pytest.raises(CommandPolicyError, match="prohibited shell character"):
        policy.validate_command("pytest && del *")

    with pytest.raises(CommandPolicyError, match="prohibited shell character"):
        policy.validate_command("pytest | cat")

    # Blocked unauthorized binary
    with pytest.raises(CommandPolicyError, match="not in the allowed commands"):
        policy.validate_command("bash -c evil")


def test_approval_policy_permission_checks(tmp_path: Path):
    """Verify ApprovalPolicy enforces write and execute permissions."""
    called = []

    def mock_confirm(desc: str) -> bool:
        called.append(desc)
        return False  # Deny permission

    policy = ApprovalPolicy(
        project_root=tmp_path,
        auto_approve_write=False,
        confirm_callback=mock_confirm,
    )

    from coder.safety.permissions import OperationType

    with pytest.raises(PermissionDeniedError, match="rejected by user"):
        policy.request_permission(
            OperationType.WRITE,
            "Create file test.py",
            target_path="test.py",
        )
    assert len(called) == 1


def test_tool_registry_execution(tmp_path: Path):
    """Verify ToolRegistry executes registered tools safely."""
    registry = ToolRegistry(project_root=tmp_path)

    # 1. write_file
    res_write = registry.execute("write_file", {"path": "test.txt", "content": "hello registry"})
    assert "Successfully wrote" in res_write

    # 2. read_file
    res_read = registry.execute("read_file", {"path": "test.txt"})
    assert res_read == "hello registry"

    # 3. search_files
    res_search = registry.execute("search_files", {"filename": "test.txt"})
    assert "test.txt" in res_search

    # 4. Unknown tool
    res_unknown = registry.execute("non_existent_tool", {})
    assert "Unknown tool" in res_unknown


def test_tool_registry_rejects_malformed_python_writes(tmp_path: Path):
    registry = ToolRegistry(project_root=tmp_path)
    action_payload = '{"thought":"write source","tool":"write_file","arguments":{}}'

    result = registry.execute(
        "write_file",
        {"path": "malformed.py", "content": action_payload},
    )

    assert "JSON tool action payload" in result
    assert not (tmp_path / "malformed.py").exists()


def test_edit_file_rejects_invalid_python_without_changing_disk(tmp_path: Path):
    file_path = tmp_path / "math.py"
    original = "def add(a, b):\n    return a + b\n"
    file_path.write_text(original, encoding="utf-8")

    with pytest.raises(PatchError, match="syntax error"):
        edit_file("math.py", "return a + b", "return invalid(", project_root=tmp_path)

    assert file_path.read_text(encoding="utf-8") == original
