# <img src="docs/store-assets/store-icon-128x128.png" width="38" align="absmiddle" alt="Ghost-Tab OS" /> Ghost-Tab OS — Visual Zero-RAM Tab & Bookmark Suite

<!-- AUTO:VERSION_BADGE:START -->
> **Aktuelle Version:** `v3.0.0` · **Stand:** 02.01.2027 · **Repository:** `https://github.com/lavornis/ghost-tab-os` *(wird automatisch über `scripts/sync_docs.py` & GitHub Actions aktuell gehalten)*
<!-- AUTO:VERSION_BADGE:END -->

**Behalte 1.000+ Tabs und 200.000+ Lesezeichen mit echten Seiten-Vorschaubildern, < 10 ms Volltextsuche, Obsidian-Sync & KI-MCP-Server — bei ~0 MB Browser-RAM. 100 % lokal, kostenlos, ohne Account.**

[![Chrome Web Store](https://img.shields.io/badge/Chrome%20Web%20Store-Ghost--Tab%20OS%20installieren-1d4ed8?style=for-the-badge&logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb) [![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-dc2626?style=for-the-badge)](LICENSE)

## Dokumentation
- 📘 **[Anleitung für Dummies (macOS, Windows & Linux)](docs/ANLEITUNG-FUER-DUMMIES.md)** — Schritt-für-Schritt ohne Fachchinesisch
- ⚙️ **[Technisches Handbuch für Experten](docs/TECHNISCHES-HANDBUCH.md)** — Architektur, APIs, SQLite-FTS5, Native Messaging, MCP & CI/CD
- 🎨 **[Design-System (`DESIGN.md`)](DESIGN.md)** — 5C-Markenidentität, Farb-Tokens (Light/Dark), Layout-Invarianten & MV3-UI-Regeln
- 📋 **[Changelog & Update-Historie (`CHANGELOG.md`)](CHANGELOG.md)** — Vollständige Übersicht aller Features & Bugfixes je Version

## Aktuelle Downloads
<!-- AUTO:DOWNLOAD_LINKS:START -->
- **Chrome Web Store (1-Klick-Installation für Chrome / Comet / Brave / Edge):** [Im Chrome Web Store installieren](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb)
- **Chrome / Comet / Brave / Edge Extension (ZIP):** [`ghost-tab-os-extension-v3.0.0.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Firefox Extension (AMO / Developer Edition / Unpacked):** [`ghost-tab-os-firefox-v3.0.0.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **macOS Companion (Apple Silicon & Intel):** [`ghost-tab-companion-macos-arm64`](https://github.com/lavornis/ghost-tab-os/releases/latest) / `macos-x64`
- **Windows Companion (64-bit):** [`ghost-tab-companion-windows-x64.exe`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Linux Companion (64-bit / ARM64):** [`ghost-tab-companion-linux-x64`](https://github.com/lavornis/ghost-tab-os/releases/latest)
<!-- AUTO:DOWNLOAD_LINKS:END -->

## Highlights in v3.0
- **⚡ 24× schnellerer Companion-Server & strikter CSRF-Schutz (`companion/server.py`, `vault.py`):** `VaultResponses`-Snapshot-Cache mit `PRAGMA data_version`-Invalidierung, Single-Query-Window-SQL, Gzip-Level 5 + `ETag`/`304`, Lazy-Imports (doppelt so schneller Start, −28 % Idle- / −34 % Peak-RAM), exaktes Loopback-Matching (`Host`/`Origin`/`Sec-Fetch-Site`), Security-Header & `item-action`-Allowlist.
- **🚀 20k-Virtualisierung im Visual Board (`extension/windowed.js`, `board.js`):** Rendert nur sichtbare Zeilen mit `ResizeObserver`, Scroll-Anchor-Erhalt, `WeakMap`-Delegation und ARIA-Listitem-Semantik — 20.000 Tabs laden **6,7× schneller** (`−99,89 %` DOM-Knoten, `−53,5 %` JS-Heap).
- **🧭 Progressive Companion-Web-UI & Unittest-Suite (`companion/ui.html`, `tests/test_potenz_core.py`):** 48-Karten-Slicing mit `IntersectionObserver` und korrekten Bucket-Summen, nicht-blockierendes `refreshLiveAsync()`, Lazy-Favicons sowie automatisierte stdlib-`unittest`-Prüfungen in CI.
- **🤖 Bewährte v2.x-Funktionen inklusive:** Local-First KI-Assistent & Struktur-Sortierer (oMLX, Ollama, LM Studio), täglicher Obsidian-Auto-Sync, manuelles **„👻 Sofort auslagern“** (3 Modi), `og:image`-First-Vorschaubilder mit Viewport-Lazy-Loader & Bot-Gate-Schutz sowie kompaktes Visual Board.

## Komponenten im Monorepo
- `extension/` — Universelle Manifest-V3-Browser-Erweiterung (Chrome, Comet, Brave, Edge, Arc, Vivaldi, Firefox) mit echten WebP-Screenshots, 2-Stufen-RAM-Schutz (`discard` + `auto-freeze`), Workspaces, Context-Swap, Chrome Tab-Gruppen, Side Panel / Sidebar & Omnibox (`gt …`).
- `companion/` — Optionaler Cross-Platform Companion (SQLite-FTS5 Vault, HTTP & Chrome Native Messaging Bridge, Obsidian-Vault-Sync, eingebauter MCP-Server, Smart-Hybrid Bookmark-Slimmer, Favicon-Rebuilder & GitHub Auto-Updater).
- `launchers/` — Schnellzugriffs-Adapter für **macOS (Raycast)**, **Windows (PowerShell / Flow Launcher)** und **Linux (Rofi / Wofi)**.
- `scripts/sync_docs.py` — Hält Versionen, Manifest, Shortcuts, API-Tabellen, CLI-Befehle und beide Handbücher bei jeder Änderung automatisch synchron.

## Lizenz
Veröffentlicht unter der [MIT + No Capture License (MITNC-1.1)](LICENSE) (`SPDX-License-Identifier: LicenseRef-MITNC-1.1`, Source-Available) © 2026 lavornis.
