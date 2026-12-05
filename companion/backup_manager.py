"""Backup, multi-format export, and universal import engine for Ghost-Tab OS.

Uses only Python standard library modules (`sqlite3`, `gzip`, `json`, `csv`,
`html`, `html.parser`, `io`, `os`, `re`, `shutil`, `tempfile`, `time`, `datetime`).
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
from html import escape as html_escape, unescape as html_unescape
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
from typing import Any

import vault

BACKUP_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
ALLOWED_BACKUP_SUFFIXES = (".db.gz", ".sqlite.gz", ".json.gz", ".json", ".db")
ALLOWED_EXPORT_SCOPES = ("ghost_tabs", "sessions", "bookmarks", "folder", "all")
ALLOWED_EXPORT_FORMATS = ("html", "json", "md", "csv", "txt")

_TIMESTAMP_PREFIX_RE = re.compile(r"[-_](\d{8}[-_]\d{6})")


def get_backup_dir(cfg: dict[str, Any] | None = None) -> Path:
    """Resolve and ensure the target backup directory."""
    vault.ensure_dirs()
    if cfg is None:
        cfg = vault.load_config()
    raw = str(cfg.get("auto_backup_dir") or "").strip()
    target = Path(raw).expanduser() if raw else vault.BACKUP_DIR
    target.mkdir(parents=True, exist_ok=True)
    return target


def _safe_backup_path(filename: str, cfg: dict[str, Any] | None = None) -> Path:
    """Validate a backup filename strictly against path traversal and resolve it."""
    name = (filename or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("Invalid backup filename")
    if not BACKUP_NAME_RE.match(name):
        raise ValueError("Invalid characters in backup filename")
    if not any(name.endswith(sfx) for sfx in ALLOWED_BACKUP_SUFFIXES):
        raise ValueError("Unsupported backup file extension")
    base = get_backup_dir(cfg).resolve()
    resolved = (base / name).resolve()
    if resolved.parent != base:
        raise ValueError("Path escapes backup directory")
    return resolved


def _format_from_name(name: str) -> str:
    if name.endswith(".json.gz") or name.endswith(".json"):
        return "json_gz" if name.endswith(".gz") else "json"
    return "sqlite_gz"


def _kind_from_name(name: str) -> str:
    if name.startswith("auto-backup-"):
        return "auto"
    if name.startswith("pre-restore-"):
        return "pre_restore"
    return "manual"


def _parse_created_at(name: str, mtime: float) -> int:
    m = _TIMESTAMP_PREFIX_RE.search(name)
    if m:
        raw = m.group(1).replace("_", "-")
        try:
            dt = datetime.strptime(raw, "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
            return int(dt.timestamp())
        except ValueError:
            pass
    return int(mtime)


def _prune_auto_backups(bdir: Path, keep_count: int) -> int:
    """Keep only the newest `keep_count` auto-backup-* files."""
    if keep_count <= 0:
        return 0
    autos = sorted(
        (
            p
            for p in bdir.iterdir()
            if p.is_file()
            and p.name.startswith("auto-backup-")
            and any(p.name.endswith(sfx) for sfx in ALLOWED_BACKUP_SUFFIXES)
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in autos[keep_count:]:
        try:
            old.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def create_backup(
    fmt: str = "sqlite_gz",
    kind: str = "manual",
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a compressed SQLite or JSON backup of the vault and return metadata."""
    if cfg is None:
        cfg = vault.load_config()
    bdir = get_backup_dir(cfg)
    fmt_clean = (fmt or "sqlite_gz").strip().lower()
    if fmt_clean not in ("sqlite_gz", "json_gz"):
        raise ValueError(f"Unsupported backup format: {fmt}")
    kind_clean = (kind or "manual").strip().lower()
    prefix_map = {
        "auto": "auto-backup",
        "pre_restore": "pre-restore",
        "manual": "manual-backup",
    }
    prefix = prefix_map.get(kind_clean, "manual-backup")
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    if fmt_clean == "sqlite_gz":
        filename = f"{prefix}-{ts}.db.gz"
        dest = bdir / filename
        # Avoid name collision within the same second
        if dest.exists():
            filename = f"{prefix}-{ts}-{int(time.time() * 1000) % 1000:03d}.db.gz"
            dest = bdir / filename
        tmp_db_fd, tmp_db_path = tempfile.mkstemp(prefix="gtos-bak-", suffix=".db", dir=str(bdir))
        os.close(tmp_db_fd)
        tmp_gz_path = str(dest) + ".tmp"
        try:
            src_conn = vault.get_conn()
            dst_conn = sqlite3.connect(tmp_db_path)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
            with open(tmp_db_path, "rb") as f_in, gzip.open(tmp_gz_path, "wb", compresslevel=6) as f_out:
                shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
            os.chmod(tmp_gz_path, 0o600)
            os.replace(tmp_gz_path, dest)
        finally:
            for p in (tmp_db_path, tmp_gz_path):
                if os.path.exists(p):
                    try:
                        os.unlink(p)
                    except OSError:
                        pass
    else:
        filename = f"{prefix}-{ts}.json.gz"
        dest = bdir / filename
        if dest.exists():
            filename = f"{prefix}-{ts}-{int(time.time() * 1000) % 1000:03d}.json.gz"
            dest = bdir / filename
        payload = export_vault(scope="all", fmt="json")
        tmp_gz_path = str(dest) + ".tmp"
        try:
            with gzip.open(tmp_gz_path, "wb", compresslevel=6) as f_out:
                f_out.write(payload["data"].encode("utf-8"))
            os.chmod(tmp_gz_path, 0o600)
            os.replace(tmp_gz_path, dest)
        finally:
            if os.path.exists(tmp_gz_path):
                try:
                    os.unlink(tmp_gz_path)
                except OSError:
                    pass

    if kind_clean == "auto":
        keep = int(cfg.get("auto_backup_keep_count") or 7)
        _prune_auto_backups(bdir, keep)

    st = dest.stat()
    return {
        "name": dest.name,
        "size": st.st_size,
        "size_mb": round(st.st_size / (1024 * 1024), 2),
        "created_at": int(st.st_mtime),
        "kind": _kind_from_name(dest.name),
        "format": _format_from_name(dest.name),
    }


