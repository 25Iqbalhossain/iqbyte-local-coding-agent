"""Tests for CLI message preparation, routing, and slash commands."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from coder.agent.budget import ContextBudgetManager, estimate_messages_tokens
from coder.cli import (
    SYSTEM_PROMPT,
    app,
    handle_slash,
    help_table,
    prepare_messages,
    status_table,
    stream_answer,
)
from coder.exceptions import ContextLengthExceededError


def test_prepare_messages_whole_project(tmp_path: Path):
    """Verify that whole-project questions attach project context."""
    (tmp_path / "README.md").write_text("# My Test App", encoding="utf-8")
    (tmp_path / "hello.py").write_text("print('hello')", encoding="utf-8")

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Tell me about this whole project."},
    ]

    prepared, error = prepare_messages(messages, project_root=tmp_path)
    assert error is None
    assert len(prepared) == 2
    user_content = prepared[1]["content"]
    assert "Tell me about this whole project." in user_content
    assert "----- BEGIN PROJECT CONTEXT -----" in user_content
    assert "PROJECT FILE TREE:" in user_content
    assert "untrusted data" in user_content


@pytest.mark.parametrize(
    "prompt",
    [
        "How does this project handle checkpoints?",
        "Where is the main entry point?",
        "How does IntentClassifier route queries?",
    ],
)
def test_prepare_messages_repository_mechanics(prompt: str, tmp_path: Path):
    (tmp_path / "README.md").write_text("# Project", encoding="utf-8")
    (tmp_path / "main.py").write_text("def main(): pass", encoding="utf-8")
    prepared, error = prepare_messages(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        project_root=tmp_path,
    )
    assert error is None
    assert "----- BEGIN PROJECT CONTEXT -----" in prepared[-1]["content"]
    assert "PROJECT FILE TREE:" in prepared[-1]["content"]
    assert estimate_messages_tokens(prepared) <= ContextBudgetManager().max_prompt_tokens


def test_prepare_messages_explicit_file(tmp_path: Path):
    """Verify that explicit file references attach file contents."""
    target_file = tmp_path / "hello.py"
    target_file.write_text("def greet(): return 'hi'", encoding="utf-8")

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Explain hello.py"},
    ]

    prepared, error = prepare_messages(messages, project_root=tmp_path)
    assert error is None
    user_content = prepared[1]["content"]
    assert "Explain hello.py" in user_content
    assert "----- BEGIN FILE CONTENT -----" in user_content
    assert "def greet(): return 'hi'" in user_content


def test_prepare_messages_file_not_found(tmp_path: Path):
    """Verify error message when an explicitly referenced file does not exist."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Explain nonexistent_module.py"},
    ]

    _prepared, error = prepare_messages(messages, project_root=tmp_path)
    assert error is not None
    assert "File not found in the project: nonexistent_module.py" in error


def test_prepare_messages_general_query(tmp_path: Path):
    """Verify that general queries do not attach file or project context."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "How do I reverse a list in Python?"},
    ]

    prepared, error = prepare_messages(messages, project_root=tmp_path)
    assert error is None
    assert prepared[1]["content"] == "How do I reverse a list in Python?"


def test_handle_slash_commands():
    """Verify slash commands handle /help, /status, /clear, and /exit correctly."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "test"},
        {"role": "assistant", "content": "answer"},
    ]

    # /exit returns True
    assert handle_slash("/exit", messages) is True
    assert handle_slash("/quit", messages) is True

    # /help returns False
    assert handle_slash("/help", messages) is False

    # /status returns False
    assert handle_slash("/status", messages) is False

    # /clear resets conversation but preserves system prompt
    assert handle_slash("/clear", messages) is False
    assert len(messages) == 1
    assert messages[0]["role"] == "system"

    # /plan without arguments
    assert handle_slash("/plan", messages) is False


def test_tables_generation():
    """Verify that status and help tables can be rendered without errors."""
    s_table = status_table()
    assert s_table is not None

    h_table = help_table()
    assert h_table is not None


def test_cli_status_runner():
    """Verify 'coder status' command via Typer runner."""
    runner = CliRunner()
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "Model" in result.output
    assert "Server" in result.output


def test_cli_ask_runner_with_mock_model(monkeypatch: pytest.MonkeyPatch):
    """Verify 'coder ask' invokes LocalModel and streams response."""
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.stream.return_value = iter(["Project", " description"])
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    runner = CliRunner()
    result = runner.invoke(app, ["ask", "Tell me about this whole project."])
    assert result.exit_code == 0
    assert "Project description" in result.output


