#!/usr/bin/env python3
"""
Ghost-Tab OS — Comet Native Bridge (AppleScript), Freeze/Thaw/Context-Swap & Reader Enricher
Works natively with Comet.app on macOS without requiring any heavy browser extensions.
"""

from __future__ import annotations

import gzip
import html
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from vault import (
    ACTIVITY_PATH,
    BACKUP_DIR,
    extract_domain,
    get_conn,
    get_constellation,
    init_db,
    load_config,
    unwrap_url,
    upsert_item,
)

COMET_BOOKMARKS_PATH = Path.home() / "Library/Application Support/Comet/Default/Bookmarks"

_enrich_queue: queue.Queue[tuple[int, str]] = queue.Queue()
_enrich_started = False
_enrich_lock = threading.Lock()


def _run_osascript(
    script: str,
    args: list[str] | None = None,
    timeout: float = 8.0,
    language: str | None = None,
) -> str:
    cmd = ["osascript"]
    if language:
        cmd.extend(["-l", language])
    cmd.extend(["-e", script])
    if args:
        cmd.append("--")
        cmd.extend(args)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "osascript failed").strip())
    return proc.stdout


def is_comet_running() -> bool:
    try:
        out = subprocess.check_output(["pgrep", "-x", "Comet"], stderr=subprocess.DEVNULL)
        return bool(out.strip())
    except Exception:
        return False


def get_comet_telemetry() -> dict[str, Any]:
    """Lightweight RSS/CPU telemetry for Comet processes."""
    try:
        out = subprocess.check_output(["ps", "-axo", "rss,pcpu,args"], text=True, timeout=3)
    except Exception:
        return {"running": False, "procs": 0, "rss_gb": 0.0, "cpu_pct": 0.0, "renderers": 0}

    procs = 0
    renderers = 0
    rss_kb = 0
    cpu = 0.0
    for line in out.splitlines():
        if "/Applications/Comet.app/" not in line:
            continue
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            r = int(parts[0])
            c = float(parts[1])
        except ValueError:
            continue
        procs += 1
        rss_kb += r
        cpu += c
        if "--type=renderer" in parts[2] and "--extension-process" not in parts[2]:
            renderers += 1
    return {
        "running": procs > 0,
        "procs": procs,
        "renderers": renderers,
        "rss_gb": round(rss_kb / 1048576.0, 2),
        "cpu_pct": round(cpu, 1),
    }


def list_live_tabs() -> list[dict[str, Any]]:
    """Lists all open Comet windows and tabs via bulk JXA AppleEvents."""
    if not is_comet_running():
        return []

    script = r'''
    (() => {
      const app = Application("Comet");
      const n = app.windows.length;
      if (!n) return JSON.stringify({ ids: [], acts: [], vis: [], min: [], urls: [], titles: [] });
      let ids = [];
      let acts = [];
      let vis = [];
      let min = [];
      try { ids = app.windows.id(); } catch (e) {}
      try { acts = app.windows.activeTabIndex(); } catch (e) {}
      try { vis = app.windows.visible(); } catch (e) {}
      try { min = app.windows.minimized(); } catch (e) {}
      let urls = [];
      let titles = [];
      try {
        urls = app.windows.tabs.url();
        titles = app.windows.tabs.title();
      } catch (e) {
        urls = [];
        titles = [];
        for (let i = 0; i < n; i++) {
          const w = app.windows[i];
          try { urls.push(w.tabs.url()); } catch (e2) { urls.push([]); }
          try { titles.push(w.tabs.title()); } catch (e2) { titles.push([]); }
        }
      }
      return JSON.stringify({ ids, acts, vis, min, urls, titles });
    })();
    '''
    try:
        raw = _run_osascript(script, timeout=12.0, language="JavaScript")
        data = json.loads(raw.strip() or "{}")
    except Exception:
        return []

    ids = data.get("ids") or []
    acts = data.get("acts") or []
    vis_list = data.get("vis") or []
    min_list = data.get("min") or []
    urls_by_win = data.get("urls") or []
    titles_by_win = data.get("titles") or []

    tabs: list[dict[str, Any]] = []
    for w_idx, w_urls in enumerate(urls_by_win, start=1):
        if not isinstance(w_urls, list):
            continue
        w_titles = (
            titles_by_win[w_idx - 1]
            if (w_idx - 1) < len(titles_by_win) and isinstance(titles_by_win[w_idx - 1], list)
            else []
        )
        raw_wid = ids[w_idx - 1] if (w_idx - 1) < len(ids) else w_idx
        w_id = str(w_idx if raw_wid is None else raw_wid)
        raw_act = acts[w_idx - 1] if (w_idx - 1) < len(acts) else 0
        try:
            act_idx = int(raw_act) if raw_act is not None else 0
        except (TypeError, ValueError):
            act_idx = 0
        win_vis = bool(vis_list[w_idx - 1]) if (w_idx - 1) < len(vis_list) else True
        win_min = bool(min_list[w_idx - 1]) if (w_idx - 1) < len(min_list) else False

        for t_idx, raw_url in enumerate(w_urls, start=1):
            url = (str(raw_url) if raw_url is not None else "").rstrip("\r\n")
            raw_title = w_titles[t_idx - 1] if (t_idx - 1) < len(w_titles) else ""
            title = str(raw_title) if raw_title is not None else ""
            clean_url, clean_title, _ = unwrap_url(url, title)
            tabs.append(
                {
                    "window_idx": w_idx,
                    "window_id": w_id,
                    "window_visible": win_vis,
                    "window_minimized": win_min,
                    "tab_idx": t_idx,
                    "active": t_idx == act_idx,
                    "title": (clean_title or title or clean_url[:80]).strip(),
                    "url": clean_url or url,
                    "raw_url": url,
                    "suspended": bool(clean_url and clean_url != url),
                    "domain": extract_domain(clean_url or url),
                }
            )
    return tabs


