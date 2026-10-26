"""Tests for the installable 'iqbyte' CLI entry point, console script, and server health checks."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from coder import __version__
from coder.cli import app
from coder.inference.local_model import LocalModel


def test_console_script_registration():
    """Verify that 'iqbyte' and 'coder' entry points are properly registered in package metadata."""
    eps = importlib.metadata.entry_points(group="console_scripts")
    ep_dict = {ep.name: ep.value for ep in eps}

    assert "iqbyte" in ep_dict, "'iqbyte' console script not found in metadata entry points"
    assert ep_dict["iqbyte"] == "coder.cli:app"
    assert "coder" in ep_dict, "'coder' console script not found in metadata entry points"
    assert ep_dict["coder"] == "coder.cli:app"


def test_iqbyte_version_flag():
    """Verify 'iqbyte --version' and '-v' print actual project version."""
    runner = CliRunner()

    res_long = runner.invoke(app, ["--version"])
    assert res_long.exit_code == 0
    assert f"Iqbyte v{__version__}" in res_long.output

    res_short = runner.invoke(app, ["-v"])
    assert res_short.exit_code == 0
    assert f"Iqbyte v{__version__}" in res_short.output


def test_iqbyte_help_flag():
    """Verify 'iqbyte --help' outputs documentation for commands and options."""
    runner = CliRunner()
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "iqbyte" in res.output.lower()
    assert "--project-dir" in res.output or "-C" in res.output
    assert "--version" in res.output or "-v" in res.output
    assert "status" in res.output
    assert "plan" in res.output
    assert "verify" in res.output
    assert "search" in res.output


def test_iqbyte_no_args_unreachable_server(monkeypatch: pytest.MonkeyPatch):
    """Verify 'iqbyte' with no arguments displays actionable guidance when inference server is offline."""
    mock_model = MagicMock(spec=LocalModel)
    mock_model.check_connection.return_value = (False, "Connection refused on port 1234")
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    runner = CliRunner()
    result = runner.invoke(app, [])

    assert result.exit_code == 1
    assert "Inference Server Unavailable" in result.output
    assert "Cannot connect to local inference server" in result.output
    assert "llama-server -m" in result.output
    assert "Qwen2.5-Coder-3B-Instruct" in result.output


def test_iqbyte_no_args_starts_interactive_session_when_healthy(monkeypatch: pytest.MonkeyPatch):
    """Verify 'iqbyte' with no arguments starts interactive REPL when server is reachable."""
    mock_model = MagicMock(spec=LocalModel)
    mock_model.check_connection.return_value = (True, None)
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    session_called = False

    def mock_run_session(model: LocalModel, project_root: str | Path = ".") -> None:
        nonlocal session_called
        session_called = True

    monkeypatch.setattr("coder.cli.run_session", mock_run_session)
    monkeypatch.setattr("coder.cli.is_interactive", lambda: True)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    runner = CliRunner()
    result = runner.invoke(app, [])

    assert result.exit_code == 0
    assert session_called is True


def test_iqbyte_invocation_from_outside_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify 'iqbyte status' and 'iqbyte index' operate on specified target project directory."""
    runner = CliRunner(env={"COLUMNS": "250"})

    # 1. Verify status reflects external project_dir via -C
    status_res = runner.invoke(app, ["status", "-C", str(tmp_path)])
    assert status_res.exit_code == 0
    assert str(tmp_path.resolve()) in status_res.output

    # 2. Verify indexing creates database inside the targeted directory
    (tmp_path / "sample.py").write_text("def sample_function(): return 123\n", encoding="utf-8")
    index_res = runner.invoke(app, ["index", "--rebuild", "-C", str(tmp_path)])
    assert index_res.exit_code == 0
    assert "Index updated successfully" in index_res.output
    assert (tmp_path / ".coder" / "index.db").is_file()
