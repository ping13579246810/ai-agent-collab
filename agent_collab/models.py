"""Data models and 7-stage state machine for the dual-agent Task Bridge."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    """7-stage task lifecycle states."""

    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    REVISION_REQUESTED = "revision_requested"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


VALID_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {
        TaskStatus.AWAITING_REVIEW,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.AWAITING_REVIEW: {
        TaskStatus.REVISION_REQUESTED,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.REVISION_REQUESTED: {
        TaskStatus.RUNNING,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: {TaskStatus.REVISION_REQUESTED, TaskStatus.CANCELLED},
    TaskStatus.CANCELLED: set(),
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class TaskRecord:
    """Persistent state for a single delegated Claude Code CLI task."""

    task_id: str
    workspace: str
    prompt: str
    status: str = TaskStatus.QUEUED.value
    session_id: str | None = None
    pid: int | None = None
    worker_pid: int | None = None
    revision_round: int = 0
    max_revisions: int = 3
    use_worktree: bool = False
    worktree_path: str | None = None
    branch_name: str | None = None
    allowed_tools: str = "Read,Edit,Write,Bash,Glob,Grep"
    permission_mode: str = "acceptEdits"
    verify_cmd: str | None = None
    max_turns: int = 20
    effort: str = "low"
    lean: bool = True
    mcp_servers: list[str] = field(default_factory=list)
    mcp_config_path: str | None = None
    log_path: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    exit_code: int | None = None
    error_message: str | None = None
    summary: str | None = None
    changed_files: list[str] = field(default_factory=list)
    review_history: list[dict[str, Any]] = field(default_factory=list)
    num_turns: int | None = None
    duration_ms: int | None = None

    def transition_to(self, next_status: TaskStatus) -> None:
        """Validate and apply a state transition."""
        current = TaskStatus(self.status)
        if next_status not in VALID_TRANSITIONS[current]:
            raise ValueError(
                f"Invalid transition from {current.value} to {next_status.value}"
            )
        self.status = next_status.value
        self.updated_at = utc_now_iso()

    def to_dict(self) -> dict[str, Any]:
        """Serialize record to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskRecord":
        """Deserialize record from dictionary."""
        return cls(**data)
