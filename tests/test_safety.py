"""Tests for safety, secrets protection, and permissions."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.agent.context import is_secret_file
from coder.tools.file_reader import FileReadError, read_file


def test_secret_detection_patterns():
    """Verify secret patterns identify sensitive credentials."""
    secrets = [
        ".env",
        ".env.prod",
        ".env.staging",
        "aws_secret_keys.json",
        "api_tokens.txt",
        "client_secret.json",
        "service_account.json",
        "private_key.pem",
        "app.key",
        "id_rsa",
        "id_ed25519",
    ]
    for s in secrets:
        assert is_secret_file(s)


def test_file_reader_path_traversal_prevention(tmp_path: Path):
    """Verify file reader prevents accessing files outside project root."""
    inside = tmp_path / "inside.txt"
    inside.write_text("inside content", encoding="utf-8")

    outside = tmp_path.parent / "outside.txt"
    outside.write_text("outside secret", encoding="utf-8")

    # Inside file works
    content = read_file("inside.txt", project_root=tmp_path)
    assert content == "inside content"

    # Outside file raises FileReadError
    with pytest.raises(FileReadError):
        read_file("../outside.txt", project_root=tmp_path)

    # Absolute path raises FileReadError
    with pytest.raises(FileReadError):
        read_file(str(outside), project_root=tmp_path)


def test_verification_failure_after_write(tmp_path: Path):
    """Verify that a content mismatch or verification failure after write raises PatchError and rolls back."""
    from unittest.mock import patch

    from coder.exceptions import PatchError
    from coder.safety.editor import SafeEditor

    editor = SafeEditor(tmp_path)
    change = editor.propose_create_file("module.py", "def valid_func():\n    return True\n")

    # Simulate post-write verification failure (e.g. disk write corruption or mismatch)
    real_open = open

    def corrupting_open(file, mode="r", *args, **kwargs):
        if "w" in mode:
            # Write mismatched content to trigger verification failure
            f = real_open(file, mode, *args, **kwargs)
            f.write("corrupted content")
            f.close()
            return real_open(file, "a", *args, **kwargs)
        return real_open(file, mode, *args, **kwargs)

    with patch("builtins.open", side_effect=corrupting_open):
        with pytest.raises(PatchError, match="Verification failed: content mismatch"):
            editor.apply_change(change)


def test_path_safety_rejection(tmp_path: Path):
    """Verify path safety rejection for traversal, UNC paths, and escapes."""
    from coder.exceptions import PatchError
    from coder.safety.editor import SafeEditor

    editor = SafeEditor(tmp_path)

    # 1. Directory traversal escape
    with pytest.raises(PatchError, match="outside the project root"):
        editor.propose_create_file("../../escaped.py", "x = 1\n")

    # 2. Rejection of empty path
    with pytest.raises(PatchError, match="File path cannot be empty"):
        editor.propose_create_file("", "x = 1\n")

    # 3. Path traversal via relative snippet edit
    with pytest.raises(PatchError, match="outside the project root"):
        editor.propose_snippet_edit("../outside.py", "target", "repl")


def test_false_success_claims_from_finish_without_execution(tmp_path: Path):
    """Verify agent cannot falsely claim success when no write occurred."""
    import json
    from unittest.mock import MagicMock

    from coder.agent.orchestrator import AgentOrchestrator
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    # Model emits a finish action claiming it created the file without calling write_file
    finish_action = json.dumps(
        {
            "thought": "I will falsely claim the file is created.",
            "tool": "finish",
            "arguments": {
                "summary": "I have created backpropragtion.py with the complete implementation."
            },
        }
    )
    mock_model.generate_chat.return_value = f"```json\n{finish_action}\n```"

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.execute("create a file backpropragtion.py")

    target_file = tmp_path / "backpropragtion.py"
    # Verify file was not silently created without evidence
    assert not target_file.exists()
    # The summary from a false finish should NOT contain disk verification confirmation
    assert "verified on disk" not in summary.lower()

