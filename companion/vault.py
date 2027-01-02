#!/usr/bin/env python3
"""
Ghost-Tab OS — Core SQLite FTS5 Vault & URL Normalizer
Zero external dependencies. Sub-20ms full-text search over 250k+ tabs & bookmarks.
"""

from __future__ import annotations

from contextlib import closing
from functools import wraps
from itertools import groupby
import json
import os
import re
import sqlite3
import time
import urllib.parse
from pathlib import Path
from typing import Any, Iterable

DATA_DIR = Path.home() / ".tab-os"
DB_PATH = DATA_DIR / "vault.db"
CONFIG_PATH = DATA_DIR / "config.json"
ACTIVITY_PATH = DATA_DIR / "activity.json"
BACKUP_DIR = DATA_DIR / "backups"

DEFAULT_CONFIG: dict[str, Any] = {
    "port": 4884,
    "auto_reaper_enabled": False,
    "idle_minutes": 60,
    "max_live_tabs": 25,
    "max_comet_ram_gb": 8.5,
    "min_tab_grace_minutes": 5,
    "keep_front_window_active_tab": True,
    "enrich_on_freeze": True,
    "auto_update_extension": True,
    "auto_backup_enabled": True,
    "auto_backup_interval_hours": 24,
    "auto_backup_keep_count": 7,
    "auto_backup_dir": "",
    "auto_backup_format": "sqlite_gz",
    "obsidian_vault": "",
    "obsidian_auto_sync_enabled": False,
    "obsidian_auto_sync_interval_hours": 24,
    "obsidian_auto_sync_days": 14,
    "obsidian_last_sync_ts": 0,
    "ai_enabled": False,
    "ai_provider": "omlx",
    "ai_base_url": "http://127.0.0.1:8000/v1",
    "ai_model": "",
    "ai_api_key": "",
    "ai_privacy_mode": "metadata",
    "ai_max_items": 80,
    "ai_timeout_sec": 90,
    "whitelist_domains": [
        "mail.google.com",
        "calendar.google.com",
        "web.whatsapp.com",
        "web.telegram.org",
        "app.slack.com",
        "discord.com",
        "127.0.0.1",
        "localhost",
    ],
}

