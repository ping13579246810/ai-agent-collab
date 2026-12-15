# AI Agent Collab (`ai-agent-collab`)

> **繁體中文** | [English](README.en.md)

### 作者實戰簡介（緣起與核心痛點）

我經過測試及除錯，完成一個輕量版的 **AI Agent 協同工作橋接器**。它透過子代理及 Python 本機回報機制，避免主對話框的雲端大模型因為等待員工回報或停工而需反覆喚醒，造成上下文快速堆疊消耗 Tokens，目前經過實戰已經可以穩定派工幹活！

- **設計概要**：不綁定特定主控端品牌（本專案實戰示範以雲端 **Antigravity** 當總管定架構與審核結果），配合這個橋接器讓總管可以呼叫底下的 **Agent** 模型當員工幹苦力（例如：用 **Claude Code CLI** 轉接本地模型），大幅節省雲端大模型 Token 額度。
- **本地無限 Tokens 組合（實戰範例）**：Claude CLI 大腦可選搭 **[CC Switch](https://github.com/farion1231/cc-switch)**（官網：[ccswitch.io](https://ccswitch.io)）＋ **[Strata](https://github.com/Niko1221/Strata)** 開源專案，轉接 `Qwen 3.8 Flash Next 120B` / `Qwen 4: 35B A3B` 等本地模型來使用，吃家用電力就能產生無限 Tokens 工作！

---

一個**通用、品牌中立、零第三方套件依賴**的輕量化 AI Agent 協作橋接器：
任何主控端（**Antigravity、Cursor、Windsurf、自動化腳本或人類開發者**）皆可透過標準 CLI 進行任務拆解、非同步派工與審查；並將具體的讀寫檔案、執行終端機指令、建置與測試除錯交給本機執行端（**Claude Code CLI**）。

> **核心特色**：
> - **品牌中立、不綁主控端**：純 CLI 介面驅動，不依賴任何特定 IDE 或雲端平台的專有 API。
> - **零外部套件依賴**：純 Python 3.10+ 標準函式庫實作，不需安裝任何第三方 Python 套件。
> - **7 段狀態機 + 斷點續跑**：`queued → running → awaiting_review → revision_requested → completed / failed / cancelled`，保存 `session_id` 支援 `--resume` 原脈絡退回修正（含 `failed → revision_requested` 續跑）。
> - **前置確定性驗收閘門（`--verify-cmd`）**：執行端結束後於本機自動跑測試或產出檢查，失敗直接攔在 `awaiting_review` 門外並標記 `failed`。
> - **輕量化 CLI 與精準 MCP 掛載**：預設 `--lean`（`--strict-mcp-config --disable-slash-commands`）+ `--effort low` 大幅縮減 ~20k tokens 系統提示，並可用 `--mcp-servers` 只掛載該任務需要的 MCP。
> - **本機零 Token 狀態感知 Watchdog（`wait`）**：區分 `llm_thinking` / `tool_executing` 雙超時，並內建單輪 `<think>` 預算、連續 `api_retry` 熔斷與 `--no-cancel`。
> - **分支隔離與即時 Web 儀表板**：內建 Git worktree 隔離、專案互斥鎖，以及深色模式即時監控介面（`python -m agent_collab ui`，每 2 秒原地更新不跳卷軸）。

---

## 為什麼不直接讓 AI 下指令呼叫 `claude -p` 就好？

沒有這套橋接器時，主控 AI 直接用終端機呼叫本地 CLI 會立刻撞到 **5 個現實痛點**；本套件就是為了把「碰運氣聊天」變成「可重複、省 Token 的工程流水線」：

| 痛點 | 直接下指令呼叫 `claude -p` | 使用 `ai-agent-collab` 橋接器 |
| :--- | :--- | :--- |
| **1. 超時與雲端空轉燒 Token** | 長任務容易同步超時；輪詢等待會反覆喚醒雲端對話，重複計費整串上下文 | **非同步派工＋本機零 Token `wait` 監控**，雲端不空轉 |
| **2. 無法原脈絡退回修改** | 每次退回重做都像請了一個失憶的新員工，必須重新讀檔 | 保存 `session_id`，支援 **`revise --resume` 斷點續跑**（含 `failed` 後續跑） |
| **3. 本地小模型容易卡死** | 陷入無限 `<think>` 思考或連續 `api_retry` 時沒人攔截，白白空轉 | 內建 **狀態感知雙超時** 與 **思考／重試熔斷機制** |
| **4. 缺乏本機自動品管** | 本地模型常回報「做完了」但測試根本沒過，得花雲端 Token 抓錯 | **`--verify-cmd` 前置驗收閘門**，本機測試失敗直接攔在審查門外 |
| **5. 全域 MCP 拖慢本地顯卡** | 每次冷啟動都塞入 ~20k tokens 無關工具清單，吃爆上下文與顯存 | 預設 **`--lean`＋`--effort low`**，僅以 `--mcp-servers` 掛載必要工具 |

---

## 一、系統架構與任務生命週期

![AI Agent Collab Architecture](assets/architecture.svg)

![7-Stage State Machine & Local Gate](assets/workflow_states.svg)

---

## 二、專案結構與模組職責

```text
ai-agent-collab/
├── pyproject.toml           # 套件定義（純標準庫，無外部相依套件）
├── README.md                # 繁體中文說明文件
├── README.en.md             # English documentation
├── LICENSE                  # MIT 授權條款
├── .gitignore               # 排除 data/ 本機任務狀態、日誌與 __pycache__/
├── assets/
│   ├── architecture.svg     # 系統架構向量圖
│   └── workflow_states.svg  # 7 段狀態機與 --verify-cmd 流程圖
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

## 三、核心必需 vs. 外部選用工具說明

> **請特別區分**：本專案本身極度精簡，只有前兩項是必需的；其餘工具皆屬**外部第三方選用工具**（不屬於本專案），依你的需求再安裝即可。

### 核心必需（Core Requirements）
1. **Python 3.10+**（建議 3.12+，Windows 環境建議同時具備 `python.exe` 與 `pythonw.exe` 以便無黑視窗背景執行）。
2. **Claude Code CLI**（`claude.exe`）：作為本機執行端。若不在 `PATH` 中，設定環境變數 `CLAUDE_EXE` 指向執行檔路徑即可。

### 外部選用工具（Optional External Tools）
1. **CC Switch（非必需，選用 API 路由切換器）**：
   - **它是什麼？** 一款獨立的跨平台開源桌面工具，用來圖形化管理與一鍵切換 Claude Code / Codex 等 CLI 工具的 API 供應商與端點（官方倉庫：[farion1231/cc-switch](https://github.com/farion1231/cc-switch) ｜ 官網：[ccswitch.io](https://ccswitch.io)）。
   - **一定要裝嗎？不一定。** 若你直接使用官方 Claude 帳號，或手動在 `~/.claude/settings.json` 設定 `ANTHROPIC_BASE_URL`，不裝 CC Switch 也能正常使用本專案；只有在你想一鍵切換本地推理機（如 Strata / Ollama）與雲端 API 時才建議搭配使用。
   - **Windows 排錯**：若 CC Switch 系統匣點擊無反應或出現 `failed to create webview (HRESULT 0x80070002)`，請重裝 Microsoft Edge WebView2 Runtime 後重啟。
2. **`uv` / `uvx`（非必需）**：
   - **本專案不需要 `uv`！** `ai-agent-collab` 完全使用 Python 標準庫，沒有任何第三方套件依賴，直接跑 `python -m agent_collab ...` 即可。
   - 只有在你想掛載透過 `uvx` 啟動的外部 MCP 伺服器（例如 `uvx mcp-for-blender`），或習慣用 `uv` 管理虛擬環境時，才需要安裝 `uv`。
3. **Git for Windows（非必需）**：僅在使用 `--worktree` 分支隔離功能時需要。

### 補充：Antigravity 主控端開啟「外掛」與 MCP 伺服器設定指引（示範案例）

若你使用 **Antigravity** 作為主控端，且希望讓 Antigravity 也能直接掛載外部 MCP（例如查詢本地推理機狀態、或連接 BlenderMCP），請依以下步驟開啟設定（**不含任何個人機敏參數，請自行替換佔位值**）：

1. **開啟軟體工程模式與外掛面板**：
   - 在 Antigravity 左側點開 **「設定」→「一般」→ 切換為「軟體工程」**，左側選單才會顯示 **「外掛」** 圖示。
2. **重啟／管理已安裝的 MCP 伺服器**：
   - 點選左側 **「外掛」** → 上方切換至 **「擴充與自訂」** → 右側切到 **「已安裝」**，即可查看各 MCP 伺服器狀態；每次修改設定檔後，請在此處點選該 MCP 伺服器的 **「重新啟動」** 才會載入新參數。
3. **Antigravity MCP 設定檔位置與去敏範例**：
   - Windows 路徑：`%USERPROFILE%\.gemini\antigravity\mcp_config.json`（macOS / Linux：`~/.gemini/antigravity/mcp_config.json`）
   - 標準 `mcpServers` 參數格式範例（以標準 `stdio` / `uvx` 啟動與本機推理橋接為例）：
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
   - > **注意**：單純使用 `agent_collab` CLI 派工給 `Claude Code CLI` 並不強制要求 Antigravity 安裝上述 MCP；此設定僅在主控端需要直接操作特定工具時使用。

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

如果你將本倉庫貼給任何 AI 助手（例如 Antigravity、Cursor、Windsurf、Claude Code）協助部署，請讓 AI 依序檢查以下 4 個步驟：

1. **環境與測試檢查**：執行 `python --version`（需 >= 3.10）與 `python -m unittest discover -s tests -v`（確認 8/8 通過）。
2. **確認執行端路徑**：檢查 `where claude`（Windows）或 `which claude`（macOS/Linux）；若不在 `PATH` 中，設定環境變數 `CLAUDE_EXE` 指向 `claude.exe`。
3. **確認模型端點**：確認 Claude Code CLI 已完成認證，或透過 CC Switch／`~/.claude/settings.json` 指向可用的推理端點（本專案本身不需額外設定模型）。
4. **最小閉環實測（Gate 1）**：在獨立空目錄建立簡單 `calc.py`，用 `python -m agent_collab submit --workspace <dir> --effort low --verify-cmd "python -m unittest" --prompt "Keep reasoning very brief. Fix calc.py and add unittest."` 派工並以 `wait <task_id>` 確認能正常產出並通過驗收。

---

## 六、開發藍圖（Roadmap）

- [x] 7 段狀態機、專案互斥鎖、Git worktree 隔離
- [x] `--lean` 輕量化模式與 `--mcp-servers` 精準掛載
- [x] 本機零 token Watchdog（`wait`）與深色模式 Web 儀表板（`ui`）
- [x] `failed → revision_requested` 續跑與 `--verify-cmd` 前置驗收閘門
- [ ] `needs_input` 雙向問題信箱（本地執行遇卡關暫停提問，主控端回答後 `--resume`）
- [ ] 結構化交接摘要契約與常用角色 Profile 預設集
