"""Lightweight dark-mode web dashboard for monitoring agent_collab tasks."""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .log_parser import parse_stream_log
from .models import TaskStatus
from .runner import _reconcile_if_finished
from .store import TaskStore

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Agent Collab · Task Bridge Monitor</title>
<style>
  :root {
    --bg: #0b0f17;
    --panel: #131926;
    --panel-2: #192132;
    --border: #253047;
    --text: #e6edf7;
    --muted: #8b9bb4;
    --blue: #3b82f6;
    --emerald: #10b981;
    --amber: #f59e0b;
    --purple: #a855f7;
    --red: #ef4444;
    --slate: #64748b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans TC", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px 24px;
    border-bottom: 1px solid var(--border);
    background: rgba(19, 25, 38, 0.9);
    backdrop-filter: blur(8px);
    position: sticky;
    top: 0;
    z-index: 10;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
    font-weight: 700;
    font-size: 18px;
  }
  .dot-live {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--emerald);
    box-shadow: 0 0 10px var(--emerald);
    animation: pulse 2s infinite;
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
  }
  .stats {
    display: flex;
    gap: 12px;
    font-size: 13px;
    color: var(--muted);
  }
  .stat-chip {
    background: var(--panel-2);
    border: 1px solid var(--border);
    padding: 4px 10px;
    border-radius: 999px;
  }
  .layout {
    display: grid;
    grid-template-columns: 380px 1fr;
    gap: 16px;
    padding: 20px 24px;
    max-width: 1480px;
    margin: 0 auto;
    min-height: calc(100vh - 68px);
  }
  @media (max-width: 960px) {
    .layout { grid-template-columns: 1fr; }
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
  }
  .card-header {
    padding: 12px 16px;
    border-bottom: 1px solid var(--border);
    font-weight: 600;
    font-size: 14px;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .task-list {
    max-height: calc(100vh - 150px);
    overflow-y: auto;
  }
  .task-item {
    padding: 14px 16px;
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.15s;
  }
  .task-item:hover { background: var(--panel-2); }
  .task-item.active {
    background: #1b2538;
    border-left: 3px solid var(--blue);
  }
  .task-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 6px;
  }
  .task-id {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13px;
    font-weight: 600;
  }
  .badge {
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
  }
  .badge-running { background: rgba(59,130,246,0.18); color: #60a5fa; border: 1px solid rgba(59,130,246,0.4); }
  .badge-awaiting_review { background: rgba(245,158,11,0.18); color: #fbbf24; border: 1px solid rgba(245,158,11,0.4); }
  .badge-completed { background: rgba(16,185,129,0.18); color: #34d399; border: 1px solid rgba(16,185,129,0.4); }
  .badge-revision_requested { background: rgba(168,85,247,0.18); color: #c084fc; border: 1px solid rgba(168,85,247,0.4); }
  .badge-failed { background: rgba(239,68,68,0.18); color: #f87171; border: 1px solid rgba(239,68,68,0.4); }
  .badge-cancelled { background: rgba(100,116,139,0.18); color: #94a3b8; border: 1px solid rgba(100,116,139,0.4); }
  .badge-queued { background: rgba(100,116,139,0.18); color: #cbd5e1; border: 1px solid rgba(100,116,139,0.4); }
  .task-meta {
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .detail-body { padding: 18px 20px; display: flex; flex-direction: column; gap: 16px; }
  .kv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 10px;
  }
  .kv {
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
  }
  .kv-label { font-size: 11px; color: var(--muted); text-transform: uppercase; }
  .kv-val {
    font-size: 13px;
    font-weight: 600;
    margin-top: 2px;
    word-break: break-all;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  .section-title { font-size: 13px; font-weight: 600; color: var(--muted); margin-bottom: 6px; }
  .box {
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .log-box {
    background: #080b11;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    max-height: 300px;
    overflow-y: auto;
    color: #cbd5e1;
  }
  .log-line { padding: 2px 0; border-bottom: 1px solid rgba(37,48,71,0.35); }
  .empty { padding: 40px; text-align: center; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="brand">
    <span class="dot-live"></span>
    <span>Antigravity × Claude Code · Task Bridge</span>
  </div>
  <div class="stats" id="stats">載入中...</div>
</header>
<div class="layout">
  <div class="card">
    <div class="card-header">
      <span>任務清單 (Tasks)</span>
      <span id="refresh-time" style="font-size:11px;"></span>
    </div>
    <div class="task-list" id="task-list"></div>
  </div>
  <div class="card">
    <div class="card-header">
      <span>任務詳情與即時日誌</span>
      <span id="selected-id" style="font-family:monospace;"></span>
    </div>
    <div id="detail" class="empty">請從左側選擇一個任務</div>
  </div>
</div>

<script>
let selectedId = null;
let renderedDetailId = null;
let lastLogSignature = '';
let tasksCache = [];

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

async function fetchTasks() {
  const res = await fetch('/api/tasks');
  tasksCache = await res.json();
  renderStats();
  renderList();
  if (!selectedId && tasksCache.length > 0) {
    selectedId = tasksCache[0].task_id;
  }
  if (selectedId) {
    await renderDetail(selectedId);
  }
  document.getElementById('refresh-time').textContent = new Date().toLocaleTimeString();
}

function renderStats() {
  const counts = { running: 0, awaiting_review: 0, completed: 0, failed: 0 };
  for (const t of tasksCache) {
    if (counts[t.status] !== undefined) counts[t.status]++;
  }
  document.getElementById('stats').innerHTML = `
    <span class="stat-chip">總任務 ${tasksCache.length}</span>
    <span class="stat-chip" style="color:#60a5fa">執行中 ${counts.running}</span>
    <span class="stat-chip" style="color:#fbbf24">待審查 ${counts.awaiting_review}</span>
    <span class="stat-chip" style="color:#34d399">已完成 ${counts.completed}</span>
  `;
}

function renderList() {
  const el = document.getElementById('task-list');
  if (!tasksCache.length) {
    el.innerHTML = '<div class="empty">尚無任務紀錄</div>';
    return;
  }
  el.innerHTML = tasksCache.map(t => `
    <div class="task-item ${t.task_id === selectedId ? 'active' : ''}" onclick="selectTask('${esc(t.task_id)}')">
      <div class="task-top">
        <span class="task-id">${esc(t.task_id)}</span>
        <span class="badge badge-${esc(t.status)}">${esc(t.status)}</span>
      </div>
      <div class="task-meta">輪次 ${t.revision_round}/${t.max_revisions} · 工具: ${esc(t.last_tool || '-')} · 日誌 ${t.log_lines} 行</div>
      <div class="task-meta">${esc(t.workspace)}</div>
    </div>
  `).join('');
}

async function selectTask(id) {
  selectedId = id;
  renderedDetailId = null;
  lastLogSignature = '';
  renderList();
  await renderDetail(id);
}

async function renderDetail(id) {
  const t = tasksCache.find(x => x.task_id === id);
  if (!t) return;
  document.getElementById('selected-id').textContent = t.task_id;

  const logRes = await fetch(`/api/tasks/${encodeURIComponent(id)}/log?tail=60`);
  const logData = await logRes.json();
  const events = logData.events || [];
  const revHtml = (t.review_history && t.review_history.length)
    ? t.review_history.map(r => `[Round ${r.round}] ${r.decision}: ${r.feedback || r.note || ''}`).join('\n')
    : '尚無審查紀錄';

  if (renderedDetailId !== id) {
    renderedDetailId = id;
    document.getElementById('detail').className = 'detail-body';
    document.getElementById('detail').innerHTML = `
      <div class="kv-grid">
        <div class="kv"><div class="kv-label">狀態</div><div class="kv-val" id="d-status"></div></div>
        <div class="kv"><div class="kv-label">修正輪次</div><div class="kv-val" id="d-round"></div></div>
        <div class="kv"><div class="kv-label">最近工具</div><div class="kv-val" id="d-tool"></div></div>
        <div class="kv"><div class="kv-label">最近事件</div><div class="kv-val" id="d-event"></div></div>
        <div class="kv"><div class="kv-label">Effort / Lean</div><div class="kv-val" id="d-effort"></div></div>
        <div class="kv"><div class="kv-label">Session ID</div><div class="kv-val" id="d-session"></div></div>
        <div class="kv"><div class="kv-label">工作區位置 (Workspace)</div><div class="kv-val" id="d-workspace"></div></div>
        <div class="kv"><div class="kv-label">日誌占用 (Log Size)</div><div class="kv-val" id="d-storage"></div></div>
      </div>
      <div>
        <div class="section-title">派工指令 (Prompt)</div>
        <div class="box" id="d-prompt"></div>
      </div>
      <div id="d-summary-wrap" style="display:none">
        <div class="section-title">回報摘要 (Summary)</div>
        <div class="box" id="d-summary"></div>
      </div>
      <div>
        <div class="section-title">審查與退回紀錄 (Review History)</div>
        <div class="box" id="d-rev"></div>
      </div>
      <div>
        <div class="section-title" id="d-log-title"></div>
        <div class="log-box" id="d-log-box"></div>
      </div>
    `;
  }

  document.getElementById('d-status').textContent = t.status;
  document.getElementById('d-round').textContent = `${t.revision_round} / ${t.max_revisions}`;
  document.getElementById('d-tool').textContent = t.last_tool || '-';
  document.getElementById('d-event').textContent = t.last_event || '-';
  document.getElementById('d-effort').textContent = `${t.effort || 'low'} / ${t.lean !== false ? 'lean' : 'full'} (${t.num_turns ?? '-'} turns)`;
  document.getElementById('d-session').textContent = t.session_id || '-';
  document.getElementById('d-workspace').textContent = t.workspace || '-';
  document.getElementById('d-storage').textContent = `${t.log_size_kb ?? '-'} KB (${t.data_dir_mb ?? '-'} MB total)`;
  document.getElementById('d-prompt').textContent = t.prompt;
  const sumWrap = document.getElementById('d-summary-wrap');
  if (t.summary) {
    sumWrap.style.display = 'block';
    document.getElementById('d-summary').textContent = t.summary;
  } else {
    sumWrap.style.display = 'none';
  }
  document.getElementById('d-rev').textContent = revHtml;
  document.getElementById('d-log-title').textContent = `即時串流事件 (Log Tail · 共 ${t.log_lines} 行)`;

  const sig = `${t.log_lines}:${events.length}:${events[events.length - 1] || ''}`;
  if (sig !== lastLogSignature) {
    lastLogSignature = sig;
    const logBox = document.getElementById('d-log-box');
    const prevTop = logBox.scrollTop;
    const wasAtBottom = (logBox.scrollHeight - prevTop - logBox.clientHeight) < 28;
    logBox.innerHTML = events.map(e => `<div class="log-line">${esc(e)}</div>`).join('') || '尚無事件';
    if (wasAtBottom) {
      logBox.scrollTop = logBox.scrollHeight;
    } else {
      logBox.scrollTop = prevTop;
    }
  }
}

fetchTasks();
setInterval(fetchTasks, 2000);
</script>
</body>
</html>
"""


def _format_log_tail(log_path: Path, tail: int = 60) -> list[str]:
    if not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    events: list[str] = []
    for raw in lines[-tail:]:
        s = raw.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        t = obj.get("type", "")
        st = obj.get("subtype", "")
        if t == "system" and st == "thinking_tokens":
            events.append(f"[thinking] estimated_tokens={obj.get('estimated_tokens')}")
        elif t == "assistant":
            for c in obj.get("message", {}).get("content", []):
                if c.get("type") == "tool_use":
                    events.append(f"[tool_use] {c.get('name')}")
                elif c.get("type") == "text":
                    events.append(f"[assistant] {c.get('text', '')[:120]}")
        elif t == "user":
            for c in obj.get("message", {}).get("content", []):
                if c.get("type") == "tool_result":
                    events.append(f"[tool_result] is_error={c.get('is_error')}")
        elif t == "result":
            events.append(f"[result/{st}] turns={obj.get('num_turns')} duration_ms={obj.get('duration_ms')}")
        else:
            events.append(f"[{t}/{st}]")
    return events


def make_handler(data_dir: str | None = None):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _send_json(self, payload: object, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed_url = urlparse(self.path)
            path = parsed_url.path
            store = TaskStore(data_dir)

            if path == "/":
                body = DASHBOARD_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/tasks":
                total_bytes = sum(
                    f.stat().st_size for f in store.data_dir.rglob("*") if f.is_file()
                )
                data_dir_mb = round(total_bytes / (1024 * 1024), 2)
                rows = []
                for rec in store.list_tasks():
                    if rec.status == TaskStatus.RUNNING.value:
                        rec = _reconcile_if_finished(store, rec)
                    lp = Path(rec.log_path)
                    info = parse_stream_log(lp)
                    d = rec.to_dict()
                    d["last_tool"] = info["last_tool"]
                    d["last_event"] = info["last_event"]
                    d["log_lines"] = info["line_count"]
                    d["log_size_kb"] = round(lp.stat().st_size / 1024, 1) if lp.exists() else 0
                    d["data_dir_mb"] = data_dir_mb
                    d["session_id"] = rec.session_id or info["session_id"]
                    rows.append(d)
                self._send_json(rows)
                return

            if path.startswith("/api/tasks/") and path.endswith("/log"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    task_id = parts[2]
                    qs = parse_qs(parsed_url.query)
                    tail = int(qs.get("tail", ["60"])[0])
                    try:
                        rec = store.load(task_id)
                    except FileNotFoundError:
                        self._send_json({"error": "not found"}, status=404)
                        return
                    events = _format_log_tail(Path(rec.log_path), tail=tail)
                    self._send_json({"task_id": task_id, "events": events})
                    return

            self._send_json({"error": "not found"}, status=404)

    return DashboardHandler


def serve_dashboard(
    host: str = "127.0.0.1",
    port: int = 15780,
    data_dir: str | None = None,
    open_browser: bool = True,
) -> None:
    """Start the local Task Bridge web dashboard."""
    server = ThreadingHTTPServer((host, port), make_handler(data_dir))
    url = f"http://{host}:{port}/"
    print(f"Task Bridge Dashboard running at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
