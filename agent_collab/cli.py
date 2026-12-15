"""CLI entrypoint for the agent_collab Task Bridge."""

from __future__ import annotations

import argparse
import json
import sys

from .runner import (
    approve_task,
    cancel_task,
    get_task_result,
    get_task_status,
    request_revision,
    submit_task,
)
from .store import TaskStore


def _print_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent_collab",
        description="Lightweight Python Task Bridge for Antigravity + Claude Code CLI",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Override task store data directory",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sub = sub.add_parser("submit", help="Submit a new task asynchronously")
    p_sub.add_argument("--workspace", required=True, help="Target project directory")
    p_sub.add_argument("--prompt", required=True, help="Task instructions for Claude CLI")
    p_sub.add_argument("--worktree", action="store_true", help="Isolate in a git worktree")
    p_sub.add_argument("--max-revisions", type=int, default=3)
    p_sub.add_argument("--max-turns", type=int, default=20)
    p_sub.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    p_sub.add_argument(
        "--full-cli",
        action="store_true",
        help="Include global MCP servers and skills (disables lean mode)",
    )
    p_sub.add_argument(
        "--mcp-servers",
        default="",
        help="Comma-separated MCP server names to keep in lean mode (e.g. strata-x99,postgres)",
    )
    p_sub.add_argument("--allowed-tools", default="Read,Edit,Write,Bash,Glob,Grep")
    p_sub.add_argument("--permission-mode", default="acceptEdits")
    p_sub.add_argument(
        "--verify-cmd",
        default=None,
        help="Optional local verification command run after claude exits 0; failure marks task failed",
    )

    p_stat = sub.add_parser("status", help="Get live status of a task")
    p_stat.add_argument("task_id")

    p_res = sub.add_parser("result", help="Get full result and handoff summary")
    p_res.add_argument("task_id")

    p_rev = sub.add_parser("revise", help="Reject review and resume task with feedback")
    p_rev.add_argument("task_id")
    p_rev.add_argument("--feedback", required=True)

    p_app = sub.add_parser("approve", help="Approve review and mark task completed")
    p_app.add_argument("task_id")
    p_app.add_argument("--note", default="Approved after review.")

    p_can = sub.add_parser("cancel", help="Cancel a running or awaiting_review task")
    p_can.add_argument("task_id")

    sub.add_parser("list", help="List all recorded tasks")

    p_mcps = sub.add_parser("list-mcps", help="List available MCP servers for selective loading")
    p_mcps.add_argument("--workspace", default=None, help="Optional workspace path for .mcp.json")

    p_ui = sub.add_parser("ui", help="Start local web progress dashboard")
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=15780)
    p_ui.add_argument("--no-browser", action="store_true")

    p_wait = sub.add_parser("wait", help="Zero-token local watchdog with state-aware circuit breakers")
    p_wait.add_argument("task_id")
    p_wait.add_argument("--poll-interval", type=float, default=5.0)
    p_wait.add_argument("--max-think-tokens", type=int, default=3000, help="0 to disable")
    p_wait.add_argument("--llm-timeout", type=float, default=180.0, help="Idle timeout while LLM is thinking/waiting")
    p_wait.add_argument("--tool-timeout", type=float, default=600.0, help="Idle timeout while external tool is executing")
    p_wait.add_argument("--max-wall-sec", type=float, default=1200.0, help="Hard wall-clock cap in seconds")
    p_wait.add_argument("--max-api-retries", type=int, default=3, help="Trip on N consecutive api_retry events")
    p_wait.add_argument("--no-cancel", action="store_true", help="Report trip without cancelling task")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "submit":
        mcp_list = [s.strip() for s in args.mcp_servers.split(",") if s.strip()]
        rec = submit_task(
            workspace=args.workspace,
            prompt=args.prompt,
            use_worktree=args.worktree,
            max_revisions=args.max_revisions,
            max_turns=args.max_turns,
            effort=args.effort,
            lean=not args.full_cli,
            mcp_servers=mcp_list,
            allowed_tools=args.allowed_tools,
            permission_mode=args.permission_mode,
            verify_cmd=args.verify_cmd,
            data_dir=args.data_dir,
        )
        _print_json(rec.to_dict())
        return 0

    if args.command == "status":
        _print_json(get_task_status(args.task_id, data_dir=args.data_dir))
        return 0

    if args.command == "result":
        _print_json(get_task_result(args.task_id, data_dir=args.data_dir))
        return 0

    if args.command == "revise":
        rec = request_revision(args.task_id, args.feedback, data_dir=args.data_dir)
        _print_json(rec.to_dict())
        return 0

    if args.command == "approve":
        rec = approve_task(args.task_id, note=args.note, data_dir=args.data_dir)
        _print_json(rec.to_dict())
        return 0

    if args.command == "cancel":
        rec = cancel_task(args.task_id, data_dir=args.data_dir)
        _print_json(rec.to_dict())
        return 0

    if args.command == "list":
        store = TaskStore(args.data_dir)
        rows = [
            {
                "task_id": r.task_id,
                "status": r.status,
                "revision_round": r.revision_round,
                "workspace": r.workspace,
                "updated_at": r.updated_at,
            }
            for r in store.list_tasks()
        ]
        _print_json(rows)
        return 0

    if args.command == "list-mcps":
        from pathlib import Path
        from .mcp_filter import discover_mcp_servers

        ws = Path(args.workspace) if args.workspace else None
        servers = discover_mcp_servers(workspace=ws)
        _print_json({"available_mcp_servers": sorted(servers.keys())})
        return 0

    if args.command == "ui":
        from .dashboard import serve_dashboard

        serve_dashboard(
            host=args.host,
            port=args.port,
            data_dir=args.data_dir,
            open_browser=not args.no_browser,
        )
        return 0

    if args.command == "wait":
        from .watchdog import watch_task

        result = watch_task(
            args.task_id,
            poll_interval=args.poll_interval,
            max_think_tokens=args.max_think_tokens,
            llm_timeout_sec=args.llm_timeout,
            tool_timeout_sec=args.tool_timeout,
            max_wall_sec=args.max_wall_sec,
            max_api_retries=args.max_api_retries,
            auto_cancel=not args.no_cancel,
            data_dir=args.data_dir,
        )
        _print_json(result)
        return 2 if result.get("tripped") else 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