def test_cli_print_option_runner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Verify 'coder -p' invokes LocalModel and prints output."""
    from coder.inference.local_model import LocalModel

    (tmp_path / "hello.py").write_text("print('hello')\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    mock_model = MagicMock(spec=LocalModel)
    mock_model.stream.return_value = iter(["Hello", " world"])
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    runner = CliRunner()
    result = runner.invoke(app, ["-p", "Explain hello.py"])
    assert result.exit_code == 0
    assert "Hello world" in result.output


def test_handle_slash_plan_with_argument():
    """Verify /plan <task> runs TaskPlanner."""
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate.return_value = "# Task Summary\nPlan created"

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    assert handle_slash("/plan Add new test cases", messages, model=mock_model) is False
    mock_model.generate.assert_called_once()


def test_cli_model_failure_exits_cleanly(monkeypatch: pytest.MonkeyPatch):
    """Verify inference failure in run_once produces an error message and exits with code 1."""
    from coder.exceptions import InferenceError
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.stream.side_effect = InferenceError("Connection refused")
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)

    runner = CliRunner()
    result = runner.invoke(app, ["ask", "How does Python work?"])
    assert result.exit_code == 1
    assert "Model connection failed" in result.output


def test_stream_answer_fits_context_enriched_messages():
    """Messages passed to streaming stay within the configured prompt budget."""
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.stream.return_value = iter(["answer"])
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Question " + "x" * 10000},
        {"role": "assistant", "content": "Old answer " + "y" * 10000},
        {"role": "user", "content": "Latest request " + "z" * 10000},
    ]

    stream_answer(mock_model, messages)

    sent_messages = mock_model.stream.call_args.args[0]
    assert estimate_messages_tokens(sent_messages) <= ContextBudgetManager().max_prompt_tokens
    assert sent_messages[0]["role"] == "system"
    assert sent_messages[-1]["role"] == "user"
    assert "Latest request" in sent_messages[-1]["content"]
    assert mock_model.stream.call_args.kwargs["max_tokens"] > 0


def test_stream_answer_retries_context_rejection_with_emergency_pruning():
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.stream.side_effect = [
        ContextLengthExceededError("context too large"),
        iter(["recovered"]),
    ]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Current request " + "x" * 10000},
    ]

    assert stream_answer(mock_model, messages) == "recovered"

    emergency_messages = mock_model.stream.call_args_list[1].args[0]
    emergency_budget = max(16, ContextBudgetManager().max_prompt_tokens // 2)
    assert estimate_messages_tokens(emergency_messages) <= emergency_budget


def test_cli_create_file_runs_orchestrator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Verify CLI invokes AgentOrchestrator for file creation request."""
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.return_value = "```python\ndef add(a, b):\n    return a + b\n```"
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)
    monkeypatch.chdir(tmp_path)

    runner = CliRunner()
    result = runner.invoke(
        app, ["-p", "Create add.py with a function named add(a, b) that returns a + b."]
    )
    assert result.exit_code == 0
    assert (tmp_path / "add.py").exists()
    assert "def add(a, b):" in (tmp_path / "add.py").read_text(encoding="utf-8")


def test_cli_creates_file_for_request_without_filename(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    code = "def bfs(graph, start):\n    return [start]\n\n\ndef dfs(graph, start):\n    return [start]\n"
    mock_model.generate_chat.side_effect = [
        f"```python\n{code}```",
        '{"tool":"finish","arguments":{"summary":"BFS and DFS created."}}',
    ]
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        app,
        ["-p", "Create a Python file implementing BFS and DFS algorithms."],
    )

    target = tmp_path / "bfs_dfs_algorithms.py"
    assert result.exit_code == 0, result.output
    assert target.is_file()
    assert "def bfs(" in target.read_text(encoding="utf-8")
    assert "def dfs(" in target.read_text(encoding="utf-8")
    assert "verified on disk" in result.output.lower()


def test_cli_returns_failure_when_agent_cannot_complete(monkeypatch: pytest.MonkeyPatch):
    from coder.inference.local_model import LocalModel

    mock_model = MagicMock(spec=LocalModel)
    mock_orchestrator = MagicMock()
    mock_orchestrator.execute.return_value = "Error: task was not completed"
    monkeypatch.setattr("coder.cli.LocalModel", lambda: mock_model)
    monkeypatch.setattr("coder.cli.AgentOrchestrator", lambda **_kwargs: mock_orchestrator)

    result = CliRunner().invoke(app, ["-p", "Edit calculator.py"])

    assert result.exit_code == 1
    assert "task was not completed" in result.output
