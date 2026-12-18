"""Permission and approval checks for agent tool execution."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path

from coder.safety.secrets import is_secret_file


class PermissionDeniedError(Exception):
    """Raised when an operation is denied by the security policy or user."""


class OperationType(StrEnum):
    """Types of tool operations requiring permission checks."""

    READ = "read"
    WRITE = "write"
    OVERWRITE = "overwrite"
    EXECUTE = "execute"
    DELETE = "delete"
    RUN_TESTS = "run_tests"
    GIT = "git"


class ApprovalPolicy:
    """Configurable permission and user confirmation policy."""

    def __init__(
        self,
        project_root: str | Path = ".",
        *,
        auto_approve_read: bool = True,
        auto_approve_write: bool = False,
        auto_approve_overwrite: bool = False,
        auto_approve_execute: bool = False,
        auto_approve_tests: bool = True,
        auto_approve_git: bool = False,
        confirm_callback: Callable[[str], bool] | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.auto_approve_read = auto_approve_read
        self.auto_approve_write = auto_approve_write
        self.auto_approve_overwrite = auto_approve_overwrite
        self.auto_approve_execute = auto_approve_execute
        self.auto_approve_tests = auto_approve_tests
        self.auto_approve_git = auto_approve_git
        self.confirm_callback = confirm_callback

    def check_file_path(self, path: str | Path) -> Path:
        """Validate that a target file path is safely within project root and not secret."""
        if not path or not str(path).strip():
            raise PermissionDeniedError("File path cannot be empty.")

        p = Path(path)
        if p.is_absolute():
            # If absolute, verify it is inside project root
            try:
                resolved = p.resolve()
                if not resolved.is_relative_to(self.project_root):
                    raise PermissionDeniedError(
                        f"Access denied: path '{path}' is outside project root."
                    )
            except (OSError, RuntimeError) as exc:
                raise PermissionDeniedError(f"Invalid path: {path}") from exc
        else:
            try:
                resolved = (self.project_root / p).resolve()
                if not resolved.is_relative_to(self.project_root):
                    raise PermissionDeniedError(
                        f"Access denied: path traversal detected in '{path}'."
                    )
            except (OSError, RuntimeError) as exc:
                raise PermissionDeniedError(f"Invalid path: {path}") from exc

        # Check secret file
        if is_secret_file(resolved) or is_secret_file(p.name):
            raise PermissionDeniedError(
                f"Access denied: '{resolved.name}' is classified as a secret or credential file."
            )

        return resolved

    def request_permission(
        self,
        op_type: OperationType,
        description: str,
        *,
        target_path: str | Path | None = None,
    ) -> bool:
        """Check if an operation is permitted, requesting user confirmation if needed."""
        if target_path is not None:
            self.check_file_path(target_path)

        if op_type == OperationType.READ and self.auto_approve_read:
            return True

        if op_type == OperationType.WRITE and self.auto_approve_write:
            return True

        if op_type == OperationType.OVERWRITE and self.auto_approve_overwrite:
            return True

        if op_type == OperationType.EXECUTE and self.auto_approve_execute:
            return True

        if op_type == OperationType.RUN_TESTS and self.auto_approve_tests:
            return True

        if op_type == OperationType.GIT and self.auto_approve_git:
            return True

        if self.confirm_callback is not None:
            approved = self.confirm_callback(description)
            if not approved:
                raise PermissionDeniedError(f"Operation rejected by user: {description}")
            return True

        # If no confirmation callback and not auto-approved, raise PermissionDeniedError
        raise PermissionDeniedError(f"Operation requires explicit approval: {description}")