def focus_live_tab(window_idx: int, tab_idx: int) -> bool:
    script = f'''
    tell application "Comet"
        activate
        if (count of windows) >= {int(window_idx)} then
            set w to window {int(window_idx)}
            set index of w to 1
            if (count of tabs of w) >= {int(tab_idx)} then
                set active tab index of w to {int(tab_idx)}
            end if
        end if
    end tell
    '''
    _run_osascript(script, timeout=5.0)
    return True


def open_url_in_comet(url: str, new_window: bool = False, background: bool = False) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        raise ValueError("Only http:// and https:// URLs are allowed")
    if new_window:
        script = '''
        on run argv
            set targetUrl to item 1 of argv
            tell application "Comet"
                activate
                set w to make new window
                set URL of active tab of w to targetUrl
            end tell
        end run
        '''
    elif background:
        script = '''
        on run argv
            set targetUrl to item 1 of argv
            tell application "Comet"
                if (count of windows) = 0 then
                    set w to make new window
                    set URL of active tab of w to targetUrl
                else
                    tell window 1
                        set prevIdx to active tab index
                        make new tab with properties {URL:targetUrl}
                        set active tab index to prevIdx
                    end tell
                end if
            end tell
        end run
        '''
    else:
        script = '''
        on run argv
            set targetUrl to item 1 of argv
            tell application "Comet"
                activate
                if (count of windows) = 0 then
                    set w to make new window
                    set URL of active tab of w to targetUrl
                else
                    tell window 1
                        make new tab with properties {URL:targetUrl}
                    end tell
                end if
            end tell
        end run
        '''
    _run_osascript(script, args=[url], timeout=6.0)
    return True


def open_urls_in_comet(urls: list[str], new_window: bool = False, background: bool = True) -> int:
    clean_urls = [u for u in urls if u.startswith(("http://", "https://"))][:40]
    if not clean_urls:
        return 0
    if new_window:
        return open_urls_in_new_window(clean_urls)
    if background:
        script = '''
        on run argv
            tell application "Comet"
                if (count of windows) = 0 then
                    set w to make new window
                    repeat with i from 1 to count of argv
                        set u to item i of argv
                        if i = 1 then
                            set URL of active tab of w to u
                        else
                            tell w to make new tab with properties {URL:u}
                        end if
                    end repeat
                else
                    tell window 1
                        set prevIdx to active tab index
                        repeat with i from 1 to count of argv
                            make new tab with properties {URL:(item i of argv)}
                        end repeat
                        set active tab index to prevIdx
                    end tell
                end if
            end tell
        end run
        '''
    else:
        script = '''
        on run argv
            tell application "Comet"
                activate
                if (count of windows) = 0 then
                    set w to make new window
                    repeat with i from 1 to count of argv
                        set u to item i of argv
                        if i = 1 then
                            set URL of active tab of w to u
                        else
                            tell w to make new tab with properties {URL:u}
                        end if
                    end repeat
                else
                    tell window 1
                        repeat with i from 1 to count of argv
                            make new tab with properties {URL:(item i of argv)}
                        end repeat
                    end tell
                end if
            end tell
        end run
        '''
    _run_osascript(script, args=clean_urls, timeout=14.0)
    return len(clean_urls)


def open_urls_in_new_window(urls: list[str]) -> int:
    clean_urls = [u for u in urls if u.startswith(("http://", "https://"))][:60]
    if not clean_urls:
        return 0
    script = '''
    on run argv
        tell application "Comet"
            activate
            set w to make new window
            repeat with i from 1 to count of argv
                set u to item i of argv
                if i = 1 then
                    set URL of active tab of w to u
                else
                    tell w to make new tab with properties {URL:u}
                end if
            end repeat
        end tell
    end run
    '''
    _run_osascript(script, args=clean_urls, timeout=12.0)
    return len(clean_urls)


def _close_tab_matching(window_idx: int, tab_idx: int, expected_url: str, window_id: str = "") -> bool:
    script = '''
    on run argv
        set wIdx to (item 1 of argv) as integer
        set tIdx to (item 2 of argv) as integer
        set expUrl to item 3 of argv
        set wId to item 4 of argv
        tell application "Comet"
            set targetWin to missing value
            if wId is not "" then
                repeat with cand in windows
                    try
                        if (id of cand as text) is equal to wId then
                            set targetWin to cand
                            exit repeat
                        end if
                    end try
                end repeat
            end if
            if targetWin is missing value and (count of windows) >= wIdx then
                set targetWin to window wIdx
            end if
            if targetWin is not missing value then
                set tabCount to count of tabs of targetWin
                if tabCount >= tIdx then
                    set t to tab tIdx of targetWin
                    if (URL of t) is equal to expUrl then
                        close t
                        return "closed"
                    end if
                end if
                repeat with i from tabCount to 1 by -1
                    set t to tab i of targetWin
                    if (URL of t) is equal to expUrl then
                        close t
                        return "closed"
                    end if
                end repeat
            end if
            return "not_found"
        end tell
    end run
    '''
    res = _run_osascript(
        script,
        args=[str(int(window_idx)), str(int(tab_idx)), expected_url, str(window_id or "")],
        timeout=6.0,
    ).strip()
    return res == "closed"


def _close_window(window_idx: int) -> bool:
    script = f'''
    tell application "Comet"
        if (count of windows) >= {int(window_idx)} then
            close window {int(window_idx)}
            return "closed"
        end if
        return "not_found"
    end tell
    '''
    return _run_osascript(script, timeout=8.0).strip() == "closed"


