#!/usr/bin/env python3
"""
Ghost-Tab OS — Lightweight Local HTTP Server & Background Reaper Daemon
Listens on 127.0.0.1:4884, uses ~20 MB RAM, serves Spatial Tab Canvas + JSON API.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import ai_engine
import comet_bridge as cb
import installer
import native_host
import obsidian_sync
import rebuild_favicons
import thumbnails
import vault
import backup_manager
import history_stats

UI_PATH = HERE / "ui.html"
_FAVICON_PNG: bytes | None = None
_UPDATE_CACHE: dict[str, Any] = {"ts": 0, "data": None}


def _get_favicon_png() -> bytes:
    global _FAVICON_PNG
    if _FAVICON_PNG is None:
        _, _FAVICON_PNG = rebuild_favicons.make_vault_icon_pngs()
    return _FAVICON_PNG


def _reaper_loop() -> None:
    last_ext_check = 0.0
    last_backup_check = 0.0
    last_obsidian_check = 0.0
    while True:
        try:
            res = cb.run_reaper_tick()
            if res.get("reaped", 0) > 0:
                reasons = ",".join(res.get("reasons", [])) or "idle"
                print(
                    f"[reaper] froze {res['reaped']} tabs (live={res.get('live_tabs')}, ram={res.get('ram_gb', 0):.2f}GB, rules={reasons})",
                    flush=True,
                )
        except Exception as exc:
            print(f"[reaper] tick error: {exc}", flush=True)

        # Gentle 6-hour GitHub check to auto-update ~/.tab-os/extension/ (SHA256 verified)
        now = time.time()
        if (now - last_ext_check) > 21600:
            last_ext_check = now
            try:
                cfg = vault.load_config()
                if cfg.get("auto_update_extension", True):
                    ext_res = installer.update_extension_from_github()
                    if ext_res.get("updated"):
                        print(
                            f"[updater] auto-updated ~/.tab-os/extension: v{ext_res.get('from')} -> v{ext_res.get('to')}",
                            flush=True,
                        )
            except Exception as exc:
                print(f"[updater] extension check error: {exc}", flush=True)

        if (now - last_backup_check) > 3600:
            last_backup_check = now
            try:
                cfg = vault.load_config()
                bak_res = backup_manager.maybe_run_scheduled_backup(cfg)
                if bak_res:
                    print(
                        f"[backup] auto-backup created: {bak_res['name']} ({bak_res['size_mb']} MB)",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[backup] auto-backup error: {exc}", flush=True)

        if (now - last_obsidian_check) > 1800:
            last_obsidian_check = now
            try:
                cfg = vault.load_config()
                obs_res = obsidian_sync.maybe_run_scheduled_obsidian_sync(cfg)
                if obs_res:
                    print(
                        f"[obsidian] auto-sync exported {obs_res.get('tabs_exported', 0)} tabs -> {obs_res.get('file')}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[obsidian] auto-sync error: {exc}", flush=True)

        time.sleep(60)


class TabOSHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # silent unless error

    def _validate_host(self) -> bool:
        """Prevents DNS-rebinding attacks against 127.0.0.1."""
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return True
        host_no_port = host.split(":", 1)[0]
        return host_no_port in ("127.0.0.1", "localhost", "[::1]")

    def _validate_post_csrf(self) -> tuple[bool, str]:
        """Blocks cross-site CSRF POSTs (e.g. text/plain form submits from arbitrary websites)."""
        if not self._validate_host():
            return False, "Forbidden Host header"
        origin = (self.headers.get("Origin") or "").strip()
        if origin and not origin.startswith(("chrome-extension://", "moz-extension://", "http://127.0.0.1", "http://localhost")):
            return False, "Forbidden Origin"
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs == "cross-site" and not origin.startswith(("chrome-extension://", "moz-extension://")):
            return False, "Forbidden cross-site request"
        ctype = (self.headers.get("Content-Type") or "").strip().lower()
        if ctype and not ctype.startswith("application/json"):
            return False, "Content-Type must be application/json"
        return True, ""

    def _cors_origin(self) -> str:
        origin = self.headers.get("Origin") or ""
        if origin.startswith(("chrome-extension://", "moz-extension://", "http://127.0.0.1", "http://localhost")):
            return origin
        return ""

    def _send_cors_headers(self) -> None:
        orig = self._cors_origin()
        if orig:
            self.send_header("Access-Control-Allow-Origin", orig)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.end_headers()

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        filename: str | None = None,
        status: int = 200,
    ) -> None:
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type)
        if filename:
            safe_fn = filename.replace('"', "")
            self.send_header("Content-Disposition", f'attachment; filename="{safe_fn}"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self, max_bytes: int = 2_000_000) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, max_bytes))
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self) -> None:
        if not self._validate_host():
            self._send_json({"ok": False, "error": "Forbidden Host"}, status=403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            html_bytes = UI_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if path in ("/favicon.ico", "/favicon.png"):
            png = _get_favicon_png()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(png)
            return

        if path == "/logo.png":
            lpath = Path(__file__).resolve().parent / "logo.png"
            if not lpath.exists():
                self.send_error(404)
                return
            raw = lpath.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/.well-known/agent.json":
            self._send_json(
                {
                    "name": "Ghost-Tab OS",
                    "description": "100% local visual Zero-RAM tab & bookmark vault with FTS5 search, constellations, scheduled backups, and multi-format export/import.",
                    "version": installer.current_version(),
                    "url": f"http://127.0.0.1:{int(vault.load_config().get('port', 4884))}",
                    "localOnly": True,
                    "authentication": {"schemes": ["none-localhost"]},
                    "capabilities": {"mcpStdio": True, "httpApi": True, "streaming": False},
                    "skills": [
                        {"id": "search", "name": "FTS5 Vault Search", "description": "Millisecond full-text search across Ghost-Tabs, sessions, and bookmarks."},
                        {"id": "constellations", "name": "Window Constellations", "description": "Inspect and thaw related tab groups from frozen browser windows."},
                        {"id": "bookmarks", "name": "Bookmark Tree", "description": "Browse bookmark folders and open folders as browser windows."},
                        {"id": "backup", "name": "Vault Backups", "description": "List, create, download, and verify compressed local snapshots."},
                        {"id": "export", "name": "Standard Export", "description": "Export all or filtered slices as Netscape HTML, JSON, Markdown, CSV, or TXT."},
                        {"id": "import", "name": "Universal Auto-Detect Import", "description": "Import Netscape HTML, Chrome Bookmarks JSON, Session Buddy JSON, CSV, Markdown, or OneTab TXT."},
                    ],
                }
            )
            return

        if path.startswith("/thumbs/"):
            fname = Path(path).name
            if not fname.endswith((".jpg", ".webp", ".png")) or "/" in fname or ".." in fname:
                self.send_error(404)
                return
            tpath = thumbnails.THUMBS_DIR / fname
            if not tpath.exists():
                self.send_error(404)
                return
            raw = tpath.read_bytes()
            ctype = "image/webp" if fname.endswith(".webp") else ("image/png" if fname.endswith(".png") else "image/jpeg")
            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "public, max-age=604800")
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/api/favicon":
            dom = (qs.get("domain") or [""])[0]
            raw = thumbnails.get_cached_domain_favicon(dom)
            max_age = 604800 if raw else 300
            body = raw if raw else _get_favicon_png()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", f"public, max-age={max_age}")
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/health":
            self._send_json({"ok": True, "version": installer.current_version(), "ts": int(time.time())})
            return

        if path == "/api/backfill-status":
            self._send_json({"ok": True, **thumbnails.get_backfill_status()})
            return

        if path == "/api/bridge/status":
            stats = vault.get_stats()
            cfg = vault.load_config()
            ov = obsidian_sync.get_obsidian_vault_path()
            ext_info = installer.extension_disk_info()
            ai_pub = ai_engine.get_public_ai_config(cfg)
            self._send_json(
                {
                    "ok": True,
                    "version": installer.current_version(),
                    "github_repo": installer.DEFAULT_GITHUB_REPO,
                    "obsidian_vault": str(ov) if ov else "",
                    "obsidian_auto_sync_enabled": bool(cfg.get("obsidian_auto_sync_enabled", False)),
                    "obsidian_auto_sync_interval_hours": int(cfg.get("obsidian_auto_sync_interval_hours") or 24),
                    "obsidian_auto_sync_days": int(cfg.get("obsidian_auto_sync_days") or 14),
                    "obsidian_last_sync_ts": int(cfg.get("obsidian_last_sync_ts") or 0),
                    "ai_enabled": ai_pub["ai_enabled"],
                    "ai_provider": ai_pub["ai_provider"],
                    "ai_model": ai_pub["ai_model"],
                    "ai_local": ai_pub["is_local"],
                    "ai_configured": ai_pub["configured"],
                    "ghost_tabs": stats["ghost_tabs"],
                    "bookmarks": stats["bookmarks"],
                    "sessions_count": stats["sessions_count"],
                    "db_mb": stats["db_mb"],
                    "extension_version": ext_info["version"],
                    "extension_fingerprint": ext_info["fingerprint"],
                    "extension_dir": ext_info["dir"],
                }
            )
            return

        if path == "/api/ai/config":
            self._send_json({"ok": True, **ai_engine.get_public_ai_config()})
            return

        if path == "/api/bridge/check-update":
            now = int(time.time())
            if not _UPDATE_CACHE["data"] or (now - _UPDATE_CACHE["ts"]) > 21600:
                _UPDATE_CACHE["data"] = installer.check_github_update()
                _UPDATE_CACHE["ts"] = now
            self._send_json(_UPDATE_CACHE["data"])
            return

        if path == "/api/overview":
            stats = vault.get_stats()
            telemetry = cb.get_comet_telemetry()
            cfg = vault.load_config()
            bm_mb = (
                round(cb.COMET_BOOKMARKS_PATH.stat().st_size / (1024 * 1024), 2)
                if cb.COMET_BOOKMARKS_PATH.exists()
                else 0.0
            )
            safe_cfg = dict(cfg)
            if safe_cfg.get("ai_api_key"):
                safe_cfg["ai_api_key"] = ""
            self._send_json(
                {
                    "stats": stats,
                    "comet": telemetry,
                    "comet_bookmarks_mb": bm_mb,
                    "config": safe_cfg,
                }
            )
            return

        if path == "/api/live":
            tabs = cb.list_live_tabs()
            telemetry = cb.get_comet_telemetry()
            self._send_json({"tabs": tabs, "comet": telemetry})
            return

        if path == "/api/search":
            q = (qs.get("q") or [""])[0]
            kind = (qs.get("kind") or ["all"])[0]
            domain = (qs.get("domain") or [""])[0]
            folder = (qs.get("folder") or [""])[0]
            session_id = (qs.get("session_id") or [""])[0]
            tag = (qs.get("tag") or [""])[0]
            limit = min(200, max(1, int((qs.get("limit") or ["80"])[0])))
            offset = max(0, int((qs.get("offset") or ["0"])[0]))
            items, ms = vault.search_items(
                q,
                kind=kind,
                domain=domain,
                folder=folder,
                session_id=session_id,
                tag=tag,
                limit=limit,
                offset=offset,
            )
            self._send_json({"items": items, "elapsed_ms": ms, "count": len(items)})
            return

        if path == "/api/folders":
            prefix = (qs.get("prefix") or [""])[0]
            limit = min(200, max(1, int((qs.get("limit") or ["120"])[0])))
            offset = max(0, int((qs.get("offset") or ["0"])[0]))
            res = vault.list_folder_view(prefix, limit=limit, offset=offset)
            self._send_json(res)
            return

        if path == "/api/folders/search":
            q = (qs.get("q") or [""])[0]
            limit = min(100, max(1, int((qs.get("limit") or ["40"])[0])))
            res = vault.search_folders(q, limit=limit)
            self._send_json(res)
            return

        if path == "/api/folder-preview":
            folder = (qs.get("folder") or [""])[0]
            limit = min(60, max(1, int((qs.get("limit") or ["30"])[0])))
            res = vault.get_folder_preview(folder, limit=limit)
            self._send_json(res)
            return

        if path == "/api/recent-batches":
            limit = min(30, max(1, int((qs.get("limit") or ["12"])[0])))
            self._send_json({"batches": vault.get_recent_batches(limit=limit)})
            return

        if path == "/api/constellation":
            item_id_raw = (qs.get("item_id") or [""])[0]
            item_id = int(item_id_raw) if item_id_raw.isdigit() else None
            session_id = (qs.get("session_id") or [""])[0]
            folder = (qs.get("folder") or [""])[0]
            domain = (qs.get("domain") or [""])[0]
            limit = min(80, max(1, int((qs.get("limit") or ["60"])[0])))
            res = vault.get_constellation(
                item_id=item_id,
                session_id=session_id,
                folder=folder,
                domain=domain,
                limit=limit,
            )
            self._send_json(res)
            return

        if path == "/api/clusters":
            conn = vault.get_conn()
            rows = conn.execute(
                """
                SELECT domain, COUNT(*) as cnt
                FROM items
                WHERE status != 'trashed' AND kind='ghost_tab' AND domain != ''
                GROUP BY domain
                ORDER BY cnt DESC
                LIMIT 24
                """
            ).fetchall()
            clusters = []
            for r in rows:
                dom = r["domain"]
                sample = [
                    dict(x)
                    for x in conn.execute(
                        "SELECT id, title, url, frozen_at, tags, excerpt, thumb, domain FROM items WHERE status!='trashed' AND kind='ghost_tab' AND domain=? ORDER BY frozen_at DESC LIMIT 10",
                        (dom,),
                    ).fetchall()
                ]
                clusters.append({"domain": dom, "count": r["cnt"], "items": sample})
            conn.close()
            self._send_json({"clusters": clusters})
            return

        if path == "/api/domain-stats":
            range_key = (qs.get("range") or ["24h"])[0]
            sort = (qs.get("sort") or ["desc"])[0]
            q = (qs.get("q") or [""])[0]
            try:
                limit = min(500, max(1, int((qs.get("limit") or ["200"])[0])))
            except ValueError:
                limit = 200
            self._send_json(
                history_stats.get_domain_stats(
                    range_key=range_key,
                    sort=sort,
                    query=q,
                    limit=limit,
                )
            )
            return

        if path == "/api/domain-stats/urls":
            dom = (qs.get("domain") or [""])[0]
            range_key = (qs.get("range") or ["24h"])[0]
            try:
                limit = min(100, max(1, int((qs.get("limit") or ["30"])[0])))
            except ValueError:
                limit = 30
            self._send_json(
                history_stats.get_domain_urls(
                    domain=dom,
                    range_key=range_key,
                    limit=limit,
                )
            )
            return

        if path == "/api/backups":
            cfg = vault.load_config()
            self._send_json(
                {
                    "ok": True,
                    "dir": str(backup_manager.get_backup_dir(cfg)),
                    "backups": backup_manager.list_backups(cfg),
                }
            )
            return

        if path == "/api/backups/download":
            name = (qs.get("name") or [""])[0]
            try:
                cfg = vault.load_config()
                bpath = backup_manager._safe_backup_path(name, cfg)
                if not bpath.exists():
                    self._send_json({"ok": False, "error": "Backup not found"}, status=404)
                    return
                ctype = "application/gzip" if bpath.name.endswith(".gz") else "application/octet-stream"
                self._send_bytes(bpath.read_bytes(), ctype, filename=bpath.name)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/export":
            scope = (qs.get("scope") or ["all"])[0]
            fmt = (qs.get("fmt") or ["json"])[0]
            folder = (qs.get("folder") or [""])[0]
            try:
                res = backup_manager.export_vault(scope=scope, fmt=fmt, folder=folder)
                self._send_bytes(res["data"].encode("utf-8"), res["mime"], filename=res["filename"])
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        self._send_json({"error": "not found"}, status=404)

    def do_POST(self) -> None:
        ok_csrf, csrf_err = self._validate_post_csrf()
        if not ok_csrf:
            self._send_json({"ok": False, "error": csrf_err}, status=403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._read_json(max_bytes=25_000_000 if path == "/api/import" else 2_000_000)

        try:
            if path == "/api/focus":
                ok = cb.focus_live_tab(int(body["window_idx"]), int(body["tab_idx"]))
                self._send_json({"ok": ok})
                return

            if path == "/api/thaw":
                res = cb.thaw_item(
                    int(body["id"]),
                    new_window=bool(body.get("new_window", False)),
                    background=bool(body.get("background", False)),
                    pop_from_ghost=bool(body.get("pop_from_ghost", True)),
                )
                self._send_json(res)
                return

            if path == "/api/thaw-batch":
                ids = body.get("ids") or []
                res = cb.thaw_batch(
                    ids,
                    new_window=bool(body.get("new_window", False)),
                    background=bool(body.get("background", True)),
                    pop_from_ghost=bool(body.get("pop_from_ghost", True)),
                )
                self._send_json(res)
                return

            if path == "/api/thaw-constellation":
                item_id_val = body.get("item_id")
                item_id = int(item_id_val) if item_id_val is not None and str(item_id_val).isdigit() else None
                res = cb.thaw_constellation(
                    item_id=item_id,
                    session_id=str(body.get("session_id") or ""),
                    folder=str(body.get("folder") or ""),
                    domain=str(body.get("domain") or ""),
                    new_window=bool(body.get("new_window", True)),
                    background=bool(body.get("background", False)),
                    pop_from_ghost=bool(body.get("pop_from_ghost", True)),
                )
                self._send_json(res)
                return

            if path == "/api/open-folder":
                res = cb.open_folder_in_comet(
                    str(body.get("folder") or ""),
                    new_window=bool(body.get("new_window", True)),
                    background=bool(body.get("background", False)),
                    limit=int(body.get("limit", 40)),
                )
                self._send_json(res)
                return

            if path == "/api/bookmarks/add":
                iid_val = body.get("item_id")
                iid = int(iid_val) if iid_val is not None and str(iid_val).isdigit() else None
                res = cb.add_bookmark_to_folder(
                    url=str(body.get("url") or ""),
                    title=str(body.get("title") or ""),
                    folder=str(body.get("folder") or ""),
                    item_id=iid,
                )
                self._send_json(res)
                return

            if path == "/api/open-url":
                target_url = str(body.get("url") or "").strip()
                if not target_url.startswith(("http://", "https://")):
                    self._send_json({"ok": False, "error": "Only http:// and https:// URLs are allowed"}, status=400)
                    return
                ok = cb.open_url_in_comet(
                    target_url,
                    new_window=bool(body.get("new_window", False)),
                    background=bool(body.get("background", False)),
                )
                self._send_json({"ok": ok})
                return

            if path == "/api/snapshot-all":
                res = cb.snapshot_all_live_tabs(close_after=False, keep_window_1=False)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-inactive":
                res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=True)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-all":
                res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=False)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/merge-windows":
                res = cb.merge_all_windows(skip_media=bool(body.get("skip_media", True)))
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-window":
                res = cb.freeze_window(
                    int(body["window_idx"]),
                    name=str(body.get("name") or ""),
                    close_after=bool(body.get("close_after", True)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-tab":
                res = cb.freeze_single_tab(
                    int(body["window_idx"]),
                    int(body["tab_idx"]),
                    close_after=bool(body.get("close_after", True)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/context-swap":
                res = cb.context_swap_session(
                    str(body["session_id"]),
                    freeze_current_window=bool(body.get("freeze_current", True)),
                )
                self._send_json(res)
                return

            if path == "/api/item-action":
                item_id = int(body["id"])
                action = str(body["action"])
                conn = vault.get_conn()
                with conn:
                    if action == "pin":
                        conn.execute("UPDATE items SET pinned = CASE WHEN pinned=1 THEN 0 ELSE 1 END WHERE id=?", (item_id,))
                    elif action == "trash":
                        conn.execute("UPDATE items SET status='trashed' WHERE id=?", (item_id,))
                    elif action == "archive":
                        conn.execute("UPDATE items SET kind='archive', status='cold' WHERE id=?", (item_id,))
                    elif action == "thawed":
                        conn.execute(
                            "UPDATE items SET last_opened_at=?, visit_count=visit_count+1, status=CASE WHEN kind='ghost_tab' THEN 'thawed' ELSE status END WHERE id=?",
                            (int(time.time()), item_id),
                        )
                    elif action == "restore_ghost":
                        conn.execute("UPDATE items SET kind='ghost_tab', status='warm' WHERE id=?", (item_id,))
                conn.close()
                self._send_json({"ok": True})
                return

            if path == "/api/config":
                cfg = vault.load_config()
                for k in (
                    "auto_reaper_enabled",
                    "idle_minutes",
                    "max_live_tabs",
                    "max_comet_ram_gb",
                    "min_tab_grace_minutes",
                    "enrich_on_freeze",
                    "whitelist_domains",
                    "auto_backup_enabled",
                    "auto_backup_interval_hours",
                    "auto_backup_keep_count",
                    "auto_backup_dir",
                    "auto_backup_format",
                    "obsidian_vault",
                    "obsidian_auto_sync_enabled",
                    "obsidian_auto_sync_interval_hours",
                    "obsidian_auto_sync_days",
                ):
                    if k not in body:
                        continue
                    if k in ("auto_backup_enabled", "obsidian_auto_sync_enabled"):
                        cfg[k] = bool(body[k])
                    elif k in ("auto_backup_interval_hours", "obsidian_auto_sync_interval_hours"):
                        cfg[k] = max(1, min(720, int(body[k])))
                    elif k == "obsidian_auto_sync_days":
                        cfg[k] = max(1, min(90, int(body[k])))
                    elif k == "auto_backup_keep_count":
                        cfg[k] = max(1, min(100, int(body[k])))
                    elif k in ("auto_backup_dir", "obsidian_vault"):
                        cfg[k] = str(body[k] or "").strip()
                    elif k == "auto_backup_format":
                        v = str(body[k] or "sqlite_gz").strip().lower()
                        if v in ("sqlite_gz", "json_gz"):
                            cfg[k] = v
                    else:
                        cfg[k] = body[k]
                vault.save_config(cfg)
                safe_cfg = dict(cfg)
                if safe_cfg.get("ai_api_key"):
                    safe_cfg["ai_api_key"] = ""
                self._send_json({"ok": True, "config": safe_cfg})
                return

            if path == "/api/ai/config":
                try:
                    res = ai_engine.save_ai_config(body)
                    self._send_json({"ok": True, **res})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/ai/models":
                try:
                    res = ai_engine.list_models(override=body if isinstance(body, dict) and body else None)
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/ai/test":
                res = ai_engine.test_connection(override=body if isinstance(body, dict) and body else None)
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/ai/analyze":
                try:
                    res = ai_engine.analyze_tabs(
                        query=str(body.get("query") or ""),
                        scope=str(body.get("scope") or "ghost"),
                        days=int(body.get("days") or 30),
                        max_items=int(body["max_items"]) if body.get("max_items") else None,
                        extra_tabs=body.get("tabs") if isinstance(body.get("tabs"), list) else None,
                        lang=str(body.get("lang") or "de"),
                    )
                    self._send_json(res, status=200 if res.get("ok") else 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
                return

            if path == "/api/ai/organize":
                try:
                    res = ai_engine.organize_tabs(
                        scope=str(body.get("scope") or "ghost"),
                        days=int(body.get("days") or 30),
                        max_items=int(body["max_items"]) if body.get("max_items") else None,
                        extra_tabs=body.get("tabs") if isinstance(body.get("tabs"), list) else None,
                        lang=str(body.get("lang") or "de"),
                        instruction=str(body.get("instruction") or ""),
                    )
                    self._send_json(res, status=200 if res.get("ok") else 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
                return

            if path == "/api/ai/apply-organization":
                try:
                    res = ai_engine.apply_companion_organization(
                        body.get("clusters") if isinstance(body.get("clusters"), list) else []
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
                return

            if path == "/api/reaper/tick":
                res = cb.run_reaper_tick()
                self._send_json({"ok": True, **res})
                return

            if path == "/api/slim-bookmarks":
                res = cb.slim_comet_bookmarks(restart_comet=True)
                self._send_json(res)
                return

            if path == "/api/thumbs/enrich-visible":
                raw_ids = body.get("ids") if isinstance(body.get("ids"), list) else []
                res = thumbnails.enrich_item_ids(
                    raw_ids,
                    allow_headless=bool(body.get("allow_headless", False)),
                )
                self._send_json(res)
                return

            if path == "/api/backfill-thumbs":
                raw_ids = body.get("ids") if isinstance(body.get("ids"), list) else None
                res = thumbnails.backfill_ghost_thumbnails(
                    limit=int(body.get("limit", 250)),
                    async_run=bool(body.get("async", False)),
                    kind=str(body.get("kind") or "ghost_tab"),
                    folder=str(body.get("folder") or ""),
                    domain=str(body.get("domain") or ""),
                    item_ids=raw_ids,
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/bridge/sync-tab":
                res = native_host.handle_message({"action": "sync_tab", **body})
                self._send_json(res)
                return

            if path == "/api/bridge/protected-tabs":
                res = cb.update_protected_tabs(
                    media_urls=body.get("media_urls") if isinstance(body.get("media_urls"), list) else [],
                    protected_urls=body.get("protected_urls") if isinstance(body.get("protected_urls"), list) else [],
                )
                self._send_json(res)
                return

            if path == "/api/bridge/obsidian-sync":
                res = obsidian_sync.sync_ghost_tabs_to_obsidian(days=int(body.get("days", 14)))
                self._send_json(res)
                return

            if path == "/api/bridge/update":
                res = installer.self_update_from_github()
                self._send_json(res)
                return

            if path == "/api/bridge/update-extension":
                res = installer.update_extension_from_github(force=bool(body.get("force", False)))
                self._send_json(res)
                return

            if path == "/api/backups/create":
                fmt = str(body.get("fmt") or "sqlite_gz")
                try:
                    res = backup_manager.create_backup(fmt=fmt, kind="manual")
                    self._send_json({"ok": True, "backup": res})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/backups/restore":
                name = str(body.get("name") or "")
                try:
                    res = backup_manager.restore_backup(name)
                    self._send_json(res)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=404)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/backups/delete":
                name = str(body.get("name") or "")
                try:
                    res = backup_manager.delete_backup(name)
                    self._send_json(res)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=404)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/import":
                content = str(body.get("content") or "")
                fmt = str(body.get("fmt") or "auto")
                target_kind = str(body.get("target_kind") or "")
                target_folder = str(body.get("target_folder") or "")
                try:
                    res = backup_manager.import_content(
                        content=content,
                        fmt=fmt,
                        target_kind=target_kind,
                        target_folder=target_folder,
                    )
                    self._send_json(res)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            self._send_json({"error": "unknown endpoint"}, status=404)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=500)


def main() -> None:
    vault.init_db()
    cfg = vault.load_config()
    port = int(cfg.get("port", 4884))

    reaper_thread = threading.Thread(target=_reaper_loop, daemon=True)
    reaper_thread.start()

    server = ThreadingHTTPServer(("127.0.0.1", port), TabOSHandler)
    print(f"Ghost-Tab OS running at http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
