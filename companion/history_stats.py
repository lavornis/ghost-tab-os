#!/usr/bin/env python3
"""
Ghost-Tab OS — Local Browser History Base-Domain Analytics
Reads Chromium-family History SQLite safely (temp copy + 20s cache), collapses
subdomains to registrable base domains (eTLD+1), and rolls up daily counts into
vault.db so quarter/year ranges retain long-term totals past Chromium's 90-day window.
100% local — zero external network calls.
"""
from __future__ import annotations

import ipaddress
import os
import platform
import shutil
import sqlite3
import tempfile
import threading
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from vault import get_conn

CHROMIUM_EPOCH_OFFSET = 11644473600
CACHE_TTL_SECONDS = 20.0

SKIP_SCHEMES = (
    "chrome://",
    "chrome-extension://",
    "moz-extension://",
    "about:",
    "comet://",
    "edge://",
    "devtools://",
    "file://",
    "data:",
    "javascript:",
    "view-source:",
    "resource:",
)

TWO_LEVEL_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "net.uk",
    "com.au", "net.au", "org.au", "edu.au", "gov.au",
    "co.jp", "ne.jp", "or.jp", "ac.jp", "go.jp",
    "com.br", "org.br", "net.br", "gov.br",
    "co.nz", "org.nz", "net.nz",
    "com.cn", "net.cn", "org.cn",
    "co.in", "org.in", "net.in",
    "com.tr", "org.tr", "gen.tr",
    "com.mx", "org.mx",
    "com.tw", "org.tw",
    "co.kr", "or.kr",
    "com.sg", "com.hk", "co.za", "com.ar", "co.il", "com.ua", "com.pl",
    "co.at", "or.at", "gv.at", "ac.at",
})

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {
    "ts": 0.0,
    "rows": [],          # list of (unix_ts, base_domain, full_host, url, title)
    "min_ts": 0.0,
    "max_ts": 0.0,
    "source": "",
}


def extract_base_domain(raw_url: str) -> tuple[str, str]:
    """Return (base_domain, full_host) for HTTP(S) URLs, else ('', '')."""
    if not raw_url:
        return "", ""
    low = raw_url.strip().lower()
    if low.startswith(SKIP_SCHEMES) or not low.startswith(("http://", "https://")):
        return "", ""

    try:
        parsed = urllib.parse.urlsplit(raw_url.strip())
    except Exception:
        return "", ""

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return "", ""

    # Skip Ghost-Tab OS local web UI
    if host in ("127.0.0.1", "localhost") and parsed.port == 4884:
        return "", ""

    if host.startswith("www.") and len(host) > 4:
        host = host[4:]

    # Preserve localhost and literal IP addresses as-is
    if host == "localhost":
        return host, host
    try:
        ipaddress.ip_address(host)
        return host, host
    except ValueError:
        pass

    parts = [p for p in host.split(".") if p]
    if len(parts) <= 2:
        return host, host

    last_two = f"{parts[-2]}.{parts[-1]}"
    if last_two in TWO_LEVEL_SUFFIXES and len(parts) >= 3:
        base = f"{parts[-3]}.{last_two}"
    else:
        base = last_two
    return base, host


def _range_bounds(range_key: str) -> tuple[float, float, str]:
    """Return (start_unix_ts, end_unix_ts, normalized_key)."""
    now = time.time()
    key = (range_key or "24h").strip().lower()
    if key == "1h":
        return now - 3600.0, now, "1h"
    if key == "day":
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        return midnight, now, "day"
    if key == "week":
        return now - 7 * 86400.0, now, "week"
    if key == "month":
        return now - 30 * 86400.0, now, "month"
    if key == "quarter":
        return now - 90 * 86400.0, now, "quarter"
    if key == "year":
        return now - 365 * 86400.0, now, "year"
    return now - 86400.0, now, "24h"


def _discover_history_candidates() -> list[tuple[str, Path]]:
    """Return candidate Chromium-family History DB paths ordered by priority."""
    sys_name = platform.system().lower()
    home = Path.home()
    candidates: list[tuple[str, Path]] = []

    if sys_name == "darwin":
        app_sup = home / "Library/Application Support"
        candidates = [
            ("Comet", app_sup / "Comet/Default/History"),
            ("Chrome", app_sup / "Google/Chrome/Default/History"),
            ("Brave", app_sup / "BraveSoftware/Brave-Browser/Default/History"),
            ("Edge", app_sup / "Microsoft Edge/Default/History"),
            ("Arc", app_sup / "Arc/User Data/Default/History"),
            ("Vivaldi", app_sup / "Vivaldi/Default/History"),
        ]
    elif sys_name == "linux":
        cfg = home / ".config"
        candidates = [
            ("Chrome", cfg / "google-chrome/Default/History"),
            ("Chromium", cfg / "chromium/Default/History"),
            ("Brave", cfg / "BraveSoftware/Brave-Browser/Default/History"),
            ("Edge", cfg / "microsoft-edge/Default/History"),
            ("Vivaldi", cfg / "vivaldi/Default/History"),
        ]
    elif sys_name == "windows":
        local_app = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        candidates = [
            ("Comet", local_app / "Comet/User Data/Default/History"),
            ("Chrome", local_app / "Google/Chrome/User Data/Default/History"),
            ("Edge", local_app / "Microsoft/Edge/User Data/Default/History"),
            ("Brave", local_app / "BraveSoftware/Brave-Browser/User Data/Default/History"),
            ("Vivaldi", local_app / "Vivaldi/User Data/Default/History"),
        ]
    return candidates


