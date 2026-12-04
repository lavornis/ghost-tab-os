#!/usr/bin/env python3
"""
Ghost-Tab OS — Dynamic Single-Source-of-Truth Documentation & Version Synchronizer
Reads VERSION, extension/manifest.json, companion/server.py, companion/cli.py, and companion/mcp_server.py
and automatically keeps ALL auto-generated blocks in:
  - extension/manifest.json (version)
  - README.md
  - docs/ANLEITUNG-FUER-DUMMIES.md
  - docs/TECHNISCHES-HANDBUCH.md
100% in sync on every single iteration & CI release!
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
MANIFEST_FILE = ROOT / "extension" / "manifest.json"
SERVER_FILE = ROOT / "companion" / "server.py"
MCP_FILE = ROOT / "companion" / "mcp_server.py"
CLI_FILE = ROOT / "companion" / "cli.py"
GITHUB_REPO = "lavornis/ghost-tab-os"


def read_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def sync_manifest_version(ver: str) -> None:
    data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    if data.get("version") != ver:
        data["version"] = ver
        MANIFEST_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def extract_shortcuts() -> str:
    data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    cmds = data.get("commands") or {}
    lines = ["| Tastenkürzel | Funktion |", "|---|---|"]
    for name, info in cmds.items():
        key = (info.get("suggested_key") or {}).get("default", "–")
        desc = info.get("description", name)
        lines.append(f"| `{key}` | {desc} |")
    omni = (data.get("omnibox") or {}).get("keyword")
    if omni:
        lines.append(f"| `{omni} <suchbegriff>` *(Adressleiste)* | Blitzsuche über Live-Tabs & Ghost-Tabs |")
    return "\n".join(lines)


def extract_http_endpoints() -> str:
    src = SERVER_FILE.read_text(encoding="utf-8")
    get_block, post_block = src.split("def do_POST", 1)
    gets = sorted(set(re.findall(r'path == "(/api/[^"]+)"', get_block)))
    posts = sorted(set(re.findall(r'path == "(/api/[^"]+)"', post_block)))
    lines = ["| Methode | Endpoint | Beschreibung |", "|---|---|---|"]
    desc_map = {
        "/api/health": "Health-Check & Companion-Version",
        "/api/overview": "Vault-Statistiken, Comet-Telemetrie & Konfiguration",
        "/api/live": "Aktuelle Live-Tabs & Browser-Telemetrie",
        "/api/search": "SQLite-FTS5 Volltextsuche (`q`, `kind`, `domain`, `folder`, `tag`, `limit`)",
        "/api/folders": "Hierarchischer Bookmark-Ordnerbaum (`prefix`, `limit`)",
        "/api/clusters": "Domain-Cluster mit Vorschau-Items",
        "/api/favicon": "Gecachtes 32×32 PNG-Favicon (`domain`)",
        "/api/bridge/status": "Status & Version für die Chrome-Extension-Bridge",
        "/api/bridge/check-update": "GitHub-Releases Auto-Update-Prüfung (6 h Cache)",
        "/api/bridge/sync-tab": "Nimmt eingefrorene Tabs inkl. WebP-Screenshot aus der Extension entgegen",
        "/api/bridge/obsidian-sync": "Schreibt Markdown-Tab-Digest direkt in den Obsidian-Vault",
        "/api/bridge/update": "Startet Self-Update über GitHub Releases / Git",
        "/api/focus": "Fokussiert einen Live-Tab",
        "/api/thaw": "Taut einen Ghost-Tab oder Bookmark im Browser auf",
        "/api/open-url": "Öffnet eine beliebige URL im Browser",
        "/api/snapshot-all": "Nicht-destruktiver Snapshot aller offenen Fenster",
        "/api/freeze-inactive": "Friert alle inaktiven Fenster ein & schließt sie",
        "/api/freeze-all": "Friert alle offenen Fenster ein",
        "/api/freeze-window": "Friert ein bestimmtes Fenster als Workspace-Session ein",
        "/api/freeze-tab": "Friert einen einzelnen Tab ein",
        "/api/context-swap": "Tauscht aktives Fenster gegen gespeicherte Session",
        "/api/item-action": "Pin / Archive / Trash auf einem Item",
        "/api/config": "Aktualisiert Companion-Einstellungen (`config.json`)",
        "/api/slim-bookmarks": "Smart-Hybrid-Slimmer für Chromium-Bookmarks",
        "/api/backfill-thumbs": "Lädt fehlende 16:9-Vorschaubilder im Hintergrund nach",
    }
    for ep in gets:
        lines.append(f"| `GET` | `{ep}` | {desc_map.get(ep, 'API-Endpunkt')} |")
    for ep in posts:
        lines.append(f"| `POST` | `{ep}` | {desc_map.get(ep, 'API-Endpunkt')} |")
    return "\n".join(lines)


def extract_mcp_tools() -> str:
    src = MCP_FILE.read_text(encoding="utf-8")
    names = re.findall(r'"name":\s*"(ghost_tab_[^"]+)"', src)
    descs = re.findall(r'"description":\s*"([^"]+)"', src)
    lines = ["| MCP-Tool | Zweck |", "|---|---|"]
    for nm, ds in zip(names, descs):
        lines.append(f"| `{nm}` | {ds} |")
    return "\n".join(lines)


def extract_cli_commands() -> str:
    src = CLI_FILE.read_text(encoding="utf-8")
    matches = re.findall(r'sub\.add_parser\("([^"]+)",\s*help="([^"]+)"\)', src)
    lines = ["| CLI-Befehl | Beschreibung |", "|---|---|"]
    for cmd, hlp in matches:
        lines.append(f"| `tabos {cmd}` | {hlp} |")
    return "\n".join(lines)


def replace_block(text: str, marker: str, content: str) -> str:
    pat = re.compile(
        rf"(<!-- AUTO:{marker}:START -->).*?(<!-- AUTO:{marker}:END -->)",
        re.S,
    )
    if not pat.search(text):
        return text
    return pat.sub(rf"\1\n{content}\n\2", text)


def sync_all(check_only: bool = False) -> bool:
    ver = read_version()
    today = datetime.now().strftime("%d.%m.%Y")
    sync_manifest_version(ver)

    blocks = {
        "VERSION_BADGE": f"> **Aktuelle Version:** `v{ver}` · **Stand:** {today} · **Repository:** `https://github.com/{GITHUB_REPO}` *(wird automatisch über `scripts/sync_docs.py` & GitHub Actions aktuell gehalten)*",
        "SHORTCUTS": extract_shortcuts(),
        "HTTP_API": extract_http_endpoints(),
        "MCP_TOOLS": extract_mcp_tools(),
        "CLI_COMMANDS": extract_cli_commands(),
        "DOWNLOAD_LINKS": "\n".join(
            [
                f"- **Chrome / Comet / Brave / Edge Extension:** [`ghost-tab-os-extension-v{ver}.zip`](https://github.com/{GITHUB_REPO}/releases/latest)",
                f"- **macOS Companion (Apple Silicon & Intel):** [`ghost-tab-companion-macos-arm64`](https://github.com/{GITHUB_REPO}/releases/latest) / `macos-x64`",
                f"- **Windows Companion (64-bit):** [`ghost-tab-companion-windows-x64.exe`](https://github.com/{GITHUB_REPO}/releases/latest)",
                f"- **Linux Companion (64-bit / ARM64):** [`ghost-tab-companion-linux-x64`](https://github.com/{GITHUB_REPO}/releases/latest)",
            ]
        ),
    }

    changed = False
    for target in (
        ROOT / "README.md",
        ROOT / "docs" / "ANLEITUNG-FUER-DUMMIES.md",
        ROOT / "docs" / "TECHNISCHES-HANDBUCH.md",
    ):
        if not target.exists():
            continue
        orig = target.read_text(encoding="utf-8")
        updated = orig
        for key, val in blocks.items():
            updated = replace_block(updated, key, val)
        if updated != orig:
            changed = True
            if not check_only:
                target.write_text(updated, encoding="utf-8")
                print(f"Synced: {target.relative_to(ROOT)}")

    if check_only and changed:
        print("ERROR: Docs are out of sync with code/VERSION. Run `python3 scripts/sync_docs.py`.")
        return False
    if not changed:
        print(f"All docs & manifest are up to date (v{ver}).")
    return True


if __name__ == "__main__":
    check = "--check" in sys.argv
    ok = sync_all(check_only=check)
    sys.exit(0 if ok else 1)
