"""Tests for new CLI commands: plan, index, search, verify, and benchmark."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from coder.cli import app
from coder.inference.local_model import LocalModel


def test_cli_plan_runner(monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder plan' invokes TaskPlanner and prints plan."""
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate.return_value = "### Implementation Plan\n1. Step one"
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    runner = CliRunner()
    result = runner.invoke(app, ["plan", "Add rate limiting to API"])
    assert result.exit_code == 0
    assert "Implementation Plan" in result.output


def test_cli_index_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder index --rebuild' indexes project files into SQLite FTS5."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "hello.py").write_text("def hello(): pass\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(app, ["index", "--rebuild"])
    assert result.exit_code == 0
    assert "Index updated successfully" in result.output
    assert "1 added" in result.output or "total files indexed" in result.output


def test_cli_search_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder search' queries the FTS5 index and renders a Rich table."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "calc.py").write_text(
        "def calculate_tax(amount): return amount * 0.1\n", encoding="utf-8"
    )

    runner = CliRunner()
    # Index first
    runner.invoke(app, ["index", "--rebuild"])

    # Now search
    result = runner.invoke(app, ["search", "calculate_tax"])
    assert result.exit_code == 0
    assert "Search Results for 'calculate_tax'" in result.output
    assert "calc.py" in result.output


def test_cli_verify_file_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder verify' validates Python syntax and linting on a file."""
    monkeypatch.chdir(tmp_path)
    good_file = tmp_path / "valid.py"
    good_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(app, ["verify", "valid.py", "--no-tests"])
    assert result.exit_code == 0
    assert "Overall Status: PASSED" in result.output
    assert "Valid Python syntax" in result.output


def test_cli_verify_invalid_file_exits_with_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder verify' fails when file has syntax error."""
    monkeypatch.chdir(tmp_path)
    bad_file = tmp_path / "invalid.py"
    bad_file.write_text("def broken(a, b\n    return", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(app, ["verify", "invalid.py", "--no-tests"])
    assert result.exit_code == 1
    assert "FAILED" in result.output


def test_cli_benchmark_baseline_runner(monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder benchmark --baseline' invokes InferenceBenchmarker."""
    from coder.inference.baseline import InferenceBaselineResult

    fake_result = InferenceBaselineResult(
        model_name="mock-3b",
        server_url="http://127.0.0.1:1234/v1",
        context_window=2048,
        prompt="Test",
        prompt_tokens=5,
        completion_tokens=10,
        total_tokens=15,
        time_to_first_token_ms=100.0,
        prompt_processing_ms=100.0,
        generation_throughput_tps=20.0,
        total_latency_seconds=0.5,
        peak_memory_mb=50.0,
        success=True,
    )

    mock_bench = MagicMock()
    mock_bench.run_standard_baseline.return_value = [fake_result]
    mock_bench.format_report.return_value = "# Benchmark Baseline Report\nPass"
    monkeypatch.setattr("coder.inference.baseline.InferenceBenchmarker", lambda: mock_bench)

    runner = CliRunner()
    result = runner.invoke(app, ["benchmark", "--baseline"])
    assert result.exit_code == 0
    assert "Benchmark Baseline Report" in result.output
