"""Custom exceptions for the coding agent."""

from __future__ import annotations


class CodingAgentError(Exception):
    """Base exception for the coding agent."""


class ConfigurationError(CodingAgentError):
    """Raised when the agent configuration is invalid."""


class InferenceError(CodingAgentError, RuntimeError):
    """Raised when the local model request fails."""


class ContextLengthExceededError(InferenceError):
    """Raised when a model request exceeds the available context window."""


class PatchError(CodingAgentError):
    """Raised when a code patch cannot be validated or applied."""


class CheckpointError(CodingAgentError):
    """Raised when a Git checkpoint operation fails."""


class CodeIndexError(CodingAgentError):
    """Raised when repository indexing or search fails."""


class RepositoryError(CodingAgentError):
    """Raised when repository scanning or file discovery fails."""


class ProjectContextError(CodingAgentError):
    """Raised when project context cannot be constructed."""


class FileReadError(CodingAgentError):
    """Raised when a project file cannot be read."""


class CommandPolicyError(CodingAgentError):
    """Raised when a command violates security policy."""


class CommandExecutionError(CodingAgentError):
    """Raised when a command execution fails or times out."""


class ActionParseError(CodingAgentError):
    """Raised when an action from the model cannot be parsed or validated."""


class PlanningError(CodingAgentError):
    """Raised when a task plan cannot be generated."""