def ensure_archive_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS domain_visit_archive (
            day_date TEXT NOT NULL,
            base_domain TEXT NOT NULL,
            visits INTEGER NOT NULL,
            last_visit INTEGER NOT NULL,
            PRIMARY KEY (day_date, base_domain)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_dva_day ON domain_visit_archive(day_date)"
    )


def _sync_daily_archive(rows: list[tuple[float, str, str, str, str]]) -> None:
    if not rows:
        return
    daily: dict[tuple[str, str], list[int]] = {}
    for unix_ts, base_dom, _, _, _ in rows:
        day_str = datetime.fromtimestamp(unix_ts).strftime("%Y-%m-%d")
        key = (day_str, base_dom)
        cur = daily.get(key)
        ts_i = int(unix_ts)
        if cur is None:
            daily[key] = [1, ts_i]
        else:
            cur[0] += 1
            if ts_i > cur[1]:
                cur[1] = ts_i

    conn = get_conn()
    try:
        with conn:
            ensure_archive_table(conn)
            conn.executemany(
                """
                INSERT INTO domain_visit_archive(day_date, base_domain, visits, last_visit)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(day_date, base_domain) DO UPDATE SET
                    visits = MAX(domain_visit_archive.visits, excluded.visits),
                    last_visit = MAX(domain_visit_archive.last_visit, excluded.last_visit)
                """,
                [(d, dom, v[0], v[1]) for (d, dom), v in daily.items()],
            )
    finally:
        conn.close()


def _read_history_file(hist_path: Path) -> list[tuple[float, str, str, str, str]]:
    """Copy a Chromium History DB to temp and extract valid HTTP(S) visits."""
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "History"
        shutil.copy2(hist_path, dst)
        for suf in ("-wal", "-shm"):
            side = Path(str(hist_path) + suf)
            if side.exists():
                try:
                    shutil.copy2(side, Path(str(dst) + suf))
                except OSError:
                    pass

        conn = sqlite3.connect(str(dst))
        try:
            raw_rows = conn.execute(
                """
                SELECT v.visit_time, u.url, u.title
                FROM visits v
                JOIN urls u ON u.id = v.url
                WHERE v.visit_time > 0
                """
            ).fetchall()
        finally:
            conn.close()

    parsed_rows: list[tuple[float, str, str, str, str]] = []
    for visit_time, url, title in raw_rows:
        unix_ts = float(visit_time) / 1_000_000.0 - CHROMIUM_EPOCH_OFFSET
        if unix_ts <= 946684800:  # ignore malformed timestamps before 2000-01-01
            continue
        base_dom, full_host = extract_base_domain(url or "")
        if not base_dom:
            continue
        parsed_rows.append((unix_ts, base_dom, full_host, url or "", title or ""))
    return parsed_rows


def _load_live_history_snapshot(force: bool = False) -> dict[str, Any]:
    now = time.time()
    with _CACHE_LOCK:
        if not force and _CACHE["source"] and (now - _CACHE["ts"]) < CACHE_TTL_SECONDS:
            return _CACHE

        rows: list[tuple[float, str, str, str, str]] = []
        source_name = ""
        for name, path in _discover_history_candidates():
            if not path.exists():
                continue
            try:
                rows = _read_history_file(path)
                source_name = name
                break
            except (PermissionError, OSError, sqlite3.Error):
                continue

        min_ts = min((r[0] for r in rows), default=0.0)
        max_ts = max((r[0] for r in rows), default=0.0)

        if rows:
            try:
                _sync_daily_archive(rows)
            except Exception:
                pass

        _CACHE["ts"] = now
        _CACHE["rows"] = rows
        _CACHE["min_ts"] = min_ts
        _CACHE["max_ts"] = max_ts
        _CACHE["source"] = source_name or "Archive"
        return _CACHE


