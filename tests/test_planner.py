"""Tests for TaskPlanner implementation planning."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from coder.agent.planner import PlanningError, TaskPlanner


def test_planner_validation():
    """Verify task description validation."""
    planner = TaskPlanner()

    with pytest.raises(ValueError):
        planner.create_plan("")

    with pytest.raises(ValueError):
        planner.create_plan("   ")

    with pytest.raises(ValueError):
        planner.create_plan("x" * 9000)


def test_planner_create_plan_success(tmp_path: Path):
    """Verify successful plan creation with mocked model."""
    mock_model = MagicMock()
    mock_model.generate.return_value = "# Task Summary\nImplement feature."

    planner = TaskPlanner(model=mock_model, project_root=str(tmp_path))
    plan = planner.create_plan("Add unit tests for context collection")

    assert "Implement feature." in plan
    prompt_sent = mock_model.generate.call_args[0][0]
    assert "Add unit tests for context collection" in prompt_sent
    assert "PROJECT CONTEXT" in prompt_sent


def test_planner_empty_response_raises_planning_error(tmp_path: Path):
    """Verify empty model response raises PlanningError."""
    mock_model = MagicMock()
    mock_model.generate.return_value = "   "

    planner = TaskPlanner(model=mock_model, project_root=str(tmp_path))
    with pytest.raises(PlanningError, match="empty task plan"):
        planner.create_plan("Some task")
