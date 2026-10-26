"""Safety and policy modules for the coding agent."""

from coder.safety.audit import AuditEntry, AuditLog
from coder.safety.checkpoint import CheckpointRecord, GitCheckpointManager
from coder.safety.command_policy import (
    CommandExecutionError,
    CommandPolicy,
    CommandPolicyError,
)
from coder.safety.editor import (
    ProposedChange,
    SafeEditor,
    parse_and_apply_unified_diff,
    validate_python_syntax,
)
from coder.safety.permissions import (
    ApprovalPolicy,
    OperationType,
    PermissionDeniedError,
)
from coder.safety.secrets import is_secret_file, redact_secrets
from coder.safety.verifier import (
    BoundedRepairLoop,
    CheckResult,
    CodeVerifier,
    VerificationReport,
)

__all__ = [
    "ApprovalPolicy",
    "AuditEntry",
    "AuditLog",
    "BoundedRepairLoop",
    "CheckResult",
    "CheckpointRecord",
    "CodeVerifier",
    "CommandExecutionError",
    "CommandPolicy",
    "CommandPolicyError",
    "GitCheckpointManager",
    "OperationType",
    "PermissionDeniedError",
    "ProposedChange",
    "SafeEditor",
    "VerificationReport",
    "is_secret_file",
    "parse_and_apply_unified_diff",
    "redact_secrets",
    "validate_python_syntax",
]
