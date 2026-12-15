"""Selective MCP server discovery and filtering for lean Claude CLI execution."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def discover_mcp_servers(
    workspace: Path | None = None,
    claude_json_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Collect configured MCP servers from ~/.claude.json and optional <workspace>/.mcp.json."""
    servers: dict[str, dict[str, Any]] = {}
    cj = claude_json_path or (Path.home() / ".claude.json")
    if cj.exists():
        try:
            data = json.loads(cj.read_text(encoding="utf-8"))
            top = data.get("mcpServers")
            if isinstance(top, dict):
                servers.update(top)
            if workspace is not None:
                ws_norm = str(workspace.resolve()).lower()
                for proj_path, proj_cfg in (data.get("projects") or {}).items():
                    if str(Path(proj_path)).lower() == ws_norm and isinstance(proj_cfg, dict):
                        proj_mcps = proj_cfg.get("mcpServers")
                        if isinstance(proj_mcps, dict):
                            servers.update(proj_mcps)
        except Exception:
            pass

    if workspace is not None:
        ws_mcp = workspace / ".mcp.json"
        if ws_mcp.exists():
            try:
                ws_data = json.loads(ws_mcp.read_text(encoding="utf-8"))
                ws_mcps = ws_data.get("mcpServers")
                if isinstance(ws_mcps, dict):
                    servers.update(ws_mcps)
            except Exception:
                pass
    return servers


def write_filtered_mcp_config(
    names: list[str],
    out_path: Path,
    workspace: Path | None = None,
    claude_json_path: Path | None = None,
) -> Path:
    """Write a minimal mcp.json containing only the requested MCP server names."""
    available = discover_mcp_servers(workspace=workspace, claude_json_path=claude_json_path)
    missing = [n for n in names if n not in available]
    if missing:
        raise ValueError(
            f"Requested MCP server(s) not found: {missing}. Available: {sorted(available.keys())}"
        )
    filtered = {n: available[n] for n in names}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps({"mcpServers": filtered}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path
