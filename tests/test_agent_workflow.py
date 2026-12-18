"""Tests for end-to-end agent execution loop, workflows, and error handling."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from coder.agent.orchestrator import AgentOrchestrator
from coder.agent.state import AgentStatus
from coder.inference.local_model import LocalModel


def test_agent_workflow_create_file(tmp_path: Path):
    """Verify agent executes write_file and completes task on disk."""
    # Simulation: Model first emits write_file action, then finish action
    mock_model = MagicMock(spec=LocalModel)

    action_write = json.dumps(
        {
            "thought": "I will create add.py with an add function.",
            "tool": "write_file",
            "arguments": {
                "path": "add.py",
                "content": "def add(a: int, b: int) -> int:\n    return a + b\n",
            },
        }
    )
    mock_model.generate_chat.return_value = f"```json\n{action_write}\n```"

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    steps_recorded = []

    def on_step(thought: str, action: object, result: str) -> None:
        steps_recorded.append((thought, action, result))

    result_summary = orchestrator.execute(
        "Create add.py that defines a function to add two numbers and returns the result.",
        on_step=on_step,
    )

    # 1. Verification of return summary
    assert "Created add.py" in result_summary
    assert mock_model.generate_chat.call_count == 1

    # 2. Verification that file was ACTUALLY created on disk
    created_file = tmp_path / "add.py"
    assert created_file.exists()
    assert "def add(a: int, b: int) -> int:" in created_file.read_text(encoding="utf-8")


def test_create_file_recovers_from_placeholder_list_directory(tmp_path: Path, monkeypatch):
    mock_model = MagicMock(spec=LocalModel)
    list_action = json.dumps(
        {
            "thought": "I need to inspect the repository.",
            "tool": "list_files",
            "arguments": {"directory": "path/to/repository"},
        }
    )
    generated_code = (
        "from collections import deque\n\n\n"
        "def bfs(graph, start):\n"
        "    visited = {start}\n"
        "    queue = deque([start])\n"
        "    order = []\n"
        "    while queue:\n"
        "        node = queue.popleft()\n"
        "        order.append(node)\n"
        "        for neighbor in graph[node]:\n"
        "            if neighbor not in visited:\n"
        "                visited.add(neighbor)\n"
        "                queue.append(neighbor)\n"
        "    return order\n\n\n"
        "def dfs(graph, start):\n"
        "    visited = set()\n"
        "    order = []\n\n"
        "    def visit(node):\n"
        "        visited.add(node)\n"
        "        order.append(node)\n"
        "        for neighbor in graph[node]:\n"
        "            if neighbor not in visited:\n"
        "                visit(neighbor)\n\n"
        "    visit(start)\n"
        "    return order\n"
    )
    mock_model.generate_chat.side_effect = [list_action, generated_code]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    monkeypatch.setattr(
        orchestrator, "_verify_and_repair", lambda _paths: (True, "Verified test file.")
    )
    result = orchestrator.execute("Create graph.py with BFS and DFS implementations.")

    created_file = tmp_path / "graph.py"
    assert created_file.is_file()
    assert "def bfs(" in created_file.read_text(encoding="utf-8")
    assert "def dfs(" in created_file.read_text(encoding="utf-8")
    assert "verified on disk" in result.lower()
    assert mock_model.generate_chat.call_count == 2
    first_messages = mock_model.generate_chat.call_args_list[0].args[0]
    assert tmp_path.as_posix() in first_messages[1]["content"]
    second_messages = mock_model.generate_chat.call_args_list[1].args[0]
    assert "return only the complete file contents" in second_messages[0]["content"].lower()


def test_repeated_response_recovers_creates_and_runs_requested_graph_file(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    repeated_response = "I should inspect the project before creating the requested file."
    generated_code = """from collections import deque


class Graph:
    def __init__(self):
        self.adjacency = {}

    def add_edge(self, source, destination):
        self.adjacency.setdefault(source, []).append(destination)
        self.adjacency.setdefault(destination, [])

    def bfs(self, start):
        visited = {start}
        queue = deque([start])
        order = []
        while queue:
            node = queue.popleft()
            order.append(node)
            for neighbor in self.adjacency[node]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        return order

    def dfs(self, start):
        visited = set()
        order = []

        def visit(node):
            visited.add(node)
            order.append(node)
            for neighbor in self.adjacency[node]:
                if neighbor not in visited:
                    visit(neighbor)

        visit(start)
        return order


