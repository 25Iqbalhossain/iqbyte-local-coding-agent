"""Automated verification pipeline and bounded repair loop for code modifications."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from coder.config import settings
from coder.exceptions import PatchError
from coder.safety.command_policy import CommandPolicy
from coder.tools.test_runner import run_tests

if TYPE_CHECKING:
    from coder.agent.orchestrator import AgentOrchestrator
    from coder.safety.checkpoint import GitCheckpointManager


@dataclass(slots=True)
class CheckResult:
    """Outcome of an individual verification check."""

    name: str
    passed: bool
    output: str
    error: str | None = None


@dataclass(slots=True)
class VerificationReport:
    """Aggregated outcome of all verification stages for a file or change."""

    file_path: str
    checks: list[CheckResult] = field(default_factory=list)
    passed: bool = True
    summary: str = ""

    def format_diagnostics(self) -> str:
        """Format a clear diagnostic summary for feedback or display."""
        lines = [
            f"Verification Report for: {self.file_path}",
            f"Overall Status: {'PASSED' if self.passed else 'FAILED'}",
        ]
        for c in self.checks:
            mark = "PASS" if c.passed else "FAIL"
            lines.append(f"  [{mark}] {c.name}: {c.output}")
            if not c.passed and c.error:
                lines.append(f"         Error details: {c.error}")
        return "\n".join(lines)


class CodeVerifier:
    """Execute deterministic verification checks: syntax, linting, type checks, and tests."""

    def __init__(self, project_root: str | Path = ".") -> None:
        self.project_root = Path(project_root).resolve(strict=True)
        self.command_policy = CommandPolicy(project_root=self.project_root)

    def check_syntax(self, file_path: str | Path) -> CheckResult:
        """Verify the file compiles or parses without syntax errors."""
        target = (self.project_root / file_path).resolve()
        if not target.is_file():
            return CheckResult(
                name="syntax",
                passed=False,
                output="File does not exist.",
                error=f"File not found: {file_path}",
            )

        suffix = target.suffix.lower()

        if suffix in (".py", ".pyw"):
            try:
                code = target.read_text(encoding="utf-8")
                ast.parse(code, filename=str(file_path))
                return CheckResult(
                    name="syntax",
                    passed=True,
                    output="Valid Python syntax.",
                )
            except SyntaxError as exc:
                err_msg = f"Line {exc.lineno}, col {exc.offset}: {exc.msg}"
                return CheckResult(
                    name="syntax",
                    passed=False,
                    output=f"Python syntax error at line {exc.lineno}.",
                    error=err_msg,
                )
            except (ValueError, OSError, TypeError) as exc:
                return CheckResult(
                    name="syntax",
                    passed=False,
                    output="Failed to parse file.",
                    error=str(exc),
                )

        if suffix == ".json":
            try:
                content = target.read_text(encoding="utf-8")
                json.loads(content)
                return CheckResult(
                    name="syntax",
                    passed=True,
                    output="Valid JSON syntax.",
                )
            except json.JSONDecodeError as exc:
                return CheckResult(
                    name="syntax",
                    passed=False,
                    output="Invalid JSON.",
                    error=f"Line {exc.lineno}, col {exc.colno}: {exc.msg}",
                )

        # Other file types pass syntax check by default
        return CheckResult(
            name="syntax",
            passed=True,
            output=f"Syntax check not applicable for {suffix} files (skipped).",
        )

    def check_lint(self, file_path: str | Path) -> CheckResult:
        """Run ruff check on the target file when available."""
        target = (self.project_root / file_path).resolve()
        if not target.is_file():
            return CheckResult(name="lint", passed=False, output="File does not exist.")

        if target.suffix.lower() not in (".py", ".pyw"):
            return CheckResult(
                name="lint", passed=True, output="Lint check only applies to Python files."
            )

        # Check if ruff binary is available in PATH or virtual environment
        ruff_bin = shutil.which("ruff")
        if not ruff_bin:
            return CheckResult(
                name="lint",
                passed=True,
                output="ruff not found in environment (skipped).",
            )

        rel_path = target.relative_to(self.project_root).as_posix()
        try:
            code, stdout, stderr = self.command_policy.run_command(["ruff", "check", rel_path])
            if code == 0:
                return CheckResult(name="lint", passed=True, output="All ruff checks passed.")
            output_msg = stdout.strip() or stderr.strip()
            return CheckResult(
                name="lint",
                passed=False,
                output="Ruff linting violations found.",
                error=output_msg,
            )
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            return CheckResult(
                name="lint",
                passed=False,
                output="Failed to run ruff check.",
                error=str(exc),
            )

    def check_type(self, file_path: str | Path) -> CheckResult:
        """Run mypy type check when available and configured."""
        target = (self.project_root / file_path).resolve()
        if not target.is_file():
            return CheckResult(name="type", passed=False, output="File does not exist.")

        if target.suffix.lower() not in (".py", ".pyw"):
            return CheckResult(
                name="type", passed=True, output="Type check only applies to Python files."
            )

        mypy_bin = shutil.which("mypy")
        if not mypy_bin:
            return CheckResult(
                name="type",
                passed=True,
                output="mypy not found in environment (skipped).",
            )

        rel_path = target.relative_to(self.project_root).as_posix()
        try:
            code, stdout, stderr = self.command_policy.run_command(
                ["mypy", "--ignore-missing-imports", rel_path]
            )
            if code == 0:
                return CheckResult(name="type", passed=True, output="Type check passed.")
            return CheckResult(
                name="type",
                passed=False,
                output="Type check errors found.",
                error=stdout.strip() or stderr.strip(),
            )
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            return CheckResult(
                name="type",
                passed=False,
                output="Failed to run mypy.",
                error=str(exc),
            )

    def run_tests(self, test_target: str | None = None) -> CheckResult:
        """Run pytest tests on the test target or repository."""
        res = run_tests(test_path=test_target, project_root=self.project_root)
        if res["success"]:
            return CheckResult(
                name="tests",
                passed=True,
                output=res["summary"],
            )
        return CheckResult(
            name="tests",
            passed=False,
            output=res["summary"],
            error=res["stdout"] or res["stderr"],
        )

    def inspect_diff(self, file_path: str | Path) -> CheckResult:
        """Check git diff to inspect changes for scope and safety."""
        target = (self.project_root / file_path).resolve()
        rel_path = (
            target.relative_to(self.project_root).as_posix()
            if target.is_relative_to(self.project_root)
            else str(file_path)
        )

        try:
            code, stdout, _stderr = self.command_policy.run_command(["git", "diff", "--", rel_path])
            if code == 0:
                if not stdout.strip():
                    return CheckResult(name="diff", passed=True, output="No unstaged git diff.")
                return CheckResult(
                    name="diff",
                    passed=True,
                    output=f"Unstaged diff ({len(stdout.splitlines())} lines).",
                )
            return CheckResult(name="diff", passed=True, output="Git diff inspection skipped.")
        except (subprocess.SubprocessError, OSError, ValueError):
            return CheckResult(
                name="diff", passed=True, output="Git not available for diff inspection."
            )

    def verify_file(
        self,
        file_path: str | Path,
        *,
        run_lint: bool = True,
        run_type: bool = False,
        run_tests: bool = False,
        test_target: str | None = None,
    ) -> VerificationReport:
        """Run the comprehensive verification pipeline on a file."""
        checks: list[CheckResult] = []

        # 1. Syntax check
        syntax_res = self.check_syntax(file_path)
        checks.append(syntax_res)

        # 2. Lint check
        if run_lint:
            checks.append(self.check_lint(file_path))

        # 3. Type check
        if run_type:
            checks.append(self.check_type(file_path))

        # 4. Tests
        if run_tests:
            checks.append(self.run_tests(test_target))

        # 5. Diff check
        checks.append(self.inspect_diff(file_path))

        passed = all(c.passed for c in checks)
        failed_names = [c.name for c in checks if not c.passed]
        summary = (
            "All verification checks passed."
            if passed
            else f"Verification failed on: {', '.join(failed_names)}"
        )

        return VerificationReport(
            file_path=str(file_path),
            checks=checks,
            passed=passed,
            summary=summary,
        )


class BoundedRepairLoop:
    """Coordinate automated diagnosis and iterative self-repair with bounded retries."""

    def __init__(
        self,
        verifier: CodeVerifier,
        orchestrator: AgentOrchestrator | None = None,
        max_iterations: int | None = None,
    ) -> None:
        self.verifier = verifier
        self.orchestrator = orchestrator
        self.max_iterations = (
            max_iterations if max_iterations is not None else settings.max_repair_iterations
        )

    def attempt_repair(
        self,
        file_path: str,
        initial_report: VerificationReport,
        repair_fn: Callable[[str, str], str],
        *,
        checkpoint_id: str | None = None,
        checkpoint_manager: GitCheckpointManager | None = None,
    ) -> VerificationReport:
        """Iteratively attempt to fix verification failures up to max_iterations.

        Args:
            file_path: Path to file needing repair.
            initial_report: Initial failed verification report.
            repair_fn: Callback (error_diagnostic: str, current_content: str) -> new_content.
            checkpoint_id: Optional checkpoint ID to roll back to if repair exhausts iterations.
            checkpoint_manager: Optional checkpoint manager for rollback.

        Returns:
            Final VerificationReport after repair attempts or rollback.
        """
        current_report = initial_report
        target_path = (self.verifier.project_root / file_path).resolve()
        if not target_path.is_relative_to(self.verifier.project_root):
            raise ValueError(f"Repair target is outside the project root: {file_path}")
        from coder.safety.editor import SafeEditor

        editor = SafeEditor(project_root=self.verifier.project_root)

        for iteration in range(1, self.max_iterations + 1):
            if current_report.passed:
                return current_report

            current_content = (
                target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
            )
            error_diagnostic = current_report.format_diagnostics()

            try:
                # Ask model/callback for corrected content
                new_content = repair_fn(error_diagnostic, current_content)
                if not new_content or not new_content.strip():
                    break

                if target_path.suffix.lower() in (".py", ".pyw"):
                    try:
                        ast.parse(new_content, filename=str(file_path))
                    except SyntaxError as exc:
                        raise ValueError(f"Repair output is not valid Python: {exc}") from exc
                    if editor._is_json_action_payload(new_content):
                        raise ValueError(
                            "Repair output is a tool-action payload, not file content."
                        )
                editor.apply_write_file(file_path, new_content, overwrite=True)
                # Re-verify
                current_report = self.verifier.verify_file(
                    file_path,
                    run_lint=True,
                    run_tests=False,
                )
            except (OSError, RuntimeError, ValueError, TypeError, PatchError) as exc:
                current_report = VerificationReport(
                    file_path=file_path,
                    checks=[
                        CheckResult(name="repair", passed=False, output=str(exc), error=str(exc))
                    ],
                    passed=False,
                    summary=f"Repair attempt {iteration} failed with exception: {exc}",
                )

        # If still failed after max iterations and checkpoint provided, roll back
        if not current_report.passed and checkpoint_id and checkpoint_manager:
            try:
                checkpoint_manager.rollback(checkpoint_id)
                current_report.summary += (
                    " (Max repair iterations reached. Rolled back to checkpoint)."
                )
            except (OSError, RuntimeError, ValueError) as exc:
                current_report.summary += f" (Rollback failed: {exc})."

        return current_report