DOMAIN_TAG_RULES: list[tuple[str, str]] = [
    (r"(github\.com|gitlab\.com|stackoverflow\.com|npmjs\.com|pypi\.org|docs\.|developer\.)", "dev"),
    (r"(youtube\.com|youtu\.be|vimeo\.com|twitch\.tv|mediathek)", "video"),
    (r"(openai\.com|anthropic\.com|huggingface\.co|perplexity\.ai|claude\.ai|gemini\.google|ollama|arxiv\.org|nousresearch)", "ai"),
    (r"(reddit\.com|news\.ycombinator\.com|x\.com|twitter\.com|substack\.com|medium\.com)", "social-reading"),
    (r"(amazon\.|ebay\.|idealo\.|geizhals\.|mydealz\.)", "shopping"),
    (r"(spiegel\.de|faz\.net|zeit\.de|heise\.de|golem\.de|welt\.de|reuters\.com|bloomberg\.com)", "news"),
    (r"(wikipedia\.org|britannica\.com|notion\.so|obsidian\.md)", "knowledge"),
    (r"(coinmarketcap|coingecko|tradingview|binance|kraken|finanzen\.net|justetf)", "finance"),
]


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(DATA_DIR, 0o700)
            os.chmod(BACKUP_DIR, 0o700)
            if DB_PATH.exists():
                os.chmod(DB_PATH, 0o600)
        except OSError:
            pass


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            user_cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user_cfg, dict):
                cfg.update(user_cfg)
        except Exception:
            pass
    else:
        save_config(cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    ensure_dirs()
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", dir=DATA_DIR, encoding="utf-8", delete=False) as out:
        tmp = Path(out.name)
        json.dump(cfg, out, indent=2, ensure_ascii=False)
    try:
        tmp.replace(CONFIG_PATH)
    finally:
        tmp.unlink(missing_ok=True)


def unwrap_url(url: str, title: str = "") -> tuple[str, str, bool]:
    """
    Unwraps legacy tab-suspender URLs (The Great Suspender, Tab Suspender, Marvellous Suspender, etc.)
    and strips giant embedded base64 favicon payloads.
    Returns (clean_url, clean_title, was_unwrapped).
    """
    if not url:
        return "", title, False
    u = url.strip()
    unwrapped = False

    # Handle nested chrome-extension:// suspender pages (max 3 iterations)
    for _ in range(3):
        if u.startswith("chrome-extension://") and any(
            k in u for k in ("suspend.html", "suspended.html", "park.html", "discard.html")
        ):
            parsed = urllib.parse.urlsplit(u)
            # Check both query and fragment (Great Suspender uses #...&uri=...)
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
            if not qs and parsed.fragment:
                qs = urllib.parse.parse_qs(parsed.fragment, keep_blank_values=False)
            target = (qs.get("url") or qs.get("uri") or [""])[0].strip()
            ext_title = (qs.get("title") or qs.get("ttl") or [""])[0].strip()
            if target and (target.startswith("http://") or target.startswith("https://")):
                u = target
                if ext_title and (not title or title.startswith("chrome-extension://") or title == u):
                    title = ext_title
                unwrapped = True
                continue
        break

    # Strip uBlock document-blocked wrapper if present
    if u.startswith("chrome-extension://") and "document-blocked.html" in u:
        parsed = urllib.parse.urlsplit(u)
        qs = urllib.parse.parse_qs(parsed.query)
        det = (qs.get("details") or [""])[0]
        if det:
            try:
                inner = json.loads(det).get("url", "")
                if inner.startswith(("http://", "https://")):
                    u = inner
                    unwrapped = True
            except Exception:
                pass

    # Cap absurdly long data: or malformed URLs so FTS/DB never bloats
    if len(u) > 4096:
        u = u[:4096]

    return u, (title or "").strip()[:500], unwrapped


def extract_domain(url: str) -> str:
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        if host.startswith("www."):
            host = host[4:]
        return host.lower()
    except Exception:
        return ""


def auto_tags(url: str, domain: str, folder: str = "") -> str:
    tags: set[str] = set()
    target = f"{domain} {url[:200]}".lower()
    for pat, tag in DOMAIN_TAG_RULES:
        if re.search(pat, target):
            tags.add(tag)
    if folder:
        low_f = folder.lower()
        for kw, tag in (
            ("ai", "ai"),
            ("ki", "ai"),
            ("btc", "finance"),
            ("crypto", "finance"),
            ("gesund", "health"),
            ("dev", "dev"),
            ("code", "dev"),
            ("arbeit", "work"),
            ("research", "research"),
        ):
            if re.search(rf"(^|[/ _-]){kw}($|[/ _-])", low_f):
                tags.add(tag)
    return " ".join(sorted(tags))


def url_hash(url: str) -> str:
    import hashlib
    return hashlib.sha256(url.encode("utf-8", errors="ignore")).hexdigest()[:32]


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA temp_store=MEMORY;")
    conn.execute("PRAGMA cache_size=-2048;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with closing(get_conn(db_path)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                tab_count INTEGER DEFAULT 0,
                created_at INTEGER NOT NULL,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL DEFAULT 'ghost_tab',   -- 'ghost_tab' | 'bookmark' | 'archive'
                url TEXT NOT NULL,
                url_hash TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL DEFAULT '',
                folder TEXT NOT NULL DEFAULT '',
                session_id TEXT DEFAULT '',
                window_idx INTEGER DEFAULT 0,
                pinned INTEGER DEFAULT 0,
                tags TEXT NOT NULL DEFAULT '',
                excerpt TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                frozen_at INTEGER DEFAULT 0,
                last_opened_at INTEGER DEFAULT 0,
                visit_count INTEGER DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'warm'       -- 'warm' | 'cold' | 'pinned' | 'trashed'
            );

            CREATE INDEX IF NOT EXISTS idx_items_kind_status ON items(kind, status);
            CREATE INDEX IF NOT EXISTS idx_items_domain ON items(domain);
            CREATE INDEX IF NOT EXISTS idx_items_session ON items(session_id);
            CREATE INDEX IF NOT EXISTS idx_items_folder ON items(folder);
            CREATE INDEX IF NOT EXISTS idx_items_frozen ON items(frozen_at DESC);

            CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                title,
                url,
                domain,
                folder,
                tags,
                excerpt,
                content='items',
                content_rowid='id',
                tokenize='unicode61 remove_diacritics 2'
            );

            CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
                INSERT INTO items_fts(rowid, title, url, domain, folder, tags, excerpt)
                VALUES (new.id, new.title, new.url, new.domain, new.folder, new.tags, new.excerpt);
            END;

            CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
                INSERT INTO items_fts(items_fts, rowid, title, url, domain, folder, tags, excerpt)
                VALUES ('delete', old.id, old.title, old.url, old.domain, old.folder, old.tags, old.excerpt);
            END;

            CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
                INSERT INTO items_fts(items_fts, rowid, title, url, domain, folder, tags, excerpt)
                VALUES ('delete', old.id, old.title, old.url, old.domain, old.folder, old.tags, old.excerpt);
                INSERT INTO items_fts(rowid, title, url, domain, folder, tags, excerpt)
                VALUES (new.id, new.title, new.url, new.domain, new.folder, new.tags, new.excerpt);
            END;
            """
        )
        # Non-destructive migrations: ensure `thumb` and `tab_idx` columns exist
        cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
        if "thumb" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN thumb TEXT NOT NULL DEFAULT '';")
        if "tab_idx" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN tab_idx INTEGER NOT NULL DEFAULT 0;")


def upsert_item(
    conn: sqlite3.Connection,
    *,
    url: str,
    title: str = "",
    kind: str = "ghost_tab",
    folder: str = "",
    force_folder: bool = False,
    session_id: str = "",
    window_idx: int = 0,
    tab_idx: int = 0,
    pinned: int = 0,
    tags: str = "",
    excerpt: str = "",
    created_at: int | None = None,
    frozen_at: int | None = None,
    status: str = "warm",
) -> int | None:
    clean_url, clean_title, _ = unwrap_url(url, title)
    if not clean_url or clean_url.startswith(("about:", "chrome://newtab", "comet://newtab", "javascript:")):
        return None
    dom = extract_domain(clean_url)
    h = url_hash(clean_url)
    now = int(time.time())
    c_at = created_at or now
    f_at = frozen_at if frozen_at is not None else (now if kind == "ghost_tab" else 0)
    merged_tags = tags or auto_tags(clean_url, dom, folder)

    row = conn.execute("SELECT id, kind, title, folder, tags, excerpt, visit_count FROM items WHERE url_hash = ?", (h,)).fetchone()
    if row:
        item_id = row["id"]
        # Upgrade bookmark -> ghost_tab when actively frozen, keeping fresh constellation folder for ghost_tab
        new_kind = "ghost_tab" if (kind == "ghost_tab" or (row["kind"] == "ghost_tab" and not force_folder)) else kind
        new_title = clean_title or row["title"]
        new_folder = (folder or row["folder"]) if (kind == "ghost_tab" or force_folder) else (row["folder"] or folder)
        new_excerpt = excerpt if len(excerpt) > len(row["excerpt"] or "") else (row["excerpt"] or "")
        tag_set = set((row["tags"] or "").split()) | set(merged_tags.split())
        conn.execute(
            """
            UPDATE items
            SET kind=?, title=?, folder=?, session_id=CASE WHEN ? != '' THEN ? ELSE session_id END,
                window_idx=CASE WHEN ? > 0 THEN ? ELSE window_idx END,
                tab_idx=CASE WHEN ? > 0 THEN ? ELSE tab_idx END,
                tags=?, excerpt=?,
                frozen_at=CASE WHEN ? > 0 THEN ? ELSE frozen_at END,
                status=?,
                visit_count=visit_count+1
            WHERE id=?
            """,
            (
                new_kind,
                new_title,
                new_folder,
                session_id,
                session_id,
                window_idx,
                window_idx,
                tab_idx,
                tab_idx,
                " ".join(sorted(tag_set)),
                new_excerpt,
                f_at,
                f_at,
                status,
                item_id,
            ),
        )
        return item_id

    cur = conn.execute(
        """
        INSERT INTO items(kind, url, url_hash, title, domain, folder, session_id, window_idx, tab_idx, pinned, tags, excerpt, created_at, frozen_at, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (kind, clean_url, h, clean_title or dom or clean_url[:80], dom, folder, session_id, window_idx, tab_idx, pinned, merged_tags, excerpt, c_at, f_at, status),
    )
    return cur.lastrowid