def merge_all_windows(skip_media: bool = True) -> dict[str, Any]:
    """
    Merge all secondary Comet windows (window_idx >= 2) into window 1 in background
    and close the merged windows from highest index downwards.
    Respects fresh playing media_urls when skip_media=True.
    """
    tabs = list_live_tabs()
    if not tabs:
        return {"moved_tabs": 0, "merged_windows": 0, "skipped_media_windows": 0}

    by_win: dict[int, list[dict[str, Any]]] = {}
    for t in tabs:
        by_win.setdefault(t["window_idx"], []).append(t)

    if len(by_win) <= 1:
        return {"moved_tabs": 0, "merged_windows": 0, "skipped_media_windows": 0}

    media_urls, _, _ = _get_fresh_protected_tabs()
    win1_urls = {t["url"] for t in by_win.get(1, []) if t.get("url")}
    all_urls_to_open: list[str] = []
    windows_to_close: list[int] = []
    skipped_media = 0

    for w_idx in sorted(by_win.keys()):
        if w_idx == 1:
            continue
        w_tabs = by_win[w_idx]
        if skip_media and any(
            (t["url"] in media_urls or t["raw_url"] in media_urls) for t in w_tabs
        ):
            skipped_media += 1
            continue
        for t in w_tabs:
            u = t.get("url") or ""
            if not u.startswith(("http://", "https://")):
                continue
            if "127.0.0.1:4884" in u or "localhost:4884" in u:
                continue
            if u not in win1_urls:
                win1_urls.add(u)
                all_urls_to_open.append(u)
        windows_to_close.append(w_idx)

    moved_tabs = 0
    if all_urls_to_open:
        moved_tabs = open_urls_in_comet(all_urls_to_open, new_window=False, background=True)

    merged_windows = 0
    for w_idx in sorted(windows_to_close, reverse=True):
        try:
            if _close_window(w_idx):
                merged_windows += 1
        except Exception:
            pass

    return {
        "moved_tabs": moved_tabs,
        "merged_windows": merged_windows,
        "skipped_media_windows": skipped_media,
    }


# --- Async Reader Text Enricher ---

def _extract_readable_excerpt(raw_html: str) -> str:
    # Prefer meta description + stripped paragraph text
    meta_desc = ""
    m = re.search(
        r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
        raw_html,
        re.I,
    )
    if not m:
        m = re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\'](?:description|og:description)["\']',
            raw_html,
            re.I,
        )
    if m:
        meta_desc = html.unescape(m.group(1)).strip()

    cleaned = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    combined = f"{meta_desc} — {cleaned}" if meta_desc else cleaned
    return combined[:3500]


def _enrich_worker() -> None:
    import thumbnails as th

    while True:
        item_id, url = _enrich_queue.get()
        try:
            if not url.startswith(("http://", "https://")):
                continue
            dom = extract_domain(url)
            if dom in ("127.0.0.1", "localhost"):
                continue
            fname, excerpt = th.fetch_thumb_and_excerpt(url)
            if fname or excerpt:
                conn = get_conn()
                with conn:
                    conn.execute(
                        """
                        UPDATE items
                        SET thumb = CASE WHEN ? != '' THEN ? ELSE thumb END,
                            excerpt = CASE WHEN length(?) > length(excerpt) THEN ? ELSE excerpt END
                        WHERE id = ?
                        """,
                        (fname, fname, excerpt, excerpt, item_id),
                    )
                conn.close()
        except Exception:
            pass
        finally:
            _enrich_queue.task_done()


def queue_enrichment(items: list[tuple[int, str]]) -> None:
    global _enrich_started
    cfg = load_config()
    if not cfg.get("enrich_on_freeze", True):
        return
    with _enrich_lock:
        if not _enrich_started:
            for _ in range(3):
                t = threading.Thread(target=_enrich_worker, daemon=True)
                t.start()
            _enrich_started = True
    for pair in items[:80]:
        _enrich_queue.put(pair)


# --- High-level Freeze / Snapshot / Thaw / Context-Swap ---

def _make_window_name(window_idx: int, tabs: list[dict[str, Any]]) -> str:
    doms: dict[str, int] = {}
    for t in tabs:
        d = t.get("domain") or ""
        if d:
            doms[d] = doms.get(d, 0) + 1
    top = [k for k, _ in sorted(doms.items(), key=lambda x: -x[1])[:2]]
    hint = ", ".join(top) if top else "Mix"
    ts = datetime.now().strftime("%d.%m %H:%M")
    return f"Fenster {window_idx} · {hint} ({ts})"


def snapshot_all_live_tabs(close_after: bool = False, keep_window_1: bool = False) -> dict[str, Any]:
    """
    Captures all currently open Comet tabs grouped by window into vault.db.
    If close_after=True, closes frozen windows after verified DB commit.
    """
    init_db()
    tabs = list_live_tabs()
    if not tabs:
        return {"windows": 0, "saved": 0, "closed_windows": 0, "sessions": []}

    by_win: dict[int, list[dict[str, Any]]] = {}
    for t in tabs:
        by_win.setdefault(t["window_idx"], []).append(t)

    now = int(time.time())
    conn = get_conn()
    saved_ids: list[tuple[int, str]] = []
    created_sessions: list[dict[str, Any]] = []
    windows_to_close: list[int] = []

    media_urls, _, _ = _get_fresh_protected_tabs()

    with conn:
        for w_idx in sorted(by_win.keys()):
            if keep_window_1 and w_idx == 1:
                continue
            w_tabs = by_win[w_idx]
            sid = f"win-{now}-{w_idx}"
            sname = _make_window_name(w_idx, w_tabs)
            cnt = 0
            for t in w_tabs:
                u = t["url"]
                # Skip Ghost-Tab OS own board tab!
                if "127.0.0.1:4884" in u or "localhost:4884" in u:
                    continue
                item_id = upsert_item(
                    conn,
                    url=u,
                    title=t["title"],
                    kind="ghost_tab",
                    folder=sname,
                    session_id=sid,
                    window_idx=w_idx,
                    tab_idx=t["tab_idx"],
                    frozen_at=now,
                    status="warm",
                )
                if item_id:
                    cnt += 1
                    saved_ids.append((item_id, u))
            if cnt > 0:
                conn.execute(
                    "INSERT OR REPLACE INTO sessions(id, name, tab_count, created_at, notes) VALUES (?, ?, ?, ?, ?)",
                    (sid, sname, cnt, now, f"Snapshot aus Comet Fenster {w_idx}"),
                )
                created_sessions.append({"id": sid, "name": sname, "tab_count": cnt, "window_idx": w_idx})
                has_media = any((t["url"] in media_urls or t["raw_url"] in media_urls) for t in w_tabs)
                if close_after and not has_media:
                    windows_to_close.append(w_idx)
    conn.close()

    closed_windows = 0
    if close_after and windows_to_close:
        # Close from highest window index downwards so indices don't shift!
        for w_idx in sorted(windows_to_close, reverse=True):
            try:
                if _close_window(w_idx):
                    closed_windows += 1
            except Exception:
                pass

    queue_enrichment(saved_ids)
    return {
        "windows": len(created_sessions),
        "saved": len(saved_ids),
        "closed_windows": closed_windows,
        "sessions": created_sessions,
    }


