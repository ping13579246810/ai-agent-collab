"""Background worker that executes claude.exe and updates TaskRecord on exit."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .git_ops import get_changed_files
from .log_parser import parse_stream_log
from .models import TaskStatus
from .runner import build_claude_command
from .store import TaskStore


def _run_verify_cmd(verify_cmd: str, workdir: Path) -> tuple[bool, str]:
    """Run deterministic local verification command; return (passed, detail)."""
    try:
        res = subprocess.run(
            verify_cmd,
            shell=True,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except Exception as exc:
        return False, str(exc)
    if res.returncode == 0:
        return True, ""
    detail = (res.stderr or res.stdout or f"exit code {res.returncode}").strip()
    return False, detail[:400]


def run_worker(task_id: str, prompt_override: str | None = None, data_dir: str | None = None) -> int:
    """Execute claude.exe for task_id, stream output to JSONL, and update state."""
    store = TaskStore(data_dir)
    record = store.load(task_id)

    workdir = Path(record.worktree_path or record.workspace)
    log_file = Path(record.log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    active_prompt = prompt_override if prompt_override is not None else record.prompt
    cmd = build_claude_command(record, active_prompt)

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW

    mode = "a" if record.revision_round > 0 and log_file.exists() else "w"
    try:
        with log_file.open(mode, encoding="utf-8", errors="replace") as fh:
            if mode == "a":
                fh.write(f'\n{{"type":"bridge","subtype":"revision_start","revision_round":{record.revision_round}}}\n')
                fh.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(workdir),
                stdin=subprocess.DEVNULL,
                stdout=fh,
                stderr=subprocess.STDOUT,
                env=env,
                creationflags=creationflags,
            )
            record.pid = proc.pid
            store.save(record)
            exit_code = proc.wait()
    except Exception as exc:
        record = store.load(task_id)
        record.error_message = str(exc)
        if record.status == TaskStatus.RUNNING.value:
            record.transition_to(TaskStatus.FAILED)
        store.save(record)
        store.release_project_lock(record.workspace, task_id)
        return 1

    record = store.load(task_id)
    record.exit_code = exit_code
    record.pid = None
    record.worker_pid = None

    parsed = parse_stream_log(log_file)
    if parsed["session_id"]:
        record.session_id = parsed["session_id"]
    if parsed["summary"]:
        record.summary = parsed["summary"]
    if parsed["num_turns"] is not None:
        record.num_turns = parsed["num_turns"]
    if parsed["duration_ms"] is not None:
        record.duration_ms = parsed["duration_ms"]

    record.changed_files = get_changed_files(workdir)

    if record.status == TaskStatus.CANCELLED.value:
        store.save(record)
        store.release_project_lock(record.workspace, task_id)
        return exit_code

    if exit_code == 0 and not parsed["is_error"]:
        if record.verify_cmd:
            ok, detail = _run_verify_cmd(record.verify_cmd, workdir)
            if ok:
                record.transition_to(TaskStatus.AWAITING_REVIEW)
                record.error_message = None
            else:
                record.transition_to(TaskStatus.FAILED)
                record.error_message = f"verify_cmd failed: {detail}"
                exit_code = 1
        else:
            record.transition_to(TaskStatus.AWAITING_REVIEW)
            record.error_message = None
    else:
        record.transition_to(TaskStatus.FAILED)
        record.error_message = (
            f"claude exited with code {exit_code}, is_error={parsed['is_error']}"
        )

    store.save(record)
    store.release_project_lock(record.workspace, task_id)
    return exit_code


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(2)
    task_id = sys.argv[1]
    data_dir = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "-" else None
    prompt_file = sys.argv[3] if len(sys.argv) > 3 else None
    prompt_override = None
    if prompt_file and Path(prompt_file).exists():
        prompt_override = Path(prompt_file).read_text(encoding="utf-8")
        Path(prompt_file).unlink(missing_ok=True)
    sys.exit(run_worker(task_id, prompt_override=prompt_override, data_dir=data_dir))


if __name__ == "__main__":
    main()
