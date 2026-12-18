"""Tests for AgentOrchestrator coordination."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from coder.agent.orchestrator import AgentOrchestrator


def test_orchestrator_init(tmp_path: Path):
    """Verify orchestrator initializes with root directory."""
    mock_model = MagicMock()
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    assert orchestrator.project_root == tmp_path.resolve()

    with pytest.raises(ValueError):
        AgentOrchestrator(model=mock_model, project_root=tmp_path / "missing")


def test_extract_code_rejects_json_actions_and_invalid_python(tmp_path: Path):
    orchestrator = AgentOrchestrator(model=MagicMock(), project_root=tmp_path)
    action = '{"thought":"write","tool":"write_file","arguments":{}}'

    assert orchestrator._extract_code_for_file(f"```json\n{action}\n```", "sample.py") is None
    assert (
        orchestrator._extract_code_for_file("```python\ndef broken(:\n    pass\n```", "sample.py")
        is None
    )
    assert orchestrator._extract_code_for_file("```python\nx = 42\n```", "sample.py") == "x = 42\n"


def test_extract_code_rejects_malformed_action_object_that_parses_as_python(tmp_path: Path):
    orchestrator = AgentOrchestrator(model=MagicMock(), project_root=tmp_path)
    malformed_action = '''{
        "thought": "write a file",
        "tool": "write_file",
        "arguments": {"path": "graph.py", "content": """def bfs(graph, start): pass""", "overwrite": true}
    }'''

    assert orchestrator._extract_code_for_file(malformed_action, "graph.py") is None


def test_orchestrator_explain_file(tmp_path: Path):
    """Verify explain_file reads target and prompts model."""
    mock_model = MagicMock()
    mock_model.generate.return_value = "File explanation"
    test_file = tmp_path / "sample.py"
    test_file.write_text("x = 42", encoding="utf-8")

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    result = orchestrator.explain_file("sample.py")

    assert result == "File explanation"
    prompt_sent = mock_model.generate.call_args[0][0]
    assert "sample.py" in prompt_sent
    assert "x = 42" in prompt_sent


def test_orchestrator_explain_project(tmp_path: Path):
    """Verify explain_project collects context and prompts model."""
    mock_model = MagicMock()
    mock_model.generate.return_value = "Project overview"
    (tmp_path / "README.md").write_text("# Project", encoding="utf-8")

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    result = orchestrator.explain_project()

    assert result == "Project overview"
    prompt_sent = mock_model.generate.call_args[0][0]
    assert "----- BEGIN PROJECT CONTEXT -----" in prompt_sent
    assert "README.md" in prompt_sent


def test_orchestrator_list_files(tmp_path: Path):
    """Verify list_project_files returns relative paths."""
    (tmp_path / "a.py").write_text("", encoding="utf-8")
    (tmp_path / "b.py").write_text("", encoding="utf-8")

    orchestrator = AgentOrchestrator(project_root=tmp_path)
    files = orchestrator.list_project_files(max_files=10)
    assert "a.py" in files
    assert "b.py" in files
