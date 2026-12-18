"""Safe file editor with pre-validation, unified diff support, and auto-rollback."""

from __future__ import annotations

import ast
import difflib
import json
from dataclasses import dataclass
from pathlib import Path

from coder.exceptions import PatchError
from coder.safety.checkpoint import GitCheckpointManager
from coder.safety.permissions import ApprovalPolicy, OperationType
from coder.safety.secrets import is_secret_file
from coder.tools.file_reader import FileReadError, read_file


@dataclass(slots=True)
class ProposedChange:
    """Structured representation of a proposed modification to a file."""

    file_path: str
    action: str  # "create", "snippet_replace", "line_replace", "unified_diff"
    original_content: str | None
    new_content: str
    diff: str
    is_valid: bool
    error_message: str | None = None


def validate_python_syntax(code: str, filename: str = "<string>") -> tuple[bool, str | None]:
    """Check whether a Python code string is syntactically valid."""
    try:
        ast.parse(code, filename=filename)
        return True, None
    except SyntaxError as exc:
        return False, f"SyntaxError at line {exc.lineno}, col {exc.offset}: {exc.msg}"


def parse_and_apply_unified_diff(original: str, diff_text: str) -> str:
    """Parse and apply a standard unified diff to text content.

    Supports hunks with @@ -start,count +start,count @@ headers and '+', '-', ' ' lines.
    """
    if not diff_text.strip():
        return original

    orig_lines = original.splitlines(keepends=True)
    diff_lines = diff_text.splitlines()

    # Find hunks
    hunks: list[list[str]] = []
    current_hunk: list[str] | None = None

    for line in diff_lines:
        if line.startswith("@@"):
            if current_hunk is not None:
                hunks.append(current_hunk)
            current_hunk = [line]
        elif current_hunk is not None:
            # Ignore git header lines inside diff
            if line.startswith(("---", "+++", "index ", "diff --git")):
                continue
            current_hunk.append(line)

    if current_hunk is not None:
        hunks.append(current_hunk)

    if not hunks:
        raise PatchError("No valid diff hunks (starting with '@@') found in diff.")

    # Apply hunks sequentially
    # To keep simple and robust, process hunks
    result_lines = list(orig_lines)
    offset = 0

    for hunk in hunks:
        header = hunk[0]
        # Parse hunk header: @@ -orig_start,orig_len +new_start,new_len @@
        try:
            parts = header.split("@@")[1].strip().split()
            orig_info = parts[0]  # e.g. -10,5 or -10
            orig_start = int(orig_info[1:].split(",")[0])
        except (IndexError, ValueError) as exc:
            raise PatchError(f"Malformed hunk header '{header}': {exc}") from exc

        # Hunk lines
        expected_context: list[str] = []
        replacement_lines: list[str] = []

        for line in hunk[1:]:
            if line.startswith("-"):
                expected_context.append(line[1:])
            elif line.startswith("+"):
                replacement_lines.append(line[1:])
            elif line.startswith(" ") or line == "":
                char = line[1:] if line.startswith(" ") else ""
                expected_context.append(char)
                replacement_lines.append(char)

        # Locate match position
        start_idx = max(0, orig_start - 1 + offset)
        expected_joined = "\n".join(expected_context).strip()

        # Check if lines match directly at start_idx
        match_found = False
        target_idx = start_idx

        # Check exact slice
        slice_end = min(len(result_lines), target_idx + len(expected_context))
        actual_slice = "".join(result_lines[target_idx:slice_end]).rstrip("\r\n")

        if actual_slice == expected_joined:
            match_found = True
        else:
            # Try searching around ±10 lines
            for search_idx in range(
                max(0, target_idx - 15), min(len(result_lines), target_idx + 15)
            ):
                candidate = "".join(
                    result_lines[search_idx : search_idx + len(expected_context)]
                ).rstrip("\r\n")
                if candidate == expected_joined:
                    target_idx = search_idx
                    match_found = True
                    break

        if not match_found:
            # Fallback: line-by-line comparison ignoring trailing whitespace
            expected_clean = [line.rstrip("\r\n") for line in expected_context]
            for search_idx in range(
                max(0, target_idx - 15), min(len(result_lines), target_idx + 15)
            ):
                actual_chunk = [
                    result_lines[i].rstrip("\r\n")
                    for i in range(
                        search_idx, min(len(result_lines), search_idx + len(expected_context))
                    )
                ]
                if actual_chunk == expected_clean:
                    target_idx = search_idx
                    match_found = True
                    break

        if not match_found:
            raise PatchError(
                f"Diff application failed: could not locate context for hunk:\n{header}\n"
                f"Expected:\n{expected_joined[:200]}"
            )

        # Apply hunk replacement
        new_chunk = [
            line if line.endswith(("\n", "\r\n")) else line + "\n" for line in replacement_lines
        ]
        del result_lines[target_idx : target_idx + len(expected_context)]
        result_lines[target_idx:target_idx] = new_chunk
        offset += len(replacement_lines) - len(expected_context)

    return "".join(result_lines)


