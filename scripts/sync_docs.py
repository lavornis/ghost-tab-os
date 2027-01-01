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
CHANGELOG_FILE = ROOT / "CHANGELOG.md"
MANIFEST_FILE = ROOT / "extension" / "manifest.json"
SERVER_FILE = ROOT / "companion" / "server.py"
MCP_FILE = ROOT / "companion" / "mcp_server.py"
CLI_FILE = ROOT / "companion" / "cli.py"
GITHUB_REPO = "lavornis/ghost-tab-os"


def read_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def extract_changelog_section(ver: str) -> tuple[str, str | None]:
    norm = ver.strip().lstrip("v")
    if not CHANGELOG_FILE.exists():
        return "", None
    lines = CHANGELOG_FILE.read_text(encoding="utf-8").splitlines()
    start_re = re.compile(rf"^## v{re.escape(norm)}\b")
    any_heading_re = re.compile(r"^## ")
    prev_ver_re = re.compile(r"^## v(\d+\.\d+\.\d+)\b")

    start_idx = None
    for i, line in enumerate(lines):
        if start_re.match(line):
            start_idx = i
            break
    if start_idx is None:
        return "", None

    end_idx = len(lines)
    prev_ver: str | None = None
    for i in range(start_idx + 1, len(lines)):
        if any_heading_re.match(lines[i]):
            end_idx = i
            m = prev_ver_re.match(lines[i])
            if m:
                prev_ver = m.group(1)
            break

    section = "\n".join(lines[start_idx:end_idx]).strip()
    return section, prev_ver


def render_release_notes(ver: str) -> str:
    norm = ver.strip().lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", norm):
        norm = read_version()
    section, prev_ver = extract_changelog_section(norm)
    if not section:
        raise SystemExit(f"ERROR: No CHANGELOG.md section found for v{norm}")
    notes = section
    if prev_ver:
        notes += f"\n\n**Full Changelog**: https://github.com/{GITHUB_REPO}/compare/v{prev_ver}...v{norm}"
    notes += f"\n\n📋 Vollständige Historie: [CHANGELOG.md](https://github.com/{GITHUB_REPO}/blob/main/CHANGELOG.md)"
    return notes


