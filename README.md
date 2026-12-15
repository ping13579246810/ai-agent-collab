# AI Agent Collab (`ai-agent-collab`) / 輕量化雙 AI Agent 協作橋接器

> **English** | **繁體中文**

A lightweight, zero-dependency Python task bridge for **Dual-AI-Agent collaboration**: a cloud orchestrator (**Antigravity**) plans, dispatches, and reviews tasks, while a local execution agent (**Claude Code CLI** routed via **CC Switch** + **Strata**, e.g. `Qwen 3.8 Flash Next`) handles file I/O, terminal commands, builds, and tests entirely on your machine.

一個輕量化、零第三方套件依賴的本機 **雙 AI Agent 協作橋接器**：由雲端總管（**Antigravity**）負責需求拆解、非同步派工與最終審查；由本機執行端（**Claude Code CLI** 透過 **CC Switch** 串接 **Strata**，例如 `Qwen 3.8 Flash Next`）負責讀寫檔案、執行終端機指令與測試除錯。

---

## Architecture / 系統架構

```text
[Cloud Orchestrator / 雲端總管] Antigravity
        │  Task breakdown, async dispatch & code review
        ▼
[Task Bridge / 任務橋接層] agent_collab (Pure Python 3.10+, zero external deps)
        │  Background worker, state machine, --verify-cmd gate & zero-token watchdog
        ▼
[Local Executor / 本機執行端] Claude Code CLI (claude.exe -p)
        │  Reads/writes local files & runs tests in target workspace
        ▼
[Model Router & Local LLM / 模型路由與本地推理] CC Switch ──► Strata (e.g., Qwen 3.8 Flash Next)
```

---

## Key Features / 核心特色

- **Zero External Dependencies / 零外部依賴**：Built purely on the Python 3.10+ standard library. 僅使用 Python 3.10+ 標準函式庫。
- **7-Stage State Machine & Resume / 七段狀態機與斷點續跑**：`queued → running → awaiting_review → revision_requested → completed / failed / cancelled`, preserving `session_id` for `--resume` revisions (including resuming from `failed`).
- **Lean CLI & Selective MCP / 輕量化模式與精準掛載**：Uses `--lean` (`--strict-mcp-config --disable-slash-commands`) and `--effort low` by default to cut ~20k tokens of prompt overhead, while `--mcp-servers` loads only the MCPs needed for the current task.
- **Deterministic Local Gate (`--verify-cmd`) / 本地前置驗收閘門**：Automatically runs local checks/tests after execution; failures are marked `failed` before reaching cloud review.
- **Zero-Token Local Watchdog (`wait`) / 本機零 Token 監控**：Polls task state locally with state-aware dual timeouts (`llm_thinking` vs. `tool_executing`), thinking-token caps, and API-retry circuit breakers (`--no-cancel` supported).
- **Worktree Isolation & Web Dashboard / 分支隔離與即時儀表板**：Built-in Git worktree isolation, workspace mutex locks, and a dark-mode live UI (`python -m agent_collab ui` at `http://127.0.0.1:15780/`).

---

## Quick Start / 快速開始

```bash
# 1. Run unit tests / 執行單元測試
python -m unittest discover -s tests -v

# 2. Submit an async task / 非同步派工
python -m agent_collab submit --workspace "/path/to/project" --effort low --verify-cmd "python -m unittest" --prompt "Keep reasoning very brief. Implement feature X and add unit tests."

# 3. Monitor locally with zero cloud tokens / 本機零 Token 監控等待
python -m agent_collab wait <task_id> --no-cancel

# 4. Review, revise, or approve / 審查、退回修正或核准結案
python -m agent_collab revise <task_id> --feedback "Fix edge case in parser"
python -m agent_collab approve <task_id> --note "Verified"

# 5. Launch live web dashboard / 啟動即時進度儀表板
python -m agent_collab ui
```

---

## Setup Notes / 環境設定補充

- **Claude Code CLI**：Ensure `claude.exe` is on `PATH`, or set the `CLAUDE_EXE` environment variable.
- **CC Switch + Local LLM**：In CC Switch (`Claude` tab), configure an `Anthropic`-compatible provider pointing to your local inference server (e.g., Strata at `http://192.168.1.10:47832/v1`) and keep the local proxy listening on `127.0.0.1:15721`.