def freeze_window(window_idx: int, name: str = "", close_after: bool = True) -> dict[str, Any]:
    init_db()
    tabs = [t for t in list_live_tabs() if t["window_idx"] == int(window_idx)]
    if not tabs:
        return {"saved": 0, "closed": False, "session_id": ""}
    now = int(time.time())
    sid = f"win-{now}-{window_idx}"
    sname = name.strip() or _make_window_name(window_idx, tabs)
    saved_ids: list[tuple[int, str]] = []

    conn = get_conn()
    with conn:
        for t in tabs:
            u = t["url"]
            if "127.0.0.1:4884" in u or "localhost:4884" in u:
                continue
            item_id = upsert_item(
                conn,
                url=u,
                title=t["title"],
                kind="ghost_tab",
                folder=sname,
                session_id=sid,
                window_idx=window_idx,
                tab_idx=t["tab_idx"],
                frozen_at=now,
                status="warm",
            )
            if item_id:
                saved_ids.append((item_id, u))
        if saved_ids:
            conn.execute(
                "INSERT OR REPLACE INTO sessions(id, name, tab_count, created_at, notes) VALUES (?, ?, ?, ?, ?)",
                (sid, sname, len(saved_ids), now, f"Eingefroren aus Comet Fenster {window_idx}"),
            )
    conn.close()

    closed = False
    if close_after and saved_ids:
        closed = _close_window(window_idx)

    queue_enrichment(saved_ids)
    return {"saved": len(saved_ids), "closed": closed, "session_id": sid, "name": sname}


def freeze_single_tab(window_idx: int, tab_idx: int, close_after: bool = True) -> dict[str, Any]:
    init_db()
    tabs = list_live_tabs()
    target = next((t for t in tabs if t["window_idx"] == int(window_idx) and t["tab_idx"] == int(tab_idx)), None)
    if not target:
        return {"saved": False, "closed": False}

    now = int(time.time())
    conn = get_conn()
    with conn:
        item_id = upsert_item(
            conn,
            url=target["url"],
            title=target["title"],
            kind="ghost_tab",
            folder=f"Einzeln · {target['domain']}",
            window_idx=window_idx,
            tab_idx=tab_idx,
            frozen_at=now,
            status="warm",
        )
    conn.close()

    closed = False
    if close_after and item_id:
        closed = _close_tab_matching(window_idx, tab_idx, target["raw_url"])
    if item_id:
        queue_enrichment([(item_id, target["url"])])
    return {"saved": bool(item_id), "item_id": item_id, "closed": closed, "title": target["title"]}


def thaw_item(
    item_id: int,
    new_window: bool = False,
    background: bool = False,
    pop_from_ghost: bool = True,
) -> dict[str, Any]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM items WHERE id = ?", (int(item_id),)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "Item not found"}
    url = row["url"]
    open_url_in_comet(url, new_window=new_window, background=background)
    popped = bool(pop_from_ghost and row["kind"] == "ghost_tab")
    with conn:
        if popped:
            conn.execute(
                "UPDATE items SET last_opened_at=?, visit_count=visit_count+1, status='thawed' WHERE id=?",
                (int(time.time()), int(item_id)),
            )
        else:
            conn.execute(
                "UPDATE items SET last_opened_at=?, visit_count=visit_count+1 WHERE id=?",
                (int(time.time()), int(item_id)),
            )
    conn.close()
    return {
        "ok": True,
        "id": item_id,
        "url": url,
        "title": row["title"],
        "background": background,
        "popped": popped,
    }


def thaw_batch(
    item_ids: list[int],
    new_window: bool = False,
    background: bool = True,
    pop_from_ghost: bool = True,
) -> dict[str, Any]:
    clean_ids = [int(i) for i in item_ids[:50] if str(i).isdigit()]
    if not clean_ids:
        return {"ok": False, "opened": 0, "error": "No valid item IDs"}
    conn = get_conn()
    placeholders = ",".join("?" for _ in clean_ids)
    rows = conn.execute(
        f"SELECT id, url, title, kind FROM items WHERE id IN ({placeholders}) AND status != 'trashed'",
        clean_ids,
    ).fetchall()
    by_id = {r["id"]: r for r in rows}
    ordered = [by_id[i] for i in clean_ids if i in by_id]
    if not ordered:
        conn.close()
        return {"ok": False, "opened": 0, "error": "No matching items"}
    opened = open_urls_in_comet([r["url"] for r in ordered], new_window=new_window, background=background)
    now = int(time.time())
    with conn:
        for r in ordered:
            if pop_from_ghost and r["kind"] == "ghost_tab":
                conn.execute(
                    "UPDATE items SET last_opened_at=?, visit_count=visit_count+1, status='thawed' WHERE id=?",
                    (now, r["id"]),
                )
            else:
                conn.execute(
                    "UPDATE items SET last_opened_at=?, visit_count=visit_count+1 WHERE id=?",
                    (now, r["id"]),
                )
    conn.close()
    return {
        "ok": True,
        "opened": opened,
        "ids": [r["id"] for r in ordered],
        "background": background,
        "popped": pop_from_ghost,
    }