def _build_fts_query(raw: str) -> str:
    tokens = re.findall(r"[\w\u00C0-\u024F.-]+", raw.strip())
    if not tokens:
        return ""
    parts = []
    for t in tokens[:8]:
        clean = t.replace('"', "")
        if not clean:
            continue
        if len(clean) >= 2:
            parts.append(f'"{clean}"*')
        else:
            parts.append(f'"{clean}"')
    return " AND ".join(parts)


def _read_query(query):
    """Borrow the server's locked read snapshot or own a short-lived CLI connection."""
    @wraps(query)
    def run(*args, conn=None, **kwargs):
        if conn is not None:
            return query(conn, *args, **kwargs)
        with closing(get_conn()) as local:
            return query(local, *args, **kwargs)
    return run


@_read_query
def search_items(
    conn,
    query: str = "",
    *,
    kind: str = "all",
    folder: str = "",
    domain: str = "",
    session_id: str = "",
    tag: str = "",
    limit: int = 80,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], float]:
    t0 = time.perf_counter()
    where = ["i.status != 'trashed'"]
    params: list[Any] = []

    if kind and kind != "all":
        where.append("i.kind = ?")
        params.append(kind)
        if kind == "ghost_tab" and not session_id:
            where.append("i.status != 'thawed'")
    if folder:
        where.append("i.folder LIKE ?")
        params.append(f"{folder}%")
    if domain:
        where.append("i.domain = ?")
        params.append(domain.lower())
    if session_id:
        where.append("i.session_id = ?")
        params.append(session_id)
    if tag:
        where.append("(' ' || i.tags || ' ') LIKE ?")
        params.append(f"% {tag.lower()} %")

    fts_q = _build_fts_query(query)
    if fts_q:
        sql = f"""
            SELECT i.*, bm25(items_fts, 10.0, 2.0, 5.0, 4.0, 6.0, 3.0) AS rank
            FROM items_fts
            JOIN items i ON i.id = items_fts.rowid
            WHERE items_fts MATCH ? AND {' AND '.join(where)}
            ORDER BY CASE WHEN i.kind='ghost_tab' AND i.status!='thawed' THEN 0 WHEN i.kind='ghost_tab' THEN 1 ELSE 2 END, rank ASC, i.frozen_at DESC
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(sql, [fts_q, *params, limit, offset]).fetchall()
    else:
        sql = f"""
            SELECT i.*
            FROM items i
            WHERE {' AND '.join(where)}
            ORDER BY CASE WHEN i.pinned=1 THEN 0 ELSE 1 END, i.frozen_at DESC, i.created_at DESC, i.id DESC
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(sql, [*params, limit, offset]).fetchall()

    items_out = [dict(r) for r in rows]

    # Attach constellation/group counts in 1-2 fast indexed batch queries (<2ms)
    sids = sorted({it["session_id"] for it in items_out if it.get("session_id")})
    flds = sorted({it["folder"] for it in items_out if it.get("folder")})
    sid_counts: dict[str, int] = {}
    fld_counts: dict[str, int] = {}
    if sids:
        ph = ",".join("?" for _ in sids)
        sid_counts = dict(
            conn.execute(
                f"SELECT session_id, COUNT(*) FROM items WHERE status != 'trashed' AND session_id IN ({ph}) GROUP BY session_id",
                sids,
            ).fetchall()
        )
    if flds:
        ph = ",".join("?" for _ in flds)
        fld_counts = dict(
            conn.execute(
                f"SELECT folder, COUNT(*) FROM items WHERE status != 'trashed' AND folder IN ({ph}) GROUP BY folder",
                flds,
            ).fetchall()
        )

    for it in items_out:
        sid = it.get("session_id") or ""
        fld = it.get("folder") or ""
        sc = sid_counts.get(sid, 0) if sid else 0
        fc = fld_counts.get(fld, 0) if fld else 0
        if sc >= 2:
            it["group_type"] = "session"
            it["group_key"] = sid
            it["group_count"] = sc
        elif fc >= 2:
            it["group_type"] = "folder"
            it["group_key"] = fld
            it["group_count"] = fc
        else:
            it["group_type"] = ""
            it["group_key"] = ""
            it["group_count"] = 1

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return items_out, elapsed_ms


