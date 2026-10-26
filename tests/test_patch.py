"""Tests for patch exception and definitions."""

from pathlib import Path

import pytest

from coder.exceptions import CodingAgentError, PatchError


def test_patch_error_hierarchy():
    """Verify PatchError inherits from CodingAgentError."""
    err = PatchError("Patch could not be applied")
    assert isinstance(err, CodingAgentError)
    assert isinstance(err, Exception)
    assert str(err) == "Patch could not be applied"


def test_write_file_creation_in_root(tmp_path: Path):
    """Verify write_file successfully creates a file in the project root."""
    from coder.tools.patch import write_file

    msg = write_file("add.py", "def add(a, b):\n    return a + b\n", project_root=tmp_path)
    assert "Successfully wrote" in msg
    assert "add.py" in msg
    assert "Verified on disk" in msg

    created = tmp_path / "add.py"
    assert created.exists()
    assert created.read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"


def test_write_file_nested_directories_created(tmp_path: Path):
    """Verify write_file automatically creates nested parent directories."""
    from coder.tools.patch import write_file

    nested_path = "src/utils/math/calc.py"
    msg = write_file(nested_path, "x = 42\n", project_root=tmp_path)
    assert "Successfully wrote" in msg
    assert "calc.py" in msg

    target = tmp_path / "src" / "utils" / "math" / "calc.py"
    assert target.exists()
    assert target.read_text(encoding="utf-8") == "x = 42\n"


def test_write_file_existing_file_refuses_overwrite_without_flag(tmp_path: Path):
    """Verify write_file refuses to overwrite an existing file without explicit overwrite=True."""
    from coder.tools.patch import write_file

    existing = tmp_path / "existing.py"
    existing.write_text("value = 'original'\n", encoding="utf-8")

    with pytest.raises(PatchError, match="File already exists"):
        write_file("existing.py", "value = 'new'\n", project_root=tmp_path, overwrite=False)

    # Content unchanged
    assert existing.read_text(encoding="utf-8") == "value = 'original'\n"


def test_write_file_existing_file_succeeds_with_overwrite_flag(tmp_path: Path):
    """Verify write_file updates existing file when overwrite=True is explicitly supplied."""
    from coder.tools.patch import write_file

    existing = tmp_path / "existing.py"
    existing.write_text("value = 'original'\n", encoding="utf-8")

    msg = write_file("existing.py", "value = 'new'\n", project_root=tmp_path, overwrite=True)
    assert "Successfully wrote" in msg
    assert existing.read_text(encoding="utf-8") == "value = 'new'\n"


def test_write_file_path_traversal_blocked(tmp_path: Path):
    """Verify write_file blocks path traversal and writes outside project root."""
    from coder.tools.patch import write_file

    with pytest.raises(PatchError, match="outside the project"):
        write_file("../escape.py", "evil", project_root=tmp_path)

    with pytest.raises(PatchError, match="outside the project"):
        write_file("nested/../../outside.py", "evil", project_root=tmp_path)


def test_write_file_secrets_blocked(tmp_path: Path):
    """Verify write_file prevents writing to secret and credential files."""
    from coder.tools.patch import write_file

    for secret in (".env", ".env.local", "id_rsa", "credentials.json", "private_key.pem"):
        with pytest.raises(PatchError, match="classified as a secret"):
            write_file(secret, "SECRET=1", project_root=tmp_path)


def test_write_file_symlink_target_blocked(tmp_path: Path):
    """Verify write_file prevents writing to a symlink."""
    from coder.tools.patch import write_file

    real_file = tmp_path / "real.py"
    real_file.write_text("real", encoding="utf-8")
    link_file = tmp_path / "link.py"
    try:
        link_file.symlink_to(real_file)
    except OSError:
        pytest.skip("Symlink creation not supported on this platform/privilege level")

    with pytest.raises(PatchError, match="symbolic link"):
        write_file("link.py", "updated", project_root=tmp_path, overwrite=True)


def test_write_file_empty_path_and_type_validation(tmp_path: Path):
    """Verify write_file validates empty paths and content types."""
    from coder.tools.patch import write_file

    with pytest.raises(PatchError, match="cannot be empty"):
        write_file("", "code", project_root=tmp_path)

    with pytest.raises(PatchError, match="cannot be empty"):
        write_file("   ", "code", project_root=tmp_path)

    with pytest.raises(PatchError, match="Content must be a string"):
        write_file("file.py", 12345, project_root=tmp_path)  # type: ignore


def test_write_file_rejects_invalid_python_and_json_action_payload(tmp_path: Path):
    from coder.tools.patch import write_file

    with pytest.raises(PatchError, match="Python content has syntax error"):
        write_file("invalid.py", "def broken(:\n    pass\n", project_root=tmp_path)

    action_payload = '{"thought":"write source","tool":"write_file","arguments":{}}'
    with pytest.raises(PatchError, match="JSON tool action payload"):
        write_file("action.py", action_payload, project_root=tmp_path)

    assert not (tmp_path / "invalid.py").exists()
    assert not (tmp_path / "action.py").exists()