def thaw_constellation(
    *,
    item_id: int | None = None,
    session_id: str = "",
    folder: str = "",
    domain: str = "",
    new_window: bool = True,
    background: bool = False,
    pop_from_ghost: bool = True,
) -> dict[str, Any]:
    """
    Restores an entire tab constellation (window/session/folder/topic) together
    in exact left-to-right browser order, and pops ghost_tabs cleanly out of the parked view.
    """
    con = get_constellation(
        item_id=item_id,
        session_id=session_id,
        folder=folder,
        domain=domain,
        limit=50,
    )
    items = con.get("items") or []
    if not items:
        return {"ok": False, "opened": 0, "error": "Konstellation leer oder nicht gefunden"}
    res = thaw_batch(
        [int(it["id"]) for it in items],
        new_window=new_window,
        background=background,
        pop_from_ghost=pop_from_ghost,
    )
    return {**res, "label": con.get("label", ""), "total_count": len(items)}


def open_folder_in_comet(
    folder: str,
    *,
    new_window: bool = True,
    background: bool = False,
    limit: int = 40,
) -> dict[str, Any]:
    """
    Opens all links of a bookmark folder (direct links first, recursive fallback if parent folder)
    into a single Comet window (safely capped at max 50 tabs per click).
    """
    clean = folder.strip("/")
    if not clean:
        return {"ok": False, "opened": 0, "error": "Ordnerpfad fehlt"}
    cap = min(50, max(1, int(limit)))
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT id, url, title FROM items
        WHERE status != 'trashed' AND kind='bookmark' AND folder = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (clean, cap),
    ).fetchall()
    if not rows:
        rows = conn.execute(
            """
            SELECT id, url, title FROM items
            WHERE status != 'trashed' AND kind='bookmark' AND folder LIKE ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (f"{clean}/%", cap),
        ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM items WHERE status != 'trashed' AND kind='bookmark' AND (folder = ? OR folder LIKE ?)",
        (clean, f"{clean}/%"),
    ).fetchone()[0]
    if not rows:
        conn.close()
        return {"ok": False, "opened": 0, "total": 0, "error": "Keine Links in diesem Ordner"}

    opened = open_urls_in_comet([r["url"] for r in rows], new_window=new_window, background=background)
    now = int(time.time())
    with conn:
        conn.executemany(
            "UPDATE items SET last_opened_at=?, visit_count=visit_count+1 WHERE id=?",
            [(now, r["id"]) for r in rows],
        )
    conn.close()
    return {
        "ok": True,
        "folder": clean,
        "name": clean.rsplit("/", 1)[-1],
        "opened": opened,
        "total": total,
        "new_window": new_window,
    }


def add_bookmark_to_folder(
    *,
    url: str = "",
    title: str = "",
    folder: str = "",
    item_id: int | None = None,
) -> dict[str, Any]:
    """
    Drops a new URL (e.g. dragged from browser address bar or pasted) into a bookmark folder,
    or moves an existing item_id into that folder, and queues background title + thumbnail enrichment.
    """
    clean_folder = folder.strip("/") or "Lesezeichenleiste"
    conn = get_conn()

    if item_id:
        row = conn.execute("SELECT id, url, title, domain FROM items WHERE id = ?", (int(item_id),)).fetchone()
        if not row:
            conn.close()
            return {"ok": False, "error": "Eintrag nicht gefunden"}
        with conn:
            conn.execute(
                "UPDATE items SET folder=?, kind='bookmark', status='cold' WHERE id=?",
                (clean_folder, int(item_id)),
            )
        conn.close()
        return {
            "ok": True,
            "id": int(item_id),
            "url": row["url"],
            "title": row["title"],
            "domain": row["domain"],
            "folder": clean_folder,
            "moved": True,
        }

    clean_u = (url or "").strip()
    if not clean_u.startswith(("http://", "https://")):
        conn.close()
        return {"ok": False, "error": "Nur http:// und https:// URLs sind erlaubt"}

    # Quick lightweight title fallback; background enricher fetches full excerpt & screenshot
    dom = extract_domain(clean_u)
    clean_t = (title or "").strip()
    if not clean_t or clean_t == clean_u:
        # Try fast 1.5s HTML <title> extraction so dropped address-bar URLs get a real name immediately
        try:
            req = urllib.request.Request(clean_u, headers={"User-Agent": "Mozilla/5.0 Ghost-Tab-OS"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                head = resp.read(32768).decode("utf-8", errors="ignore")
            tm = re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S)
            if tm:
                extracted = html.unescape(re.sub(r"\s+", " ", tm.group(1))).strip()
                if extracted:
                    clean_t = extracted[:240]
        except Exception:
            pass

    now = int(time.time())
    with conn:
        saved_id = upsert_item(
            conn,
            url=clean_u,
            title=clean_t or dom or clean_u[:80],
            kind="bookmark",
            folder=clean_folder,
            force_folder=True,
            created_at=now,
            frozen_at=0,
            status="cold",
        )
    conn.close()
    if saved_id:
        queue_enrichment([(saved_id, clean_u)])
    return {
        "ok": bool(saved_id),
        "id": saved_id,
        "url": clean_u,
        "title": clean_t or dom or clean_u[:80],
        "domain": dom,
        "folder": clean_folder,
        "moved": False,
    }


def context_swap_session(session_id: str, freeze_current_window: bool = True) -> dict[str, Any]:
    """
    True zero-RAM Context-Swap:
    1. Freezes current front Comet window (window 1) into a saved session so nothing is lost
    2. Opens all tabs of target session_id in a fresh Comet window
    """
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, url, title FROM items WHERE session_id = ? AND status != 'trashed' ORDER BY id ASC LIMIT 50",
        (session_id,),
    ).fetchall()
    conn.close()
    if not rows:
        return {"ok": False, "error": "Session leer oder nicht gefunden"}

    frozen_res = None
    if freeze_current_window and is_comet_running():
        frozen_res = freeze_window(1, close_after=True)

    opened = open_urls_in_new_window([r["url"] for r in rows])
    now = int(time.time())
    conn = get_conn()
    with conn:
        conn.executemany(
            "UPDATE items SET last_opened_at=?, visit_count=visit_count+1 WHERE id=?",
            [(now, r["id"]) for r in rows],
        )
    conn.close()
    return {"ok": True, "opened": opened, "frozen_previous": frozen_res}


# --- Auto-Reaper (idle tab tracking & gentle eviction) ---

def _load_activity() -> dict[str, int]:
    if ACTIVITY_PATH.exists():
        try:
            return json.loads(ACTIVITY_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_activity(act: dict[str, int]) -> None:
    tmp = ACTIVITY_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(act), encoding="utf-8")
    tmp.replace(ACTIVITY_PATH)


_PROTECTED_LOCK = threading.Lock()
_PROTECTED_TABS: dict[str, Any] = {
    "ts": 0.0,
    "media_urls": set(),
    "protected_urls": set(),
}
_PROTECTED_TTL_SEC = 150.0


def update_protected_tabs(media_urls: list[str] | None = None, protected_urls: list[str] | None = None) -> dict[str, Any]:
    """Store actively playing media and protected tab URLs pushed by the browser extension."""
    m_set = {str(u).strip() for u in (media_urls or []) if u}
    p_set = {str(u).strip() for u in (protected_urls or []) if u} | m_set
    now = time.time()
    with _PROTECTED_LOCK:
        _PROTECTED_TABS["ts"] = now
        _PROTECTED_TABS["media_urls"] = m_set
        _PROTECTED_TABS["protected_urls"] = p_set
    return {"ok": True, "media_count": len(m_set), "protected_count": len(p_set)}


def _get_fresh_protected_tabs() -> tuple[set[str], set[str], bool]:
    now = time.time()
    with _PROTECTED_LOCK:
        fresh = _PROTECTED_TABS["ts"] > 0 and (now - _PROTECTED_TABS["ts"]) <= _PROTECTED_TTL_SEC
        if not fresh:
            return set(), set(), False
        return set(_PROTECTED_TABS["media_urls"]), set(_PROTECTED_TABS["protected_urls"]), True


def _comet_has_active_media_assertion() -> bool:
    """macOS failsafe: detect active audio/video playback power assertions held by Comet."""
    try:
        out = subprocess.check_output(["pmset", "-g", "assertions"], text=True, timeout=2.0)
    except Exception:
        return False
    for line in out.splitlines():
        low = line.lower()
        if "(comet):" in low and (
            "playing audio" in low
            or "video wake lock" in low
            or "nodisplaysleepassertion" in low
        ):
            return True
    return False


def run_reaper_tick() -> dict[str, Any]:
    """
    3-Rule Smart Auto-Reaper (runs every 60s):
      1. Idle rule:     Freeze any non-whitelisted background tab untouched >= idle_minutes.
      2. Tab-cap rule:  If live non-whitelisted tabs > max_live_tabs, freeze oldest background tabs
                        (older than min_tab_grace_minutes) until back within max_live_tabs.
      3. RAM brake:     If Comet RSS > max_comet_ram_gb, proactively freeze up to 12 oldest
                        background tabs (older than min_tab_grace_minutes) immediately!
    Always spares: active tabs in visible non-minimized windows, playing media/video tabs,
    whitelisted domains, and Ghost-Tab OS own board.
    """
    cfg = load_config()
    if not is_comet_running():
        return {"reaped": 0, "live_tabs": 0, "enabled": cfg.get("auto_reaper_enabled", False)}

    tabs = list_live_tabs()
    media_urls, protected_urls, ext_fresh = _get_fresh_protected_tabs()
    now = int(time.time())
    act = _load_activity()

    live_keys = set()
    for t in tabs:
        key = f"{t['window_id']}:{t['url']}"
        legacy_key = f"{t['window_id']}:{t['raw_url']}"
        live_keys.add(key)
        if key not in act:
            act[key] = act.get(legacy_key, now)
        is_vis_active = bool(t["active"] and t.get("window_visible", True) and not t.get("window_minimized", False))
        is_prot = (
            t["url"] in media_urls
            or t["raw_url"] in media_urls
            or t["url"] in protected_urls
            or t["raw_url"] in protected_urls
        )
        if (t["window_idx"] == 1 and t["active"]) or is_vis_active or is_prot:
            act[key] = now

    act = {k: v for k, v in act.items() if k in live_keys}
    _save_activity(act)

    if not cfg.get("auto_reaper_enabled", False):
        return {"reaped": 0, "live_tabs": len(tabs), "enabled": False}

    idle_sec = max(3, int(cfg.get("idle_minutes", 60))) * 60
    grace_sec = max(1, int(cfg.get("min_tab_grace_minutes", 5))) * 60
    max_live = max(5, int(cfg.get("max_live_tabs", 25)))
    max_ram_gb = max(2.5, float(cfg.get("max_comet_ram_gb", 8.5)))
    whitelist = {d.lower() for d in cfg.get("whitelist_domains", [])}
    media_assertion_active = False if ext_fresh else _comet_has_active_media_assertion()

    eligible: list[tuple[int, dict[str, Any]]] = []
    for t in tabs:
        if t["window_idx"] == 1 and t["active"] and cfg.get("keep_front_window_active_tab", True):
            continue
        if t["active"] and t.get("window_visible", True) and not t.get("window_minimized", False):
            continue
        if (
            t["url"] in media_urls
            or t["raw_url"] in media_urls
            or t["url"] in protected_urls
            or t["raw_url"] in protected_urls
        ):
            continue
        if not ext_fresh and media_assertion_active and not t.get("suspended"):
            continue
        dom = t["domain"].lower()
        if any(dom == w or dom.endswith("." + w) for w in whitelist):
            continue
        if "127.0.0.1:4884" in t["url"] or "localhost:4884" in t["url"]:
            continue
        key = f"{t['window_id']}:{t['url']}"
        age = now - act.get(key, now)
        if t.get("suspended"):
            # Tabs already parked by a legacy Tab Suspender extension are idle by definition;
            # prioritize freezing them into Ghost-Tab OS before touching live background tabs.
            age = max(age, grace_sec + 60)
        eligible.append((age, t))

    # Sort oldest background tabs first
    eligible.sort(key=lambda x: -x[0])

    selected_ids: set[tuple[int, int]] = set()
    candidates: list[dict[str, Any]] = []
    reasons: list[str] = []
    if not ext_fresh and media_assertion_active:
        reasons.append("media_playing_protected")

    # Rule 1: Idle timeout
    for age, t in eligible:
        if age >= idle_sec:
            selected_ids.add((t["window_idx"], t["tab_idx"]))
            candidates.append(t)
    if candidates:
        reasons.append(f"idle>={idle_sec // 60}m")

    # Rule 2: Hard Tab Cap (max_live_tabs)
    remaining_eligible = [(age, t) for age, t in eligible if (t["window_idx"], t["tab_idx"]) not in selected_ids]
    excess = len(remaining_eligible) - max_live
    if excess > 0:
        cap_added = 0
        for age, t in remaining_eligible:
            if cap_added >= excess:
                break
            if age >= grace_sec:
                selected_ids.add((t["window_idx"], t["tab_idx"]))
                candidates.append(t)
                cap_added += 1
        if cap_added:
            reasons.append(f"tab_cap>{max_live}")

    # Rule 3: RAM Pressure Brake (max_comet_ram_gb)
    # Only top up when Rules 1+2 haven't already scheduled >= 8 closes in this tick,
    # and always spare the 2 freshest non-idle eligible tabs so heavy extensions never wipe active work.
    telemetry = get_comet_telemetry()
    ram_gb = float(telemetry.get("rss_gb", 0.0))
    if ram_gb > max_ram_gb and len(candidates) < 8:
        still_left = [(age, t) for age, t in eligible if (t["window_idx"], t["tab_idx"]) not in selected_ids]
        # eligible is sorted oldest-first; keep the last 2 (newest) eligible tabs untouched by RAM brake
        ram_pool = still_left[:-2] if len(still_left) > 2 else []
        ram_budget = max(0, 8 - len(candidates))
        ram_added = 0
        for age, t in ram_pool:
            if ram_added >= ram_budget:
                break
            if age >= grace_sec:
                selected_ids.add((t["window_idx"], t["tab_idx"]))
                candidates.append(t)
                ram_added += 1
        if ram_added:
            reasons.append(f"ram={ram_gb:.1f}GB>{max_ram_gb}GB")

    reaped = 0
    saved_ids: list[tuple[int, str]] = []
    if candidates:
        batch_stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        # Group reaped tabs by original Comet window so topic/window constellations stay intact!
        by_win: dict[int, list[dict[str, Any]]] = {}
        for t in candidates:
            by_win.setdefault(t["window_idx"], []).append(t)

        conn = get_conn()
        with conn:
            for w_idx, w_tabs in sorted(by_win.items()):
                w_tabs_sorted = sorted(w_tabs, key=lambda x: x["tab_idx"])
                sid = f"reap-{batch_stamp}-w{w_idx}"
                w_folder = _make_window_name(w_idx, w_tabs_sorted)
                cnt_w = 0
                for t in w_tabs_sorted:
                    item_id = upsert_item(
                        conn,
                        url=t["url"],
                        title=t["title"],
                        kind="ghost_tab",
                        folder=w_folder,
                        session_id=sid,
                        window_idx=t["window_idx"],
                        tab_idx=t["tab_idx"],
                        frozen_at=now,
                        status="warm",
                    )
                    if item_id:
                        cnt_w += 1
                        saved_ids.append((item_id, t["url"]))
                if cnt_w >= 2:
                    conn.execute(
                        "INSERT OR REPLACE INTO sessions(id, name, tab_count, created_at, notes) VALUES (?, ?, ?, ?, ?)",
                        (sid, w_folder, cnt_w, now, f"Auto-Geparkt aus Comet Fenster {w_idx}"),
                    )
        conn.close()

        for t in sorted(candidates, key=lambda x: (-x["window_idx"], -x["tab_idx"])):
            try:
                if _close_tab_matching(t["window_idx"], t["tab_idx"], t["raw_url"], window_id=t["window_id"]):
                    reaped += 1
            except Exception as exc:
                print(f"[reaper] close error W{t['window_idx']}:T{t['tab_idx']}: {exc}", flush=True)
        queue_enrichment(saved_ids)

    return {
        "reaped": reaped,
        "live_tabs": len(tabs) - reaped,
        "ram_gb": ram_gb,
        "reasons": reasons,
        "enabled": True,
    }


# --- Safe Comet 163MB Bookmarks Slimmer ---

def backup_comet_bookmarks() -> Path | None:
    if not COMET_BOOKMARKS_PATH.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = BACKUP_DIR / f"comet-bookmarks-{ts}.json.gz"
    with COMET_BOOKMARKS_PATH.open("rb") as src, gzip.open(dest, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    return dest


def slim_comet_bookmarks(
    restart_comet: bool = True,
    mode: str = "smart",
    offload_folders: tuple[str, ...] = (),
    min_urls_to_offload: int = 5000,
) -> dict[str, Any]:
    """
    Smart-Hybrid Bookmark Slimmer (default mode='smart'):
    - Creates a full gzipped backup first + snapshots all open tabs before restarting.
    - Keeps the user's visible daily bookmark bar 1:1 intact!
    - Unwraps any legacy suspender URLs inside kept folders so every link is clean & tiny.
    - Replaces massive archive folders (>= min_urls_to_offload bookmarks, or explicitly listed
      in offload_folders) in-place with 1-click Ghost-Tab OS portal bookmarks directly into
      their Vault folder trees!
    - Adds a compact '⚡ Vault' bookmark at the front of the bar.
    - Removes redundant .bak / EncryptedBookmarks2 bloat so Chromium rebuilds tiny ones.
    """
    if not COMET_BOOKMARKS_PATH.exists():
        return {"ok": False, "error": "Comet Bookmarks file not found"}

    orig_mb = round(COMET_BOOKMARKS_PATH.stat().st_size / (1024 * 1024), 2)
    bkp = backup_comet_bookmarks()

    # Safety: snapshot currently open Comet tabs before quitting Comet
    if is_comet_running():
        try:
            snapshot_all_live_tabs(close_after=False, keep_window_1=False)
        except Exception:
            pass

    raw_data = json.loads(COMET_BOOKMARKS_PATH.read_text(encoding="utf-8", errors="ignore"))

    was_running = is_comet_running()
    if was_running:
        try:
            _run_osascript('tell application "Comet" to quit', timeout=12.0)
            for _ in range(30):
                if not is_comet_running():
                    break
                time.sleep(0.4)
        except Exception:
            pass

    now_chrome = str(int((time.time() + 11644473600) * 1_000_000))
    offload_set = {x.lower() for x in offload_folders}
    kept_urls = 0
    unwrapped_in_kept = 0
    offloaded_summary: list[dict[str, Any]] = []

    def count_urls(node: dict[str, Any]) -> int:
        if node.get("type") == "url":
            return 1
        return sum(count_urls(c) for c in (node.get("children") or []) if isinstance(c, dict))

    def clean_node(node: dict[str, Any]) -> dict[str, Any]:
        nonlocal kept_urls, unwrapped_in_kept
        if node.get("type") == "url":
            kept_urls += 1
            cu, ct, was_u = unwrap_url(node.get("url") or "", node.get("name") or "")
            if was_u:
                unwrapped_in_kept += 1
                node = dict(node)
                node["url"] = cu
                if ct:
                    node["name"] = ct
            return node
        if node.get("type") == "folder":
            new_node = dict(node)
            new_node["children"] = [clean_node(c) for c in (node.get("children") or []) if isinstance(c, dict)]
            return new_node
        return node

    if mode == "smart":
        bbar = raw_data.get("roots", {}).get("bookmark_bar", {})
        bbar_name = (bbar.get("name") or "Lesezeichenleiste").strip()
        old_children = bbar.get("children") or []
        new_children: list[dict[str, Any]] = []

        # Add compact 1-click Vault portal at position 0 (avoid duplicate if re-run)
        vault_portal = {
            "date_added": now_chrome,
            "date_last_used": "0",
            "guid": "00000000-0000-4000-a000-000000000001",
            "id": "9999001",
            "name": "⚡ Vault",
            "type": "url",
            "url": "http://127.0.0.1:4884",
        }
        new_children.append(vault_portal)

        portal_idx = 10
        for ch in old_children:
            if not isinstance(ch, dict):
                continue
            cname = (ch.get("name") or "").strip()
            curl = (ch.get("url") or "").strip()
            # Skip already-inserted portal on re-runs
            if curl.startswith("http://127.0.0.1:4884") and cname in ("⚡ Vault", "⚡ Ghost-Tab OS (Tabs & 234k Bookmarks)"):
                continue
            if ch.get("type") == "folder":
                cnt = count_urls(ch)
                should_offload = (cname.lower() in offload_set) or (not offload_set and cnt >= min_urls_to_offload)
                if should_offload:
                    label_cnt = f"{cnt/1000:.1f}k".replace(".0k", "k") if cnt >= 1000 else str(cnt)
                    folder_q = urllib.parse.quote(f"{bbar_name}/{cname}", safe="")
                    portal_idx += 1
                    new_children.append(
                        {
                            "date_added": ch.get("date_added") or now_chrome,
                            "date_last_used": "0",
                            "guid": ch.get("guid") or f"00000000-0000-4000-a000-0000000000{portal_idx:02d}",
                            "id": str(9999000 + portal_idx),
                            "name": f"⚡ {cname} ({label_cnt} im Vault)",
                            "type": "url",
                            "url": f"http://127.0.0.1:4884/?tab=bookmarks&folder={folder_q}",
                        }
                    )
                    offloaded_summary.append({"folder": cname, "bookmarks": cnt})
                else:
                    new_children.append(clean_node(ch))
            else:
                new_children.append(clean_node(ch))

        bbar["children"] = new_children
        raw_data["roots"]["bookmark_bar"] = bbar
        raw_data["checksum"] = ""
        out_data = raw_data
    else:
        out_data = {
            "checksum": "",
            "roots": {
                "bookmark_bar": {
                    "children": [
                        {
                            "date_added": now_chrome,
                            "date_last_used": "0",
                            "guid": "00000000-0000-4000-a000-000000000001",
                            "id": "10",
                            "name": "⚡ Ghost-Tab OS (Tabs & 234k Bookmarks)",
                            "type": "url",
                            "url": "http://127.0.0.1:4884",
                        }
                    ],
                    "date_added": now_chrome,
                    "date_last_used": "0",
                    "date_modified": now_chrome,
                    "guid": "0bc5d13f-2cba-5d74-951f-3f233fe6c908",
                    "id": "1",
                    "name": "Lesezeichenleiste",
                    "type": "folder",
                },
                "other": {"children": [], "date_added": now_chrome, "date_last_used": "0", "date_modified": now_chrome, "guid": "82b081ec-3dd3-529c-8475-ab6c344590dd", "id": "2", "name": "Weitere Lesezeichen", "type": "folder"},
                "synced": {"children": [], "date_added": now_chrome, "date_last_used": "0", "date_modified": now_chrome, "guid": "4cf2e351-0e85-532b-bb37-df045d8f8d0f", "id": "3", "name": "Mobile Lesezeichen", "type": "folder"},
            },
            "version": 1,
        }

    COMET_BOOKMARKS_PATH.write_text(json.dumps(out_data, indent=2, ensure_ascii=False), encoding="utf-8")
    new_mb = round(COMET_BOOKMARKS_PATH.stat().st_size / (1024 * 1024), 2)
    removed_mb = 0.0
    for extra in ("Bookmarks.bak", "EncryptedBookmarks2", "EncryptedBookmarks2.bak"):
        p = COMET_BOOKMARKS_PATH.parent / extra
        if p.exists():
            removed_mb += p.stat().st_size / (1024 * 1024)
            p.unlink(missing_ok=True)

    if was_running and restart_comet:
        subprocess.Popen(["open", "-a", "Comet"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return {
        "ok": True,
        "mode": mode,
        "backup": str(bkp),
        "before_mb": orig_mb,
        "after_mb": new_mb,
        "kept_bookmarks": kept_urls,
        "unwrapped_in_kept": unwrapped_in_kept,
        "offloaded": offloaded_summary,
        "freed_total_mb": round((orig_mb - new_mb) + removed_mb, 1),
    }
