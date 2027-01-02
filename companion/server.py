#!/usr/bin/env python3
"""
Ghost-Tab OS — Lightweight Local HTTP Server & Background Reaper Daemon
Listens on 127.0.0.1:4884, uses ~20 MB RAM, serves Spatial Tab Canvas + JSON API.
"""

from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from functools import lru_cache
import json
import re
import sqlite3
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

import installer
import vault

UI_PATH = HERE / "ui.html"
_FAVICON_PNG: bytes | None = None
_UPDATE_CACHE: dict[str, Any] = {"ts": 0, "data": None}


def _get_favicon_png() -> bytes:
    global _FAVICON_PNG
    if _FAVICON_PNG is None:
        icon = HERE.parent / "extension" / "icons" / "icon32.png"
        _FAVICON_PNG = (icon if icon.exists() else HERE / "logo.png").read_bytes()
    return _FAVICON_PNG


def _reaper_loop() -> None:
    last_ext_check = 0.0
    last_backup_check = 0.0
    last_obsidian_check = 0.0
    while True:
        try:
            cfg = vault.load_config()
            res = {}
            if cfg.get("auto_reaper_enabled"):
                import comet_bridge as cb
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
                bak_res = None
                if cfg.get("auto_backup_enabled"):
                    import backup_manager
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
                obs_res = None
                if cfg.get("obsidian_auto_sync_enabled"):
                    import obsidian_sync
                    obs_res = obsidian_sync.maybe_run_scheduled_obsidian_sync(cfg)
                if obs_res:
                    print(
                        f"[obsidian] auto-sync exported {obs_res.get('tabs_exported', 0)} tabs -> {obs_res.get('file')}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[obsidian] auto-sync error: {exc}", flush=True)

        time.sleep(60)


JSON_TYPE = "application/json; charset=utf-8"
VAULT_READS = {
    "/api/overview", "/api/search", "/api/folders", "/api/folders/search",
    "/api/folder-preview", "/api/recent-batches", "/api/constellation",
    "/api/clusters", "/api/export",
}


def _stamp(path):
    try:
        st = path.stat()
        return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return None


def _gzip_accepted(header):
    for part in header.lower().split(","):
        token, _, params = part.partition(";")
        if token.strip() == "gzip":
            return not params or bool(re.fullmatch(r"\s*q\s*=\s*(?:1(?:\.0{0,3})?|0?\.\d{0,2}[1-9]0*)\s*", params))
    return False


def _encode(data, compress):
    if compress and len(data) >= 768:
        import zlib
        encoder = zlib.compressobj(5, wbits=31)
        return encoder.compress(data) + encoder.flush(), True
    return data, False


