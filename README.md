# AI Agent Collab (`ai-agent-collab`)

> **繁體中文**（英文切換版 `README.en.md` 將於中文版定稿後補上）

一個輕量化、零第三方套件依賴的本機 **雙 AI Agent 協作橋接器**：
由雲端總管（**Antigravity** 或其他主控 AI）負責需求拆解、規格制定、非同步派工與最終審查；由本機執行端（**Claude Code CLI** 透過 **CC Switch** 串接 **Strata** 等本地推理服務，例如 `Qwen 3.8 Flash Next`）負責讀寫檔案、執行終端機指令、建置與測試除錯。

> **核心特色**：
> - **零外部依賴**：純 Python 3.10+ 標準函式庫實作，不需安裝任何第三方套件。
> - **檔案全在本機**：內網推理機（如 Strata）只做純推理，所有檔案與測試都在本機工作目錄執行。
> - **7 段狀態機 + 斷點續跑**：`queued → running → awaiting_review → revision_requested → completed / failed / cancelled`，保存 `session_id` 支援 `--resume` 原脈絡退回修正（含 `failed → revision_requested` 續跑）。
> - **前置確定性驗收閘門（`--verify-cmd`）**：執行端結束後於本機自動跑測試或產出檢查，失敗直接攔在 `awaiting_review` 門外並標記 `failed`。
> - **輕量化 CLI 與精準 MCP 掛載**：預設 `--lean`（`--strict-mcp-config --disable-slash-commands`）+ `--effort low` 大幅縮減 ~20k tokens 系統提示，並可用 `--mcp-servers` 只掛載該任務需要的 MCP。
> - **本機零 Token 狀態感知 Watchdog（`wait`）**：區分 `llm_thinking` / `tool_executing` 雙超時，並內建單輪 `<think>` 預算、連續 `api_retry` 熔斷與 `--no-cancel`。
> - **分支隔離與即時 Web 儀表板**：內建 Git worktree 隔離、專案互斥鎖，以及深色模式即時監控介面（`python -m agent_collab ui`，每 2 秒原地更新不跳卷軸）。

---

## 一、系統架構

```text
使用者需求
   │
   ▼
[1. 決策與審查層] Antigravity（雲端總管／總工程師）
   │  • 拆解任務、建立 SPEC、非同步派工
   │  • 實地讀檔與審查結果，不合格則退回修正
   ▼
[2. 任務橋接層] agent_collab（Python 3.10+ 標準庫，零外部依賴）
   │  • 背景啟動 claude.exe -p，立即回傳 task_id（避免同步逾時）
   │  • --verify-cmd 本機驗收閘門 + 零 token Watchdog + Web 即時儀表板
   ▼
[3. 本地執行層] Claude Code CLI（claude.exe -p）
   │  • 在指定本機專案目錄讀檔、建檔、改檔、執行測試
   ▼
[4. 模型路由與推理層] CC Switch（127.0.0.1:15721）──► 內網 Strata（例如 Qwen 3.8 Flash Next）
```

---

## 二、專案結構與模組職責

```text
ai-agent-collab/
├── pyproject.toml           # 套件定義（純標準庫，無外部相依套件）
├── README.md                # 本說明文件
├── LICENSE                  # MIT 授權條款
├── .gitignore               # 排除 data/ 本機任務狀態、日誌與 __pycache__/
├── agent_collab/
│   ├── __init__.py          # 套件進入點
│   ├── __main__.py          # 支援 python -m agent_collab 執行
│   ├── cli.py               # CLI 指令解析（submit / wait / status / result / revise / approve / cancel / list / list-mcps / ui）
│   ├── models.py            # 7 段狀態機（TaskStatus）、狀態轉換規則與 TaskRecord 資料模型
│   ├── store.py             # JSON 任務持久化、專案互斥鎖與最大退回輪數 Decision Gate
│   ├── runner.py            # 非同步派工、--resume 續跑、--verify-cmd 閘門與 claude.exe 自動偵測
│   ├── _worker.py           # 背景無黑視窗執行 worker（執行 claude.exe 與 --verify-cmd）
│   ├── watchdog.py          # 本機零 token 狀態感知 Watchdog（雙超時、思考/重試熔斷）
│   ├── log_parser.py        # Claude stream-json 日誌即時解析器
│   ├── mcp_filter.py        # 依任務精準過濾與掛載指定 MCP（--mcp-servers）
│   ├── git_ops.py           # Git worktree 建立與分支隔離工具
│   └── dashboard.py         # 內建深色模式 Web 進度儀表板（127.0.0.1:15780）
└── tests/
    └── test_bridge.py       # 8 項核心單元測試（狀態機、互斥鎖、Watchdog、MCP 過濾、--verify-cmd）
```

---

## 三、前置需求與工具關聯說明（含 `uv` 說明）

