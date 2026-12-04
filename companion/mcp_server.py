#!/usr/bin/env python3
"""
Ghost-Tab OS — Built-in Model Context Protocol (MCP) Server (JSON-RPC 2.0 over stdio)
Allows ANY AI agent (Claude Desktop, Cursor, Antigravity, Hermes, VS Code Copilot)
to search frozen Ghost-Tabs & 200k+ Bookmarks, inspect sessions, and trigger Obsidian digests.
Zero external dependencies!
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import obsidian_sync
import vault

PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "ghost_tab_search",
        "description": "Search Ghost-Tabs and Bookmarks in the local SQLite-FTS5 vault (<15ms). Returns title, URL, domain, folder, excerpt, and notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Full-text search query (title, domain, folder, or page content)"},
                "kind": {"type": "string", "enum": ["all", "ghost_tab", "bookmark"], "default": "all"},
                "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 100},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ghost_tab_stats",
        "description": "Return vault statistics: ghost tab count, bookmark count, saved sessions, top domains, and DB size.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ghost_tab_list_sessions",
        "description": "List saved frozen browser window sessions (workspaces) with tab counts and timestamps.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ghost_tab_browse_folder",
        "description": "Browse bookmark folder hierarchy (subfolders and direct bookmarks) starting from an optional folder prefix.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prefix": {"type": "string", "default": "", "description": "Folder path prefix, e.g. 'Bookmarks Bar/Archive'"},
                "limit": {"type": "integer", "default": 30},
            },
        },
    },
    {
        "name": "ghost_tab_export_obsidian",
        "description": "Export recent frozen Ghost-Tabs as a structured Markdown digest into the configured Obsidian Vault.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "default": 14},
            },
        },
    },
]


def _get_version() -> str:
    vf = HERE.parent / "VERSION"
    if vf.exists():
        return vf.read_text(encoding="utf-8").strip()
    return "1.1.0"


def _handle_tool(name: str, args: dict[str, Any]) -> Any:
    vault.init_db()
    if name == "ghost_tab_search":
        items, ms = vault.search_items(
            str(args.get("query") or ""),
            kind=str(args.get("kind") or "all"),
            limit=min(100, max(1, int(args.get("limit") or 20))),
        )
        return {
            "elapsed_ms": ms,
            "count": len(items),
            "items": [
                {
                    "id": it["id"],
                    "kind": it["kind"],
                    "title": it["title"],
                    "url": it["url"],
                    "domain": it["domain"],
                    "folder": it["folder"],
                    "tags": it["tags"],
                    "excerpt": (it.get("excerpt") or "")[:300],
                    "notes": it.get("notes") or "",
                }
                for it in items
            ],
        }
    if name == "ghost_tab_stats":
        return vault.get_stats()
    if name == "ghost_tab_list_sessions":
        return {"sessions": vault.get_stats().get("sessions", [])}
    if name == "ghost_tab_browse_folder":
        return vault.list_folder_view(
            str(args.get("prefix") or ""),
            limit=min(100, max(1, int(args.get("limit") or 30))),
        )
    if name == "ghost_tab_export_obsidian":
        return obsidian_sync.sync_ghost_tabs_to_obsidian(days=int(args.get("days") or 14))
    raise ValueError(f"Unknown tool: {name}")


def _write_msg(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve_stdio() -> None:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        # Notifications have no id
        if req_id is None:
            continue

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ghost-tab-os", "version": _get_version()},
                }
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                out = _handle_tool(tool_name, tool_args)
                result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}]}
            elif method == "ping":
                result = {}
            else:
                _write_msg({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
                continue
            _write_msg({"jsonrpc": "2.0", "id": req_id, "result": result})
        except BrokenPipeError:
            return
        except Exception as exc:
            try:
                _write_msg({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}})
            except BrokenPipeError:
                return


if __name__ == "__main__":
    serve_stdio()
