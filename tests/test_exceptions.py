"""Regression tests for custom exception hierarchy and error handling."""

from __future__ import annotations

import pytest

from coder.agent.action import ActionParseError as ActionParseErrorLocal
from coder.agent.context import ProjectContextError as ProjectContextErrorLocal
from coder.agent.planner import PlanningError as PlanningErrorLocal
from coder.exceptions import (
    ActionParseError,
    CheckpointError,
    CodeIndexError,
    CodingAgentError,
    CommandExecutionError,
    CommandPolicyError,
    ConfigurationError,
    ContextLengthExceededError,
    FileReadError,
    InferenceError,
    PatchError,
    PlanningError,
    ProjectContextError,
    RepositoryError,
)
from coder.repository.index import CodeIndexError as CodeIndexErrorLocal
from coder.repository.scanner import RepositoryError as RepositoryErrorLocal
from coder.safety.command_policy import (
    CommandExecutionError as CommandExecutionErrorLocal,
)
from coder.safety.command_policy import (
    CommandPolicyError as CommandPolicyErrorLocal,
)
from coder.tools.file_reader import FileReadError as FileReadErrorLocal


def test_exception_hierarchy_inheritance():
    """Verify all custom exceptions inherit from CodingAgentError base class."""
    exceptions = [
        ConfigurationError,
        InferenceError,
        ContextLengthExceededError,
        PatchError,
        CheckpointError,
        CodeIndexError,
        RepositoryError,
        ProjectContextError,
        FileReadError,
        CommandPolicyError,
        CommandExecutionError,
        ActionParseError,
        PlanningError,
    ]

    for exc in exceptions:
        assert issubclass(exc, CodingAgentError), (
            f"{exc.__name__} must inherit from CodingAgentError"
        )
        assert issubclass(exc, Exception), f"{exc.__name__} must inherit from Exception"

    assert issubclass(ContextLengthExceededError, InferenceError)
    assert issubclass(InferenceError, RuntimeError)


def test_exception_reexports_match():
    """Verify submodule exception definitions are canonical references from coder.exceptions."""
    assert CodeIndexErrorLocal is CodeIndexError
    assert RepositoryErrorLocal is RepositoryError
    assert ProjectContextErrorLocal is ProjectContextError
    assert FileReadErrorLocal is FileReadError
    assert CommandPolicyErrorLocal is CommandPolicyError
    assert CommandExecutionErrorLocal is CommandExecutionError
    assert ActionParseErrorLocal is ActionParseError
    assert PlanningErrorLocal is PlanningError


def test_ensure_server_available_resilience():
    """Verify ensure_server_available tolerates non-tuple mock connection returns."""
    from unittest.mock import MagicMock

    from coder.cli import ensure_server_available
    from coder.inference.local_model import LocalModel

    # 1. Standard mock without explicitly configured tuple
    mock_model = MagicMock(spec=LocalModel)
    ensure_server_available(mock_model)

    # 2. Mock returning healthy connection
    mock_model.check_connection.return_value = (True, None)
    ensure_server_available(mock_model)

    # 3. Mock returning unhealthy connection triggers typer.Exit
    import typer

    mock_model.check_connection.return_value = (False, "Offline")
    with pytest.raises(typer.Exit) as exc_info:
        ensure_server_available(mock_model)
    assert exc_info.value.exit_code == 1
