"""Stream-JSON log parser for Claude Code CLI UTF-8 JSONL logs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def parse_stream_log(log_path: Path) -> dict[str, Any]:
    """Extract session_id, summary, turns, duration, and last tool activity from JSONL."""
    info: dict[str, Any] = {
        "session_id": None,
        "summary": None,
        "is_error": False,
        "num_turns": None,
        "duration_ms": None,
        "last_tool": None,
        "last_event": None,
        "line_count": 0,
        "thinking_tokens": 0,
        "max_thinking_tokens": 0,
        "phase": "idle",
        "consecutive_api_retries": 0,
    }
    if not log_path.exists():
        return info

    last_assistant_text: str | None = None
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    info["line_count"] = len(lines)

    for raw in lines:
        line = raw.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        if obj.get("session_id"):
            info["session_id"] = obj["session_id"]

        ev_type = obj.get("type")
        subtype = obj.get("subtype", "")
        info["last_event"] = f"{ev_type}/{subtype}" if subtype else ev_type

        if ev_type == "system" and subtype == "thinking_tokens":
            est = int(obj.get("estimated_tokens") or 0)
            info["thinking_tokens"] = est
            info["phase"] = "llm_thinking"
            if est > info["max_thinking_tokens"]:
                info["max_thinking_tokens"] = est
        elif ev_type == "system" and subtype == "api_retry":
            info["consecutive_api_retries"] += 1
            info["phase"] = "api_retry"
        elif ev_type in ("assistant", "user", "result"):
            # Reset per-turn thinking counter & retry streak on real progress.
            info["thinking_tokens"] = 0
            info["consecutive_api_retries"] = 0

        if ev_type == "assistant":
            content = obj.get("message", {}).get("content", [])
            has_tool_use = False
            for item in content:
                if item.get("type") == "tool_use":
                    info["last_tool"] = item.get("name")
                    has_tool_use = True
                elif item.get("type") == "text" and item.get("text"):
                    last_assistant_text = item["text"]
            info["phase"] = "tool_executing" if has_tool_use else "llm_output"
        elif ev_type == "user":
            info["phase"] = "llm_waiting"
        elif ev_type == "result":
            info["phase"] = "finished"
            info["is_error"] = bool(obj.get("is_error", False))
            info["num_turns"] = obj.get("num_turns")
            info["duration_ms"] = obj.get("duration_ms")
            if obj.get("result"):
                info["summary"] = obj["result"]

    if info["summary"] is None and last_assistant_text:
        info["summary"] = last_assistant_text

    return info
