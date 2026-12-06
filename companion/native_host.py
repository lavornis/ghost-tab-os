#!/usr/bin/env python3
"""
Ghost-Tab OS — Chrome Native Messaging Host (macOS, Windows, Linux)
Official browser-to-companion stdio protocol (4-byte uint32 little-endian length prefix + UTF-8 JSON).
Allows the Chrome Extension to sync tabs/screenshots & query 200k+ SQLite-FTS5 bookmarks
on ANY OS without requiring AppleScript or open network ports.
"""

from __future__ import annotations

import base64
import json
import struct
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import obsidian_sync
import thumbnails
import vault


def _read_native_message() -> dict[str, Any] | None:
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        return None
    msg_len = struct.unpack("<I", raw_len)[0]
    if msg_len == 0 or msg_len > 20_000_000:
        return None
    data = sys.stdin.buffer.read(msg_len)
    if len(data) < msg_len:
        return None
    return json.loads(data.decode("utf-8"))


def _send_native_message(obj: dict[str, Any]) -> None:
    encoded = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(encoded)))
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def save_extension_screenshot(url: str, data_url: str) -> str:
    """Stores a base64 WebP/JPEG/PNG data URL from the extension into ~/.tab-os/thumbs/."""
    if not data_url or "," not in data_url or not data_url.startswith("data:image/"):
        return ""
    thumbnails.ensure_thumb_dirs()
    header, b64 = data_url.split(",", 1)
    ext = "webp" if "webp" in header else ("png" if "png" in header else "jpg")
    fname = f"{vault.url_hash(url)}.{ext}"
    dest = thumbnails.THUMBS_DIR / fname
    try:
        raw = base64.b64decode(b64)
        if len(raw) > 200:
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(dest)
            return fname
    except Exception:
        pass
    return ""


def handle_message(msg: dict[str, Any]) -> dict[str, Any]:
    vault.init_db()
    action = msg.get("action", "")

    if action == "ping":
        s = vault.get_stats()
        return {"ok": True, "stats": s}

    if action == "sync_tab":
        url = str(msg.get("url") or "")
        if not url.startswith(("http://", "https://")):
            return {"ok": False, "error": "invalid url"}
        thumb_name = save_extension_screenshot(url, str(msg.get("screenshot") or ""))
        now = int(time.time())
        ws_id = str(msg.get("workspaceId") or "")
        ws_name = str(msg.get("workspaceName") or msg.get("groupTitle") or "Extension")
        tags = " ".join(msg.get("tags") or []) if isinstance(msg.get("tags"), list) else str(msg.get("tags") or "")

        conn = vault.get_conn()
        with conn:
            item_id = vault.upsert_item(
                conn,
                url=url,
                title=str(msg.get("title") or ""),
                kind="ghost_tab",
                folder=ws_name,
                session_id=ws_id,
                pinned=1 if msg.get("pinned") else 0,
                tags=tags,
                excerpt=str(msg.get("excerpt") or ""),
                frozen_at=now,
                status="warm",
            )
            if item_id:
                if thumb_name:
                    conn.execute("UPDATE items SET thumb=? WHERE id=?", (thumb_name, item_id))
                if msg.get("notes"):
                    conn.execute("UPDATE items SET notes=? WHERE id=?", (str(msg["notes"]), item_id))
            if ws_id:
                conn.execute(
                    """
                    INSERT INTO sessions(id, name, tab_count, created_at, notes)
                    VALUES (?, ?, 1, ?, 'Synced from Chrome Extension')
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name, tab_count=tab_count+1
                    """,
                    (ws_id, ws_name, now),
                )
        conn.close()
        if item_id and not thumb_name:
            try:
                if vault.load_config().get("enrich_on_freeze", True):
                    thumbnails.queue_enrich_item(
                        int(item_id),
                        url,
                        existing_excerpt=str(msg.get("excerpt") or ""),
                    )
            except Exception:
                pass
        return {"ok": True, "id": item_id, "thumb": thumb_name}

    if action == "search":
        items, ms = vault.search_items(
            str(msg.get("query") or ""),
            kind=str(msg.get("kind") or "all"),
            limit=min(100, max(1, int(msg.get("limit") or 40))),
        )
        return {"ok": True, "elapsed_ms": ms, "items": items}

    if action == "obsidian_sync":
        return obsidian_sync.sync_ghost_tabs_to_obsidian(days=int(msg.get("days") or 14))

    return {"ok": False, "error": f"unknown action: {action}"}


def main() -> None:
    while True:
        msg = _read_native_message()
        if msg is None:
            break
        try:
            resp = handle_message(msg)
        except Exception as exc:
            resp = {"ok": False, "error": str(exc)}
        _send_native_message(resp)


if __name__ == "__main__":
    main()