class SafeEditor:
    """Provide verified, reversible, and safety-enforced filesystem modifications."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        checkpoint_manager: GitCheckpointManager | None = None,
        approval_policy: ApprovalPolicy | None = None,
        max_bytes: int = 1_000_000,
    ) -> None:
        self.project_root = Path(project_root).resolve(strict=True)
        if not self.project_root.is_dir():
            raise ValueError(f"Project root is not a directory: {self.project_root}")

        self.checkpoint_manager = checkpoint_manager or GitCheckpointManager(self.project_root)
        self.approval_policy = approval_policy or ApprovalPolicy(
            project_root=self.project_root,
            auto_approve_read=True,
            auto_approve_write=True,
            auto_approve_overwrite=True,
            auto_approve_execute=True,
        )
        self.max_bytes = max_bytes

    def _resolve_safe(self, file_path: str) -> Path:
        """Resolve and validate path against traversal, symlinks, and secrets."""
        if not file_path or not str(file_path).strip():
            raise PatchError("File path cannot be empty.")

        requested = Path(str(file_path).strip().strip("'\"`"))
        path_in_root = requested if requested.is_absolute() else (self.project_root / requested)

        if path_in_root.is_symlink():
            raise PatchError("Cannot modify a symbolic link.")

        curr_p = path_in_root.parent
        while curr_p != self.project_root and curr_p != curr_p.parent:
            if curr_p.is_symlink():
                raise PatchError("Cannot modify inside a directory containing symbolic links.")
            curr_p = curr_p.parent

        try:
            target = path_in_root.resolve()
        except (OSError, RuntimeError) as exc:
            raise PatchError(f"Invalid path '{file_path}': {exc}") from exc

        if not target.is_relative_to(self.project_root):
            raise PatchError("Target path is outside the project root directory.")

        if is_secret_file(target) or is_secret_file(requested):
            raise PatchError(f"Access denied: '{requested.name}' is classified as a secret file.")

        return target

    @staticmethod
    def _is_json_action_payload(content: str) -> bool:
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            payload = None
        if (
            isinstance(payload, dict)
            and {"tool", "arguments"}.issubset(payload)
            and isinstance(payload["tool"], str)
            and isinstance(payload["arguments"], dict)
        ):
            return True

        try:
            tree = ast.parse(content)
        except SyntaxError:
            return False

        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            keys = {
                key.value
                for key in node.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
            if {"tool", "arguments"}.issubset(keys):
                return True
        return False

    def _validate_content(self, file_path: str, content: str) -> None:
        if not isinstance(content, str):
            raise PatchError("Content must be a string.")
        if len(content.encode("utf-8")) > self.max_bytes:
            raise PatchError(f"Content exceeds maximum size of {self.max_bytes} bytes.")
        if file_path.lower().endswith(".py"):
            if self._is_json_action_payload(content):
                raise PatchError("Refusing to write a JSON tool action payload to a Python file.")
            syntax_ok, syntax_error = validate_python_syntax(content, file_path)
            if not syntax_ok:
                raise PatchError(f"Python content has syntax error: {syntax_error}")

    def propose_snippet_edit(
        self,
        file_path: str,
        target: str,
        replacement: str,
    ) -> ProposedChange:
        """Prepare and validate a targeted snippet replacement without applying it."""
        resolved = self._resolve_safe(file_path)
        rel_path = resolved.relative_to(self.project_root).as_posix()

        if not resolved.exists():
            return ProposedChange(
                file_path=rel_path,
                action="snippet_replace",
                original_content=None,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"File not found: {rel_path}",
            )

        try:
            original = read_file(rel_path, project_root=self.project_root, max_bytes=self.max_bytes)
        except FileReadError as exc:
            return ProposedChange(
                file_path=rel_path,
                action="snippet_replace",
                original_content=None,
                new_content="",
                diff="",
                is_valid=False,
                error_message=str(exc),
            )

        count = original.count(target)
        if count == 0:
            return ProposedChange(
                file_path=rel_path,
                action="snippet_replace",
                original_content=original,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"Target snippet not found in {rel_path}.",
            )

        if count > 1:
            return ProposedChange(
                file_path=rel_path,
                action="snippet_replace",
                original_content=original,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"Target snippet matches {count} locations in {rel_path}. Needs more context.",
            )

        new_content = original.replace(target, replacement, 1)

        # Check Python syntax if python file
        if rel_path.endswith(".py"):
            syntax_ok, syntax_err = validate_python_syntax(new_content, rel_path)
            if not syntax_ok:
                return ProposedChange(
                    file_path=rel_path,
                    action="snippet_replace",
                    original_content=original,
                    new_content=new_content,
                    diff="",
                    is_valid=False,
                    error_message=f"Proposed replacement causes syntax error: {syntax_err}",
                )

        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
        )

        return ProposedChange(
            file_path=rel_path,
            action="snippet_replace",
            original_content=original,
            new_content=new_content,
            diff=diff,
            is_valid=True,
        )

    def propose_unified_diff(
        self,
        file_path: str,
        diff_text: str,
    ) -> ProposedChange:
        """Prepare and validate applying a unified diff without writing to disk."""
        resolved = self._resolve_safe(file_path)
        rel_path = resolved.relative_to(self.project_root).as_posix()

        if not resolved.exists():
            return ProposedChange(
                file_path=rel_path,
                action="unified_diff",
                original_content=None,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"File not found: {rel_path}",
            )

        try:
            original = read_file(rel_path, project_root=self.project_root, max_bytes=self.max_bytes)
        except FileReadError as exc:
            return ProposedChange(
                file_path=rel_path,
                action="unified_diff",
                original_content=None,
                new_content="",
                diff="",
                is_valid=False,
                error_message=str(exc),
            )

        try:
            new_content = parse_and_apply_unified_diff(original, diff_text)
        except PatchError as exc:
            return ProposedChange(
                file_path=rel_path,
                action="unified_diff",
                original_content=original,
                new_content="",
                diff="",
                is_valid=False,
                error_message=str(exc),
            )

        if rel_path.endswith(".py"):
            syntax_ok, syntax_err = validate_python_syntax(new_content, rel_path)
            if not syntax_ok:
                return ProposedChange(
                    file_path=rel_path,
                    action="unified_diff",
                    original_content=original,
                    new_content=new_content,
                    diff="",
                    is_valid=False,
                    error_message=f"Diff result causes syntax error: {syntax_err}",
                )

        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
        )

        return ProposedChange(
            file_path=rel_path,
            action="unified_diff",
            original_content=original,
            new_content=new_content,
            diff=diff,
            is_valid=True,
        )

    def propose_line_edit(
        self,
        file_path: str,
        start_line: int,
        end_line: int,
        replacement: str,
    ) -> ProposedChange:
        """Prepare and validate a 1-based line range replacement."""
        resolved = self._resolve_safe(file_path)
        rel_path = resolved.relative_to(self.project_root).as_posix()

        if not resolved.exists():
            return ProposedChange(
                file_path=rel_path,
                action="line_replace",
                original_content=None,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"File not found: {rel_path}",
            )

        original = read_file(rel_path, project_root=self.project_root, max_bytes=self.max_bytes)
        lines = original.splitlines(keepends=True)

        if start_line < 1 or start_line > len(lines) + 1:
            return ProposedChange(
                file_path=rel_path,
                action="line_replace",
                original_content=original,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"Invalid start_line {start_line}. Total lines: {len(lines)}",
            )

        if end_line < start_line or end_line > len(lines):
            return ProposedChange(
                file_path=rel_path,
                action="line_replace",
                original_content=original,
                new_content="",
                diff="",
                is_valid=False,
                error_message=f"Invalid end_line {end_line}. Must be between {start_line} and {len(lines)}",
            )

        repl_lines = [
            line if line.endswith(("\n", "\r\n")) else line + "\n"
            for line in replacement.splitlines()
        ]
        new_lines = list(lines)
        del new_lines[start_line - 1 : end_line]
        new_lines[start_line - 1 : start_line - 1] = repl_lines
        new_content = "".join(new_lines)

        if rel_path.endswith(".py"):
            syntax_ok, syntax_err = validate_python_syntax(new_content, rel_path)
            if not syntax_ok:
                return ProposedChange(
                    file_path=rel_path,
                    action="line_replace",
                    original_content=original,
                    new_content=new_content,
                    diff="",
                    is_valid=False,
                    error_message=f"Replacement causes syntax error: {syntax_err}",
                )

        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
        )

        return ProposedChange(
            file_path=rel_path,
            action="line_replace",
            original_content=original,
            new_content=new_content,
            diff=diff,
            is_valid=True,
        )

    def propose_create_file(
        self,
        file_path: str,
        content: str,
        overwrite: bool = False,
    ) -> ProposedChange:
        """Prepare and validate creating a new file."""
        resolved = self._resolve_safe(file_path)
        rel_path = resolved.relative_to(self.project_root).as_posix()

        if resolved.exists() and not overwrite:
            return ProposedChange(
                file_path=rel_path,
                action="create",
                original_content=None,
                new_content=content,
                diff="",
                is_valid=False,
                error_message=f"File already exists: {rel_path}. Specify overwrite=True to replace.",
            )

        self._validate_content(rel_path, content)

        original = resolved.read_text(encoding="utf-8") if resolved.exists() else None

        diff = "".join(
            difflib.unified_diff(
                (original or "").splitlines(keepends=True),
                content.splitlines(keepends=True),
                fromfile="/dev/null" if not original else f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
        )

        return ProposedChange(
            file_path=rel_path,
            action="create",
            original_content=original,
            new_content=content,
            diff=diff,
            is_valid=True,
        )

    def apply_change(
        self,
        change: ProposedChange,
        *,
        auto_checkpoint: bool = True,
    ) -> str:
        """Apply a validated change to disk with automated checkpoint and rollback on failure."""
        if not change.is_valid:
            raise PatchError(
                f"Cannot apply invalid change to {change.file_path}: {change.error_message}"
            )

        target = self._resolve_safe(change.file_path)
        rel_path = target.relative_to(self.project_root).as_posix()
        self._validate_content(rel_path, change.new_content)

        # Permission check
        op_type = (
            OperationType.OVERWRITE if change.original_content is not None else OperationType.WRITE
        )
        self.approval_policy.request_permission(
            op_type,
            description=f"Apply {change.action} to {change.file_path}",
            target_path=rel_path,
        )

        checkpoint_id: str | None = None
        if auto_checkpoint:
            checkpoint_id = self.checkpoint_manager.create_checkpoint(
                description=f"Before {change.action} on {change.file_path}",
                files=[rel_path],
            )

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Write with explicit UTF-8 and no extra newline translations
            with open(target, "w", encoding="utf-8", newline="") as f:
                f.write(change.new_content)

            # Post-write verification
            if not target.is_file():
                raise PatchError(
                    f"Verification failed: {change.file_path} not found on disk after write."
                )

            with open(target, encoding="utf-8", newline="") as f:
                disk_content = f.read()

            if disk_content.encode("utf-8") != change.new_content.encode("utf-8"):
                raise PatchError(
                    f"Verification failed: content mismatch on disk for {change.file_path}."
                )

        except Exception as exc:
            # Auto-rollback on any failure
            if checkpoint_id:
                self.checkpoint_manager.rollback(checkpoint_id)
            raise PatchError(
                f"Failed to apply change to {change.file_path} (rolled back): {exc}"
            ) from exc

        preview = "\n".join(change.diff.splitlines()[:15])
        if change.action == "create":
            return (
                f"Successfully wrote {len(change.new_content)} characters to {rel_path}. "
                f"Verified on disk.\nDiff preview:\n{preview}"
            )
        return f"Successfully applied {change.action} to {rel_path}.\nDiff preview:\n{preview}"

    def apply_snippet_edit(self, file_path: str, target: str, replacement: str) -> str:
        """Convenience method: propose and apply a snippet replacement."""
        prop = self.propose_snippet_edit(file_path, target, replacement)
        return self.apply_change(prop)

    def apply_unified_diff(self, file_path: str, diff_text: str) -> str:
        """Convenience method: propose and apply a unified diff."""
        prop = self.propose_unified_diff(file_path, diff_text)
        return self.apply_change(prop)

    def apply_line_edit(
        self, file_path: str, start_line: int, end_line: int, replacement: str
    ) -> str:
        """Convenience method: propose and apply a line range replacement."""
        prop = self.propose_line_edit(file_path, start_line, end_line, replacement)
        return self.apply_change(prop)

    def apply_write_file(self, file_path: str, content: str, overwrite: bool = False) -> str:
        """Convenience method: propose and apply file creation."""
        prop = self.propose_create_file(file_path, content, overwrite=overwrite)
        return self.apply_change(prop)

    def rollback_latest(self) -> bool:
        """Undo the most recent change via the checkpoint manager."""
        return self.checkpoint_manager.rollback_latest()
