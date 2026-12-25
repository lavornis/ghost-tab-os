# <img src="docs/store-assets/store-icon-128x128.png" width="38" align="absmiddle" alt="Ghost-Tab OS" /> Ghost-Tab OS — Visual Zero-RAM Tab & Bookmark Suite

<!-- AUTO:VERSION_BADGE:START -->
> **Aktuelle Version:** `v1.9.6` · **Stand:** 25.12.2026 · **Repository:** `https://github.com/lavornis/ghost-tab-os` *(wird automatisch über `scripts/sync_docs.py` & GitHub Actions aktuell gehalten)*
<!-- AUTO:VERSION_BADGE:END -->

**Behalte 1.000+ Tabs und 200.000+ Lesezeichen mit echten Seiten-Vorschaubildern, < 10 ms Volltextsuche, Obsidian-Sync & KI-MCP-Server — bei ~0 MB Browser-RAM. 100 % lokal, kostenlos, ohne Account.**

[![Chrome Web Store](https://img.shields.io/badge/Chrome%20Web%20Store-Ghost--Tab%20OS%20installieren-1d4ed8?style=for-the-badge&logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb) [![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-dc2626?style=for-the-badge)](LICENSE)

## Dokumentation
- 📘 **[Anleitung für Dummies (macOS, Windows & Linux)](docs/ANLEITUNG-FUER-DUMMIES.md)** — Schritt-für-Schritt ohne Fachchinesisch
- ⚙️ **[Technisches Handbuch für Experten](docs/TECHNISCHES-HANDBUCH.md)** — Architektur, APIs, SQLite-FTS5, Native Messaging, MCP & CI/CD
- 🎨 **[Design-System (`DESIGN.md`)](DESIGN.md)** — 5C-Markenidentität, Farb-Tokens (Light/Dark), Layout-Invarianten & MV3-UI-Regeln

## Aktuelle Downloads
<!-- AUTO:DOWNLOAD_LINKS:START -->
- **Chrome Web Store (1-Klick-Installation für Chrome / Comet / Brave / Edge):** [Im Chrome Web Store installieren](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb)
- **Chrome / Comet / Brave / Edge Extension (ZIP):** [`ghost-tab-os-extension-v1.9.6.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Firefox Extension (AMO / Developer Edition / Unpacked):** [`ghost-tab-os-firefox-v1.9.6.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **macOS Companion (Apple Silicon & Intel):** [`ghost-tab-companion-macos-arm64`](https://github.com/lavornis/ghost-tab-os/releases/latest) / `macos-x64`
- **Windows Companion (64-bit):** [`ghost-tab-companion-windows-x64.exe`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Linux Companion (64-bit / ARM64):** [`ghost-tab-companion-linux-x64`](https://github.com/lavornis/ghost-tab-os/releases/latest)
<!-- AUTO:DOWNLOAD_LINKS:END -->

## Komponenten im Monorepo
- `extension/` — Universelle Manifest-V3-Browser-Erweiterung (Chrome, Comet, Brave, Edge, Arc, Vivaldi, Firefox) mit echten WebP-Screenshots, 2-Stufen-RAM-Schutz (`discard` + `auto-freeze`), Workspaces, Context-Swap, Chrome Tab-Gruppen, Side Panel / Sidebar & Omnibox (`gt …`).
- `companion/` — Optionaler Cross-Platform Companion (SQLite-FTS5 Vault, HTTP & Chrome Native Messaging Bridge, Obsidian-Vault-Sync, eingebauter MCP-Server, Smart-Hybrid Bookmark-Slimmer, Favicon-Rebuilder & GitHub Auto-Updater).
- `launchers/` — Schnellzugriffs-Adapter für **macOS (Raycast)**, **Windows (PowerShell / Flow Launcher)** und **Linux (Rofi / Wofi)**.
- `scripts/sync_docs.py` — Hält Versionen, Manifest, Shortcuts, API-Tabellen, CLI-Befehle und beide Handbücher bei jeder Änderung automatisch synchron.

## Lizenz
Veröffentlicht unter der [MIT + No Capture License (MITNC-1.1)](LICENSE) (`SPDX-License-Identifier: LicenseRef-MITNC-1.1`, Source-Available) © 2026 lavornis.
