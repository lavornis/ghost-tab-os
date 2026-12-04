#!/usr/bin/env python3
"""
Ghost-Tab OS — Cross-Platform Obsidian Vault Sync (macOS, Windows, Linux)
Writes structured Markdown notes & weekly Tab Digests directly into the user's Obsidian vault.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from vault import get_conn, load_config, save_config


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


def sync_ghost_tabs_to_obsidian(
    vault_dir: Path | None = None,
    subfolder: str = "Ghost-Tabs",
    days: int = 14,
) -> dict[str, Any]:
    """
    Exports recent Ghost-Tabs grouped by workspace/topic into clean Obsidian Markdown
    (with YAML frontmatter, tags, links, excerpts, and notes).
    """
    target_vault = vault_dir or get_obsidian_vault_path()
    if not target_vault:
        return {"ok": False, "error": "Kein Obsidian-Vault konfiguriert (Settings -> obsidian_vault)"}

    out_dir = target_vault / subfolder
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = get_conn()
    cutoff = int(datetime.now().timestamp()) - (days * 86400)
    rows = conn.execute(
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
        "tags: [ghost-tab-os, tab-digest, reading-list]",
        "---",
        "",
        f"# Ghost-Tab Digest — {today_str}",
        "",
        f"> Synchronisiert aus **Ghost-Tab OS** ({len(rows)} aktive/eingefrorene Tabs der letzten {days} Tage · 0 MB Browser-RAM).",
        "",
    ]

    for grp, items in sorted(by_group.items(), key=lambda x: -len(x[1])):
        lines.append(f"## {grp} ({len(items)})")
        lines.append("")
        for it in items:
            safe_title = (it["title"] or it["url"]).replace("[", "(").replace("]", ")").replace("\n", " ").strip()
            pin = "📌 " if it["pinned"] else ""
            tag_str = " ".join(f"#{t}" for t in (it["tags"] or "").split() if t)
            lines.append(f"- {pin}[{safe_title}]({it['url']}) `{it['domain']}` {tag_str}".rstrip())
            if it["notes"]:
                lines.append(f"  - **Notiz:** {it['notes'].strip()}")
            elif it["excerpt"]:
                snip = it["excerpt"].replace("\n", " ").strip()[:180]
                lines.append(f"  - *{snip}…*")
        lines.append("")

    digest_path.write_text("\n".join(lines), encoding="utf-8")

    # Maintain rolling index note in Obsidian
    digests = sorted(out_dir.glob("Tab-Digest-*.md"), reverse=True)[:30]
    idx_lines = [
        "---",
        "title: Ghost-Tab OS Index",
        "tags: [ghost-tab-os, moc]",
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
    index_path.write_text("\n".join(idx_lines), encoding="utf-8")

    return {
        "ok": True,
        "vault": str(target_vault),
        "file": str(digest_path),
        "tabs_exported": len(rows),
        "groups": len(by_group),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(sync_ghost_tabs_to_obsidian(), indent=2, ensure_ascii=False))
