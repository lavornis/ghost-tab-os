#!/usr/bin/env python3
"""
Ghost-Tab OS — Cross-Platform Obsidian Vault Sync (macOS, Windows, Linux)
Privacy-Hardened:
  - Marks all generated digests with `publish: false` & `private: true` in YAML frontmatter
    so Obsidian Publish / Quartz / Digital Garden never accidentally expose personal tabs.
  - Redacts sensitive query parameters (`token`, `key`, `auth`, `code`, `sig`, `session`, `password`, etc.).
  - Supports configurable `obsidian_exclude_domains` in ~/.tab-os/config.json.
  - Creates a protective `.gitignore` inside the Ghost-Tabs folder if not present.
  - Enforces path-traversal protection on `subfolder`.
"""

from __future__ import annotations

import os
import re
import time
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Any

from vault import get_conn, load_config, save_config

SENSITIVE_QUERY_KEYS = re.compile(
    r"(token|secret|key|auth|pass|pwd|sig|signature|session|sid|code|jwt|bearer|access_token|id_token|api_key|apikey|cookie)",
    re.I,
)


def sanitize_url_for_markdown(url: str) -> str:
    """Strips sensitive query parameters (auth tokens, API keys, session IDs) before writing to Markdown."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url)
        if not parsed.query:
            return url
        pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        cleaned = []
        changed = False
        for k, v in pairs:
            if SENSITIVE_QUERY_KEYS.search(k):
                cleaned.append((k, "REDACTED"))
                changed = True
            else:
                cleaned.append((k, v))
        if not changed:
            return url
        new_q = urllib.parse.urlencode(cleaned)
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_q, ""))
    except Exception:
        return url


def detect_default_obsidian_vault() -> str:
    """Auto-detects common Obsidian vault locations on macOS, Windows, and Linux."""
    home = Path.home()
    candidates = [
        home / "Documents" / "Obsidian Vault",
        home / "Obsidian Vault",
        home / "Obsidian",
        home / "Documents" / "Obsidian",
    ]
    for c in candidates:
        if c.is_dir() and (c / ".obsidian").is_dir():
            return str(c)
    for c in candidates:
        if c.is_dir():
            return str(c)
    return ""


def get_obsidian_vault_path() -> Path | None:
    cfg = load_config()
    raw = (cfg.get("obsidian_vault") or "").strip()
    if not raw:
        raw = detect_default_obsidian_vault()
        if raw:
            cfg["obsidian_vault"] = raw
            save_config(cfg)
    if not raw:
        return None
    p = Path(os.path.expanduser(raw))
    return p if p.exists() else None


def _domain_excluded(domain: str, excludes: list[str]) -> bool:
    d = (domain or "").lower()
    if not d:
        return False
    return any(d == ex or d.endswith("." + ex) for ex in excludes)


def _safe_write_text(path: Path, content: str) -> None:
    """Writes UTF-8 text; falls back to atomic temp-file + os.replace on PermissionError (macOS provenance/TCC)."""
    try:
        path.write_text(content, encoding="utf-8")
    except PermissionError:
        tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
        try:
            tmp.write_text(content, encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            raise


def sync_ghost_tabs_to_obsidian(
    vault_dir: Path | None = None,
    subfolder: str = "Ghost-Tabs",
    days: int = 14,
) -> dict[str, Any]:
    """
    Exports recent Ghost-Tabs grouped by workspace/topic into privacy-hardened Obsidian Markdown.
    """
    target_vault = (vault_dir or get_obsidian_vault_path())
    if not target_vault:
        return {"ok": False, "error": "Kein Obsidian-Vault konfiguriert (Settings -> obsidian_vault)"}

    resolved_vault = target_vault.resolve()
    safe_sub = subfolder.strip().strip("/\\") or "Ghost-Tabs"
    out_dir = (resolved_vault / safe_sub).resolve()
    if resolved_vault not in out_dir.parents and out_dir != resolved_vault:
        return {"ok": False, "error": "Ungültiger Subfolder-Pfad (Path Traversal blockiert)"}

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        # Protective .gitignore inside Ghost-Tabs/ prevents accidental git push of private browsing history
        gi = out_dir / ".gitignore"
        if not gi.exists():
            _safe_write_text(
                gi,
                "# Keep private tab digests out of shared/public git vaults by default\n*.md\n!.gitignore\n",
            )
    except PermissionError as exc:
        return {
            "ok": False,
            "error": (
                "Keine Schreibrechte für den Obsidian-Vault "
                f"(macOS: Systemeinstellungen → Datenschutz & Sicherheit → Dateien & Ordner prüfen): {exc}"
            ),
        }

    cfg = load_config()
    exclude_domains = [d.strip().lower() for d in (cfg.get("obsidian_exclude_domains") or []) if d.strip()]

    conn = get_conn()
    cutoff = int(datetime.now().timestamp()) - (days * 86400)
    raw_rows = conn.execute(
        """
        SELECT id, title, url, domain, folder, tags, excerpt, notes, frozen_at, pinned
        FROM items
        WHERE status != 'trashed' AND kind = 'ghost_tab' AND (frozen_at >= ? OR pinned = 1)
        ORDER BY pinned DESC, frozen_at DESC
        LIMIT 400
        """,
        (cutoff,),
    ).fetchall()
    conn.close()

    rows = []
    skipped_private = 0
    for r in raw_rows:
        if _domain_excluded(r["domain"], exclude_domains):
            skipped_private += 1
            continue
        rows.append(r)

    today_str = datetime.now().strftime("%Y-%m-%d")
    digest_path = out_dir / f"Tab-Digest-{today_str}.md"
    index_path = out_dir / "00-Ghost-Tab-Index.md"

    by_group: dict[str, list[Any]] = {}
    for r in rows:
        grp = (r["folder"] or r["domain"] or "Allgemein").strip()
        by_group.setdefault(grp, []).append(r)

    lines = [
        "---",
        f"title: Ghost-Tab Digest ({today_str})",
        f"date: {today_str}",
        f"tabs_count: {len(rows)}",
        "private: true",
        "publish: false",
        "dg-publish: false",
        "tags: [ghost-tab-os, tab-digest, private]",
        "---",
        "",
        f"# Ghost-Tab Digest — {today_str}",
        "",
        f"> **Privat (`publish: false`)** — Synchronisiert aus **Ghost-Tab OS** ({len(rows)} Tabs der letzten {days} Tage · URL-Tokens automatisch bereinigt).",
        "",
    ]

    for grp, items in sorted(by_group.items(), key=lambda x: -len(x[1])):
        lines.append(f"## {grp} ({len(items)})")
        lines.append("")
        for it in items:
            safe_title = (it["title"] or it["url"]).replace("[", "(").replace("]", ")").replace("\n", " ").strip()
            safe_url = sanitize_url_for_markdown(it["url"])
            pin = "📌 " if it["pinned"] else ""
            tag_str = " ".join(f"#{t}" for t in (it["tags"] or "").split() if t)
            lines.append(f"- {pin}[{safe_title}]({safe_url}) `{it['domain']}` {tag_str}".rstrip())
            if it["notes"]:
                lines.append(f"  - **Notiz:** {it['notes'].strip()}")
            elif it["excerpt"]:
                snip = it["excerpt"].replace("\n", " ").strip()[:180]
                lines.append(f"  - *{snip}…*")
        lines.append("")

    try:
        _safe_write_text(digest_path, "\n".join(lines))
    except PermissionError as exc:
        return {
            "ok": False,
            "error": (
                "Keine Schreibrechte für den Obsidian-Vault "
                f"(macOS: Systemeinstellungen → Datenschutz & Sicherheit → Dateien & Ordner prüfen): {exc}"
            ),
        }

    digests = sorted(out_dir.glob("Tab-Digest-*.md"), reverse=True)[:30]
    idx_lines = [
        "---",
        "title: Ghost-Tab OS Index",
        "private: true",
        "publish: false",
        "dg-publish: false",
        "tags: [ghost-tab-os, moc, private]",
        "---",
        "",
        "# ⚡ Ghost-Tab OS — Obsidian Index",
        "",
        f"Letzter Sync: **{datetime.now().strftime('%d.%m.%Y %H:%M')}**",
        "",
        "## Letzte Tab-Digests",
        "",
    ]
    for d in digests:
        idx_lines.append(f"- [[{d.stem}]]")
    idx_lines.append("")

    index_updated = True
    index_warning = ""
    try:
        _safe_write_text(index_path, "\n".join(idx_lines))
    except PermissionError as exc:
        index_updated = False
        index_warning = str(exc)

    try:
        cfg_now = load_config()
        cfg_now["obsidian_last_sync_ts"] = int(time.time())
        save_config(cfg_now)
    except Exception:
        pass

    result: dict[str, Any] = {
        "ok": True,
        "vault": str(resolved_vault),
        "file": str(digest_path),
        "tabs_exported": len(rows),
        "skipped_excluded_domains": skipped_private,
        "groups": len(by_group),
        "index_updated": index_updated,
        "synced_at": int(time.time()),
    }
    if index_warning:
        result["warning"] = f"Index-Datei übersprungen ({index_warning})"
    return result


def maybe_run_scheduled_obsidian_sync(cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Runs automatic Obsidian digest sync when enabled and interval has elapsed."""
    if cfg is None:
        cfg = load_config()
    if not cfg.get("obsidian_auto_sync_enabled", False):
        return None
    if not get_obsidian_vault_path():
        return None
    interval_hours = max(1, min(168, int(cfg.get("obsidian_auto_sync_interval_hours") or 24)))
    last_ts = int(cfg.get("obsidian_last_sync_ts") or 0)
    now = int(time.time())
    if last_ts and (now - last_ts) < interval_hours * 3600:
        return None
    days = max(1, min(90, int(cfg.get("obsidian_auto_sync_days") or 14)))
    res = sync_ghost_tabs_to_obsidian(days=days)
    return res if res.get("ok") else None


if __name__ == "__main__":
    import json
    print(json.dumps(sync_ghost_tabs_to_obsidian(), indent=2, ensure_ascii=False))
