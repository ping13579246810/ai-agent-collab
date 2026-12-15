"""Local zero-token state-aware Watchdog & circuit breaker for agent_collab."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .log_parser import parse_stream_log
from .models import TaskStatus
from .runner import cancel_task, get_task_status
from .store import TaskStore

TERMINAL_OR_REVIEW_STATUSES = {
    TaskStatus.AWAITING_REVIEW.value,
    TaskStatus.COMPLETED.value,
    TaskStatus.FAILED.value,
    TaskStatus.CANCELLED.value,
}


def _trip(
    task_id: str,
    reason: str,
    auto_cancel: bool,
    data_dir: str | Path | None,
    extra: dict[str, Any],
) -> dict[str, Any]:
    if auto_cancel:
        cancel_task(task_id, data_dir=data_dir)
    snapshot = get_task_status(task_id, data_dir=data_dir)
    snapshot["watch_reason"] = reason
    snapshot["tripped"] = True
    snapshot["cancelled"] = auto_cancel
    snapshot.update(extra)
    return snapshot


def watch_task(
    task_id: str,
    poll_interval: float = 5.0,
    max_think_tokens: int = 3000,
    llm_timeout_sec: float = 180.0,
    tool_timeout_sec: float = 600.0,
    max_wall_sec: float = 1200.0,
    max_api_retries: int = 3,
    auto_cancel: bool = True,
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Poll a task locally with zero LLM tokens using state-aware timeouts.

    Distinguishes ``tool_executing`` (longer ``tool_timeout_sec`` so Blender renders
    or long test suites are not falsely killed) from ``llm_thinking`` / ``llm_waiting``
    (shorter ``llm_timeout_sec``), and also enforces ``max_think_tokens``,
    ``max_api_retries``, and overall ``max_wall_sec``.
    """
    store = TaskStore(data_dir)
    interval = max(0.05, float(poll_interval))
    start_ts = time.time()

    while True:
        rec = store.load(task_id)
        elapsed_sec = round(time.time() - start_ts, 1)

        log_path = Path(rec.log_path) if rec.log_path else None
        parsed = parse_stream_log(log_path) if log_path else {}
        phase = parsed.get("phase", "idle")
        think_tokens = int(parsed.get("thinking_tokens", 0) or 0)
        max_think = int(parsed.get("max_thinking_tokens", 0) or 0)
        api_retries = int(parsed.get("consecutive_api_retries", 0) or 0)

        diag = {
            "phase": phase,
            "elapsed_sec": elapsed_sec,
            "max_thinking_tokens": max_think,
            "consecutive_api_retries": api_retries,
        }

        if rec.status in TERMINAL_OR_REVIEW_STATUSES:
            snapshot = get_task_status(task_id, data_dir=data_dir)
            snapshot["watch_reason"] = "status_reached"
            snapshot["tripped"] = False
            snapshot.update(diag)
            return snapshot

        if max_api_retries > 0 and api_retries >= max_api_retries:
            return _trip(
                task_id,
                "api_retry_circuit_breaker",
                auto_cancel,
                data_dir,
                {**diag, "max_api_retries": max_api_retries},
            )

        if max_think_tokens > 0 and think_tokens > max_think_tokens:
            return _trip(
                task_id,
                "thinking_circuit_breaker",
                auto_cancel,
                data_dir,
                {**diag, "thinking_tokens": think_tokens, "max_think_tokens": max_think_tokens},
            )

        if max_wall_sec > 0 and elapsed_sec > max_wall_sec:
            return _trip(
                task_id,
                "wall_timeout",
                auto_cancel,
                data_dir,
                {**diag, "max_wall_sec": max_wall_sec},
            )

        if log_path and log_path.exists():
            idle_sec = round(time.time() - log_path.stat().st_mtime, 1)
            active_limit = tool_timeout_sec if phase == "tool_executing" else llm_timeout_sec
            if active_limit > 0 and idle_sec > active_limit:
                reason = "tool_stalled" if phase == "tool_executing" else "llm_stalled"
                return _trip(
                    task_id,
                    reason,
                    auto_cancel,
                    data_dir,
                    {**diag, "idle_seconds": idle_sec, "active_timeout_sec": active_limit},
                )

        time.sleep(interval)