if __name__ == "__main__":
    graph = Graph()
    for edge in (("A", "B"), ("A", "C"), ("B", "D")):
        graph.add_edge(*edge)
    print("BFS:", graph.bfs("A"))
    print("DFS:", graph.dfs("A"))
"""
    mock_model.generate_chat.side_effect = [
        repeated_response,
        repeated_response,
        generated_code,
    ]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.execute(
        "Create examples/graph_algorithms.py in the current repository. "
        "Implement a Graph class with working BFS and DFS traversal methods "
        "and a runnable example. Create the directory if necessary, write the "
        "code to disk, run the file, and verify that the file exists and the "
        "output is correct. Do not merely print the code in your response."
    )

    created_file = tmp_path / "examples" / "graph_algorithms.py"
    assert created_file.is_file()
    source = created_file.read_text(encoding="utf-8")
    assert "class Graph" in source
    assert "def bfs(" in source
    assert "def dfs(" in source
    assert 'if __name__ == "__main__"' in source
    assert "Execution result:" in result
    assert "Exit code 0" in result
    assert "BFS: ['A', 'B', 'C', 'D']" in result
    assert "DFS: ['A', 'B', 'D', 'C']" in result
    assert mock_model.generate_chat.call_count == 3


def test_failed_created_file_verification_uses_targeted_recovery(tmp_path: Path, monkeypatch):
    initial_source = """class Graph:
    def bfs(self, start):
        return [start]

    def dfs(self, start):
        return [start]