@_read_query
def get_constellation(
    conn,
    *,
    item_id: int | None = None,
    session_id: str = "",
    folder: str = "",
    domain: str = "",
    limit: int = 60,
) -> dict[str, Any]:
    """
    Returns the complete visual tab constellation (window/session/folder/topic)
    ordered in original left-to-right browser tab order (`tab_idx ASC, id ASC`).
    """
    highlight_id = int(item_id) if item_id else 0
    gtype = ""
    gkey = ""
    label = ""

    if highlight_id and not session_id and not folder:
        row = conn.execute(
            "SELECT id, session_id, folder, domain, title FROM items WHERE id = ?",
            (highlight_id,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "Item not found", "items": []}
        if row["session_id"]:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM items WHERE status != 'trashed' AND session_id = ?",
                (row["session_id"],),
            ).fetchone()[0]
            if cnt >= 2:
                session_id = row["session_id"]
        if not session_id and row["folder"]:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM items WHERE status != 'trashed' AND folder = ?",
                (row["folder"],),
            ).fetchone()[0]
            if cnt >= 2:
                folder = row["folder"]
        if not session_id and not folder and row["domain"]:
            domain = row["domain"]

    rows = []
    if session_id:
        gtype = "session"
        gkey = session_id
        srow = conn.execute("SELECT name FROM sessions WHERE id = ?", (session_id,)).fetchone()
        rows = conn.execute(
            """
            SELECT id, kind, url, title, domain, folder, session_id, window_idx, tab_idx,
                   pinned, tags, excerpt, thumb, frozen_at, created_at, status
            FROM items
            WHERE status != 'trashed' AND session_id = ?
            ORDER BY CASE WHEN tab_idx > 0 THEN tab_idx ELSE 99999 END ASC, id ASC
            LIMIT ?
            """,
            (session_id, int(limit)),
        ).fetchall()
        label = (srow["name"] if srow else "") or (rows[0]["folder"] if rows and rows[0]["folder"] else session_id)
    elif folder:
        gtype = "folder"
        gkey = folder
        label = folder
        rows = conn.execute(
            """
            SELECT id, kind, url, title, domain, folder, session_id, window_idx, tab_idx,
                   pinned, tags, excerpt, thumb, frozen_at, created_at, status
            FROM items
            WHERE status != 'trashed' AND folder = ?
            ORDER BY CASE WHEN tab_idx > 0 THEN tab_idx ELSE 99999 END ASC, frozen_at DESC, id ASC
            LIMIT ?
            """,
            (folder, int(limit)),
        ).fetchall()
    elif domain:
        gtype = "domain"
        gkey = domain.lower()
        label = f"Thema: {domain.lower()}"
        rows = conn.execute(
            """
            SELECT id, kind, url, title, domain, folder, session_id, window_idx, tab_idx,
                   pinned, tags, excerpt, thumb, frozen_at, created_at, status
            FROM items
            WHERE status != 'trashed' AND domain = ?
            ORDER BY CASE WHEN kind='ghost_tab' THEN 0 ELSE 1 END, frozen_at DESC, id DESC
            LIMIT ?
            """,
            (domain.lower(), int(limit)),
        ).fetchall()

    items_list = [dict(r) for r in rows]
    parked_count = sum(1 for it in items_list if it.get("status") != "thawed")
    return {
        "ok": True,
        "group_type": gtype,
        "group_key": gkey,
        "label": label or "Tab-Konstellation",
        "highlight_id": highlight_id,
        "total_count": len(items_list),
        "parked_count": parked_count,
        "items": items_list,
    }


