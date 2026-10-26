"""File creation and targeted editing tools with safety controls."""

from __future__ import annotations

from pathlib import Path

from coder.exceptions import PatchError

__all__ = ["PatchError", "write_file", "edit_file"]


def write_file(
    file_path: str,
    content: str,
    project_root: str | Path = ".",
    *,
    overwrite: bool = False,
    max_bytes: int = 1_000_000,
) -> str:
    """Create or replace a file through the safety-validated editor."""
    from coder.safety.editor import SafeEditor

    editor = SafeEditor(project_root=project_root, max_bytes=max_bytes)
    return editor.apply_write_file(file_path, content, overwrite=overwrite)


def edit_file(
    file_path: str,
    target: str,
    replacement: str,
    project_root: str | Path = ".",
    *,
    max_bytes: int = 1_000_000,
) -> str:
    """Replace one unique snippet through the safety-validated editor."""
    from coder.safety.editor import SafeEditor

    editor = SafeEditor(project_root=project_root, max_bytes=max_bytes)
    result = editor.apply_snippet_edit(file_path, target, replacement)
    return f"Successfully updated {file_path}.\n{result}"
