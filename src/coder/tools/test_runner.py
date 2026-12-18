"""Safe test runner execution for pytest."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from coder.safety.command_policy import CommandExecutionError, CommandPolicy, CommandPolicyError


def run_tests(
    test_path: str | None = None,
    project_root: str | Path = ".",
    *,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Execute tests safely in the repository.

    Args:
        test_path: Optional path to specific test file or directory.
        project_root: Repository root.
        timeout: Maximum execution time in seconds.

    Returns:
        Dict with 'success', 'exit_code', 'summary', 'stdout', 'stderr'.
    """
    root = Path(project_root).resolve(strict=True)
    policy = CommandPolicy(project_root=root, timeout=timeout)

    command = ["pytest", "-q"]
    if test_path:
        # Validate that test_path does not leave project
        t_path = Path(test_path)
        if t_path.is_absolute():
            raise ValueError("Test path must be relative to project root.")
        resolved = (root / t_path).resolve()
        if not resolved.is_relative_to(root):
            raise ValueError("Test path cannot be outside project root.")
        command.append(t_path.as_posix())

    try:
        code, stdout, stderr = policy.run_command(command, max_output_chars=4000)
    except (CommandPolicyError, CommandExecutionError) as exc:
        return {
            "success": False,
            "exit_code": 1,
            "summary": f"Failed to run tests: {exc}",
            "stdout": "",
            "stderr": str(exc),
        }

    combined_output = "\n".join(part for part in (stdout, stderr) if part)
    collection_error = code == 2 or bool(
        re.search(
            r"(?:ERROR collecting|Errors during collection| error during collection)",
            combined_output,
            re.IGNORECASE,
        )
    )
    if collection_error:
        diagnostic_lines = []
        lines = combined_output.splitlines()
        for index, line in enumerate(lines):
            if re.search(
                r"(?:ERROR collecting|Errors during collection| error during collection)",
                line,
                re.IGNORECASE,
            ):
                diagnostic_lines.extend(lines[index : index + 8])
                break
        detail = "\n".join(diagnostic_lines).strip() or combined_output[-1200:].strip()
        summary = "Pytest collection failed (syntax or import error)"
        if detail:
            summary += f": {detail[:1000]}"
        return {
            "success": False,
            "exit_code": code,
            "summary": summary,
            "stdout": stdout,
            "stderr": stderr,
            "failure_type": "collection",
            "diagnostic": detail,
        }

    # Extract pytest summary line if present
    summary = "Tests passed" if code == 0 else "Tests failed"
    lines = stdout.strip().splitlines()
    for line in reversed(lines):
        if re.search(
            r"(=+\s*\d+\s*(?:passed|failed|error).*\s*=+|no tests ran)", line, re.IGNORECASE
        ):
            summary = line.strip(" =")
            break

    return {
        "success": code == 0,
        "exit_code": code,
        "summary": summary,
        "stdout": stdout,
        "stderr": stderr,
        "failure_type": "assertion" if code == 1 else None,
        "diagnostic": "" if code == 0 else combined_output[-1200:].strip(),
    }
