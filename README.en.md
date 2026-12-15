# AI Agent Collab (`ai-agent-collab`)

> [繁體中文](README.md) | **English**

### Author's Note (Why This Exists)

After hands-on testing and debugging, I built this lightweight **AI Agent collaboration bridge**. By pairing subagents with a local Python reporting/watchdog mechanism, it prevents the cloud lead model in your main conversation from repeatedly waking up to poll for worker updates or idle failures—saving massive context-stacking token costs. It is battle-tested and ready for real daily tasks.

- **Core Idea**: Brand-neutral by design (in our reference setup, cloud **Antigravity** acts as the lead architect & reviewer), dispatching heavy lifting to local **Agent** workers (e.g., **Claude Code CLI** routed to a local LLM) to dramatically cut cloud token usage.
- **Local "Unlimited Tokens" Stack (Reference Setup)**: Route Claude Code CLI via **[CC Switch](https://github.com/farion1231/cc-switch)** ([ccswitch.io](https://ccswitch.io)) + **[Strata](https://github.com/Niko1221/Strata)** to local models like `Qwen 3.8 Flash Next 120B` or `Qwen 4: 35B A3B`, running on home electricity with zero cloud API fees!

---

A **brand-neutral, zero-dependency, lightweight AI Agent collaboration bridge**:
Any lead orchestrator (**Antigravity, Cursor, Windsurf, automation scripts, or human developers**) can break down tasks, dispatch asynchronously, and review results via a clean CLI, while delegating local file I/O, terminal execution, builds, and tests to a local executor (**Claude Code CLI**).

> **Key Features**:
> - **Brand-Neutral Orchestration**: Pure CLI interface with zero proprietary IDE or cloud API lock-in.
> - **Zero External Dependencies**: Built 100% on the Python 3.10+ standard library.
> - **7-Stage State Machine & Resume**: `queued → running → awaiting_review → revision_requested → completed / failed / cancelled`, preserving `session_id` for `--resume` revisions (including resuming from `failed`).
> - **Deterministic Local Gate (`--verify-cmd`)**: Automatically runs local tests or file checks after execution; failures are marked `failed` before reaching review.
> - **Lean CLI & Selective MCP**: Uses `--lean` (`--strict-mcp-config --disable-slash-commands`) and `--effort low` by default to cut ~20k tokens of prompt overhead, while `--mcp-servers` loads only the MCPs needed for the task.
> - **Zero-Token Local Watchdog (`wait`)**: Polls task state locally with state-aware dual timeouts (`llm_thinking` vs. `tool_executing`), thinking-token caps, and API-retry circuit breakers (`--no-cancel` supported).
> - **Worktree Isolation & Web Dashboard**: Built-in Git worktree isolation, workspace mutex locks, and a dark-mode live UI (`python -m agent_collab ui` at `http://127.0.0.1:15780/`).

---

## Why Not Just Call `claude -p` Directly?

Without a bridge, letting a cloud orchestrator invoke a local CLI directly quickly runs into **5 real-world bottlenecks**:

| Bottleneck | Calling `claude -p` Directly | Using `ai-agent-collab` |
| :--- | :--- | :--- |
| **1. Timeouts & Cloud Token Burn** | Long tasks time out; polling repeatedly wakes the cloud model and re-bills the full context | **Async dispatch + zero-token local `wait` Watchdog** |
| **2. No Context-Preserving Revisions** | Every retry starts from scratch like an amnesiac new hire | Saves `session_id` for **`revise --resume`** (even after `failed`) |
| **3. Local Models Stall or Loop** | Infinite `<think>` loops or repeated `api_retry` calls burn time undetected | **State-aware dual timeouts** + **thinking/retry circuit breakers** |
| **4. Missing Automated QC** | Local models claim "done" while tests fail, forcing the cloud LLM to debug | **`--verify-cmd` local gate** blocks broken output before cloud review |
| **5. Bloated Global MCP Prompts** | Every cold start injects ~20k tokens of unused MCP/skill schemas | **`--lean` + `--effort low`** by default, plus **`--mcp-servers`** filtering |

---

## 1. Architecture & Task Lifecycle

![AI Agent Collab Architecture](assets/architecture.svg)

![7-Stage State Machine & Local Gate](assets/workflow_states.svg)

---

## 2. Repository Structure

```text
ai-agent-collab/
├── pyproject.toml           # Package metadata (pure stdlib, zero external dependencies)
├── README.md                # Traditional Chinese documentation
├── README.en.md             # English documentation (this file)
├── LICENSE                  # MIT License
├── .gitignore               # Excludes local data/ task state, logs, and __pycache__/
├── assets/
│   ├── architecture.svg     # System architecture vector diagram
│   └── workflow_states.svg  # 7-stage state machine & --verify-cmd gate diagram
├── agent_collab/
│   ├── __init__.py          # Package entry
│   ├── __main__.py          # Enables python -m agent_collab
│   ├── cli.py               # CLI parser (submit / wait / status / result / revise / approve / cancel / list / list-mcps / ui)
│   ├── models.py            # 7-stage state machine (TaskStatus), transition rules, and TaskRecord
│   ├── store.py             # JSON persistence, workspace mutex lock, and revision Decision Gate
│   ├── runner.py            # Async dispatch, --resume, --verify-cmd gate, and claude.exe discovery
│   ├── _worker.py           # Windowless background worker executing claude.exe & --verify-cmd
│   ├── watchdog.py          # Zero-token local state-aware Watchdog & circuit breakers
│   ├── log_parser.py        # Real-time Claude stream-json log parser
│   ├── mcp_filter.py        # Selective MCP server filtering (--mcp-servers)
│   ├── git_ops.py           # Git worktree creation & branch isolation helpers
│   └── dashboard.py         # Built-in dark-mode Web progress dashboard (127.0.0.1:15780)
└── tests/
    └── test_bridge.py       # 8 core unit tests (state machine, locks, Watchdog, MCP filter, --verify-cmd)
```

---

## 3. Core Requirements vs. Optional External Tools

> **Important Distinction**: `ai-agent-collab` itself only requires the first two items below. Everything else is an **optional external tool** (not part of this project) depending on your workflow.

### Core Requirements
1. **Python 3.10+** (3.12+ recommended; on Windows, `pythonw.exe` enables windowless background execution).
2. **Claude Code CLI** (`claude.exe`): Local execution agent. If not on `PATH`, set the `CLAUDE_EXE` environment variable.

### Optional External Tools
1. **CC Switch (Optional API Router / Switcher)**:
   - **What is it?** An independent, open-source cross-platform desktop assistant for switching API providers and endpoints for CLI coding tools like Claude Code and Codex (Official Repo: [farion1231/cc-switch](https://github.com/farion1231/cc-switch) | Website: [ccswitch.io](https://ccswitch.io)).
   - **Is it required? No.** If you use an official Claude account or configure `ANTHROPIC_BASE_URL` directly in `~/.claude/settings.json`, you do not need CC Switch. It is only recommended if you want one-click switching between local inference servers (e.g., Strata / Ollama) and cloud APIs.
   - **Windows Tip**: If CC Switch fails to open with `failed to create webview (HRESULT 0x80070002)`, reinstall Microsoft Edge WebView2 Runtime and restart it.
2. **`uv` / `uvx` (Optional)**:
   - **`ai-agent-collab` does NOT require `uv`.** It uses only the Python standard library and runs directly via `python -m agent_collab ...`.
   - You only need `uv` if you attach external MCP servers launched via `uvx` (such as `uvx mcp-for-blender`) or prefer managing virtual environments with `uv`.
3. **Git for Windows (Optional)**: Only required when using `--worktree` branch isolation.

### Tip: Enabling Plugins & Configuring MCP in Antigravity (Reference Setup)

If you use **Antigravity** as your lead orchestrator and want it to connect directly to external MCP servers (e.g., to inspect a local inference server or control Blender), follow these steps (**all values below are sanitized placeholders**):

1. **Enable Software Engineering Mode**:
   - In Antigravity's left sidebar, open **Settings → General → select "Software Engineering"** so the **Plugins** icon becomes visible in the sidebar.
2. **Restart / Manage Installed MCP Servers**:
   - Open **Plugins** → top tab **Extensions & Customizations** → right filter **Installed**. After editing your MCP config, click **Restart** on the target MCP server so changes take effect.
3. **Antigravity MCP Config Path & Sanitized Example**:
   - Windows path: `%USERPROFILE%\.gemini\antigravity\mcp_config.json` (macOS / Linux: `~/.gemini/antigravity/mcp_config.json`)
   - Example `mcpServers` configuration:
     ```json
     {
       "mcpServers": {
         "your-local-mcp": {
           "command": "uvx",
           "args": ["your-mcp-package"],
           "env": {
             "API_BASE_URL": "http://127.0.0.1:8080/v1",
             "API_KEY": "YOUR_API_KEY_HERE"
           }
         }
       }
     }
     ```
   - > **Note**: Running `agent_collab` CLI tasks via `Claude Code CLI` does **not** require Antigravity to install extra MCPs; this setup is only needed when the orchestrator itself needs direct MCP access.

---

## 4. Quick Start & Common Commands

```powershell
# 1. Clone and run all 8/8 unit tests
git clone https://github.com/ping13579246810/ai-agent-collab.git
cd ai-agent-collab
python -m unittest discover -s tests -v

# (Optional) Register global CLI command `agent-collab`
pip install -e . --no-build-isolation
```

### Typical Dispatch & Review Loop

```powershell
# 1. Submit an async task (defaults to --lean + --effort low, with local --verify-cmd gate)
python -m agent_collab submit `
  --workspace "/path/to/your_project" `
  --effort low `
  --verify-cmd "python -m unittest" `
  --prompt "Keep reasoning very brief. Implement feature X and add unit tests."

# 1b. Attach specific MCP servers only when needed
python -m agent_collab list-mcps --workspace "/path/to/your_project"
python -m agent_collab submit --workspace "/path/to/your_project" --mcp-servers blender --prompt "..."

# 2. Monitor locally with zero cloud tokens
python -m agent_collab wait <task_id> --max-think-tokens 3000 --llm-timeout 180 --tool-timeout 600 --no-cancel

# 3. Check status or full handoff result
python -m agent_collab status <task_id>
python -m agent_collab result <task_id>

# 4. Reject review (or resume after failed) keeping the same session_id
python -m agent_collab revise <task_id> --feedback "Add edge-case handling and docstrings"

# 5. Approve and complete
python -m agent_collab approve <task_id> --note "Verified"

# 6. Launch live Web progress dashboard (http://127.0.0.1:15780/)
python -m agent_collab ui
```

---

## 5. AI-Friendly Deployment Checklist

If you share this repository with an AI assistant (Antigravity, Cursor, Windsurf, Claude Code, etc.) to set it up for you, have it verify these 4 steps:

1. **Environment & Tests**: Run `python --version` (>= 3.10) and `python -m unittest discover -s tests -v` (verify 8/8 pass).
2. **Executor Path**: Check `where claude` (Windows) or `which claude` (macOS/Linux); if missing from `PATH`, set `CLAUDE_EXE`.
3. **Model Endpoint**: Verify Claude Code CLI is authenticated or routed via CC Switch / `~/.claude/settings.json`.
4. **Minimal Loop (Gate 1)**: Create a tiny `calc.py` in an empty folder, run `submit` with `--verify-cmd "python -m unittest"`, and monitor with `wait <task_id>`.

---

## 6. Roadmap

- [x] 7-stage state machine, workspace mutex lock, Git worktree isolation
- [x] `--lean` mode and `--mcp-servers` selective MCP loading
- [x] Zero-token local Watchdog (`wait`) and dark-mode Web dashboard (`ui`)
- [x] `failed → revision_requested` resume and `--verify-cmd` local verification gate
- [ ] `needs_input` two-way question inbox (pause when local agent needs clarification, `--resume` after reply)
- [ ] Structured handoff summary contract and role Profile presets