def get_domain_stats(
    range_key: str = "24h",
    sort: str = "desc",
    query: str = "",
    limit: int = 200,
) -> dict[str, Any]:
    """Aggregate browser visits within range_key, grouped by registrable base domain."""
    start_ts, end_ts, norm_range = _range_bounds(range_key)
    norm_sort = "asc" if (sort or "").strip().lower() == "asc" else "desc"
    q_low = (query or "").strip().lower()
    cap = min(500, max(1, int(limit or 200)))

    snap = _load_live_history_snapshot()
    rows: list[tuple[float, str, str, str, str]] = snap["rows"]
    min_live_ts: float = snap["min_ts"]
    max_live_ts: float = snap["max_ts"]

    # Map base_domain -> accumulator
    agg: dict[str, dict[str, Any]] = {}
    total_visits = 0

    for unix_ts, base_dom, full_host, url, _ in rows:
        if unix_ts < start_ts or unix_ts > end_ts:
            continue
        total_visits += 1
        rec = agg.get(base_dom)
        if rec is None:
            agg[base_dom] = {
                "domain": base_dom,
                "visits": 1,
                "urls": {url},
                "hosts": {full_host},
                "last_visit": unix_ts,
            }
        else:
            rec["visits"] += 1
            rec["urls"].add(url)
            rec["hosts"].add(full_host)
            if unix_ts > rec["last_visit"]:
                rec["last_visit"] = unix_ts

    # Merge older archived days if range starts prior to Chromium's retained History window
    archive_min_day = ""
    start_day = datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d")
    cutoff_day = (
        datetime.fromtimestamp(min_live_ts).strftime("%Y-%m-%d")
        if min_live_ts > 0
        else "9999-12-31"
    )
    if not rows or start_ts < min_live_ts:
        conn = get_conn()
        try:
            ensure_archive_table(conn)
            arch_rows = conn.execute(
                """
                SELECT base_domain, SUM(visits) AS visits, MAX(last_visit) AS last_visit, MIN(day_date) AS first_day
                FROM domain_visit_archive
                WHERE day_date >= ? AND day_date < ?
                GROUP BY base_domain
                """,
                (start_day, cutoff_day),
            ).fetchall()
            for r in arch_rows:
                bdom = r["base_domain"]
                cnt = int(r["visits"] or 0)
                lv = float(r["last_visit"] or 0)
                if not archive_min_day or (r["first_day"] and r["first_day"] < archive_min_day):
                    archive_min_day = r["first_day"] or archive_min_day
                total_visits += cnt
                rec = agg.get(bdom)
                if rec is None:
                    agg[bdom] = {
                        "domain": bdom,
                        "visits": cnt,
                        "urls": set(),
                        "hosts": {bdom},
                        "last_visit": lv,
                    }
                else:
                    rec["visits"] += cnt
                    if lv > rec["last_visit"]:
                        rec["last_visit"] = lv
        finally:
            conn.close()

    items: list[dict[str, Any]] = []
    for rec in agg.values():
        hosts_sorted = sorted(rec["hosts"], key=lambda h: (h != rec["domain"], len(h), h))
        if q_low and q_low not in rec["domain"] and not any(q_low in h for h in hosts_sorted):
            continue
        visits = rec["visits"]
        share = round((visits / total_visits) * 100.0, 1) if total_visits > 0 else 0.0
        items.append(
            {
                "domain": rec["domain"],
                "visits": visits,
                "unique_urls": len(rec["urls"]),
                "subdomains": len(rec["hosts"]),
                "sample_hosts": hosts_sorted[:4],
                "share_pct": share,
                "last_visit": int(rec["last_visit"]),
            }
        )

    if norm_sort == "asc":
        items.sort(key=lambda x: (x["visits"], x["domain"]))
    else:
        items.sort(key=lambda x: (-x["visits"], -x["last_visit"], x["domain"]))

    cov_from = int(min_live_ts) if min_live_ts else 0
    if archive_min_day:
        try:
            arch_ts = int(datetime.strptime(archive_min_day, "%Y-%m-%d").timestamp())
            if not cov_from or arch_ts < cov_from:
                cov_from = arch_ts
        except ValueError:
            pass

    return {
        "ok": True,
        "range": norm_range,
        "sort": norm_sort,
        "query": q_low,
        "total_visits": total_visits,
        "total_domains": len(items),
        "coverage_from": cov_from,
        "coverage_to": int(max_live_ts) if max_live_ts else int(end_ts),
        "source": snap["source"],
        "items": items[:cap],
    }


def get_domain_urls(
    domain: str,
    range_key: str = "24h",
    limit: int = 30,
) -> dict[str, Any]:
    """Return top visited individual URLs belonging to base_domain within range_key."""
    target = (domain or "").strip().lower()
    if target.startswith("www.") and len(target) > 4:
        target = target[4:]
    start_ts, end_ts, norm_range = _range_bounds(range_key)
    cap = min(100, max(1, int(limit or 30)))

    if not target:
        return {"ok": True, "domain": "", "range": norm_range, "items": []}

    snap = _load_live_history_snapshot()
    by_url: dict[str, dict[str, Any]] = {}
    for unix_ts, base_dom, _, url, title in snap["rows"]:
        if base_dom != target or unix_ts < start_ts or unix_ts > end_ts:
            continue
        cur = by_url.get(url)
        if cur is None:
            by_url[url] = {
                "url": url,
                "title": title or url,
                "visits": 1,
                "last_visit": int(unix_ts),
            }
        else:
            cur["visits"] += 1
            if int(unix_ts) > cur["last_visit"]:
                cur["last_visit"] = int(unix_ts)
            if title and (cur["title"] == url or not cur["title"]):
                cur["title"] = title

    items = sorted(by_url.values(), key=lambda x: (-x["visits"], -x["last_visit"], x["url"]))[:cap]
    return {"ok": True, "domain": target, "range": norm_range, "items": items}
