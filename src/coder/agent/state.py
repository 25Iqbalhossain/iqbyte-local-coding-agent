
"""State management for the local coding agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar, Literal

MessageRole = Literal["system", "user", "assistant", "tool"]


class AgentStatus(StrEnum):
    """Lifecycle states of an agent task."""

    IDLE = "idle"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentStateError(Exception):
    """Raised when an agent state transition is invalid."""


@dataclass(slots=True)
class AgentMessage:
    """A single message in the agent conversation."""

    role: MessageRole
    content: str
    name: str | None = None
    created_at: datetime = field(
        default_factory=lambda: datetime.now(UTC)
    )

    def __post_init__(self) -> None:
        allowed_roles = {
            "system",
            "user",
            "assistant",
            "tool",
        }

        if self.role not in allowed_roles:
            raise ValueError(f"Unsupported message role: {self.role}")

        if not isinstance(self.content, str):
            raise TypeError("Message content must be a string.")

        if not isinstance(self.created_at, datetime):
            raise TypeError("created_at must be a datetime.")

        if (
            self.created_at.tzinfo is None
            or self.created_at.utcoffset() is None
        ):
            raise ValueError("created_at must be timezone-aware.")

    def to_dict(self) -> dict[str, str]:
        """Convert the message to an LLM-compatible dictionary."""

        return {
            "role": self.role,
            "content": self.content,
        }


@dataclass(slots=True)
class AgentState:
    """Maintain the state of one coding-agent task."""

    status: AgentStatus = AgentStatus.IDLE
    task: str | None = None
    plan: str | None = None
    result: str | None = None
    error: str | None = None

    messages: list[AgentMessage] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    created_at: datetime = field(
        default_factory=lambda: datetime.now(UTC)
    )
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(UTC)
    )

    _ALLOWED_TRANSITIONS: ClassVar[dict[AgentStatus, set[AgentStatus]]] = {
        AgentStatus.IDLE: {
            AgentStatus.PLANNING,
            AgentStatus.RUNNING,
            AgentStatus.CANCELLED,
        },
        AgentStatus.PLANNING: {
            AgentStatus.RUNNING,
            AgentStatus.WAITING_FOR_APPROVAL,
            AgentStatus.COMPLETED,
            AgentStatus.FAILED,
            AgentStatus.CANCELLED,
        },
        AgentStatus.RUNNING: {
            AgentStatus.PLANNING,
            AgentStatus.WAITING_FOR_APPROVAL,
            AgentStatus.COMPLETED,
            AgentStatus.FAILED,
            AgentStatus.CANCELLED,
        },
        AgentStatus.WAITING_FOR_APPROVAL: {
            AgentStatus.RUNNING,
            AgentStatus.CANCELLED,
            AgentStatus.FAILED,
        },
        AgentStatus.COMPLETED: {
            AgentStatus.PLANNING,
            AgentStatus.RUNNING,
            AgentStatus.CANCELLED,
        },
        AgentStatus.FAILED: {
            AgentStatus.PLANNING,
            AgentStatus.RUNNING,
            AgentStatus.CANCELLED,
        },
        AgentStatus.CANCELLED: {
            AgentStatus.PLANNING,
            AgentStatus.RUNNING,
        },
    }

    def __post_init__(self) -> None:
        if not isinstance(self.status, AgentStatus):
            self.status = AgentStatus(self.status)

        if self.task is not None and not self.task.strip():
            raise ValueError("Task cannot be empty.")

        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware.")

        if self.updated_at.tzinfo is None:
            raise ValueError("updated_at must be timezone-aware.")

    @property
    def is_terminal(self) -> bool:
        """Whether the current task has reached a terminal state."""

        return self.status in {
            AgentStatus.COMPLETED,
            AgentStatus.FAILED,
            AgentStatus.CANCELLED,
        }

    def set_task(self, task: str) -> None:
        """Set the task for the current agent run."""

        if not isinstance(task, str) or not task.strip():
            raise ValueError("Task description cannot be empty.")

        self.task = task.strip()
        self.plan = None
        self.result = None
        self.error = None
        self._touch()

    def set_plan(self, plan: str) -> None:
        """Store the generated implementation plan."""

        if not isinstance(plan, str) or not plan.strip():
            raise ValueError("Plan cannot be empty.")

        self.plan = plan.strip()
        self._touch()

    def add_message(
        self,
        role: MessageRole,
        content: str,
        *,
        name: str | None = None,
    ) -> AgentMessage:
        """Append a conversation message."""

        message = AgentMessage(
            role=role,
            content=content,
            name=name,
        )

        self.messages.append(message)
        self._touch()

        return message

    def get_messages(
        self,
        *,
        include_system: bool = True,
    ) -> list[dict[str, str]]:
        """Return messages in the format expected by chat APIs."""

        return [
            message.to_dict()
            for message in self.messages
            if include_system or message.role != "system"
        ]

    def transition_to(self, new_status: AgentStatus) -> None:
        """Validate and apply an agent lifecycle transition."""

        if not isinstance(new_status, AgentStatus):
            new_status = AgentStatus(new_status)

        if new_status == self.status:
            return

        allowed = self._ALLOWED_TRANSITIONS[self.status]

        if new_status not in allowed:
            raise AgentStateError(
                f"Invalid agent state transition: "
                f"{self.status.value} -> {new_status.value}"
            )

        self.status = new_status
        self._touch()

    def complete(self, result: str) -> None:
        """Mark the current task as completed."""

        if not isinstance(result, str) or not result.strip():
            raise ValueError("Completion result cannot be empty.")

        self.result = result.strip()
        self.error = None
        self.transition_to(AgentStatus.COMPLETED)

    def fail(self, error: str) -> None:
        """Mark the current task as failed."""

        if not isinstance(error, str) or not error.strip():
            raise ValueError("Error description cannot be empty.")

        self.error = error.strip()
        self.result = None
        self.transition_to(AgentStatus.FAILED)

    def cancel(self) -> None:
        """Cancel the current task."""

        self.transition_to(AgentStatus.CANCELLED)

    def reset(self, *, clear_history: bool = False) -> None:
        """Prepare the state for a new task."""

        if clear_history:
            self.messages.clear()

        self.task = None
        self.plan = None
        self.result = None
        self.error = None
        self.metadata.clear()

        self.transition_to(AgentStatus.IDLE)
        self._touch()

    def snapshot(self) -> dict[str, Any]:
        """Return a serializable snapshot for logging or debugging."""

        return {
            "status": self.status.value,
            "task": self.task,
            "plan": self.plan,
            "result": self.result,
            "error": self.error,
            "message_count": len(self.messages),
            "metadata": dict(self.metadata),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    def _touch(self) -> None:
        """Update the last-modified timestamp."""

        self.updated_at = datetime.now(UTC)