def sync_manifest_version(ver: str) -> None:
    data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    if data.get("version") != ver:
        data["version"] = ver
        MANIFEST_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_locale_messages(locale: str = "de") -> dict[str, str]:
    loc_file = ROOT / "extension" / "_locales" / locale / "messages.json"
    if not loc_file.exists():
        return {}
    try:
        raw = json.loads(loc_file.read_text(encoding="utf-8"))
        return {k: str(v.get("message") or "") for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        return {}


def _resolve_msg(val: str, msgs_de: dict[str, str], msgs_en: dict[str, str]) -> str:
    m = re.fullmatch(r"__MSG_([A-Za-z0-9_]+)__", str(val or "").strip())
    if not m:
        return val
    key = m.group(1)
    return msgs_de.get(key) or msgs_en.get(key) or val


def extract_shortcuts() -> str:
    data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    msgs_de = _load_locale_messages("de")
    msgs_en = _load_locale_messages("en")
    cmds = data.get("commands") or {}
    lines = ["| Tastenkürzel | Funktion |", "|---|---|"]
    for name, info in cmds.items():
        key = (info.get("suggested_key") or {}).get("default", "–")
        desc = _resolve_msg(info.get("description", name), msgs_de, msgs_en)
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
        "/api/folders/search": "Schnellsuche über alle Vault-Ordner & Unterordner nach Relevanz (`q`, `limit`)",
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
        "/api/backfill-thumbs": "Lädt fehlende 16:9-Vorschaubilder kontextuell & inkrementell (inkl. Bookmarks, optional asynchron) nach",
        "/api/thumbs/enrich-visible": "Lädt fehlende Vorschaubilder für gerade sichtbare Karten (Ghost-Tabs & Bookmarks) live on-demand nach",
        "/api/backfill-status": "Live-Fortschritt des laufenden Thumbnail-Backfills",
        "/api/backups": "Listet gespeicherte lokale Vault-Backups & Zielordner",
        "/api/backups/create": "Erstellt manuelles SQLite- oder JSON-Backup (`.db.gz` / `.json.gz`)",
        "/api/backups/restore": "Prüft & stellt Backup sicher wieder her (inkl. Pre-Restore-Snapshot)",
        "/api/backups/delete": "Löscht ein bestimmtes Backup-Archiv",
        "/api/backups/download": "Lädt ein Backup-Archiv direkt herunter",
        "/api/export": "Selektiver/Voll-Export als Netscape HTML, JSON, Markdown, CSV oder TXT",
        "/api/import": "Universeller Auto-Detect-Import (Netscape HTML, JSON, Session Buddy, CSV, MD, TXT)",
        "/api/constellation": "Verwandte Tabs desselben Domains/Ordners/Sessions als Konstellation",
        "/api/folder-preview": "Schnell-Vorschau der Links eines Bookmark-Ordners",
        "/api/open-folder": "Öffnet alle Links eines Bookmark-Ordners in einem Browser-Fenster",
        "/api/bookmarks/add": "Fügt Link direkt per API/Drag&Drop in einen Bookmark-Ordner ein",
        "/api/recent-batches": "Listet zuletzt eingefrorene Batch-Gruppen",
        "/api/thaw-batch": "Taut mehrere Items gebündelt wieder auf",
        "/api/thaw-constellation": "Stellt eine gesamte Tab-Konstellation im neuen Fenster wieder her",
        "/api/reaper/tick": "Führt sofort einen Idle/RAM-Reaper-Prüflauf aus",
        "/api/bridge/update-extension": "Aktualisiert die lokale Extension aus GitHub Releases",
        "/api/bridge/protected-tabs": "Übermittelt geschützte Tabs (Audio/Video/Whitelist) von der Extension an den Reaper",
        "/api/merge-windows": "Fasst alle offenen Fenster unter Schutz laufender Medien in einem Fenster zusammen",
        "/api/domain-stats": "Liefert nach Basis-Domain (eTLD+1) gruppierte Besuchsstatistiken",
        "/api/domain-stats/urls": "Liefert die konkreten URLs hinter einer Top-Domain-Gruppe",
        "/api/ai/config": "Liest/speichert die Local-First-KI-Konfiguration (API-Key immer maskiert)",
        "/api/ai/models": "Listet verfügbare Modelle vom lokalen/externen LLM-Server",
        "/api/ai/test": "Testet Verbindung & Latenz zum konfigurierten KI-Modell",
        "/api/ai/analyze": "Analysiert Tabs/Vault per LLM und liefert anklickbare Treffer-Auswahl",
        "/api/ai/organize": "Schlägt thematische Workspace-Cluster, Tags & Aufräum-Kandidaten vor",
        "/api/ai/apply-organization": "Wendet bestätigte Workspace-/Tag-Zuordnungen im Companion-Vault an",
    }
    for ep in gets:
        lines.append(f"| `GET` | `{ep}` | {desc_map.get(ep, 'API-Endpunkt')} |")
    for ep in posts:
        lines.append(f"| `POST` | `{ep}` | {desc_map.get(ep, 'API-Endpunkt')} |")
    return "\n".join(lines)


def extract_mcp_tools() -> str:
    src = MCP_FILE.read_text(encoding="utf-8")
    pairs = re.findall(r'"name":\s*"(ghost_tab_[^"]+)",\s*\n\s*"description":\s*"([^"]+)"', src)
    lines = ["| MCP-Tool | Zweck |", "|---|---|"]
    for nm, ds in pairs:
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
                "- **Chrome Web Store (1-Klick-Installation für Chrome / Comet / Brave / Edge):** [Im Chrome Web Store installieren](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb)",
                f"- **Chrome / Comet / Brave / Edge Extension (ZIP):** [`ghost-tab-os-extension-v{ver}.zip`](https://github.com/{GITHUB_REPO}/releases/latest)",
                f"- **Firefox Extension (AMO / Developer Edition / Unpacked):** [`ghost-tab-os-firefox-v{ver}.zip`](https://github.com/{GITHUB_REPO}/releases/latest)",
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
    if check_only and not extract_changelog_section(ver)[0]:
        print(f"ERROR: CHANGELOG.md is missing an entry for v{ver}.")
        return False
    if not changed:
        print(f"All docs & manifest are up to date (v{ver}).")
    return True


if __name__ == "__main__":
    if "--release-notes" in sys.argv:
        idx = sys.argv.index("--release-notes")
        req_ver = sys.argv[idx + 1] if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("-") else read_version()
        print(render_release_notes(req_ver))
        sys.exit(0)
    check = "--check" in sys.argv
    ok = sync_all(check_only=check)
    sys.exit(0 if ok else 1)