@_read_query
def list_folder_view(conn, prefix: str = "", limit: int = 120, offset: int = 0) -> dict[str, Any]:
    """
    Returns immediate child subfolders (with recursive counts) and direct items for a folder prefix.
    Supports seamless tree browsing over 3,600+ bookmark folders in < 15ms.
    """
    t0 = time.perf_counter()
    clean_prefix = prefix.strip("/")

    if not clean_prefix:
        rows = conn.execute(
            "SELECT folder, COUNT(*) AS cnt FROM items WHERE status != 'trashed' AND kind='bookmark' AND folder != '' GROUP BY folder"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT folder, COUNT(*) AS cnt FROM items WHERE status != 'trashed' AND kind='bookmark' AND (folder = ? OR folder LIKE ?) GROUP BY folder",
            (clean_prefix, f"{clean_prefix}/%"),
        ).fetchall()

    subfolders: dict[str, int] = {}
    direct_count = 0
    total_recursive = 0
    prefix_slash = f"{clean_prefix}/" if clean_prefix else ""

    for fpath, cnt in rows:
        total_recursive += cnt
        if fpath == clean_prefix:
            direct_count += cnt
            continue
        rem = fpath[len(prefix_slash):] if prefix_slash else fpath
        if not rem:
            direct_count += cnt
            continue
        child_seg = rem.split("/", 1)[0]
        child_full = f"{prefix_slash}{child_seg}" if prefix_slash else child_seg
        subfolders[child_full] = subfolders.get(child_full, 0) + cnt

    child_list = [
        {"path": k, "name": k.rsplit("/", 1)[-1], "count": v}
        for k, v in sorted(subfolders.items(), key=lambda x: (-x[1], x[0].lower()))
    ]

    # Fetch direct items in this folder; if none directly but recursive items exist, caller can inspect subfolders or recursive list
    if clean_prefix:
        direct_rows = conn.execute(
            """
            SELECT * FROM items
            WHERE status != 'trashed' AND kind='bookmark' AND folder = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (clean_prefix, limit, offset),
        ).fetchall()
        if not direct_rows and total_recursive > 0:
            # Show newest items across subfolders as convenient preview
            direct_rows = conn.execute(
                """
                SELECT * FROM items
                WHERE status != 'trashed' AND kind='bookmark' AND folder LIKE ?
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (f"{clean_prefix}/%", limit, offset),
            ).fetchall()
    else:
        direct_rows = conn.execute(
            """
            SELECT * FROM items
            WHERE status != 'trashed' AND kind='bookmark'
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    parts = [p for p in clean_prefix.split("/") if p]
    breadcrumbs = []
    acc = ""
    for p in parts:
        acc = f"{acc}/{p}" if acc else p
        breadcrumbs.append({"name": p, "path": acc})

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "prefix": clean_prefix,
        "breadcrumbs": breadcrumbs,
        "subfolders": child_list,
        "direct_count": direct_count,
        "total_recursive": total_recursive,
        "items": [dict(r) for r in direct_rows],
        "elapsed_ms": elapsed_ms,
    }


def search_folders(q: str = "", limit: int = 40, db_path: Path | None = None, *, conn=None) -> dict[str, Any]:
    """Search bookmark folder paths at any nesting depth with recursive counts and relevance ranking."""
    if conn is None:
        with closing(get_conn(db_path or DB_PATH)) as local:
            return search_folders(q, limit, conn=local)
    t0 = time.perf_counter()
    rows = conn.execute(
        "SELECT folder, COUNT(*) AS cnt FROM items WHERE status != 'trashed' AND kind='bookmark' AND folder != '' GROUP BY folder"
    ).fetchall()

    totals: dict[str, int] = {}
    for raw_path, cnt in rows:
        fpath = (raw_path or "").strip("/")
        if not fpath:
            continue
        parts = [p.strip() for p in fpath.split("/") if p.strip()]
        acc = ""
        for part in parts:
            acc = f"{acc}/{part}" if acc else part
            totals[acc] = totals.get(acc, 0) + int(cnt)

    q_clean = (q or "").strip()
    q_lower = q_clean.lower()
    tokens = [tok for tok in q_lower.split() if tok]

    matches: list[tuple[int, int, str, str]] = []
    for fpath, cnt in totals.items():
        low = fpath.lower()
        if tokens and not all(tok in low for tok in tokens):
            continue
        leaf = fpath.rsplit("/", 1)[-1].lower()
        if not q_lower:
            tier = 0
        elif leaf == q_lower:
            tier = 0
        elif leaf.startswith(q_lower):
            tier = 1
        elif q_lower in leaf:
            tier = 2
        else:
            tier = 3
        matches.append((tier, -cnt, fpath.casefold(), fpath))

    matches.sort(key=lambda x: (x[0], x[1], x[2]))
    total_matches = len(matches)
    cap = min(100, max(1, int(limit or 40)))
    folders = []
    for _tier, neg_cnt, _fold, fpath in matches[:cap]:
        if "/" in fpath:
            parent, name = fpath.rsplit("/", 1)
        else:
            parent, name = "", fpath
        folders.append({"path": fpath, "name": name, "parent": parent, "count": -neg_cnt})

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "query": q_clean,
        "elapsed_ms": elapsed_ms,
        "total": total_matches,
        "folders": folders,
    }


@_read_query
def get_folder_preview(conn, folder: str, limit: int = 30) -> dict[str, Any]:
    """
    Fast hover-preview for any bookmark folder: returns up to `limit` direct links
    (falling back to recursive links if the folder only contains subfolders) with
    thumbnail & domain metadata so users can inspect links on mouse-over.
    """
    t0 = time.perf_counter()
    clean = folder.strip("/")
    direct_cnt = conn.execute(
        "SELECT COUNT(*) FROM items WHERE status != 'trashed' AND kind='bookmark' AND folder = ?",
        (clean,),
    ).fetchone()[0]
    rec_cnt = conn.execute(
        "SELECT COUNT(*) FROM items WHERE status != 'trashed' AND kind='bookmark' AND (folder = ? OR folder LIKE ?)",
        (clean, f"{clean}/%"),
    ).fetchone()[0] if clean else direct_cnt

    if direct_cnt > 0:
        rows = conn.execute(
            """
            SELECT id, title, url, domain, thumb, excerpt, folder, created_at
            FROM items
            WHERE status != 'trashed' AND kind='bookmark' AND folder = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (clean, int(limit)),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, title, url, domain, thumb, excerpt, folder, created_at
            FROM items
            WHERE status != 'trashed' AND kind='bookmark' AND folder LIKE ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (f"{clean}/%", int(limit)),
        ).fetchall()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "folder": clean,
        "name": clean.rsplit("/", 1)[-1] if clean else "Alle Bookmarks",
        "direct_count": direct_cnt,
        "total_count": rec_cnt,
        "items": [dict(r) for r in rows],
        "elapsed_ms": elapsed_ms,
    }