def _json(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()


@lru_cache(maxsize=2)
def _html(stamp, compress):
    from hashlib import sha256
    data, encoded = _encode(UI_PATH.read_bytes(), compress)
    return data, encoded, '"' + sha256(data).hexdigest() + '"'


def _query(path, qs, conn):
    def arg(key, default=""):
        return qs.get(key, [default])[0]

    def limit(default, maximum=200):
        return min(maximum, max(1, int(arg("limit", default))))

    if path == "/api/overview":
        return vault.get_stats(conn=conn)
    if path == "/api/search":
        items, ms = vault.search_items(
            arg("q"), kind=arg("kind", "all"), domain=arg("domain"), folder=arg("folder"),
            session_id=arg("session_id"), tag=arg("tag"), limit=limit(80),
            offset=max(0, int(arg("offset", 0))), conn=conn,
        )
        return {"items": items, "elapsed_ms": ms, "count": len(items)}
    if path == "/api/folders":
        return vault.list_folder_view(arg("prefix"), limit(120), max(0, int(arg("offset", 0))), conn=conn)
    if path == "/api/folders/search":
        return vault.search_folders(arg("q"), limit(40, 100), conn=conn)
    if path == "/api/folder-preview":
        return vault.get_folder_preview(arg("folder"), limit(30, 60), conn=conn)
    if path == "/api/recent-batches":
        return {"batches": vault.get_recent_batches(limit(12, 30), conn=conn)}
    if path == "/api/constellation":
        item = arg("item_id")
        return vault.get_constellation(
            item_id=int(item) if item.isdigit() else None, session_id=arg("session_id"),
            folder=arg("folder"), domain=arg("domain"), limit=limit(60, 80), conn=conn,
        )
    if path == "/api/clusters":
        return {"clusters": vault.get_clusters(conn=conn)}
    raise ValueError("Unknown query")


class VaultResponses:
    """One serialized read-only snapshot at a time. Never hold it during network I/O."""

    def __init__(self):
        self.lock = threading.RLock()
        self.reader = None
        self.entries = OrderedDict()
        self.size = 0
        self.version = self.identity = None

    def close(self):
        with self.lock:
            self.entries.clear()
            self.size = 0
            if self.reader is not None:
                self.reader.close()
                self.reader = None
            self.version = self.identity = None

    def _sync(self):
        stamp = _stamp(vault.DB_PATH)
        if not stamp or stamp[:2] != self.identity:
            self.close()
            if not stamp:
                raise FileNotFoundError("Vault unavailable")
            self.reader = sqlite3.connect(vault.DB_PATH.as_uri() + "?mode=ro", uri=True,
                                          timeout=5, check_same_thread=False)
            self.reader.row_factory = sqlite3.Row
            self.reader.execute("PRAGMA cache_size=-1024")
            self.identity = stamp[:2]
        # data_version is comparable only on the same connection. It catches
        # external WAL commits even when the main file timestamp hasn't moved.
        version = stamp, self.reader.execute("PRAGMA data_version").fetchone()[0]
        if version != self.version:
            self.entries.clear()
            self.size = 0
            self.version = version

    def get(self, path, query, compress):
        export = path == "/api/export"
        overview = path == "/api/overview"
        extra = None
        if overview:
            import comet_bridge as cb
            extra = _stamp(vault.CONFIG_PATH), _stamp(cb.COMET_BOOKMARKS_PATH)
        key = path, query, compress, extra
        with self.lock:
            self._sync()
            hit = self.entries.get(key)
            if hit and hit[0] > time.monotonic():
                self.entries.move_to_end(key)
                return hit[1]
            generation = self.version
            reader = self.reader
            qs = urllib.parse.parse_qs(query)
            if not export:
                reader.execute("BEGIN")
                try:
                    payload = _query(path, qs, reader)
                finally:
                    reader.rollback()

        mime, filename = JSON_TYPE, None
        if export:
            import backup_manager
            result = backup_manager.export_vault(
                scope=qs.get("scope", ["all"])[0], fmt=qs.get("fmt", ["json"])[0],
                folder=qs.get("folder", [""])[0],
            )
            mime, filename = result["mime"], result["filename"]
            data = result["data"].encode()
        else:
            if overview:
                cfg = vault.load_config()
                cfg["ai_api_key"] = ""
                payload = {
                    "stats": payload, "config": cfg, "comet": cb.get_comet_telemetry(),
                    "comet_bookmarks_mb": round(extra[1][3] / 1048576, 2) if extra[1] else 0.0,
                }
            data = _json(payload)
        data, encoded = _encode(data, compress)
        result = data, mime, filename, encoded
        ttl = 1 if export or overview else 60
        with self.lock:
            if (self.version == generation and self.reader is reader
                    and len(data) <= 512 * 1024 and len(query) <= 4096):
                previous = self.entries.pop(key, None)
                if previous:
                    self.size -= len(previous[1][0])
                self.entries[key] = time.monotonic() + ttl, result
                self.size += len(data)
                while self.size > 2 * 1024 * 1024 or len(self.entries) > 96:
                    self.size -= len(self.entries.popitem(last=False)[1][1][0])
        return result


_RESPONSES = VaultResponses()
_LOCAL = r"(?:localhost|127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?"
_EXTENSION = re.compile(r"(?:chrome|moz)-extension://[a-z0-9_-]+", re.I)


def _ai_error_status(exc: Exception) -> int:
    if isinstance(exc, ValueError):
        return 400
    msg = str(exc).lower()
    if isinstance(exc, (TimeoutError, OSError)) or "connection failed" in msg or "timed out" in msg:
        return 503
    if msg.startswith("http "):
        return 502
    return 500


def _local(value):
    match = re.fullmatch(_LOCAL, value, re.I)
    return bool(match and (not match[1] or int(match[1]) <= 65535))


class TabOSHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Vary", "Origin, Accept-Encoding")
        super().end_headers()

    def _validate_host(self) -> bool:
        hosts = self.headers.get_all("Host", [])
        if not hosts:
            return self.request_version == "HTTP/1.0"
        return len(hosts) == 1 and _local(hosts[0].strip())

    def _cors_origin(self) -> str:
        origins = self.headers.get_all("Origin", [])
        if len(origins) != 1:
            return ""
        origin = origins[0].strip()
        if _EXTENSION.fullmatch(origin) or (origin.lower().startswith("http://") and _local(origin[7:])):
            return origin
        return ""

    def _trusted_source(self):
        origin = self._cors_origin()
        if "Origin" in self.headers and not origin:
            return False
        sites = self.headers.get_all("Sec-Fetch-Site", [])
        return (not sites or (len(sites) == 1 and sites[0].strip().lower() in
                              ("none", "same-origin", "same-site")) or bool(_EXTENSION.fullmatch(origin)))

    def _validate_post_csrf(self) -> tuple[bool, str]:
        if not self._validate_host():
            return False, "Forbidden Host header"
        if not self._trusted_source():
            return False, "Forbidden Origin"
        if "Content-Type" in self.headers and self.headers.get_content_type() != "application/json":
            return False, "Content-Type must be application/json"
        return True, ""

    def _send_cors_headers(self) -> None:
        orig = self._cors_origin()
        if orig:
            self.send_header("Access-Control-Allow-Origin", orig)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self) -> None:
        if not self._validate_host() or not self._trusted_source():
            self.send_error(403)
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.end_headers()

    def _send_json(self, payload: Any, status: int = 200) -> None:
        data, encoded = _encode(_json(payload), self._compress() and status == 200)
        self._send_bytes(data, JSON_TYPE, status=status, encoded=encoded)

    def _compress(self):
        return _gzip_accepted(self.headers.get("Accept-Encoding", ""))

    def _send_bytes(self, data, content_type, filename=None, encoded=False, *, status=200, etag=None):
        tags = [s.strip().removeprefix("W/") for s in self.headers.get("If-None-Match", "").split(",")]
        unchanged = etag and (etag in tags or "*" in tags)
        self.send_response(304 if unchanged else status)
        self._send_cors_headers()
        self.send_header("Cache-Control", "private, no-cache" if etag else "no-store")
        if etag:
            self.send_header("ETag", etag)
        if unchanged:
            self.end_headers()
            return
        if encoded:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", content_type)
        if filename:
            safe_fn = re.sub(r'[\r\n"]', "", filename)
            self.send_header("Content-Disposition", f'attachment; filename="{safe_fn}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self, max_bytes: int = 2_000_000) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > max_bytes:
            raise ValueError("Request too large")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object")
        return payload

    def do_GET(self) -> None:
        try:
            self._get()
        except (ValueError, OverflowError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)
        except (sqlite3.Error, FileNotFoundError):
            self._send_json({"ok": False, "error": "Vault unavailable"}, status=503)

    def _get(self):
        if not self._validate_host():
            self._send_json({"ok": False, "error": "Forbidden Host"}, status=403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path in ("/api/export", "/api/backups/download") and not self._trusted_source():
            self._send_json({"ok": False, "error": "Forbidden Origin"}, status=403)
            return
        if path in VAULT_READS:
            self._send_bytes(*_RESPONSES.get(path, parsed.query, self._compress()))
            return
        if path in ("/", "/index.html"):
            data, encoded, tag = _html(_stamp(UI_PATH), self._compress())
            self._send_bytes(data, "text/html; charset=utf-8", encoded=encoded, etag=tag)
            return
        qs = urllib.parse.parse_qs(parsed.query)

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
            tpath = vault.DATA_DIR / "thumbs" / fname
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
            import thumbnails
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
            import thumbnails
            self._send_json({"ok": True, **thumbnails.get_backfill_status()})
            return

        if path == "/api/bridge/status":
            import obsidian_sync
            import ai_engine
            stats = vault.get_stats(counts_only=True)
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
            import ai_engine
            self._send_json({"ok": True, **ai_engine.get_public_ai_config()})
            return

        if path == "/api/bridge/check-update":
            now = int(time.time())
            if not _UPDATE_CACHE["data"] or (now - _UPDATE_CACHE["ts"]) > 21600:
                _UPDATE_CACHE["data"] = installer.check_github_update()
                _UPDATE_CACHE["ts"] = now
            self._send_json(_UPDATE_CACHE["data"])
            return

        if path == "/api/live":
            import comet_bridge as cb
            tabs = cb.list_live_tabs()
            telemetry = cb.get_comet_telemetry()
            self._send_json({"tabs": tabs, "comet": telemetry})
            return

        if path == "/api/domain-stats":
            import history_stats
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
            import history_stats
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
            import backup_manager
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
            import backup_manager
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

        self._send_json({"error": "not found"}, status=404)

    def do_POST(self) -> None:
        ok_csrf, csrf_err = self._validate_post_csrf()
        if not ok_csrf:
            self._send_json({"ok": False, "error": csrf_err}, status=403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            body = self._read_json(max_bytes=25_000_000 if path == "/api/import" else 2_000_000)
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        try:
            if path == "/api/focus":
                import comet_bridge as cb
                ok = cb.focus_live_tab(int(body["window_idx"]), int(body["tab_idx"]))
                self._send_json({"ok": ok})
                return

            if path == "/api/thaw":
                import comet_bridge as cb
                res = cb.thaw_item(
                    int(body["id"]),
                    new_window=bool(body.get("new_window", False)),
                    background=bool(body.get("background", False)),
                    pop_from_ghost=bool(body.get("pop_from_ghost", True)),
                )
                self._send_json(res)
                return

            if path == "/api/thaw-batch":
                import comet_bridge as cb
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
                import comet_bridge as cb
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
                import comet_bridge as cb
                res = cb.open_folder_in_comet(
                    str(body.get("folder") or ""),
                    new_window=bool(body.get("new_window", True)),
                    background=bool(body.get("background", False)),
                    limit=int(body.get("limit", 40)),
                )
                self._send_json(res)
                return

            if path == "/api/bookmarks/add":
                import comet_bridge as cb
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
                import comet_bridge as cb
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
                import comet_bridge as cb
                res = cb.snapshot_all_live_tabs(close_after=False, keep_window_1=False)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-inactive":
                import comet_bridge as cb
                res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=True)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-all":
                import comet_bridge as cb
                res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=False)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/merge-windows":
                import comet_bridge as cb
                res = cb.merge_all_windows(skip_media=bool(body.get("skip_media", True)))
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-window":
                import comet_bridge as cb
                res = cb.freeze_window(
                    int(body["window_idx"]),
                    name=str(body.get("name") or ""),
                    close_after=bool(body.get("close_after", True)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/freeze-tab":
                import comet_bridge as cb
                res = cb.freeze_single_tab(
                    int(body["window_idx"]),
                    int(body["tab_idx"]),
                    close_after=bool(body.get("close_after", True)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/context-swap":
                import comet_bridge as cb
                res = cb.context_swap_session(
                    str(body["session_id"]),
                    freeze_current_window=bool(body.get("freeze_current", True)),
                )
                self._send_json(res)
                return

            if path == "/api/item-action":
                item_id = int(body["id"])
                action = str(body["action"])
                if action not in {"pin", "trash", "archive", "thawed", "restore_ghost"}:
                    self._send_json({"ok": False, "error": "Unknown item action"}, status=400)
                    return
                with closing(vault.get_conn()) as conn, conn:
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
                import ai_engine
                try:
                    res = ai_engine.save_ai_config(body)
                    self._send_json({"ok": True, **res})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/ai/models":
                import ai_engine
                try:
                    res = ai_engine.list_models(override=body if isinstance(body, dict) and body else None)
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/ai/test":
                import ai_engine
                res = ai_engine.test_connection(override=body if isinstance(body, dict) and body else None)
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/ai/analyze":
                import ai_engine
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
                    self._send_json({"ok": False, "error": str(exc)}, status=_ai_error_status(exc))
                return

            if path == "/api/ai/organize":
                import ai_engine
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
                    self._send_json({"ok": False, "error": str(exc)}, status=_ai_error_status(exc))
                return

            if path == "/api/ai/apply-organization":
                import ai_engine
                try:
                    res = ai_engine.apply_companion_organization(
                        body.get("clusters") if isinstance(body.get("clusters"), list) else []
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=_ai_error_status(exc))
                return

            if path == "/api/reaper/tick":
                import comet_bridge as cb
                res = cb.run_reaper_tick()
                self._send_json({"ok": True, **res})
                return

            if path == "/api/slim-bookmarks":
                import comet_bridge as cb
                res = cb.slim_comet_bookmarks(restart_comet=True)
                self._send_json(res)
                return

            if path == "/api/thumbs/enrich-visible":
                import thumbnails
                raw_ids = body.get("ids") if isinstance(body.get("ids"), list) else []
                res = thumbnails.enrich_item_ids(
                    raw_ids,
                    allow_headless=bool(body.get("allow_headless", False)),
                )
                self._send_json(res)
                return

            if path == "/api/backfill-thumbs":
                import thumbnails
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
                import native_host
                res = native_host.handle_message({"action": "sync_tab", **body})
                self._send_json(res)
                return

            if path == "/api/bridge/protected-tabs":
                import comet_bridge as cb
                res = cb.update_protected_tabs(
                    media_urls=body.get("media_urls") if isinstance(body.get("media_urls"), list) else [],
                    protected_urls=body.get("protected_urls") if isinstance(body.get("protected_urls"), list) else [],
                )
                self._send_json(res)
                return

            if path == "/api/bridge/obsidian-sync":
                import obsidian_sync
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
                import backup_manager
                fmt = str(body.get("fmt") or "sqlite_gz")
                try:
                    res = backup_manager.create_backup(fmt=fmt, kind="manual")
                    self._send_json({"ok": True, "backup": res})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/backups/restore":
                import backup_manager
                name = str(body.get("name") or "")
                try:
                    with _RESPONSES.lock:
                        _RESPONSES.close()
                        res = backup_manager.restore_backup(name)
                    self._send_json(res)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=404)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if path == "/api/backups/delete":
                import backup_manager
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
                import backup_manager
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


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 128


def main() -> None:
    vault.init_db()
    cfg = vault.load_config()
    port = int(cfg.get("port", 4884))

    reaper_thread = threading.Thread(target=_reaper_loop, daemon=True)
    reaper_thread.start()

    server = LocalServer(("127.0.0.1", port), TabOSHandler)
    print(f"Ghost-Tab OS running at http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        _RESPONSES.close()


if __name__ == "__main__":
    main()
