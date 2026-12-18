"""Security policy and execution for local development commands."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from coder.exceptions import CommandExecutionError, CommandPolicyError

DEFAULT_ALLOWED_COMMANDS = frozenset(
    {
        "pytest",
        "python",
        "git",
        "ruff",
        "mypy",
    }
)

# Specific safe subcommands or full invocations allowed
SAFE_COMMAND_PREFIXES = (
    ("pytest",),
    ("python", "-m", "pytest"),
    ("python", "-m", "unittest"),
    ("git", "status"),
    ("git", "diff"),
    ("git", "log"),
    ("ruff", "check"),
    ("mypy",),
)

DISALLOWED_CHARS = frozenset({"&", "|", ";", ">", "<", "`", "$", "\n", "\r"})


class CommandPolicy:
    """Validate and execute permitted shell commands safely."""

    def __init__(
        self,
        project_root: str | Path = ".",
        allowed_commands: Sequence[str] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.timeout = timeout
        self.allowed_binaries = (
            set(allowed_commands) if allowed_commands is not None else set(DEFAULT_ALLOWED_COMMANDS)
        )

    def validate_command(self, command: str | list[str]) -> list[str]:
        """Validate that a command is permitted and contains no shell injections.

        Returns:
            The parsed command arguments list.
        """
        if isinstance(command, str):
            cmd_str = command.strip()
            if not cmd_str:
                raise CommandPolicyError("Command cannot be empty.")

            # Reject shell chaining and redirection characters
            for char in DISALLOWED_CHARS:
                if char in cmd_str:
                    raise CommandPolicyError(
                        f"Command contains prohibited shell character '{char}'."
                    )

            try:
                tokens = shlex.split(cmd_str, posix=False)
            except ValueError as exc:
                raise CommandPolicyError(f"Malformed command line: {exc}") from exc
        elif isinstance(command, list):
            if not command:
                raise CommandPolicyError("Command cannot be empty.")
            tokens = [str(arg).strip() for arg in command if str(arg).strip()]
            if not tokens:
                raise CommandPolicyError("Command cannot be empty.")
            for arg in tokens:
                for char in DISALLOWED_CHARS:
                    if char in arg:
                        raise CommandPolicyError(
                            f"Command argument contains prohibited shell character '{char}'."
                        )
        else:
            raise TypeError("Command must be a string or list of arguments.")

        binary = Path(tokens[0]).stem.lower()

        if binary not in self.allowed_binaries:
            raise CommandPolicyError(
                f"Command binary '{tokens[0]}' is not in the allowed commands: {sorted(self.allowed_binaries)}"
            )

        # Check for safe usage patterns
        norm_tokens = tuple(t.lower() for t in tokens)
        is_safe = False
        for prefix in SAFE_COMMAND_PREFIXES:
            if len(norm_tokens) >= len(prefix) and norm_tokens[: len(prefix)] == prefix:
                is_safe = True
                break

        if not is_safe and binary == "python" and len(tokens) == 2:
            # Special check for python running a file inside project
            script_path = (self.project_root / tokens[1]).resolve()
            if script_path.is_relative_to(self.project_root) and script_path.is_file():
                is_safe = True

        if not is_safe:
            raise CommandPolicyError(
                f"Command '{' '.join(tokens)}' is not permitted by command policy."
            )

        return tokens

    def run_command(
        self,
        command: str | list[str],
        *,
        max_output_chars: int = 4000,
    ) -> tuple[int, str, str]:
        """Run a validated command inside the project directory.

        Returns:
            A tuple of (exit_code, stdout, stderr).
        """
        tokens = self.validate_command(command)

        try:
            process = subprocess.run(
                tokens,
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
            stdout = process.stdout
            stderr = process.stderr

            if len(stdout) > max_output_chars:
                stdout = (
                    stdout[:max_output_chars]
                    + f"\n... [Output truncated to {max_output_chars} chars]"
                )

            if len(stderr) > max_output_chars:
                stderr = (
                    stderr[:max_output_chars]
                    + f"\n... [Stderr truncated to {max_output_chars} chars]"
                )

            return process.returncode, stdout, stderr

        except subprocess.TimeoutExpired as exc:
            raise CommandExecutionError(
                f"Command '{' '.join(tokens)}' timed out after {self.timeout} seconds."
            ) from exc
        except OSError as exc:
            raise CommandExecutionError(
                f"Failed to execute command '{' '.join(tokens)}': {exc}"
            ) from exc
