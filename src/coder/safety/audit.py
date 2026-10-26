"""Audit logging for agent actions and safety decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(slots=True)
class AuditEntry:
    """Record of a single tool execution or security event."""

    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    tool_name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    success: bool = True
    result: str = ""
    error: str | None = None
    approved: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Convert entry to serializable dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "success": self.success,
            "result": self.result,
            "error": self.error,
            "approved": self.approved,
        }


class AuditLog:
    """In-memory record of agent actions for observability."""

    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    def record(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        success: bool = True,
        result: str = "",
        error: str | None = None,
        approved: bool = True,
    ) -> AuditEntry:
        """Record an action in the audit log."""
        entry = AuditEntry(
            tool_name=tool_name,
            arguments=arguments,
            success=success,
            result=result,
            error=error,
            approved=approved,
        )
        self.entries.append(entry)
        return entry

    def clear(self) -> None:
        """Clear all audit entries."""
        self.entries.clear()
