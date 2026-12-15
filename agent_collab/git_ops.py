"""Git branch/worktree isolation and diff inspection helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def find_git_exe() -> str | None:
    """Locate git executable from PATH or common Windows install paths."""
    found = shutil.which("git")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files\Git\cmd\git.exe"),
        Path(r"C:\Program Files\Git\bin\git.exe"),
        Path(r"C:\Program Files (x86)\Git\cmd\git.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    return None


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    git_exe = find_git_exe()
    if not git_exe:
        return subprocess.CompletedProcess(
            args=["git", *args],
            returncode=127,
            stdout="",
            stderr="git executable not found",
        )
    return subprocess.run(
        [git_exe, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def is_git_repo(workspace: Path) -> bool:
    """Return True if workspace is inside a git repository."""
    res = _run_git(workspace, ["rev-parse", "--is-inside-work-tree"])
    return res.returncode == 0 and res.stdout.strip() == "true"


def create_task_worktree(workspace: Path, task_id: str) -> tuple[Path, str]:
    """Create an isolated git worktree and branch for a task."""
    branch_name = f"collab/{task_id}"
    wt_root = workspace / ".collab_worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    wt_path = wt_root / task_id
    if wt_path.exists():
        return wt_path, branch_name
    res = _run_git(workspace, ["worktree", "add", "-b", branch_name, str(wt_path)])
    if res.returncode != 0:
        raise RuntimeError(f"Failed to create git worktree: {res.stderr.strip()}")
    return wt_path, branch_name


def get_changed_files(workdir: Path) -> list[str]:
    """Return modified/untracked files in workdir if it is a git repo, else empty list."""
    if not is_git_repo(workdir):
        return []
    res = _run_git(workdir, ["status", "--porcelain"])
    if res.returncode != 0:
        return []
    files: list[str] = []
    for line in res.stdout.splitlines():
        if len(line) >= 4:
            files.append(line[3:].strip())
    return files
