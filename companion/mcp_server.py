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

import ai_engine
import backup_manager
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
    {
        "name": "ghost_tab_get_constellation",
        "description": "Return all related tabs belonging to the same frozen window session, folder, or domain constellation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "Reference item ID to expand its constellation"},
                "session_id": {"type": "string", "default": "", "description": "Workspace session ID"},
                "folder": {"type": "string", "default": "", "description": "Folder name or path"},
                "domain": {"type": "string", "default": "", "description": "Domain name filter"},
                "limit": {"type": "integer", "default": 40, "minimum": 1, "maximum": 80},
            },
        },
    },
    {
        "name": "ghost_tab_list_backups",
        "description": "List local compressed vault backup archives (.db.gz and .json.gz) and the active backup folder path.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ghost_tab_create_backup",
        "description": "Create a manual compressed local backup of the vault in sqlite_gz or json_gz format.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fmt": {"type": "string", "enum": ["sqlite_gz", "json_gz"], "default": "sqlite_gz"},
            },
        },
    },
    {
        "name": "ghost_tab_export",
        "description": "Export all items or a selected scope (ghost_tabs, sessions, bookmarks, folder) in md, json, html, csv, or txt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["all", "ghost_tabs", "sessions", "bookmarks", "folder"], "default": "ghost_tabs"},
                "fmt": {"type": "string", "enum": ["md", "json", "html", "csv", "txt"], "default": "md"},
                "folder": {"type": "string", "default": ""},
                "max_chars": {"type": "integer", "default": 120000, "minimum": 1000, "maximum": 500000},
            },
        },
    },
    {
        "name": "ghost_tab_ai_status",
        "description": "Return configured local-first AI provider status (keys masked) and automatic Obsidian daily sync schedule.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _get_version() -> str:
    for cand in (HERE / "VERSION", HERE.parent / "VERSION"):
        if cand.exists():
            return cand.read_text(encoding="utf-8").strip()
    return "1.5.1"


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
    if name == "ghost_tab_get_constellation":
        iid = args.get("item_id")
        return vault.get_constellation(
            item_id=int(iid) if iid is not None and str(iid).isdigit() else None,
            session_id=str(args.get("session_id") or ""),
            folder=str(args.get("folder") or ""),
            domain=str(args.get("domain") or ""),
            limit=min(80, max(1, int(args.get("limit") or 40))),
        )
    if name == "ghost_tab_list_backups":
        cfg = vault.load_config()
        return {
            "dir": str(backup_manager.get_backup_dir(cfg)),
            "backups": backup_manager.list_backups(cfg),
        }
    if name == "ghost_tab_create_backup":
        fmt = str(args.get("fmt") or "sqlite_gz")
        return backup_manager.create_backup(fmt=fmt, kind="manual")
    if name == "ghost_tab_export":
        res = backup_manager.export_vault(
            scope=str(args.get("scope") or "ghost_tabs"),
            fmt=str(args.get("fmt") or "md"),
            folder=str(args.get("folder") or ""),
        )
        max_chars = min(500000, max(1000, int(args.get("max_chars") or 120000)))
        text = res["data"]
        truncated = len(text) > max_chars
        return {
            "filename": res["filename"],
            "mime": res["mime"],
            "count": res["count"],
            "truncated": truncated,
            "data": text[:max_chars] if truncated else text,
        }
    if name == "ghost_tab_ai_status":
        cfg = vault.load_config()
        return {
            "ai": ai_engine.get_public_ai_config(cfg),
            "obsidian_auto_sync": {
                "enabled": bool(cfg.get("obsidian_auto_sync_enabled", False)),
                "interval_hours": int(cfg.get("obsidian_auto_sync_interval_hours") or 24),
                "days": int(cfg.get("obsidian_auto_sync_days") or 14),
                "last_sync_ts": int(cfg.get("obsidian_last_sync_ts") or 0),
                "vault": str(obsidian_sync.get_obsidian_vault_path() or ""),
            },
        }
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