@_read_query
def get_recent_batches(conn, limit: int = 12) -> list[dict[str, Any]]:
    """
    Groups currently parked (not yet thawed) ghost_tabs by their folder/stack name
    and returns up to 40 ordered tabs per stack for instant visual browser-window
    hover previews and 1-click full-constellation restore.
    """
    rows = conn.execute(
        """
        WITH parked AS (
            SELECT id, CASE WHEN folder != '' THEN folder ELSE 'Eingefroren' END AS stack,
                   COALESCE(NULLIF(frozen_at, 0), created_at) AS ts, session_id,
                   CASE WHEN tab_idx > 0 THEN tab_idx ELSE 99999 END AS pos
            FROM items WHERE status NOT IN ('trashed', 'thawed') AND kind='ghost_tab'
        ), recent AS (
            SELECT stack, COUNT(*) AS cnt, MAX(ts) AS latest_ts, MAX(session_id) AS sid
            FROM parked GROUP BY stack ORDER BY latest_ts DESC, stack DESC LIMIT ?
        ), ranked AS (
            SELECT p.id, r.*, ROW_NUMBER() OVER (
                PARTITION BY p.stack ORDER BY p.pos, p.ts DESC, p.id
            ) AS rn
            FROM parked p JOIN recent r USING(stack)
        )
        SELECT r.*, i.title, i.url, i.domain, i.thumb, i.excerpt, i.tab_idx, i.window_idx
        FROM ranked r JOIN items i ON i.id=r.id
        WHERE rn <= 40 ORDER BY latest_ts DESC, stack DESC, rn
        """,
        (int(limit),),
    )
    batches = []
    for sname, group in groupby(rows, key=lambda row: row["stack"]):
        items = list(group)
        r = items[0]
        dom_counts: dict[str, int] = {}
        for it in items:
            d = it["domain"] or ""
            if d:
                dom_counts[d] = dom_counts.get(d, 0) + 1
        top_doms = [d for d, _ in sorted(dom_counts.items(), key=lambda x: -x[1])[:3]]
        compact_tabs = [
            {
                "id": it["id"],
                "title": it["title"],
                "url": it["url"],
                "domain": it["domain"],
                "thumb": it["thumb"],
                "excerpt": (it["excerpt"] or "")[:160],
                "tab_idx": it["tab_idx"],
                "window_idx": it["window_idx"],
            }
            for it in items
        ]
        batches.append(
            {
                "folder": sname,
                "session_id": r["sid"] or "",
                "count": r["cnt"],
                "latest_at": r["latest_ts"],
                "ids": [it["id"] for it in items],
                "domains": top_doms,
                "previews": compact_tabs[:4],
                "tabs": compact_tabs,
            }
        )
    return batches