"""
    corrected_source = initial_source + "\n\n# corrected implementation\n"
    write_action = json.dumps(
        {
            "tool": "write_file",
            "arguments": {"path": "graph.py", "content": initial_source},
        }
    )
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = [write_action, corrected_source]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    monkeypatch.setattr(
        orchestrator,
        "_verify_and_repair",
        MagicMock(side_effect=[(False, "syntax check failed"), (True, "verified after recovery")]),
    )

    result = orchestrator.execute("Create graph.py with a Graph class and BFS and DFS methods.")

    assert (tmp_path / "graph.py").read_text(encoding="utf-8") == corrected_source
    assert "verified on disk" in result.lower()
    assert "verified after recovery" in result
    assert mock_model.generate_chat.call_count == 2
    repair_prompt = mock_model.generate_chat.call_args_list[1].args[0][1]["content"]
    assert "syntax check failed" in repair_prompt


def test_invalid_python_write_is_replaced_before_reporting_completion(tmp_path: Path, monkeypatch):
    invalid_content = "class Graph:\n    def bfs(self, start):\n        queue =\n"
    valid_content = "def bfs(graph, start):\n    return [start]\n\n\ndef dfs(graph, start):\n    return [start]\n"
    invalid_write = json.dumps(
        {
            "tool": "write_file",
            "arguments": {"path": "graph.py", "content": invalid_content},
        }
    )
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = [invalid_write, valid_content]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    monkeypatch.setattr(orchestrator, "_verify_and_repair", lambda _paths: (True, "verified"))

    result = orchestrator.execute("Create graph.py implementing BFS and DFS.")

    created_file = tmp_path / "graph.py"
    assert created_file.read_text(encoding="utf-8") == valid_content
    assert "Created graph.py" in result
    assert "queue =" not in created_file.read_text(encoding="utf-8")
    assert mock_model.generate_chat.call_count == 2


def test_create_file_write_is_pinned_to_requested_path_and_finishes(tmp_path: Path, monkeypatch):
    mock_model = MagicMock(spec=LocalModel)
    write_action = json.dumps(
        {
            "tool": "write_file",
            "arguments": {
                "path": "src/coder/graph.py",
                "content": "def bfs(graph, start):\n    return [start]\n",
            },
        }
    )
    mock_model.generate_chat.return_value = write_action
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    monkeypatch.setattr(
        orchestrator, "_verify_and_repair", lambda _paths: (True, "Verified test file.")
    )

    result = orchestrator.execute("Create graph.py with a BFS function.")

    assert (tmp_path / "graph.py").is_file()
    assert not (tmp_path / "src/coder/graph.py").exists()
    assert "verified on disk" in result.lower()
    assert mock_model.generate_chat.call_count == 1


def test_agent_workflow_fix_bug(tmp_path: Path):
    """Verify agent inspects code, applies targeted edit, and finishes."""
    buggy_file = tmp_path / "calculator.py"
    buggy_file.write_text(
        "def divide(a, b):\n    return a * b  # Bug: multiplication instead of division\n",
        encoding="utf-8",
    )

    mock_model = MagicMock(spec=LocalModel)

    action_read = json.dumps(
        {
            "thought": "Inspecting the buggy file.",
            "tool": "read_file",
            "arguments": {"path": "calculator.py"},
        }
    )
    action_edit = json.dumps(
        {
            "thought": "Fixing multiplication to division.",
            "tool": "edit_file",
            "arguments": {
                "path": "calculator.py",
                "target": "return a * b",
                "replacement": "return a / b",
            },
        }
    )
    action_finish = json.dumps(
        {
            "thought": "Bug fixed.",
            "tool": "finish",
            "arguments": {"summary": "Fixed divide function in calculator.py."},
        }
    )

    mock_model.generate_chat.side_effect = [
        f"```json\n{action_read}\n```",
        f"```json\n{action_edit}\n```",
        f"```json\n{action_finish}\n```",
    ]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.execute("fix this bug in calculator.py")

    assert "Fixed divide function" in summary
    assert "return a / b" in buggy_file.read_text(encoding="utf-8")


def test_agent_workflow_malformed_json_recovery(tmp_path: Path):
    """Verify agent recovers when model emits malformed JSON on first try."""
    mock_model = MagicMock(spec=LocalModel)

    malformed_output = (
        "Sure! Here is the action:\n```json\n{ tool: write_file, arguments: missing_quotes }\n```"
    )
    valid_finish = json.dumps(
        {
            "thought": "Corrected format.",
            "tool": "finish",
            "arguments": {"summary": "Task complete."},
        }
    )

    mock_model.generate_chat.side_effect = [
        malformed_output,
        f"```json\n{valid_finish}\n```",
    ]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.run_agent("Do something")

    assert summary == "Task complete."
    # Model should have been called twice (1st: failed parse, 2nd: corrected)
    assert mock_model.generate_chat.call_count == 2


def test_agent_workflow_loop_detection(tmp_path: Path):
    """Verify loop detection intervenes when tool called repeatedly with identical args."""
    mock_model = MagicMock(spec=LocalModel)

    repeated_action = json.dumps(
        {
            "thought": "Reading files again.",
            "tool": "list_files",
            "arguments": {},
        }
    )
    finish_action = json.dumps(
        {
            "thought": "Stopping loop.",
            "tool": "finish",
            "arguments": {"summary": "Loop halted."},
        }
    )

    mock_model.generate_chat.side_effect = [
        f"```json\n{repeated_action}\n```",
        f"```json\n{repeated_action}\n```",
        f"```json\n{repeated_action}\n```",
        f"```json\n{finish_action}\n```",
    ]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.run_agent("List files repeatedly")

    assert summary == "Loop halted."
    assert mock_model.generate_chat.call_count == 4


def test_agent_workflow_max_iterations(tmp_path: Path):
    """Verify agent terminates gracefully when max iterations limit is reached."""
    mock_model = MagicMock(spec=LocalModel)

    # Return different arguments each time to not trigger loop detection before max iterations
    mock_model.generate_chat.side_effect = [
        f'```json\n{{"tool": "list_files", "arguments": {{"directory": "dir_{i}"}}}}\n```'
        for i in range(5)
    ]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path, max_iterations=3)
    summary = orchestrator.run_agent("Never ending task")

    assert "reached the configured iteration limit" in summary
    assert mock_model.generate_chat.call_count == 3
    assert orchestrator.last_state.status == AgentStatus.FAILED


def test_agent_recovers_from_repeated_failed_edit_with_file_context(tmp_path: Path):
    target = tmp_path / "calculator.py"
    target.write_text("def subtract(a, b):\n    return a - b\n", encoding="utf-8")
    mock_model = MagicMock(spec=LocalModel)
    failed_edit = json.dumps(
        {
            "thought": "Try an outdated snippet.",
            "tool": "edit_file",
            "arguments": {
                "path": "calculator.py",
                "target": "return a - missing",
                "replacement": "return a + b",
            },
        }
    )
    corrected_edit = json.dumps(
        {
            "thought": "Use the current file contents.",
            "tool": "edit_file",
            "arguments": {
                "path": "calculator.py",
                "target": "return a - b",
                "replacement": "return a + b",
            },
        }
    )
    finish = json.dumps(
        {"thought": "Done.", "tool": "finish", "arguments": {"summary": "Edit verified."}}
    )
    mock_model.generate_chat.side_effect = [failed_edit, failed_edit, corrected_edit, finish]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.run_agent("Update calculator.py")

    assert result.startswith("Edit verified.")
    assert "return a + b" in target.read_text(encoding="utf-8")
    assert orchestrator.last_state.status == AgentStatus.COMPLETED
    assert len(orchestrator.audit_log.entries) == 2
    retry_messages = mock_model.generate_chat.call_args_list[1].args[0]
    assert "Current file contents" in retry_messages[-1]["content"]


def test_agent_rejects_finish_after_failed_tool_operation(tmp_path: Path):
    target = tmp_path / "calculator.py"
    target.write_text("def subtract(a, b):\n    return a - b\n", encoding="utf-8")
    mock_model = MagicMock(spec=LocalModel)
    failed_edit = json.dumps(
        {
            "thought": "Use a missing snippet.",
            "tool": "edit_file",
            "arguments": {"path": "calculator.py", "target": "missing", "replacement": "x"},
        }
    )
    finish = json.dumps(
        {"thought": "Done.", "tool": "finish", "arguments": {"summary": "False success."}}
    )
    mock_model.generate_chat.side_effect = [failed_edit, finish]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path, max_iterations=2)

    result = orchestrator.run_agent("Update calculator.py")

    assert result.startswith("Error:")
    assert "False success" not in result
    assert orchestrator.last_state.status == AgentStatus.FAILED


def test_agent_rejects_finish_when_required_file_is_missing(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.return_value = json.dumps(
        {"thought": "Done.", "tool": "finish", "arguments": {"summary": "Created."}}
    )
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path, max_iterations=1)

    result = orchestrator.run_agent("Create solution.py with the solution")

    assert result.startswith("Error:")
    assert not (tmp_path / "solution.py").exists()
    assert orchestrator.last_state.status == AgentStatus.FAILED


def test_agent_records_model_errors_as_failed_state(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = RuntimeError("model unavailable")
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.run_agent("Implement a small change")

    assert result == "Error: Model request failed: model unavailable"
    assert orchestrator.last_state.status == AgentStatus.FAILED


def test_whole_project_evidence_gathering_does_not_modify_files(tmp_path: Path):
    """Verify whole project questions gather evidence without modifying files."""
    (tmp_path / "README.md").write_text("# Project Root", encoding="utf-8")
    (tmp_path / "hello.py").write_text("print('hello')", encoding="utf-8")

    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate.return_value = "Verified architecture overview."

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    result = orchestrator.execute("Tell me about this whole project")

    assert result == "Verified architecture overview."
    prompt_sent = mock_model.generate.call_args[0][0]
    assert "README.md" in prompt_sent
    assert "hello.py" in prompt_sent
    # Ensure no extra files created
    files = list(tmp_path.iterdir())
    assert len(files) == 2


def test_acceptance_create_file_from_code_response(tmp_path: Path):
    """Acceptance Test: Model responds with plain python code for file creation.

    The agent must:
    - Recognize a file-creation task.
    - Generate valid Python code.
    - Create add.py in the project root.
    - Read the file back and verify it.
    - Report the exact path and actual verification result.
    """
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.return_value = (
        "Here is the function for add.py:\n\n"
        "```python\n"
        "def add(a: int, b: int) -> int:\n"
        "    return a + b\n"
        "```\n"
        "This function takes two numbers and returns their sum."
    )

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    steps = []

    def on_step(thought: str, action: object, result: str) -> None:
        steps.append((thought, action, result))

    prompt = "Create add.py with a function named add(a, b) that returns a + b."
    result = orchestrator.execute(prompt, on_step=on_step)

    # 1. Verify file was created in project root
    target_file = tmp_path / "add.py"
    assert target_file.exists()
    content = target_file.read_text(encoding="utf-8")
    assert "def add(a: int, b: int) -> int:" in content
    assert "return a + b" in content

    # 2. Verify summary reports exact path and actual verification result
    exact_path = target_file.resolve().as_posix()
    assert exact_path in result or "add.py" in result
    assert "verified on disk" in result.lower()

    # 3. Verify step was executed
    assert len(steps) >= 1
    assert any(getattr(action, "tool", None) == "write_file" for _, action, _ in steps)


def test_create_unnamed_python_file_from_plain_code_response(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    code_response = (
        "Here are both graph traversals:\n"
        "```python\n"
        "from collections import deque\n\n\n"
        "def bfs(graph, start):\n"
        "    visited = {start}\n"
        "    queue = deque([start])\n"
        "    order = []\n"
        "    while queue:\n"
        "        node = queue.popleft()\n"
        "        order.append(node)\n"
        "        for neighbor in graph[node]:\n"
        "            if neighbor not in visited:\n"
        "                visited.add(neighbor)\n"
        "                queue.append(neighbor)\n"
        "    return order\n\n"
        "def dfs(graph, start):\n"
        "    visited = set()\n"
        "    order = []\n"
        "    def visit(node):\n"
        "        visited.add(node)\n"
        "        order.append(node)\n"
        "        for neighbor in graph[node]:\n"
        "            if neighbor not in visited:\n"
        "                visit(neighbor)\n"
        "    visit(start)\n"
        "    return order\n"
        "```"
    )
    finish_response = json.dumps(
        {"tool": "finish", "arguments": {"summary": "Created BFS and DFS implementations."}}
    )
    mock_model.generate_chat.side_effect = [code_response, finish_response]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.execute("Create a Python file implementing BFS and DFS algorithms.")

    target = tmp_path / "bfs_dfs_algorithms.py"
    assert target.is_file()
    contents = target.read_text(encoding="utf-8")
    assert "def bfs(" in contents and "def dfs(" in contents
    assert target.resolve().is_relative_to(tmp_path.resolve())
    assert "verified on disk" in result.lower()
    assert any(
        entry.tool_name == "write_file" and entry.success
        for entry in orchestrator.audit_log.entries
    )
    assert mock_model.generate_chat.call_count == 1


def test_repeated_unproductive_create_response_fails_without_claiming_success(tmp_path: Path):
    response = "BFS uses a queue and DFS uses recursion. Here is an explanation."
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = [response, response]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.execute("Create a Python file implementing BFS and DFS algorithms.")

    assert result.startswith("Error:")
    assert "repeating the same response" in result
    assert not (tmp_path / "bfs_dfs_algorithms.py").exists()
    assert orchestrator.last_state.status == AgentStatus.FAILED
    assert mock_model.generate_chat.call_count == 3


def test_create_write_failure_is_reported_with_filesystem_error(tmp_path: Path, monkeypatch):
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = [
        "```python\ndef bfs(graph, start):\n    return [start]\n```",
        "```python\ndef bfs(graph, start):\n    return [start]\n```",
    ]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    monkeypatch.setattr(
        orchestrator.tools,
        "execute",
        lambda *_args, **_kwargs: "Tool 'write_file' failed: disk is full",
    )

    result = orchestrator.execute("Create a Python file implementing BFS and DFS algorithms.")

    assert result.startswith("Error:")
    assert "disk is full" in result
    assert not (tmp_path / "bfs_dfs_algorithms.py").exists()


def test_repeated_successful_write_is_not_executed_twice(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    write = json.dumps(
        {
            "tool": "write_file",
            "arguments": {
                "path": "graph.py",
                "content": "def bfs(graph, start):\n    return [start]\n",
            },
        }
    )
    mock_model.generate_chat.side_effect = [write, write, write]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.run_agent("Create graph.py with a BFS function")

    write_entries = [
        entry for entry in orchestrator.audit_log.entries if entry.tool_name == "write_file"
    ]
    assert len(write_entries) == 1
    assert (tmp_path / "graph.py").is_file()
    assert "verified on disk" in result.lower()
    assert orchestrator.last_state.status == AgentStatus.COMPLETED


def test_multiple_requested_files_are_all_written_and_verified(tmp_path: Path):
    mock_model = MagicMock(spec=LocalModel)
    writes = [
        json.dumps(
            {
                "tool": "write_file",
                "arguments": {"path": "first.py", "content": "def first():\n    return 1\n"},
            }
        ),
        json.dumps(
            {
                "tool": "write_file",
                "arguments": {"path": "second.py", "content": "def second():\n    return 2\n"},
            }
        ),
        json.dumps({"tool": "finish", "arguments": {"summary": "Both modules created."}}),
    ]
    mock_model.generate_chat.side_effect = writes
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    result = orchestrator.execute("Create first.py and second.py with one function in each.")

    assert (tmp_path / "first.py").read_text(encoding="utf-8") == "def first():\n    return 1\n"
    assert (tmp_path / "second.py").read_text(encoding="utf-8") == "def second():\n    return 2\n"
    assert "Verified syntax and available lint checks" in result
    assert orchestrator.last_state.status == AgentStatus.COMPLETED


def test_cli_creation_completion_requires_verification(tmp_path: Path, monkeypatch):
    mock_model = MagicMock(spec=LocalModel)
    write = json.dumps(
        {
            "tool": "write_file",
            "arguments": {
                "path": "graph.py",
                "content": "def bfs(graph, start):\n    return [start]\n",
            },
        }
    )
    finish = json.dumps({"tool": "finish", "arguments": {"summary": "Done."}})
    mock_model.generate_chat.side_effect = [write, finish]
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path, max_iterations=2)
    monkeypatch.setattr(
        orchestrator, "_verify_and_repair", lambda _paths: (False, "forced verification failure")
    )

    result = orchestrator.run_agent("Create graph.py with BFS")

    assert result.startswith("Error:")
    assert "did not return valid file contents" in result.lower()
    assert "Done." not in result
    assert orchestrator.last_state.status == AgentStatus.FAILED


def test_acceptance_create_file_refuses_silent_overwrite_when_exists(tmp_path: Path):
    """Acceptance Test: When target file already exists, agent does not overwrite it silently."""
    existing_file = tmp_path / "add.py"
    original_content = "# Pre-existing file content\n"
    existing_file.write_text(original_content, encoding="utf-8")

    mock_model = MagicMock(spec=LocalModel)
    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)

    prompt = "Create add.py with a function named add(a, b) that returns a + b."
    result = orchestrator.execute(prompt)

    # Model was not even prompted to overwrite
    assert mock_model.generate_chat.call_count == 0
    # Original file is untouched
    assert existing_file.read_text(encoding="utf-8") == original_content
    # Refusal reported to user
    assert "already exists" in result.lower()
    assert "silent overwrite" in result.lower() or "overwrite=true" in result.lower()


def test_acceptance_create_file_nested_path(tmp_path: Path):
    """Verify file creation with nested path creates parent directories and verifies."""
    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.return_value = "```python\ndef calculate():\n    return 100\n```"

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    result = orchestrator.execute("Create src/utils/calc.py with calculate function")

    nested_target = tmp_path / "src" / "utils" / "calc.py"
    assert nested_target.exists()
    assert "def calculate():" in nested_target.read_text(encoding="utf-8")
    assert "verified on disk" in result.lower()


def test_agent_workflow_context_length_emergency_recovery(tmp_path: Path):
    """Verify orchestrator recovers when first call raises ContextLengthExceededError."""
    from coder.exceptions import ContextLengthExceededError

    mock_model = MagicMock(spec=LocalModel)
    valid_finish = json.dumps(
        {
            "thought": "Recovered with smaller context.",
            "tool": "finish",
            "arguments": {"summary": "Task complete after context prune."},
        }
    )

    # First call raises ContextLengthExceededError, emergency pruned retry succeeds
    mock_model.generate_chat.side_effect = [
        ContextLengthExceededError("request exceeds context size"),
        f"```json\n{valid_finish}\n```",
    ]

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.run_agent("Do something that needs pruning")

    assert "Task complete after context prune" in summary
    assert mock_model.generate_chat.call_count == 2


def test_agent_workflow_context_length_exhaustion_clean_error(tmp_path: Path):
    """Verify orchestrator returns clear error if emergency retry still exceeds context."""
    from coder.exceptions import ContextLengthExceededError

    mock_model = MagicMock(spec=LocalModel)
    mock_model.generate_chat.side_effect = ContextLengthExceededError("context still too large")

    orchestrator = AgentOrchestrator(model=mock_model, project_root=tmp_path)
    summary = orchestrator.run_agent("Do something impossible to fit")

    assert "Error:" in summary
    assert "Context budget exceeded" in summary


def test_e2e_regression_backpropagation_request(tmp_path: Path):
    """10.6 End-to-end regression test for the original request:

    `tell me about backproporagartion with example and create a file backpropragtion.py`

    NOTE: This is a SIMULATED integration test using mock LLM responses.
    It verifies system behavior and policies without requiring a live local-model session.
    """
    import ast
    import difflib

    from coder.agent.intent import QueryIntent, detect_intent
    from coder.safety.permissions import ApprovalPolicy

    request_prompt = (
        "tell me about backproporagartion with example and create a file backpropragtion.py"
    )

    # 1. Intent recognition: educational task with file creation recognized
    intent, ref_file = detect_intent(request_prompt)
    assert intent == QueryIntent.CREATE_FILE
    assert ref_file == "backpropragtion.py"

    # 2. Filename evaluated for likely spelling errors
    stem = ref_file.rsplit(".", 1)[0]
    expected_term = "backpropagation"
    close_matches = difflib.get_close_matches(stem.lower(), [expected_term], cutoff=0.7)
    assert expected_term in close_matches, (
        "Spelling evaluator should detect 'backpropragtion' as a typo of 'backpropagation'"
    )

    # 3. Policy & Confirmation:
    # If file exists without overwrite, policy requires confirmation or aborts
    confirmations_requested = []

    def confirm_cb(desc: str) -> bool:
        confirmations_requested.append(desc)
        return True  # user approves creation

    approval_policy = ApprovalPolicy(
        project_root=tmp_path,
        auto_approve_read=True,
        auto_approve_write=True,
        confirm_callback=confirm_cb,
    )

    # 4. Simulation of model responses with valid tool arguments
    mock_model = MagicMock(spec=LocalModel)

    backprop_code = (
        '"""Educational example of backpropagation with gradient descent."""\n\n'
        "def sigmoid(x: float) -> float:\n"
        "    import math\n"
        "    return 1.0 / (1.0 + math.exp(-x))\n\n"
        "def sigmoid_derivative(output: float) -> float:\n"
        "    return output * (1.0 - output)\n\n"
        "def train_step(x: float, y_true: float, weight: float, lr: float = 0.1) -> float:\n"
        "    # Forward pass\n"
        "    y_pred = sigmoid(x * weight)\n"
        "    # Error & gradient via backpropagation\n"
        "    error = y_pred - y_true\n"
        "    gradient = error * sigmoid_derivative(y_pred) * x\n"
        "    # Update weight\n"
        "    return weight - lr * gradient\n"
    )

    action_write = json.dumps(
        {
            "thought": "I will explain backpropagation and create backpropragtion.py with a self-contained example.",
            "tool": "write_file",
            "arguments": {
                "path": "backpropragtion.py",
                "content": backprop_code,
            },
        }
    )
    action_finish = json.dumps(
        {
            "thought": "The file has been written and verified.",
            "tool": "finish",
            "arguments": {
                "summary": (
                    "Backpropagation is an algorithm used in training neural networks to calculate gradients "
                    "of the loss function with respect to weights using the chain rule. "
                    "Created backpropragtion.py containing a minimal working gradient descent example."
                )
            },
        }
    )

    mock_model.generate_chat.side_effect = [
        f"```json\n{action_write}\n```",
        f"```json\n{action_finish}\n```",
    ]

    orchestrator = AgentOrchestrator(
        model=mock_model,
        project_root=tmp_path,
        approval_policy=approval_policy,
    )

    steps_recorded = []

    def on_step(thought: str, action: object, result: str) -> None:
        steps_recorded.append((thought, action, result))

    # 5. Execute task
    summary = orchestrator.execute(request_prompt, on_step=on_step)

    # 6. Verify valid tool arguments were used
    assert len(steps_recorded) == 2
    write_step = steps_recorded[0]
    assert write_step[1].tool == "write_file"
    assert write_step[1].arguments["path"] == "backpropragtion.py"
    assert "def train_step" in write_step[1].arguments["content"]

    # 7. Real file write occurred on disk
    target_file = tmp_path / "backpropragtion.py"
    assert target_file.exists(), "Target file must actually exist on disk"
    disk_content = target_file.read_text(encoding="utf-8")
    assert disk_content == backprop_code

    # 8. Python syntax verification
    parsed_ast = ast.parse(disk_content)
    assert parsed_ast is not None, "File must have valid Python syntax"

    # 9. Final completion reflects real execution evidence
    assert "backpropagation" in summary.lower()
    assert "verified on disk" in summary.lower()
    assert target_file.resolve().as_posix() in summary
