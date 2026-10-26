"""Search source code and symbols across repository files with ripgrep and fallback."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from coder.tools.file_reader import FileReadError, read_file
from coder.tools.file_search import list_project_files


def search_code(
    query: str,
    project_root: str | Path = ".",
    *,
    is_regex: bool = False,
    max_results: int = 25,
    max_scanned_files: int = 500,
) -> list[dict[str, Any]]:
    """Search for a text snippet or pattern across files in the project.

    Uses ripgrep when available in PATH, falling back to Python file scanning.

    Returns:
        List of dicts with 'file', 'line', 'content'.
    """
    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    root = Path(project_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Project root must be a directory.")

    # Attempt fast ripgrep search if installed
    rg_path = shutil.which("rg")
    if rg_path:
        try:
            results = _search_with_ripgrep(
                rg_path, query, root, is_regex=is_regex, max_results=max_results
            )
            if results is not None:
                return results
        except (subprocess.SubprocessError, OSError, ValueError):
            # Fall back to pure-Python scanner on any ripgrep error
            pass

    return _search_with_python(
        query, root, is_regex=is_regex, max_results=max_results, max_scanned_files=max_scanned_files
    )


def _search_with_ripgrep(
    rg_path: str,
    query: str,
    root: Path,
    *,
    is_regex: bool,
    max_results: int,
) -> list[dict[str, Any]] | None:
    """Execute ripgrep command and parse JSON output safely."""
    cmd = [
        rg_path,
        "--json",
        "--max-count",
        str(max_results),
        "--glob",
        "!.git/*",
        "--glob",
        "!node_modules/*",
        "--glob",
        "!.venv/*",
        "--glob",
        "!venv/*",
        "--glob",
        "!*.pyc",
        "--glob",
        "!.coder/*",
    ]
    if not is_regex:
        cmd.append("--fixed-strings")

    cmd.extend(["-e", query, "."])

    try:
        proc = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10.0,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    results: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue

        if data.get("type") == "match":
            payload = data.get("data", {})
            file_path = payload.get("path", {}).get("text", "")
            line_num = payload.get("line_number", 0)
            line_text = payload.get("lines", {}).get("text", "").strip()

            norm_path = file_path.replace("\\", "/").removeprefix("./")
            results.append(
                {
                    "file": norm_path,
                    "line": line_num,
                    "content": line_text[:200],
                }
            )
            if len(results) >= max_results:
                break

    return results


def _search_with_python(
    query: str,
    root: Path,
    *,
    is_regex: bool,
    max_results: int,
    max_scanned_files: int,
) -> list[dict[str, Any]]:
    """Pure-Python fallback search across project files."""
    pattern = None
    if is_regex:
        try:
            pattern = re.compile(query)
        except re.error as exc:
            raise ValueError(f"Invalid regular expression: {exc}") from exc
    else:
        query_lower = query.lower()

    files = list_project_files(root, max_files=max_scanned_files)
    results: list[dict[str, Any]] = []

    for rel_path in files:
        try:
            content = read_file(rel_path, project_root=root)
        except (FileReadError, OSError, ValueError):
            continue

        for line_num, line in enumerate(content.splitlines(), start=1):
            matched = False
            if pattern:
                matched = pattern.search(line) is not None
            else:
                matched = query_lower in line.lower()

            if matched:
                results.append(
                    {
                        "file": rel_path,
                        "line": line_num,
                        "content": line.strip()[:200],
                    }
                )
                if len(results) >= max_results:
                    return results

    return results