@_read_query
def get_clusters(conn) -> list[dict[str, Any]]:
    """Rank narrow rows first. Fetch excerpts only for the selected previews."""
    rows = conn.execute("""
        WITH ranked AS (
            SELECT id, domain, COUNT(*) OVER (PARTITION BY domain) AS cnt,
                   ROW_NUMBER() OVER (PARTITION BY domain ORDER BY frozen_at DESC, id) AS rn
            FROM items WHERE status != 'trashed' AND kind='ghost_tab' AND domain != ''
        ), top AS (
            SELECT domain FROM ranked WHERE rn=1 ORDER BY cnt DESC, domain DESC LIMIT 24
        )
        SELECT i.id, i.title, i.url, i.frozen_at, i.tags, i.excerpt, i.thumb, i.domain, r.cnt
        FROM ranked r JOIN items i ON i.id=r.id
        WHERE rn <= 10 AND r.domain IN (SELECT domain FROM top)
        ORDER BY cnt DESC, r.domain DESC, rn
    """)
    clusters = []
    for domain, group in groupby(rows, key=lambda row: row["domain"]):
        items = [dict(row) for row in group]
        count = items[0]["cnt"]
        for item in items:
            del item["cnt"]
        clusters.append({"domain": domain, "count": count, "items": items})
    return clusters


