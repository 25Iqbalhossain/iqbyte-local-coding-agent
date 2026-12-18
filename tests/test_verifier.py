"""Unit tests for CodeVerifier and BoundedRepairLoop."""

from __future__ import annotations

from pathlib import Path

import pytest

from coder.safety.checkpoint import GitCheckpointManager
from coder.safety.verifier import (
    BoundedRepairLoop,
    CheckResult,
    CodeVerifier,
    VerificationReport,
)
from coder.tools import test_runner


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    """Fixture providing a temporary repository root with sample files."""
    (tmp_path / "good.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n    return\n", encoding="utf-8")
    (tmp_path / "valid.json").write_text('{"status": "ok"}', encoding="utf-8")
    (tmp_path / "invalid.json").write_text('{"status": "ok",}', encoding="utf-8")
    return tmp_path


def test_syntax_check_python_valid(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_syntax("good.py")
    assert res.passed is True
    assert "Valid Python syntax" in res.output


def test_syntax_check_python_invalid(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_syntax("bad.py")
    assert res.passed is False
    assert "syntax error" in res.output.lower()
    assert res.error is not None
    assert "Line 1" in res.error


def test_syntax_check_json_valid(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_syntax("valid.json")
    assert res.passed is True
    assert "Valid JSON syntax" in res.output


def test_syntax_check_json_invalid(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_syntax("invalid.json")
    assert res.passed is False
    assert "Invalid JSON" in res.output


def test_syntax_check_missing_file(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_syntax("does_not_exist.py")
    assert res.passed is False
    assert "not found" in (res.error or "").lower()


def test_lint_check_clean(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    res = verifier.check_lint("good.py")
    # Even if ruff is missing or clean, passed is True
    assert res.passed is True


def test_verification_report_diagnostics():
    report = VerificationReport(
        file_path="src/main.py",
        checks=[
            CheckResult(name="syntax", passed=True, output="Valid syntax."),
            CheckResult(
                name="lint",
                passed=False,
                output="Violations found.",
                error="F401 unused import 'os'",
            ),
        ],
        passed=False,
        summary="Verification failed on: lint",
    )
    text = report.format_diagnostics()
    assert "FAILED" in text
    assert "[PASS] syntax" in text
    assert "[FAIL] lint" in text
    assert "F401" in text


def test_verify_file_aggregation(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    report = verifier.verify_file("good.py", run_lint=False, run_tests=False)
    assert report.passed is True
    assert len(report.checks) >= 2  # syntax + diff
    assert "All verification checks passed" in report.summary

    bad_report = verifier.verify_file("bad.py", run_lint=False, run_tests=False)
    assert bad_report.passed is False
    assert "syntax" in bad_report.summary


def test_bounded_repair_loop_success_on_first_try(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    repair_loop = BoundedRepairLoop(verifier=verifier, max_iterations=3)

    initial_report = verifier.verify_file("bad.py", run_lint=False, run_tests=False)
    assert initial_report.passed is False

    def mock_repair(diag: str, code: str) -> str:
        assert "syntax error" in diag.lower()
        return "def fixed():\n    return 42\n"

    final_report = repair_loop.attempt_repair("bad.py", initial_report, mock_repair)
    assert final_report.passed is True
    assert (project_dir / "bad.py").read_text(encoding="utf-8") == "def fixed():\n    return 42\n"


def test_bounded_repair_loop_exhaustion_and_rollback(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    cp_mgr = GitCheckpointManager(project_dir)
    checkpoint_id = cp_mgr.create_checkpoint("initial bad state", files=["bad.py"])

    repair_loop = BoundedRepairLoop(verifier=verifier, max_iterations=2)
    initial_report = verifier.verify_file("bad.py", run_lint=False, run_tests=False)

    call_count = 0

    def bad_repair(diag: str, code: str) -> str:
        nonlocal call_count
        call_count += 1
        return "still broken(:\n"

    final_report = repair_loop.attempt_repair(
        "bad.py",
        initial_report,
        bad_repair,
        checkpoint_id=checkpoint_id,
        checkpoint_manager=cp_mgr,
    )

    assert call_count == 2
    assert final_report.passed is False
    assert "Rolled back" in final_report.summary
    # Check that original bad file was restored
    assert (project_dir / "bad.py").read_text(encoding="utf-8") == "def broken(:\n    return\n"


def test_bounded_repair_rejects_tool_action_payload_without_overwriting(project_dir: Path):
    verifier = CodeVerifier(project_dir)
    checkpoints = GitCheckpointManager(project_dir)
    checkpoint_id = checkpoints.create_checkpoint("before malformed repair", files=["good.py"])
    original = (project_dir / "good.py").read_text(encoding="utf-8")
    report = VerificationReport(
        file_path="good.py",
        checks=[CheckResult(name="lint", passed=False, output="repair needed")],
        passed=False,
        summary="Verification failed on: lint",
    )
    payload = '''{
        "thought": "repair the file",
        "tool": "write_file",
        "arguments": {"path": "good.py", "content": """def repaired(): pass""", "overwrite": true}
    }'''
    result = BoundedRepairLoop(verifier, max_iterations=1).attempt_repair(
        "good.py",
        report,
        lambda _diagnostic, _content: payload,
        checkpoint_id=checkpoint_id,
        checkpoint_manager=checkpoints,
    )

    assert result.passed is False
    assert "tool-action payload" in result.format_diagnostics()
    assert (project_dir / "good.py").read_text(encoding="utf-8") == original


def test_test_runner_reports_collection_import_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    class FakePolicy:
        def __init__(self, **kwargs):
            pass

        def run_command(self, command, max_output_chars):
            return (
                2,
                "ERROR collecting tests/test_sample.py\nImportError: cannot import name 'missing' from 'sample'",
                "",
            )

    monkeypatch.setattr(test_runner, "CommandPolicy", FakePolicy)
    result = test_runner.run_tests(project_root=tmp_path)
    assert result["failure_type"] == "collection"
    assert "ImportError: cannot import name 'missing'" in result["diagnostic"]
    assert "collection failed" in result["summary"]


def test_test_runner_distinguishes_assertion_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    class FakePolicy:
        def __init__(self, **kwargs):
            pass

        def run_command(self, command, max_output_chars):
            return 1, "FAILED tests/test_sample.py::test_value - AssertionError", ""

    monkeypatch.setattr(test_runner, "CommandPolicy", FakePolicy)
    result = test_runner.run_tests(project_root=tmp_path)
    assert result["failure_type"] == "assertion"
    assert result["success"] is False