1. **Python 3.10+**（建議 3.12+，Windows 環境建議同時具備 `python.exe` 與 `pythonw.exe` 以便無黑視窗背景執行）。
2. **Claude Code CLI**：確認本機已安裝 `claude.exe`（若不在 `PATH` 中，可設定環境變數 `CLAUDE_EXE` 指向執行檔路徑）。
3. **CC Switch（或相容 Anthropic API 路由）**：
   - 在 CC Switch `Claude` 分頁新增本地推理供應商（例如 `Strata`，API 格式選 `Anthropic`，填入推理位址如 `http://192.168.1.10:47832/v1` 與模型名稱如 `Qwen 3.8 Flash Next`），並開啟本地代理 `127.0.0.1:15721`。
   - **Windows 排錯**：若 CC Switch 系統匣點擊無反應、日誌出現 `failed to create webview (HRESULT 0x80070002)`，請重裝 Microsoft Edge WebView2 Runtime 後重啟 CC Switch。
4. **Git for Windows**（選用，僅在使用 `--worktree` 分支隔離時需要）。
5. **關於 `uv` / `uvx` 與本套件的關係（重要）**：
   - **本套件本身不需要 `uv`**：`agent_collab` 完全使用 Python 標準庫，直接執行 `python -m agent_collab ...` 即可，沒有任何第三方相依套件。
   - **何時會用到 `uv`？**
     1. **外掛 MCP 伺服器**：若你的任務需要掛載透過 `uvx` 啟動的外部 MCP（例如 `uvx mcp-for-blender`），此時是該 MCP 需要 `uv`，而非 `agent_collab`。
     2. **選用虛擬環境管理**：若同學習慣用 `uv`，也可以用 `uv run python -m agent_collab ...` 或 `uv pip install -e .` 安裝為全域指令 `agent-collab`。

---

## 四、快速開始與常用指令

```powershell
# 1. 下載專案並跑通 8/8 單元測試
git clone https://github.com/ping13579246810/ai-agent-collab.git
cd ai-agent-collab
python -m unittest discover -s tests -v

# （選用）若想註冊為全域 CLI 指令 agent-collab
pip install -e . --no-build-isolation
```

### 常用派工與審查閉環

```powershell
# 1. 非同步派工（預設 --lean + --effort low，並附帶本機 --verify-cmd 驗收閘門）
python -m agent_collab submit `
  --workspace "C:\path\to\your_project" `
  --effort low `
  --verify-cmd "python -m unittest" `
  --prompt "Keep reasoning very brief. 實作功能並補充單元測試。"

# 1b. 若該任務需要特定 MCP（先查詢可用清單，再精準掛載）
python -m agent_collab list-mcps --workspace "C:\path\to\your_project"
python -m agent_collab submit --workspace "C:\path\to\your_project" --mcp-servers blender --prompt "..."

# 2. 本機零 token 監控等待（狀態感知雙超時＋思考／重試熔斷）
python -m agent_collab wait <task_id> --max-think-tokens 3000 --llm-timeout 180 --tool-timeout 600 --no-cancel

# 3. 單次查詢狀態或結果
python -m agent_collab status <task_id>
python -m agent_collab result <task_id>

# 4. 若審查不通過（或 failed 後續跑），沿用原 session_id 退回修正
python -m agent_collab revise <task_id> --feedback "請補充邊界條件處理與 docstring"

# 5. 複驗通過後核准結案
python -m agent_collab approve <task_id> --note "Verified"

# 6. 啟動即時 Web 進度儀表板（http://127.0.0.1:15780/）
python -m agent_collab ui
```

---

## 五、給 AI 助手的自動部署與驗收指南（AI-Friendly Deployment）

如果你將本倉庫貼給你的 AI 助手（例如 Antigravity、Claude Code、Cursor）協助部署，請讓 AI 依序檢查以下 4 個步驟：

1. **環境與測試檢查**：執行 `python --version`（需 >= 3.10）與 `python -m unittest discover -s tests -v`（確認 8/8 通過）。
2. **確認執行端路徑**：檢查 `where claude`（Windows）或 `which claude`（macOS/Linux）；若不在 `PATH` 中，設定環境變數 `CLAUDE_EXE` 指向 `claude.exe`。
3. **確認本地模型路由**：確認本地端（如 CC Switch `127.0.0.1:15721` 或 `~/.claude/settings.json`）已指向可用的 LLM 端點。
4. **最小閉環實測（Gate 1）**：在獨立空目錄建立簡單 `calc.py`，用 `python -m agent_collab submit --workspace <dir> --effort low --verify-cmd "python -m unittest" --prompt "Keep reasoning very brief. Fix calc.py and add unittest."` 派工並以 `wait <task_id>` 確認能正常產出並通過驗收。

---

## 六、開發藍圖（Roadmap）

- [x] 7 段狀態機、專案互斥鎖、Git worktree 隔離
- [x] `--lean` 輕量化模式與 `--mcp-servers` 精準掛載
- [x] 本機零 token Watchdog（`wait`）與深色模式 Web 儀表板（`ui`）
- [x] `failed → revision_requested` 續跑與 `--verify-cmd` 前置驗收閘門
- [ ] `needs_input` 雙向問題信箱（本地執行遇卡關暫停提問，主控端回答後 `--resume`）
- [ ] 結構化交接摘要契約與常用角色 Profile 預設集
