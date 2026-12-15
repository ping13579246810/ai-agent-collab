# AI Agent Collab (`ai-agent-collab`)

> **繁體中文**（英文版 `README.en.md` 將於中文版定稿後補上切換連結）

一個輕量化、零第三方套件依賴的本機 **雙 AI Agent 協作橋接器**：
由雲端總管（**Antigravity**）負責需求拆解、規格制定、非同步派工與最終審查；由本機執行端（**Claude Code CLI** 透過 **CC Switch** 串接 **Strata**，例如 `Qwen 3.8 Flash Next`）負責讀寫檔案、執行終端機指令、建置與測試除錯。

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

## 二、前置需求

1. **Python 3.10+**（建議 3.12+，Windows 環境建議同時具備 `python.exe` 與 `pythonw.exe` 以便無黑視窗背景執行）。
2. **Git for Windows**（選用，若需 `--worktree` 分支隔離則必須安裝）。
3. **Claude Code CLI**：確認本機已安裝 `claude.exe`（若不在 `PATH` 中，可設定環境變數 `CLAUDE_EXE` 指向執行檔路徑）。
4. **CC Switch（Windows 桌面版）**：
   - 在 `Claude` 分頁（對應 Claude Code CLI）新增本地推理供應商（例如 `Strata`，API 格式選 `Anthropic`，填入本地推理位址如 `http://192.168.1.10:47832/v1` 與模型名稱如 `Qwen 3.8 Flash Next`），並開啟本地代理 `127.0.0.1:15721`。
   - **排錯提示**：若 CC Switch 系統匣點擊無反應、日誌出現 `failed to create webview (HRESULT 0x80070002)`，請重裝 Microsoft Edge WebView2 Runtime 後重啟 CC Switch。

---

## 三、快速開始

```powershell
# 1. 取得專案並執行單元測試（驗證 8/8 通過）
git clone https://github.com/ping13579246810/ai-agent-collab.git
cd ai-agent-collab
python -m unittest discover -s tests -v

# 2. 啟動即時進度儀表板（http://127.0.0.1:15780/）
python -m agent_collab ui
```

---

## 四、常用指令與閉環流程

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
```

---

## 五、實戰調校心得

- **小步拆單＋`--lean`**：將大需求拆成單檔／單模組微步驟，搭配預設 `--lean` 與 `--effort low` 避免本地模型在過長上下文下陷入冗長思考，能大幅提升 KV Cache 命中與整體吞吐。
- **確定性驗收前置（`--verify-cmd`）**：把編譯、語法檢查（如 `node --check`）或 `unittest` 放進 `--verify-cmd`，讓不合規的產出在本機就被攔截，減少雲端來回審查的 token 消耗。
- **無閃爍背景監控**：Windows 下以 `pythonw.exe` 啟動背景 `_worker` 與 `ui`，並透過 `kernel32.OpenProcess` 檢查 PID，避免背景輪詢跳出終端黑視窗干擾桌面。