@_read_query
def get_stats(conn, *, counts_only=False) -> dict[str, Any]:
    counts = dict(
        conn.execute(
            "SELECT kind, COUNT(*) FROM items WHERE status != 'trashed' AND NOT (kind='ghost_tab' AND status='thawed') GROUP BY kind"
        ).fetchall()
    )
    sessions_cnt = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    db_mb = round(DB_PATH.stat().st_size / (1024 * 1024), 2) if DB_PATH.exists() else 0.0
    stats = {
        "ghost_tabs": counts.get("ghost_tab", 0),
        "bookmarks": counts.get("bookmark", 0),
        "archive": counts.get("archive", 0),
        "total": sum(counts.values()),
        "sessions_count": sessions_cnt,
        "db_mb": db_mb,
    }
    if counts_only:
        return stats
    top_domains = [
        {"domain": r[0], "count": r[1]}
        for r in conn.execute(
            "SELECT domain, COUNT(*) c FROM items WHERE status NOT IN ('trashed', 'thawed') AND kind='ghost_tab' AND domain != '' GROUP BY domain ORDER BY c DESC LIMIT 16"
        ).fetchall()
    ]
    top_folders = [
        {"folder": r[0], "count": r[1]}
        for r in conn.execute(
            "SELECT folder, COUNT(*) c FROM items WHERE status != 'trashed' AND folder != '' GROUP BY folder ORDER BY c DESC LIMIT 25"
        ).fetchall()
    ]
    tags_raw = conn.execute(
        "SELECT tags FROM items WHERE status NOT IN ('trashed', 'thawed') AND kind='ghost_tab' AND tags != ''"
    ).fetchall()
    tag_counts: dict[str, int] = {}
    for (ts,) in tags_raw:
        for t in ts.split():
            tag_counts[t] = tag_counts.get(t, 0) + 1
    top_tags = [{"tag": k, "count": v} for k, v in sorted(tag_counts.items(), key=lambda x: -x[1])[:15]]
    sessions = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.*, (SELECT COUNT(*) FROM items i WHERE i.session_id = s.id AND i.status != 'trashed') AS active_count
            FROM sessions s ORDER BY s.created_at DESC LIMIT 40
            """
        ).fetchall()
    ]
    return {
        **stats,
        "top_domains": top_domains,
        "top_folders": top_folders,
        "top_tags": top_tags,
        "sessions": sessions,
        "recent_batches": get_recent_batches(12, conn=conn),
    }


def bulk_import_comet_bookmarks(bookmarks_path: Path) -> dict[str, Any]:
    """
    Fast bulk migration of Chromium/Comet Bookmarks JSON into SQLite FTS5 vault.
    Temporarily drops FTS triggers during bulk load, then rebuilds FTS5 index in one pass.
    """
    t0 = time.perf_counter()
    init_db()
    raw = json.loads(bookmarks_path.read_text(encoding="utf-8", errors="ignore"))

    rows_to_insert: list[tuple] = []
    seen_hashes: set[str] = set()
    stats = {"scanned": 0, "unwrapped": 0, "deduped": 0, "skipped": 0, "folders": 0}

    def chrome_time_to_unix(val: str | int | None) -> int:
        try:
            us = int(val or 0)
            if us > 11644473600000000:
                return int((us - 11644473600000000) / 1_000_000)
        except Exception:
            pass
        return int(time.time())

    def walk(node: dict[str, Any], path_parts: list[str]) -> None:
        t = node.get("type")
        if t == "folder":
            stats["folders"] += 1
            name = (node.get("name") or "").strip()
            next_parts = path_parts + ([name] if name else [])
            for ch in node.get("children") or []:
                if isinstance(ch, dict):
                    walk(ch, next_parts)
        elif t == "url":
            stats["scanned"] += 1
            raw_u = node.get("url") or ""
            raw_t = node.get("name") or ""
            clean_u, clean_t, was_unwrapped = unwrap_url(raw_u, raw_t)
            if was_unwrapped:
                stats["unwrapped"] += 1
            if not clean_u or clean_u.startswith(("javascript:", "about:", "data:", "chrome://", "comet://")):
                stats["skipped"] += 1
                return
            h = url_hash(clean_u)
            if h in seen_hashes:
                stats["deduped"] += 1
                return
            seen_hashes.add(h)
            folder_str = "/".join(path_parts)
            dom = extract_domain(clean_u)
            tg = auto_tags(clean_u, dom, folder_str)
            c_at = chrome_time_to_unix(node.get("date_added"))
            rows_to_insert.append(
                (
                    "bookmark",
                    clean_u,
                    h,
                    clean_t or dom or clean_u[:80],
                    dom,
                    folder_str,
                    "",
                    0,
                    0,
                    tg,
                    "",
                    c_at,
                    0,
                    "warm",
                )
            )

    for rname, rnode in (raw.get("roots") or {}).items():
        if isinstance(rnode, dict):
            walk(rnode, [])

    conn = get_conn()
    # Check already existing hashes so re-runs are idempotent & fast
    existing = {r[0] for r in conn.execute("SELECT url_hash FROM items").fetchall()}
    fresh_rows = [r for r in rows_to_insert if r[2] not in existing]

    with conn:
        # Drop triggers for blazing-fast bulk insert, then rebuild FTS in a single optimized merge
        conn.execute("DROP TRIGGER IF EXISTS items_ai;")
        conn.execute("DROP TRIGGER IF EXISTS items_ad;")
        conn.execute("DROP TRIGGER IF EXISTS items_au;")
        conn.executemany(
            """
            INSERT OR IGNORE INTO items(
                kind, url, url_hash, title, domain, folder, session_id, window_idx,
                pinned, tags, excerpt, created_at, frozen_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            fresh_rows,
        )
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('rebuild');")
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('optimize');")
    conn.close()
    # Recreate triggers
    init_db()

    stats["inserted"] = len(fresh_rows)
    stats["elapsed_s"] = round(time.perf_counter() - t0, 2)
    return stats


if __name__ == "__main__":
    init_db()
    print("Initialized Ghost-Tab OS vault:", DB_PATH)
