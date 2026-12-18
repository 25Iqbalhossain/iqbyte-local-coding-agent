"""Project context collection for the local coding agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from coder.config import settings
from coder.exceptions import ProjectContextError
from coder.safety.secrets import is_binary_file, is_secret_file
from coder.tools.file_reader import FileReadError, read_file

IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".svn",
        ".hg",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "build",
        "dist",
        "site-packages",
        ".idea",
        ".vscode",
        ".coverage",
        "htmlcov",
        ".ssh",
        ".aws",
        ".secrets",
    }
)

# Prioritized files for whole-project understanding
CORE_PROJECT_FILES = (
    "README.md",
    "AGENTS.md",
    "pyproject.toml",
    "requirements.txt",
    "src/coder/config.py",
    "src/coder/cli.py",
    "src/coder/agent/orchestrator.py",
    "src/coder/agent/planner.py",
    "src/coder/agent/context.py",
    "src/coder/agent/state.py",
    "src/coder/agent/intent.py",
    "src/coder/inference/local_model.py",
    "src/coder/tools/registry.py",
    "src/coder/tools/patch.py",
    "src/coder/tools/file_reader.py",
    "src/coder/tools/file_search.py",
    "src/coder/safety/command_policy.py",
    "src/coder/safety/permissions.py",
)

ARCHITECTURE_PRIORITY_FILES = (
    "src/coder/agent/orchestrator.py",
    "src/coder/agent/planner.py",
    "src/coder/agent/context.py",
    "src/coder/agent/state.py",
    "src/coder/agent/intent.py",
    "src/coder/inference/local_model.py",
    "src/coder/tools/registry.py",
    "src/coder/safety/command_policy.py",
    "src/coder/cli.py",
    "src/coder/config.py",
    "pyproject.toml",
    "README.md",
    "AGENTS.md",
)


@dataclass(frozen=True, slots=True)
class ProjectContext:
    """Immutable snapshot of the relevant project information."""

    project_name: str
    file_tree: tuple[str, ...]
    file_contents: tuple[tuple[str, str], ...]
    truncated: bool = False
    diagnostics: str | None = None

    def to_prompt_context(self) -> str:
        """Serialize the snapshot into a bounded text context."""
        sections = [
            f"Project name: {self.project_name}",
            "",
            "PROJECT FILE TREE:",
        ]

        if self.file_tree:
            sections.extend(f"- {path}" for path in self.file_tree)
        else:
            sections.append("(No project files found)")

        if self.file_contents:
            sections.extend(["", "SELECTED FILE CONTENTS:"])
            for path, content in self.file_contents:
                sections.extend(
                    [
                        "",
                        f"--- FILE: {path} ---",
                        content,
                    ]
                )
        elif self.diagnostics:
            sections.extend(["", f"Diagnostics: {self.diagnostics}"])

        if self.truncated:
            sections.extend(
                [
                    "",
                    "Note: The project snapshot was truncated to respect configured size limits.",
                ]
            )

        return "\n".join(sections)


class ProjectContextBuilder:
    """Collect a bounded, safe overview of a software repository."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        max_files: int | None = None,
        max_file_bytes: int | None = None,
        max_file_chars: int | None = None,
        max_context_chars: int | None = None,
    ) -> None:
        try:
            root = Path(project_root).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ProjectContextError(f"Cannot resolve project root: {project_root}") from exc

        if not root.is_dir():
            raise ProjectContextError(f"Project root is not a directory: {root}")

        self.max_files = max_files if max_files is not None else settings.max_project_files
        self.max_file_bytes = (
            max_file_bytes if max_file_bytes is not None else settings.max_file_bytes
        )
        self.max_file_chars = (
            max_file_chars if max_file_chars is not None else settings.max_file_chars
        )
        self.max_context_chars = (
            max_context_chars if max_context_chars is not None else settings.max_context_chars
        )

        if self.max_files < 1:
            raise ValueError("max_files must be positive.")
        if self.max_file_bytes < 1:
            raise ValueError("max_file_bytes must be positive.")
        if self.max_file_chars < 1:
            raise ValueError("max_file_chars must be positive.")
        if self.max_context_chars < 1:
            raise ValueError("max_context_chars must be positive.")

        self.project_root = root

    def list_files(self) -> tuple[list[str], bool]:
        """Return project-relative paths and whether scanning was truncated.

        Skips ignored directories, symlinks, secret files, and paths outside root.
        """
        files: list[str] = []
        truncated = False

        for current_dir, directories, filenames in os.walk(
            self.project_root,
            followlinks=False,
        ):
            current_path = Path(current_dir)

            # Filter out ignored directories, egg-info, secret directories, and symlinks
            directories[:] = sorted(
                name
                for name in directories
                if name not in IGNORED_DIRECTORIES
                and not name.endswith(".egg-info")
                and not name.endswith(".dist-info")
                and not is_secret_file(name)
                and not (current_path / name).is_symlink()
            )

            for filename in sorted(filenames):
                path = current_path / filename

                # Skip symlinks, secret files, and binary files in file tree
                if path.is_symlink():
                    continue

                if is_secret_file(path) or is_secret_file(filename):
                    continue

                if not path.is_file():
                    continue

                if is_binary_file(path):
                    continue

                try:
                    relative_path = path.relative_to(self.project_root).as_posix()
                except ValueError:
                    continue

                files.append(relative_path)

                if len(files) >= self.max_files:
                    truncated = True
                    return files, truncated

        return files, truncated

    def _read_selected_file(self, relative_path: str) -> str | None:
        """Safely read a selected file with size bounds and security checks."""
        if not relative_path or not relative_path.strip():
            return None

        # Prevent path traversal and secret leakage
        if is_secret_file(relative_path):
            return None

        requested = Path(relative_path)
        if requested.is_absolute():
            return None

        try:
            target = (self.project_root / requested).resolve(strict=True)
        except (OSError, RuntimeError):
            return None

        if not target.is_relative_to(self.project_root):
            return None

        # Skip symlinks and non-files
        if target.is_symlink() or (self.project_root / requested).is_symlink():
            return None

        if not target.is_file():
            return None

        if is_binary_file(target):
            return None

        try:
            content = read_file(
                relative_path,
                project_root=self.project_root,
                max_bytes=self.max_file_bytes,
            )
        except (
            FileReadError,
            OSError,
            ValueError,
            RuntimeError,
            UnicodeError,
        ):
            return None

        return content

    def _select_candidate_files(
        self,
        available_files: set[str],
        *,
        focus: str = "general",
    ) -> list[str]:
        """Determine candidate files in priority order with dynamic fallback."""
        if focus == "architecture":
            base_priority = list(ARCHITECTURE_PRIORITY_FILES)
        else:
            base_priority = list(CORE_PROJECT_FILES)

        chosen: list[str] = []
        chosen_set: set[str] = set()

        # Add existing priority files first
        for candidate in base_priority:
            if candidate in available_files and candidate not in chosen_set:
                chosen.append(candidate)
                chosen_set.add(candidate)

        # Fallback: if few or no priority files found, discover top-level and src files
        if len(chosen) < 6:
            # Top-level documentation/configs
            for f in sorted(available_files):
                if f not in chosen_set and "/" not in f and "\\" not in f:
                    lower = f.lower()
                    if lower.startswith(
                        ("readme", "agent", "license", "contributing")
                    ) or lower.endswith((".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".py")):
                        chosen.append(f)
                        chosen_set.add(f)

            # Source files under src/ or other directories
            for f in sorted(available_files):
                if f not in chosen_set and f.endswith(
                    (".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".h")
                ):
                    chosen.append(f)
                    chosen_set.add(f)
                    if len(chosen) >= 12:
                        break

        return chosen

    def build(self, *, focus: str = "general") -> ProjectContext:
        """Build a project snapshot from its tree and key files."""
        file_tree, list_truncated = self.list_files()
        available_files = set(file_tree)

        if not file_tree:
            return ProjectContext(
                project_name=self.project_root.name,
                file_tree=(),
                file_contents=(),
                truncated=False,
                diagnostics="No readable project files found in the directory.",
            )

        candidate_files = self._select_candidate_files(
            available_files,
            focus=focus,
        )

        selected_contents: list[tuple[str, str]] = []
        truncated = list_truncated

        # Calculate characters reserved for project name and file tree
        tree_text = f"Project name: {self.project_root.name}\n\nPROJECT FILE TREE:\n" + "\n".join(
            f"- {p}" for p in file_tree
        )
        remaining_chars = self.max_context_chars - len(tree_text) - 150

        if remaining_chars <= 200:
            # Budget exhausted just by file tree
            return ProjectContext(
                project_name=self.project_root.name,
                file_tree=tuple(file_tree),
                file_contents=(),
                truncated=True,
            )

        for relative_path in candidate_files:
            content = self._read_selected_file(relative_path)

            if content is None or not content.strip():
                continue

            # Bound individual file size to allow multi-file representation
            file_truncated = False
            if len(content) > self.max_file_chars:
                content = content[: self.max_file_chars] + "\n[File content truncated...]"
                file_truncated = True

            header = f"\n--- FILE: {relative_path} ---\n"
            entry_cost = len(header) + len(content)

            if entry_cost > remaining_chars:
                # If we have space for partial content of this file, include truncated portion
                available_for_file = remaining_chars - len(header) - 40
                if available_for_file > 200:
                    content = content[:available_for_file] + "\n[File content truncated...]"
                    selected_contents.append((relative_path, content))
                truncated = True
                break

            selected_contents.append((relative_path, content))
            if file_truncated:
                truncated = True

            remaining_chars -= entry_cost
            if remaining_chars <= 100:
                truncated = True
                break

        diagnostics = None
        if not selected_contents:
            diagnostics = "File tree scanned, but no key source files could be read."

        return ProjectContext(
            project_name=self.project_root.name,
            file_tree=tuple(file_tree),
            file_contents=tuple(selected_contents),
            truncated=truncated,
            diagnostics=diagnostics,
        )
