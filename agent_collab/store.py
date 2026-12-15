"""Persistent JSON task store and per-workspace concurrency lock."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Iterable

from .models import TaskRecord, TaskStatus, utc_now_iso

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class ProjectLockError(RuntimeError):
    """Raised when a workspace already has an active task lock."""


class TaskStore:
    """File-backed store for TaskRecord objects and project locks."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.tasks_dir = self.data_dir / "tasks"
        self.logs_dir = self.data_dir / "logs"
        self.locks_dir = self.data_dir / "locks"
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.locks_dir.mkdir(parents=True, exist_ok=True)

    def task_path(self, task_id: str) -> Path:
        """Return the JSON file path for a task_id."""
        return self.tasks_dir / f"{task_id}.json"

    def log_path(self, task_id: str) -> Path:
        """Return the UTF-8 JSONL log path for a task_id."""
        return self.logs_dir / f"{task_id}.jsonl"

    def _lock_path(self, workspace: str) -> Path:
        norm = str(Path(workspace).resolve()).lower()
        digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
        return self.locks_dir / f"{digest}.lock"

    def save(self, record: TaskRecord) -> None:
        """Atomically write a TaskRecord to disk."""
        record.updated_at = utc_now_iso()
        target = self.task_path(record.task_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, target)

    def load(self, task_id: str) -> TaskRecord:
        """Load a TaskRecord by task_id."""
        target = self.task_path(task_id)
        if not target.exists():
            raise FileNotFoundError(f"Task not found: {task_id}")
        data = json.loads(target.read_text(encoding="utf-8"))
        return TaskRecord.from_dict(data)

    def list_tasks(self) -> list[TaskRecord]:
        """Return all tasks sorted by created_at descending."""
        records: list[TaskRecord] = []
        for path in self.tasks_dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                records.append(TaskRecord.from_dict(data))
            except Exception:
                continue
        records.sort(key=lambda r: r.created_at, reverse=True)
        return records

    def acquire_project_lock(self, workspace: str, task_id: str) -> None:
        """Acquire an exclusive lock for a workspace unless another active task holds it."""
        lock_file = self._lock_path(workspace)
        if lock_file.exists():
            holder = lock_file.read_text(encoding="utf-8").strip()
            if holder and holder != task_id:
                try:
                    other = self.load(holder)
                    if other.status in {
                        TaskStatus.QUEUED.value,
                        TaskStatus.RUNNING.value,
                        TaskStatus.REVISION_REQUESTED.value,
                    }:
                        raise ProjectLockError(
                            f"Workspace '{workspace}' is locked by active task {holder} ({other.status})"
                        )
                except FileNotFoundError:
                    pass
        lock_file.write_text(task_id, encoding="utf-8")

    def release_project_lock(self, workspace: str, task_id: str) -> None:
        """Release the workspace lock if held by task_id."""
        lock_file = self._lock_path(workspace)
        if lock_file.exists():
            holder = lock_file.read_text(encoding="utf-8").strip()
            if holder == task_id:
                lock_file.unlink(missing_ok=True)


def check_revision_gate(record: TaskRecord) -> None:
    """Enforce Decision Gate: block revision if max_revisions has been reached."""
    if record.revision_round >= record.max_revisions:
        raise ValueError(
            f"Decision Gate reached: revision_round={record.revision_round} "
            f">= max_revisions={record.max_revisions}. Escalate or fail task."
        )
