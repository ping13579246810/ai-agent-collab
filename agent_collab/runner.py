"""Task submission, revision, approval, and cancellation operations."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from .git_ops import create_task_worktree, is_git_repo
from .log_parser import parse_stream_log
from .mcp_filter import write_filtered_mcp_config
from .models import TaskRecord, TaskStatus, utc_now_iso
from .store import TaskStore, check_revision_gate

def _find_local_claude_exe() -> Path | None:
    """Search standard Windows Claude-3p local install directory if not on PATH."""
    base = Path.home() / "AppData" / "Local" / "Claude-3p" / "claude-code"
    if not base.exists():
        return None
    matches = sorted(base.glob("*/*/claude.exe"), reverse=True)
    return matches[0] if matches else None


def find_claude_exe() -> str:
    """Locate claude.exe from env, PATH, or standard local installation path."""
    env_path = os.environ.get("CLAUDE_EXE")
    if env_path and Path(env_path).exists():
        return env_path
    which = shutil.which("claude")
    if which:
        return which
    local_exe = _find_local_claude_exe()
    if local_exe and local_exe.exists():
        return str(local_exe)
    raise FileNotFoundError("Cannot locate claude.exe. Set CLAUDE_EXE env var.")


def build_claude_command(record: TaskRecord, prompt: str) -> list[str]:
    """Build the claude.exe CLI argument list."""
    allowed = record.allowed_tools
    if record.mcp_servers:
        mcp_wildcards = [f"mcp__{name}__*" for name in record.mcp_servers]
        allowed = ",".join([allowed, *mcp_wildcards])

    cmd = [
        find_claude_exe(),
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        record.permission_mode,
        "--allowedTools",
        allowed,
        "--max-turns",
        str(record.max_turns),
        "--effort",
        record.effort,
    ]
    if record.lean:
        cmd.extend(["--strict-mcp-config", "--disable-slash-commands"])
        if record.mcp_config_path:
            cmd.extend(["--mcp-config", record.mcp_config_path])
    if record.session_id and record.revision_round > 0:
        cmd.extend(["--resume", record.session_id])
    return cmd


def _spawn_worker(
    store: TaskStore,
    record: TaskRecord,
    prompt_override: str | None = None,
) -> int:
    """Launch _worker.py in a detached background process and return worker PID."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    worker_exe = str(pythonw) if sys.platform == "win32" and pythonw.exists() else sys.executable

    data_arg = str(store.data_dir)
    cmd = [worker_exe, "-m", "agent_collab._worker", record.task_id, data_arg]
    if prompt_override is not None:
        prompt_tmp = store.tasks_dir / f"{record.task_id}.rev_prompt.txt"
        prompt_tmp.write_text(prompt_override, encoding="utf-8")
        cmd.append(str(prompt_tmp))

    package_root = str(Path(__file__).resolve().parent.parent)

    if sys.platform == "win32":
        cmdline = subprocess.list2cmdline(cmd)
        ps_script = (
            "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
            f"-Arguments @{{CommandLine={cmdline!r}; CurrentDirectory={package_root!r}}}; "
            "if ($r.ReturnValue -ne 0) { exit 1 }; Write-Output $r.ProcessId"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            check=True,
        )
        return int(res.stdout.strip().splitlines()[-1])

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{package_root}{os.pathsep}{existing_pp}" if existing_pp else package_root
    proc = subprocess.Popen(
        cmd,
        cwd=package_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )
    return proc.pid


def submit_task(
    workspace: str,
    prompt: str,
    *,
    use_worktree: bool = False,
    max_revisions: int = 3,
    max_turns: int = 20,
    effort: str = "low",
    lean: bool = True,
    mcp_servers: list[str] | None = None,
    allowed_tools: str = "Read,Edit,Write,Bash,Glob,Grep",
    permission_mode: str = "acceptEdits",
    verify_cmd: str | None = None,
    data_dir: Path | str | None = None,
) -> TaskRecord:
    """Create a task, acquire project lock, and start Claude Code CLI asynchronously."""
    ws_path = Path(workspace).resolve()
    if not ws_path.exists():
        raise FileNotFoundError(f"Workspace does not exist: {ws_path}")

    store = TaskStore(data_dir)
    task_id = f"task_{uuid.uuid4().hex[:10]}"
    store.acquire_project_lock(str(ws_path), task_id)

    wt_path: str | None = None
    branch_name: str | None = None
    if use_worktree:
        if not is_git_repo(ws_path):
            store.release_project_lock(str(ws_path), task_id)
            raise ValueError(f"use_worktree=True requires a git repo: {ws_path}")
        wt, br = create_task_worktree(ws_path, task_id)
        wt_path = str(wt)
        branch_name = br

    selected_mcps = [s.strip() for s in (mcp_servers or []) if s.strip()]
    mcp_cfg_path: str | None = None
    if selected_mcps and lean:
        cfg_file = store.tasks_dir / f"{task_id}.mcp.json"
        write_filtered_mcp_config(selected_mcps, cfg_file, workspace=ws_path)
        mcp_cfg_path = str(cfg_file)

    record = TaskRecord(
        task_id=task_id,
        workspace=str(ws_path),
        prompt=prompt,
        use_worktree=use_worktree,
        worktree_path=wt_path,
        branch_name=branch_name,
        max_revisions=max_revisions,
        max_turns=max_turns,
        effort=effort,
        lean=lean,
        mcp_servers=selected_mcps,
        mcp_config_path=mcp_cfg_path,
        allowed_tools=allowed_tools,
        permission_mode=permission_mode,
        verify_cmd=verify_cmd,
        log_path=str(store.log_path(task_id)),
    )
    record.transition_to(TaskStatus.RUNNING)
    store.save(record)

    worker_pid = _spawn_worker(store, record)
    record.worker_pid = worker_pid
    store.save(record)
    return record


