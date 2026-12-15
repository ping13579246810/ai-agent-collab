"""Unit tests for the agent_collab Task Bridge."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_collab.log_parser import parse_stream_log
from agent_collab.mcp_filter import write_filtered_mcp_config
from agent_collab.models import TaskRecord, TaskStatus
from agent_collab.runner import build_claude_command
from agent_collab.store import ProjectLockError, TaskStore, check_revision_gate
from agent_collab.watchdog import watch_task


class TestTaskBridge(unittest.TestCase):
    def test_state_transitions(self) -> None:
        rec = TaskRecord(task_id="t1", workspace="C:/tmp/proj", prompt="do x")
        self.assertEqual(rec.status, TaskStatus.QUEUED.value)
        rec.transition_to(TaskStatus.RUNNING)
        rec.transition_to(TaskStatus.AWAITING_REVIEW)
        rec.transition_to(TaskStatus.REVISION_REQUESTED)
        rec.transition_to(TaskStatus.RUNNING)
        rec.transition_to(TaskStatus.AWAITING_REVIEW)
        rec.transition_to(TaskStatus.COMPLETED)
        self.assertEqual(rec.status, TaskStatus.COMPLETED.value)

        with self.assertRaises(ValueError):
            rec.transition_to(TaskStatus.RUNNING)

        failed_rec = TaskRecord(task_id="t_fail", workspace="C:/tmp/proj", prompt="do y")
        failed_rec.transition_to(TaskStatus.RUNNING)
        failed_rec.transition_to(TaskStatus.FAILED)
        failed_rec.transition_to(TaskStatus.REVISION_REQUESTED)
        self.assertEqual(failed_rec.status, TaskStatus.REVISION_REQUESTED.value)

    def test_store_and_project_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = TaskStore(tmp)
            ws = str(Path(tmp) / "ws")
            Path(ws).mkdir()

            r1 = TaskRecord(task_id="t1", workspace=ws, prompt="p1")
            r1.transition_to(TaskStatus.RUNNING)
            store.acquire_project_lock(ws, "t1")
            store.save(r1)

            with self.assertRaises(ProjectLockError):
                store.acquire_project_lock(ws, "t2")

            store.release_project_lock(ws, "t1")
            store.acquire_project_lock(ws, "t2")

    def test_decision_gate(self) -> None:
        rec = TaskRecord(
            task_id="t1",
            workspace="C:/tmp/proj",
            prompt="p",
            revision_round=3,
            max_revisions=3,
        )
        with self.assertRaises(ValueError):
            check_revision_gate(rec)

    def test_parse_stream_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "sample.jsonl"
            lines = [
                json.dumps({"type": "system", "subtype": "init", "session_id": "sess-123"}),
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {"content": [{"type": "tool_use", "name": "Read"}]},
                    }
                ),
                json.dumps(
                    {
                        "type": "result",
                        "subtype": "success",
                        "is_error": False,
                        "num_turns": 4,
                        "duration_ms": 1234,
                        "result": "All done",
                        "session_id": "sess-123",
                    }
                ),
            ]
            log_file.write_text("\n".join(lines), encoding="utf-8")
            parsed = parse_stream_log(log_file)
            self.assertEqual(parsed["session_id"], "sess-123")
            self.assertEqual(parsed["last_tool"], "Read")
            self.assertEqual(parsed["num_turns"], 4)
            self.assertEqual(parsed["duration_ms"], 1234)
            self.assertEqual(parsed["summary"], "All done")
            self.assertFalse(parsed["is_error"])

    def test_selective_mcp_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cj = Path(tmp) / ".claude.json"
            cj.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "strata-x99": {"command": "python"},
                            "heavy-browser": {"command": "node"},
                            "unused-db": {"command": "npx"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            out = Path(tmp) / "filtered.mcp.json"
            write_filtered_mcp_config(["strata-x99"], out, claude_json_path=cj)
            result = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(list(result["mcpServers"].keys()), ["strata-x99"])

            with self.assertRaises(ValueError):
                write_filtered_mcp_config(["nonexistent"], out, claude_json_path=cj)

    def test_mcp_allowed_tools_auto_added(self) -> None:
        rec = TaskRecord(
            task_id="t_blender",
            workspace="C:/tmp/proj",
            prompt="render cube",
            mcp_servers=["blender"],
            mcp_config_path="C:/tmp/t_blender.mcp.json",
        )
        cmd = build_claude_command(rec, "render cube")
        allowed_idx = cmd.index("--allowedTools") + 1
        self.assertIn("mcp__blender__*", cmd[allowed_idx])
        self.assertIn("--strict-mcp-config", cmd)
        self.assertIn("--mcp-config", cmd)

    def test_watchdog_thinking_circuit_breaker_and_completion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = TaskStore(tmp)
            ws = Path(tmp) / "ws"
            ws.mkdir()

            log_ok = Path(tmp) / "ok.jsonl"
            log_ok.write_text("", encoding="utf-8")
            rec_ok = TaskRecord(task_id="t_ok", workspace=str(ws), prompt="p", log_path=str(log_ok))
            rec_ok.transition_to(TaskStatus.RUNNING)
            rec_ok.transition_to(TaskStatus.AWAITING_REVIEW)
            store.save(rec_ok)

            res_ok = watch_task("t_ok", poll_interval=0.05, data_dir=tmp)
            self.assertFalse(res_ok["tripped"])
            self.assertEqual(res_ok["watch_reason"], "status_reached")

            log_think = Path(tmp) / "think.jsonl"
            log_think.write_text(
                "\n".join([
                    json.dumps({"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 3500}),
                ]),
                encoding="utf-8",
            )
            rec_think = TaskRecord(task_id="t_think", workspace=str(ws), prompt="p", log_path=str(log_think))
            rec_think.transition_to(TaskStatus.RUNNING)
            store.acquire_project_lock(str(ws), "t_think")
            store.save(rec_think)

            res_trip = watch_task(
                "t_think",
                poll_interval=0.05,
                max_think_tokens=3000,
                llm_timeout_sec=0,
                tool_timeout_sec=0,
                max_wall_sec=0,
                auto_cancel=True,
                data_dir=tmp,
            )
            self.assertTrue(res_trip["tripped"])
            self.assertEqual(res_trip["watch_reason"], "thinking_circuit_breaker")
            self.assertEqual(res_trip["thinking_tokens"], 3500)
            self.assertEqual(store.load("t_think").status, TaskStatus.CANCELLED.value)

            log_retry = Path(tmp) / "retry.jsonl"
            log_retry.write_text(
                "\n".join([
                    json.dumps({"type": "system", "subtype": "api_retry"}),
                    json.dumps({"type": "system", "subtype": "api_retry"}),
                    json.dumps({"type": "system", "subtype": "api_retry"}),
                ]),
                encoding="utf-8",
            )
            rec_retry = TaskRecord(task_id="t_retry", workspace=str(ws), prompt="p", log_path=str(log_retry))
            rec_retry.transition_to(TaskStatus.RUNNING)
            store.acquire_project_lock(str(ws), "t_retry")
            store.save(rec_retry)

            res_retry = watch_task(
                "t_retry",
                poll_interval=0.05,
                max_api_retries=3,
                auto_cancel=False,
                data_dir=tmp,
            )
            self.assertTrue(res_retry["tripped"])
            self.assertEqual(res_retry["watch_reason"], "api_retry_circuit_breaker")
            self.assertEqual(res_retry["phase"], "api_retry")
            self.assertFalse(res_retry["cancelled"])
            store.release_project_lock(str(ws), "t_retry")

            log_tool = Path(tmp) / "tool.jsonl"
            log_tool.write_text(
                json.dumps({
                    "type": "assistant",
                    "message": {"content": [{"type": "tool_use", "name": "mcp__blender__execute_blender_code"}]},
                }),
                encoding="utf-8",
            )
            self.assertEqual(parse_stream_log(log_tool)["phase"], "tool_executing")

    def test_verify_cmd_gate(self) -> None:
        from agent_collab._worker import _run_verify_cmd

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ok, detail = _run_verify_cmd("python -c \"print('ok')\"", ws)
            self.assertTrue(ok)
            self.assertEqual(detail, "")

            ok_fail, detail_fail = _run_verify_cmd("python -c \"import sys; sys.exit(2)\"", ws)
            self.assertFalse(ok_fail)
            self.assertIn("2", detail_fail)


if __name__ == "__main__":
    unittest.main()