def list_backups(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """List existing backups sorted newest first."""
    bdir = get_backup_dir(cfg)
    out: list[dict[str, Any]] = []
    for p in bdir.iterdir():
        if not p.is_file():
            continue
        if not any(p.name.endswith(sfx) for sfx in ALLOWED_BACKUP_SUFFIXES):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        out.append(
            {
                "name": p.name,
                "size": st.st_size,
                "size_mb": round(st.st_size / (1024 * 1024), 2),
                "created_at": _parse_created_at(p.name, st.st_mtime),
                "kind": _kind_from_name(p.name),
                "format": _format_from_name(p.name),
            }
        )
    out.sort(key=lambda x: x["created_at"], reverse=True)
    return out


def maybe_run_scheduled_backup(cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Create an automatic backup if enabled and interval has elapsed."""
    if cfg is None:
        cfg = vault.load_config()
    if not cfg.get("auto_backup_enabled", True):
        return None
    interval_hours = max(1, int(cfg.get("auto_backup_interval_hours") or 24))
    interval_sec = interval_hours * 3600
    backups = list_backups(cfg)
    auto_backups = [b for b in backups if b["kind"] == "auto"]
    now = int(time.time())
    if auto_backups and (now - auto_backups[0]["created_at"]) < interval_sec:
        return None
    fmt = str(cfg.get("auto_backup_format") or "sqlite_gz")
    if fmt not in ("sqlite_gz", "json_gz"):
        fmt = "sqlite_gz"
    return create_backup(fmt=fmt, kind="auto", cfg=cfg)


def restore_backup(filename: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Safely verify and restore a SQLite or JSON backup into the live vault."""
    if cfg is None:
        cfg = vault.load_config()
    src_path = _safe_backup_path(filename, cfg)
    if not src_path.exists():
        raise FileNotFoundError(f"Backup not found: {filename}")

    # Always snapshot the live database before restoring
    safety_backup = None
    if vault.DB_PATH.exists():
        safety_backup = create_backup(fmt="sqlite_gz", kind="pre_restore", cfg=cfg)

    name = src_path.name
    if name.endswith(".json.gz") or name.endswith(".json"):
        if name.endswith(".json.gz"):
            with gzip.open(src_path, "rb") as f_in:
                raw_text = f_in.read().decode("utf-8")
        else:
            raw_text = src_path.read_text(encoding="utf-8")
        res = import_content(raw_text, fmt="ghost_tab_json")
        return {
            "ok": True,
            "mode": "json_merge",
            "restored_from": name,
            "safety_backup": safety_backup["name"] if safety_backup else None,
            **res,
        }

    # SQLite restore (.db.gz, .sqlite.gz, .db)
    bdir = get_backup_dir(cfg)
    tmp_fd, tmp_db_path = tempfile.mkstemp(prefix="gtos-restore-", suffix=".db", dir=str(bdir))
    os.close(tmp_fd)
    try:
        if name.endswith(".gz"):
            with gzip.open(src_path, "rb") as f_in, open(tmp_db_path, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
        else:
            shutil.copyfile(src_path, tmp_db_path)

        # Integrity check before overwriting live vault
        chk = sqlite3.connect(tmp_db_path)
        try:
            qc = chk.execute("PRAGMA quick_check").fetchone()
            if not qc or qc[0] != "ok":
                raise ValueError(f"SQLite integrity check failed: {qc}")
            tbl = chk.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='items'"
            ).fetchone()
            if not tbl:
                raise ValueError("Backup DB does not contain 'items' table")
            count = chk.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        finally:
            chk.close()

        # Replace DB atomically and remove stale WAL/SHM files
        staged_target = str(vault.DB_PATH) + ".restore-tmp"
        shutil.copyfile(tmp_db_path, staged_target)
        os.chmod(staged_target, 0o600)
        for sidecar in (str(vault.DB_PATH) + "-wal", str(vault.DB_PATH) + "-shm"):
            if os.path.exists(sidecar):
                try:
                    os.unlink(sidecar)
                except OSError:
                    pass
        os.replace(staged_target, vault.DB_PATH)
        vault.init_db(vault.DB_PATH)
        return {
            "ok": True,
            "mode": "sqlite_replace",
            "restored_from": name,
            "item_count": int(count),
            "safety_backup": safety_backup["name"] if safety_backup else None,
        }
    finally:
        if os.path.exists(tmp_db_path):
            try:
                os.unlink(tmp_db_path)
            except OSError:
                pass


def delete_backup(filename: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Delete a backup file safely."""
    target = _safe_backup_path(filename, cfg)
    if not target.exists():
        raise FileNotFoundError(f"Backup not found: {filename}")
    target.unlink()
    return {"ok": True, "deleted": target.name}


def _query_export_items(
    conn: sqlite3.Connection,
    scope: str = "all",
    folder: str = "",
) -> list[dict[str, Any]]:
    scope = (scope or "all").strip().lower()
    if scope not in ALLOWED_EXPORT_SCOPES:
        raise ValueError(f"Unsupported export scope: {scope}")

    where = ["status NOT IN ('archived', 'trashed')"]
    params: list[Any] = []
    if scope == "ghost_tabs":
        where.append("kind = 'ghost_tab'")
    elif scope == "sessions":
        where.append("(kind = 'session' OR COALESCE(session_id, '') != '')")
    elif scope == "bookmarks":
        where.append("kind = 'bookmark'")
    elif scope == "folder":
        fclean = (folder or "").strip()
        if not fclean:
            raise ValueError("Folder name required when scope='folder'")
        where.append("(folder = ? OR folder LIKE ?)")
        params.extend([fclean, fclean + "/%"])

    sql = f"""
        SELECT id, url, title, domain, kind, folder, session_id, pinned, tags,
               excerpt, status, created_at, frozen_at, last_opened_at
        FROM items
        WHERE {' AND '.join(where)}
        ORDER BY kind ASC, folder ASC, COALESCE(frozen_at, created_at) DESC, id DESC
    """
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _render_netscape_html(items: list[dict[str, Any]], scope: str) -> str:
    now_ts = int(time.time())
    lines = [
        "<!DOCTYPE NETSCAPE-Bookmark-file-1>",
        "<!-- This is an automatically generated file.",
        "     It will be read and overwritten.",
        "     DO NOT EDIT! -->",
        '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
        f"<TITLE>Ghost-Tab OS Export ({html_escape(scope)})</TITLE>",
        f"<H1>Ghost-Tab OS ({html_escape(scope)})</H1>",
        "<DL><p>",
    ]

    # Group by (kind, folder) so Chrome/Firefox/Safari preserve folder hierarchy
    groups: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        folder = (it.get("folder") or "").strip()
        if not folder:
            k = it.get("kind") or "ghost_tab"
            folder = {
                "ghost_tab": "Ghost-Tabs",
                "session": f"Sessions/{it.get('session_id') or 'Snapshot'}",
                "bookmark": "Bookmarks",
            }.get(k, "Ghost-Tab OS")
        groups.setdefault(folder, []).append(it)

    for folder_name in sorted(groups.keys(), key=str.casefold):
        parts = [p.strip() for p in folder_name.split("/") if p.strip()]
        indent = "    "
        for idx, part in enumerate(parts):
            pad = indent * (idx + 1)
            lines.append(f'{pad}<DT><H3 ADD_DATE="{now_ts}">{html_escape(part)}</H3>')
            lines.append(f"{pad}<DL><p>")
        item_pad = indent * (len(parts) + 1)
        for it in groups[folder_name]:
            url = html_escape(it.get("url") or "", quote=True)
            title = html_escape(it.get("title") or it.get("url") or "Untitled")
            ts = int(it.get("frozen_at") or it.get("created_at") or now_ts)
            tags = (it.get("tags") or "").strip()
            tags_attr = f' TAGS="{html_escape(tags, quote=True)}"' if tags else ""
            lines.append(f'{item_pad}<DT><A HREF="{url}" ADD_DATE="{ts}"{tags_attr}>{title}</A>')
        for idx in range(len(parts), 0, -1):
            pad = indent * idx
            lines.append(f"{pad}</DL><p>")

    lines.append("</DL><p>")
    return "\n".join(lines) + "\n"


def _render_markdown(items: list[dict[str, Any]], scope: str) -> str:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# Ghost-Tab OS Export ({scope})",
        f"_Exported: {now_iso} • {len(items)} items_",
        "",
    ]
    groups: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        folder = (it.get("folder") or "").strip() or (it.get("kind") or "ghost_tab")
        groups.setdefault(folder, []).append(it)
    for folder_name in sorted(groups.keys(), key=str.casefold):
        lines.append(f"## {folder_name}")
        for it in groups[folder_name]:
            title = (it.get("title") or it.get("url") or "Untitled").replace("[", "\\[").replace("]", "\\]")
            url = it.get("url") or ""
            tags = f" `#{it['tags']}`" if it.get("tags") else ""
            lines.append(f"- [{title}]({url}){tags}")
        lines.append("")
    return "\n".join(lines)


def _render_csv(items: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["url", "title", "kind", "folder", "tags", "created_at", "frozen_at", "pinned", "domain"])
    for it in items:
        writer.writerow(
            [
                it.get("url") or "",
                it.get("title") or "",
                it.get("kind") or "ghost_tab",
                it.get("folder") or "",
                it.get("tags") or "",
                it.get("created_at") or "",
                it.get("frozen_at") or "",
                it.get("pinned") or 0,
                it.get("domain") or "",
            ]
        )
    # UTF-8 BOM makes Excel on macOS/Windows open umlauts cleanly
    return "\ufeff" + buf.getvalue()


def _render_txt(items: list[dict[str, Any]]) -> str:
    lines = []
    for it in items:
        url = (it.get("url") or "").strip()
        if not url:
            continue
        title = (it.get("title") or "").strip().replace("\r", " ").replace("\n", " ")
        lines.append(f"{url} | {title}" if title else url)
    return "\n".join(lines) + ("\n" if lines else "")


def export_vault(
    scope: str = "all",
    fmt: str = "json",
    folder: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Export selected scope or full vault in a standard portable format."""
    fmt_clean = (fmt or "json").strip().lower()
    if fmt_clean not in ALLOWED_EXPORT_FORMATS:
        raise ValueError(f"Unsupported export format: {fmt}")
    scope_clean = (scope or "all").strip().lower()

    conn = vault.get_conn(db_path or vault.DB_PATH)
    try:
        items = _query_export_items(conn, scope=scope_clean, folder=folder)
    finally:
        conn.close()

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    safe_scope = re.sub(r"[^a-zA-Z0-9_-]+", "-", folder or scope_clean).strip("-") or "export"

    if fmt_clean == "html":
        data = _render_netscape_html(items, scope_clean)
        mime = "text/html; charset=utf-8"
        ext = "html"
    elif fmt_clean == "md":
        data = _render_markdown(items, scope_clean)
        mime = "text/markdown; charset=utf-8"
        ext = "md"
    elif fmt_clean == "csv":
        data = _render_csv(items)
        mime = "text/csv; charset=utf-8"
        ext = "csv"
    elif fmt_clean == "txt":
        data = _render_txt(items)
        mime = "text/plain; charset=utf-8"
        ext = "txt"
    else:
        payload = {
            "schema": "ghost-tab-os/v1.5",
            "exported_at": int(time.time()),
            "scope": scope_clean,
            "folder": folder or None,
            "count": len(items),
            "items": [
                {
                    "url": it.get("url") or "",
                    "title": it.get("title") or "",
                    "kind": it.get("kind") or "ghost_tab",
                    "folder": it.get("folder") or "",
                    "session_id": it.get("session_id") or "",
                    "pinned": int(it.get("pinned") or 0),
                    "tags": it.get("tags") or "",
                    "excerpt": it.get("excerpt") or "",
                    "status": it.get("status") or "warm",
                    "created_at": it.get("created_at"),
                    "frozen_at": it.get("frozen_at"),
                }
                for it in items
            ],
        }
        data = json.dumps(payload, ensure_ascii=False, indent=2)
        mime = "application/json; charset=utf-8"
        ext = "json"

    return {
        "filename": f"ghost-tab-os-{safe_scope}-{ts}.{ext}",
        "mime": mime,
        "count": len(items),
        "data": data,
    }


class _NetscapeBookmarksParser(HTMLParser):
    """Streaming Netscape HTML bookmark parser preserving nested <H3> folders."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.folder_stack: list[str] = []
        self.pending_h3: str | None = None
        self.in_h3 = False
        self.h3_buf: list[str] = []
        self.in_a = False
        self.a_href = ""
        self.a_add_date = ""
        self.a_tags = ""
        self.a_buf: list[str] = []
        self.items: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "h3":
            self.in_h3 = True
            self.h3_buf = []
        elif t == "dl":
            if self.pending_h3 is not None:
                self.folder_stack.append(self.pending_h3)
                self.pending_h3 = None
        elif t == "a":
            href = attr_map.get("href", "").strip()
            if href:
                self.in_a = True
                self.a_href = href
                self.a_add_date = attr_map.get("add_date", "")
                self.a_tags = attr_map.get("tags", "")
                self.a_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "h3" and self.in_h3:
            self.in_h3 = False
            name = "".join(self.h3_buf).strip()
            if name:
                self.pending_h3 = name
        elif t == "dl":
            if self.folder_stack:
                self.folder_stack.pop()
        elif t == "a" and self.in_a:
            self.in_a = False
            title = "".join(self.a_buf).strip()
            created = None
            if self.a_add_date.isdigit():
                val = int(self.a_add_date)
                created = val // 1000 if val > 10_000_000_000 else val
            self.items.append(
                {
                    "url": self.a_href,
                    "title": title,
                    "folder": "/".join(self.folder_stack),
                    "kind": "bookmark",
                    "tags": self.a_tags,
                    "created_at": created,
                }
            )

    def handle_data(self, data: str) -> None:
        if self.in_h3:
            self.h3_buf.append(data)
        elif self.in_a:
            self.a_buf.append(data)


def _walk_chromium_tree(node: dict[str, Any], path: list[str], out: list[dict[str, Any]]) -> None:
    ntype = node.get("type")
    if ntype == "url" and node.get("url"):
        out.append(
            {
                "url": node["url"],
                "title": node.get("name") or "",
                "folder": "/".join(path),
                "kind": "bookmark",
            }
        )
        return
    name = (node.get("name") or "").strip()
    next_path = path + ([name] if name else [])
    for child in node.get("children") or []:
        if isinstance(child, dict):
            _walk_chromium_tree(child, next_path, out)


def _parse_json_records(data: Any) -> tuple[str, list[dict[str, Any]]]:
    if isinstance(data, dict):
        # 1) Ghost-Tab OS JSON export
        if isinstance(data.get("items"), list):
            return "ghost_tab_json", data["items"]
        # 2) Chrome Bookmarks file format
        if isinstance(data.get("roots"), dict):
            out: list[dict[str, Any]] = []
            for root_node in data["roots"].values():
                if isinstance(root_node, dict):
                    _walk_chromium_tree(root_node, [], out)
            return "chromium_bookmarks_json", out
        # 3) Session Buddy export JSON
        if isinstance(data.get("sessions"), list):
            out = []
            for sess in data["sessions"]:
                sname = (sess.get("name") or sess.get("id") or "Imported Session").strip()
                for win in sess.get("windows") or []:
                    for tab in win.get("tabs") or []:
                        if tab.get("url"):
                            out.append(
                                {
                                    "url": tab["url"],
                                    "title": tab.get("title") or "",
                                    "kind": "session",
                                    "session_id": sname,
                                    "folder": sname,
                                    "pinned": 1 if tab.get("pinned") else 0,
                                }
                            )
            return "session_buddy_json", out
        # Single ghost/tab object list wrapped in tabs/bookmarks
        if isinstance(data.get("tabs"), list):
            return "tabs_json", data["tabs"]
        if isinstance(data.get("bookmarks"), list):
            return "bookmarks_json", data["bookmarks"]
    elif isinstance(data, list):
        # Flat array of URLs or {url, title, ...} dicts (or Session Buddy window/tab arrays)
        out = []
        for entry in data:
            if isinstance(entry, str) and entry.strip():
                out.append({"url": entry.strip(), "title": "", "kind": "ghost_tab"})
            elif isinstance(entry, dict):
                if entry.get("url"):
                    out.append(entry)
                elif isinstance(entry.get("tabs"), list):
                    for t in entry["tabs"]:
                        if isinstance(t, dict) and t.get("url"):
                            out.append(t)
        return "json_list", out
    raise ValueError("Unrecognized JSON import structure")


def _parse_csv_records(text: str) -> list[dict[str, Any]]:
    clean = text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(clean))
    if not reader.fieldnames:
        return []
    norm_fields = {f.lower().strip(): f for f in reader.fieldnames if f}
    url_col = norm_fields.get("url") or norm_fields.get("href") or norm_fields.get("link")
    if not url_col:
        # Fallback: first column
        url_col = reader.fieldnames[0]
    title_col = norm_fields.get("title") or norm_fields.get("name")
    kind_col = norm_fields.get("kind") or norm_fields.get("type")
    folder_col = norm_fields.get("folder") or norm_fields.get("group") or norm_fields.get("category")
    tags_col = norm_fields.get("tags")
    created_col = norm_fields.get("created_at")

    out: list[dict[str, Any]] = []
    for row in reader:
        u = (row.get(url_col) or "").strip()
        if not u or not (u.startswith("http://") or u.startswith("https://") or "://" in u):
            continue
        created = None
        if created_col and (row.get(created_col) or "").strip().isdigit():
            created = int(row[created_col].strip())
        out.append(
            {
                "url": u,
                "title": (row.get(title_col) or "").strip() if title_col else "",
                "kind": (row.get(kind_col) or "ghost_tab").strip() if kind_col else "ghost_tab",
                "folder": (row.get(folder_col) or "").strip() if folder_col else "",
                "tags": (row.get(tags_col) or "").strip() if tags_col else "",
                "created_at": created,
            }
        )
    return out


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")


def _parse_markdown_or_txt(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    current_folder = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            current_folder = line.lstrip("#").strip()
            continue
        # Check Markdown links first: - [Title](https://...)
        md_matches = _MD_LINK_RE.findall(line)
        if md_matches:
            for title, url in md_matches:
                out.append(
                    {
                        "url": url.strip(),
                        "title": html_unescape(title.strip()),
                        "folder": current_folder,
                        "kind": "ghost_tab",
                    }
                )
            continue
        # Check OneTab style: https://example.com | Title
        if " | " in line:
            left, right = line.split(" | ", 1)
            u = left.strip()
            if u.startswith("http://") or u.startswith("https://"):
                out.append(
                    {
                        "url": u,
                        "title": right.strip(),
                        "folder": current_folder,
                        "kind": "ghost_tab",
                    }
                )
                continue
        # Plain URL line
        if line.startswith("http://") or line.startswith("https://"):
            parts = line.split(None, 1)
            out.append(
                {
                    "url": parts[0].strip(),
                    "title": parts[1].strip() if len(parts) > 1 else "",
                    "folder": current_folder,
                    "kind": "ghost_tab",
                }
            )
    return out


def detect_and_parse(content: str, fmt: str = "auto") -> tuple[str, list[dict[str, Any]]]:
    """Detect input format and return `(detected_format, normalized_records)`."""
    text = (content or "").lstrip("\ufeff").strip()
    if not text:
        return "empty", []

    fmt_req = (fmt or "auto").strip().lower()

    if fmt_req == "json" or (fmt_req == "auto" and text[0] in ("{", "[")):
        try:
            parsed = json.loads(text)
            return _parse_json_records(parsed)
        except Exception:
            if fmt_req == "json":
                raise

    if fmt_req in ("html", "netscape_html") or (
        fmt_req == "auto"
        and (
            "NETSCAPE-Bookmark-file" in text[:500]
            or "<DL>" in text[:1500].upper()
            or "<A HREF=" in text[:2500].upper()
        )
    ):
        parser = _NetscapeBookmarksParser()
        parser.feed(text)
        parser.close()
        if parser.items or fmt_req in ("html", "netscape_html"):
            return "netscape_html", parser.items

    first_line = text.splitlines()[0].lower() if text else ""
    if fmt_req == "csv" or (
        fmt_req == "auto"
        and "," in first_line
        and ("url" in first_line or "href" in first_line or "link" in first_line)
    ):
        rows = _parse_csv_records(text)
        if rows or fmt_req == "csv":
            return "csv", rows

    rows = _parse_markdown_or_txt(text)
    detected = "markdown" if _MD_LINK_RE.search(text[:2000]) else "txt"
    return detected, rows


def import_content(
    content: str,
    fmt: str = "auto",
    target_kind: str = "",
    target_folder: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Parse external bookmarks/tabs/backups and upsert cleanly into the vault."""
    detected_fmt, records = detect_and_parse(content, fmt=fmt)
    if not records:
        return {
            "ok": True,
            "detected_format": detected_fmt,
            "imported": 0,
            "skipped": 0,
            "total_parsed": 0,
        }

    db = db_path or vault.DB_PATH
    vault.init_db(db)
    conn = vault.get_conn(db)
    imported = 0
    skipped = 0
    kind_override = (target_kind or "").strip()
    folder_override = (target_folder or "").strip()
    now_ts = int(time.time())

    try:
        for rec in records:
            if not isinstance(rec, dict):
                skipped += 1
                continue
            raw_url = str(rec.get("url") or "").strip()
            if not raw_url:
                skipped += 1
                continue
            title = str(rec.get("title") or "").strip()
            kind = kind_override or str(rec.get("kind") or "ghost_tab").strip()
            if kind not in ("ghost_tab", "session", "bookmark"):
                kind = "ghost_tab"
            folder = folder_override or str(rec.get("folder") or "").strip()
            tags = str(rec.get("tags") or "").strip()
            excerpt = str(rec.get("excerpt") or "").strip()
            session_id = str(rec.get("session_id") or "").strip()
            pinned = int(rec.get("pinned") or 0)
            created_at = rec.get("created_at")
            frozen_at = rec.get("frozen_at") or (created_at if created_at else now_ts)
            status = str(rec.get("status") or "warm").strip()

            row_id = vault.upsert_item(
                conn,
                url=raw_url,
                title=title,
                kind=kind,
                folder=folder,
                force_folder=bool(folder),
                session_id=session_id,
                pinned=pinned,
                tags=tags,
                excerpt=excerpt,
                created_at=int(created_at) if created_at else None,
                frozen_at=int(frozen_at) if frozen_at else None,
                status=status if status in ("warm", "cold", "thawed", "archived") else "warm",
            )
            if row_id is not None:
                imported += 1
            else:
                skipped += 1
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "detected_format": detected_fmt,
        "imported": imported,
        "skipped": skipped,
        "total_parsed": len(records),
    }