def _is_pid_alive(pid: int | None) -> bool:
    """Return True if a process with the given PID appears to be running."""
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _reconcile_if_finished(store: TaskStore, record: TaskRecord) -> TaskRecord:
    """Reconcile stale running state if worker/claude already exited."""
    if record.status != TaskStatus.RUNNING.value:
        return record
    if _is_pid_alive(record.pid) or _is_pid_alive(record.worker_pid):
        return record

    parsed = parse_stream_log(Path(record.log_path))
    if parsed["session_id"]:
        record.session_id = parsed["session_id"]
    if parsed["summary"]:
        record.summary = parsed["summary"]
    if parsed["num_turns"] is not None:
        record.num_turns = parsed["num_turns"]
    if parsed["duration_ms"] is not None:
        record.duration_ms = parsed["duration_ms"]

    record.pid = None
    record.worker_pid = None
    if parsed["last_event"] and parsed["last_event"].startswith("result") and not parsed["is_error"]:
        record.exit_code = 0
        record.transition_to(TaskStatus.AWAITING_REVIEW)
    elif parsed["line_count"] > 0:
        record.transition_to(TaskStatus.FAILED)
        record.error_message = record.error_message or "Worker exited before updating state."
    store.save(record)
    store.release_project_lock(record.workspace, record.task_id)
    return record


def get_task_status(task_id: str, *, data_dir: Path | str | None = None) -> dict:
    """Return task status enriched with live JSONL log progress."""
    store = TaskStore(data_dir)
    record = _reconcile_if_finished(store, store.load(task_id))
    parsed = parse_stream_log(Path(record.log_path))
    return {
        "task_id": record.task_id,
        "status": record.status,
        "revision_round": record.revision_round,
        "max_revisions": record.max_revisions,
        "session_id": record.session_id or parsed["session_id"],
        "pid": record.pid,
        "last_tool": parsed["last_tool"],
        "last_event": parsed["last_event"],
        "log_lines": parsed["line_count"],
        "updated_at": record.updated_at,
    }


def get_task_result(task_id: str, *, data_dir: Path | str | None = None) -> dict:
    """Return full task result and handoff summary for Antigravity review."""
    store = TaskStore(data_dir)
    record = _reconcile_if_finished(store, store.load(task_id))
    return record.to_dict()


def request_revision(
    task_id: str,
    feedback: str,
    *,
    data_dir: Path | str | None = None,
) -> TaskRecord:
    """Reject review, enforce Decision Gate, and resume Claude session with feedback."""
    store = TaskStore(data_dir)
    record = store.load(task_id)
    check_revision_gate(record)

    if not record.session_id:
        raise ValueError(f"Task {task_id} has no session_id to resume.")

    store.acquire_project_lock(record.workspace, task_id)
    record.transition_to(TaskStatus.REVISION_REQUESTED)
    record.revision_round += 1
    record.review_history.append(
        {
            "round": record.revision_round,
            "decision": "revision_requested",
            "feedback": feedback,
            "timestamp": utc_now_iso(),
        }
    )
    store.save(record)

    revision_prompt = (
        f"[Review Feedback - Round {record.revision_round}/{record.max_revisions}]\n"
        f"{feedback}\n\n"
        "Please fix the issues above, run relevant tests, and summarize your changes."
    )
    record.transition_to(TaskStatus.RUNNING)
    store.save(record)

    worker_pid = _spawn_worker(store, record, prompt_override=revision_prompt)
    record.worker_pid = worker_pid
    store.save(record)
    return record


def approve_task(
    task_id: str,
    note: str = "Approved after review.",
    *,
    data_dir: Path | str | None = None,
) -> TaskRecord:
    """Mark an awaiting_review task as completed."""
    store = TaskStore(data_dir)
    record = store.load(task_id)
    record.review_history.append(
        {
            "round": record.revision_round,
            "decision": "approved",
            "note": note,
            "timestamp": utc_now_iso(),
        }
    )
    record.transition_to(TaskStatus.COMPLETED)
    store.save(record)
    store.release_project_lock(record.workspace, task_id)
    return record


def cancel_task(task_id: str, *, data_dir: Path | str | None = None) -> TaskRecord:
    """Terminate any running process for task_id and mark it cancelled."""
    store = TaskStore(data_dir)
    record = store.load(task_id)
    for pid in (record.pid, record.worker_pid):
        if pid:
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/PID", str(pid), "/T", "/F"],
                        capture_output=True,
                        check=False,
                    )
                else:
                    os.kill(pid, 15)
            except OSError:
                pass
    record.pid = None
    record.worker_pid = None
    record.transition_to(TaskStatus.CANCELLED)
    store.save(record)
    store.release_project_lock(record.workspace, task_id)
    return record
