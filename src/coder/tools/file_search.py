"""Secure repository-wide file search and path resolution."""

from __future__ import annotations

import os
from pathlib import Path

from coder.safety.secrets import is_secret_file

IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "build",
        "dist",
        ".idea",
        ".vscode",
        ".coverage",
        "htmlcov",
    }
)


def find_files(
    filename: str,
    project_root: str | Path = ".",
    *,
    max_results: int = 10,
    max_scanned_files: int = 10_000,
) -> list[str]:
    """Find project files by relative path, nested subpath, or basename.

    Returns paths relative to project_root, using forward slashes.
    """
    if not filename or not filename.strip():
        raise ValueError("Filename cannot be empty.")

    if max_results < 1 or max_scanned_files < 1:
        raise ValueError("Search limits must be positive.")

    root = Path(project_root).resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Project root must be a directory.")

    requested = Path(filename)

    if requested.is_absolute():
        raise ValueError("Absolute paths are not allowed.")

    candidate = (root / requested).resolve()

    if not candidate.is_relative_to(root):
        raise ValueError("Search path is outside the project.")

    # Reject secret files immediately
    if is_secret_file(candidate) or is_secret_file(requested.name):
        return []

    # Prefer an exact directly existing relative path if not a symlink
    if candidate.is_file() and not candidate.is_symlink():
        return [candidate.relative_to(root).as_posix()]

    # Normalized parts for repository-wide matching
    # Strip any leading "." or empty parts
    norm_parts = [p.lower() for p in requested.parts if p and p != "."]
    if not norm_parts:
        return []

    matches: list[str] = []
    scanned_files = 0

    for current_dir, directories, filenames in os.walk(
        root,
        followlinks=False,
    ):
        directories[:] = sorted(
            directory
            for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not is_secret_file(directory)
            and not (Path(current_dir) / directory).is_symlink()
        )

        for name in sorted(filenames):
            scanned_files += 1

            if scanned_files > max_scanned_files:
                return matches

            if is_secret_file(name):
                continue

            path = Path(current_dir) / name
            if path.is_symlink():
                continue

            try:
                rel = path.relative_to(root)
            except ValueError:
                continue

            rel_parts = [p.lower() for p in rel.parts]

            # Case 1: Basename match (e.g. "orchestrator.py")
            if len(norm_parts) == 1:
                if rel_parts[-1] == norm_parts[0]:
                    matches.append(rel.as_posix())
                    if len(matches) >= max_results:
                        return matches

            # Case 2: Nested path suffix match (e.g. "agent/orchestrator.py")
            else:
                if (
                    len(rel_parts) >= len(norm_parts)
                    and rel_parts[-len(norm_parts) :] == norm_parts
                ):
                    matches.append(rel.as_posix())
                    if len(matches) >= max_results:
                        return matches

    return matches


def list_project_files(
    project_root: str | Path = ".",
    *,
    max_files: int = 500,
) -> list[str]:
    """List safe project files relative to project_root."""
    root = Path(project_root).resolve(strict=True)
    files: list[str] = []

    for current_dir, directories, filenames in os.walk(
        root,
        followlinks=False,
    ):
        directories[:] = sorted(
            directory
            for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not is_secret_file(directory)
            and not (Path(current_dir) / directory).is_symlink()
        )

        for name in sorted(filenames):
            if is_secret_file(name):
                continue

            path = Path(current_dir) / name
            if path.is_symlink() or not path.is_file():
                continue

            try:
                rel_path = path.relative_to(root).as_posix()
                files.append(rel_path)
                if len(files) >= max_files:
                    return files
            except ValueError:
                continue

    return files
