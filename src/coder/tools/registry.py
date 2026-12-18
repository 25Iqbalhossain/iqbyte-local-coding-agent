"""Tool registry and dispatcher for agent actions."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from coder.safety.audit import AuditLog
from coder.safety.command_policy import CommandPolicy
from coder.safety.permissions import ApprovalPolicy, OperationType
from coder.tools.code_search import search_code
from coder.tools.file_reader import read_file
from coder.tools.file_search import find_files, list_project_files
from coder.tools.test_runner import run_tests


@dataclass(slots=True)
class ToolDefinition:
    """Specification of an agent tool."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    operation_type: OperationType = OperationType.READ


class ToolRegistry:
    """Manage and safely invoke coding agent tools."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        approval_policy: ApprovalPolicy | None = None,
        audit_log: AuditLog | None = None,
    ) -> None:
        from coder.safety.editor import SafeEditor

        self.project_root = Path(project_root).resolve()
        self.approval_policy = approval_policy or ApprovalPolicy(
            project_root=self.project_root,
            auto_approve_read=True,
            auto_approve_write=True,
            auto_approve_execute=True,
        )
        self.audit_log = audit_log or AuditLog()
        self.tools: dict[str, ToolDefinition] = {}
        self.command_policy = CommandPolicy(project_root=self.project_root)
        self.editor = SafeEditor(
            project_root=self.project_root,
            approval_policy=ApprovalPolicy(
                project_root=self.project_root,
                auto_approve_write=True,
                auto_approve_overwrite=True,
            ),
        )

        self._register_default_tools()

    def register(self, tool: ToolDefinition) -> None:
        """Register a new tool."""
        self.tools[tool.name] = tool

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        """Return schema definitions for prompting or OpenAI function calling."""
        defs = []
        for tool in self.tools.values():
            defs.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
            )
        return defs

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """Execute a registered tool with argument and permission validation."""
        if tool_name not in self.tools:
            return f"Error: Unknown tool '{tool_name}'. Available tools: {', '.join(sorted(self.tools.keys()))}"

        tool = self.tools[tool_name]

        # Permission check
        desc = f"Execute tool '{tool_name}' with args {arguments}"
        target_path = (
            arguments.get("path") or arguments.get("file_path") or arguments.get("filename")
        )
        try:
            self.approval_policy.request_permission(
                tool.operation_type,
                description=desc,
                target_path=target_path,
            )
        except Exception as exc:
            self.audit_log.record(
                tool_name,
                arguments,
                success=False,
                error=str(exc),
                approved=False,
            )
            return f"Permission Denied: {exc}"

        try:
            raw_result = tool.handler(**arguments)
            if isinstance(raw_result, (dict, list)):
                result = json.dumps(raw_result, indent=2)
            else:
                result = str(raw_result)

            self.audit_log.record(
                tool_name,
                arguments,
                success=True,
                result=result[:1000],
                approved=True,
            )
            return result
        except Exception as exc:
            error_msg = f"Tool '{tool_name}' failed: {exc}"
            self.audit_log.record(
                tool_name,
                arguments,
                success=False,
                error=error_msg,
                approved=True,
            )
            return error_msg

    def _register_default_tools(self) -> None:
        """Register all default tools for the coding assistant."""

        # 1. list_files
        def _list_files(directory: str = "", max_files: int = 150) -> list[str]:
            root = self.project_root
            if directory:
                sub = (root / directory).resolve()
                if not sub.is_relative_to(root) or not sub.is_dir():
                    return []
                root = sub
            return list_project_files(root, max_files=max_files)

        self.register(
            ToolDefinition(
                name="list_files",
                description="List files in the repository safely.",
                parameters={
                    "type": "object",
                    "properties": {
                        "directory": {
                            "type": "string",
                            "description": "Optional subdirectory relative to project root.",
                        },
                        "max_files": {
                            "type": "integer",
                            "description": "Maximum number of files to return (default 150).",
                        },
                    },
                },
                handler=_list_files,
                operation_type=OperationType.READ,
            )
        )

        # 2. search_files
        def _search_files(filename: str) -> list[str]:
            return find_files(filename, project_root=self.project_root)

        self.register(
            ToolDefinition(
                name="search_files",
                description="Find files across the repository by relative path, nested subpath, or filename.",
                parameters={
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "description": "Filename or partial path (e.g. 'orchestrator.py' or 'agent/orchestrator.py').",
                        }
                    },
                    "required": ["filename"],
                },
                handler=_search_files,
                operation_type=OperationType.READ,
            )
        )

        # 3. search_code
        def _search_code(query: str, is_regex: bool = False) -> list[dict[str, Any]]:
            return search_code(query, project_root=self.project_root, is_regex=is_regex)

        self.register(
            ToolDefinition(
                name="search_code",
                description="Search for symbols, functions, or text across all project files.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Text snippet or regex to search for.",
                        },
                        "is_regex": {
                            "type": "boolean",
                            "description": "Whether query is a regular expression.",
                        },
                    },
                    "required": ["query"],
                },
                handler=_search_code,
                operation_type=OperationType.READ,
            )
        )

        # 4. read_file
        def _read_file(
            path: str,
            start_line: int = 1,
            end_line: int | None = None,
        ) -> str:
            # First attempt exact path, fallback to search if not found directly
            target = path
            resolved_matches = find_files(path, project_root=self.project_root)
            if resolved_matches:
                target = resolved_matches[0]

            content = read_file(target, project_root=self.project_root)
            lines = content.splitlines()

            if start_line > 1 or end_line is not None:
                start_idx = max(0, start_line - 1)
                end_idx = len(lines) if end_line is None else min(len(lines), end_line)
                selected = lines[start_idx:end_idx]
                numbered = [f"{i + start_idx + 1:4d} | {line}" for i, line in enumerate(selected)]
                return (
                    f"File: {target} (lines {start_line}-{end_idx} of {len(lines)})\n"
                    + "\n".join(numbered)
                )

            return content

        self.register(
            ToolDefinition(
                name="read_file",
                description="Read contents of a file safely. Can optionally slice line ranges.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Relative path to file (e.g. 'src/coder/cli.py' or 'hello.py').",
                        },
                        "start_line": {
                            "type": "integer",
                            "description": "1-based starting line number.",
                        },
                        "end_line": {
                            "type": "integer",
                            "description": "1-based ending line number (inclusive).",
                        },
                    },
                    "required": ["path"],
                },
                handler=_read_file,
                operation_type=OperationType.READ,
            )
        )

        # 5. write_file
        def _write_file(path: str, content: str, overwrite: bool = False) -> str:
            return self.editor.apply_write_file(path, content, overwrite=overwrite)

        self.register(
            ToolDefinition(
                name="write_file",
                description="Create a new file in the project. Fails if file exists unless overwrite=True.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Relative path for the new file (e.g. 'add.py').",
                        },
                        "content": {
                            "type": "string",
                            "description": "Exact text content to write into the file.",
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": "Whether to overwrite if file already exists.",
                        },
                    },
                    "required": ["path", "content"],
                },
                handler=_write_file,
                operation_type=OperationType.WRITE,
            )
        )

        # 6. edit_file
        def _edit_file(path: str, target: str, replacement: str) -> str:
            # Disambiguate file path if needed
            target_file = path
            matches = find_files(path, project_root=self.project_root)
            if matches:
                target_file = matches[0]
            result = self.editor.apply_snippet_edit(target_file, target, replacement)
            return f"Successfully updated {target_file}.\n{result}"

        self.register(
            ToolDefinition(
                name="edit_file",
                description="Make a targeted edit to an existing file by replacing a unique snippet.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Relative path to the file to modify.",
                        },
                        "target": {
                            "type": "string",
                            "description": "Exact existing code snippet to replace (must match uniquely).",
                        },
                        "replacement": {
                            "type": "string",
                            "description": "New code to replace the target snippet with.",
                        },
                    },
                    "required": ["path", "target", "replacement"],
                },
                handler=_edit_file,
                operation_type=OperationType.WRITE,
            )
        )

        # 7. run_command
        def _run_command(command: str) -> str:
            code, stdout, stderr = self.command_policy.run_command(command)
            output = stdout
            if stderr:
                output += f"\nStderr:\n{stderr}"
            return f"Exit code {code}\nOutput:\n{output.strip()}"

        self.register(
            ToolDefinition(
                name="run_command",
                description="Run an approved development command (e.g. pytest, git status, git diff, ruff check).",
                parameters={
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "Command line string to execute.",
                        }
                    },
                    "required": ["command"],
                },
                handler=_run_command,
                operation_type=OperationType.EXECUTE,
            )
        )

        # 8. run_tests
        def _run_tests(test_path: str = "") -> str:
            result = run_tests(test_path=test_path or None, project_root=self.project_root)
            return (
                f"Tests {'Passed' if result['success'] else 'Failed'} (code {result['exit_code']})\n"
                f"Summary: {result['summary']}\n"
                f"{result['stdout'][:1500]}"
            )

        self.register(
            ToolDefinition(
                name="run_tests",
                description="Run the pytest test suite or a specific test file.",
                parameters={
                    "type": "object",
                    "properties": {
                        "test_path": {
                            "type": "string",
                            "description": "Optional specific test file path.",
                        }
                    },
                },
                handler=_run_tests,
                operation_type=OperationType.EXECUTE,
            )
        )

        # 9. inspect_git_diff
        def _inspect_git_diff(path: str = "") -> str:
            cmd = ["git", "diff"]
            if path:
                cmd.append(path)
            try:
                _code, stdout, _stderr = self.command_policy.run_command(cmd)
                if not stdout.strip():
                    return "No uncommitted git modifications detected."
                return stdout.strip()
            except (subprocess.SubprocessError, OSError, ValueError) as exc:
                return f"Git diff unavailable: {exc}"

        self.register(
            ToolDefinition(
                name="inspect_git_diff",
                description="Inspect git modifications before completing tasks.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Optional specific file to diff.",
                        }
                    },
                },
                handler=_inspect_git_diff,
                operation_type=OperationType.READ,
            )
        )
