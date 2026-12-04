# Changelog

## v1.2.1 (2026-12-04) — Real Headless Webpage Screenshot Engine
- **Echte Seiten-Vorschaubilder im Companion (`companion/thumbnails.py`):** Automatische Erkennung lokaler Chromium-Browser (Chrome / Brave / Edge / Chromium auf macOS, Windows & Linux) zum Rendern echter `480×270`-Screenshots des tatsächlichen Seiteninhalts beim Einfrieren & Nachladen.
- **Blank-/Bot-Block-Qualitäts-Gate:** Erkennt und verwirft automatisch leere weiße Fehler-/Block-Seiten (Standardabweichung & Mindestgröße) mit sauberem Fallback auf `og:image` oder Excerpt-Karte.

## v1.2.0 (2026-12-04) — Security & Supply-Chain Hardening
- **Localhost Server Hardening (`server.py`):** Strikte `Host`-Header-Whitelist (Anti-DNS-Rebinding), Anti-CSRF-Schutz auf allen `POST`-Endpunkten (`application/json` + `Origin` + `Sec-Fetch-Site`), strikter `http/https`-URL-Scheme-Filter.
- **AppleScript Injection-Schutz (`comet_bridge.py`):** URLs werden nur noch über `osascript ... on run argv -- <url>` übergeben statt per String-Interpolation.
- **Obsidian Privacy-Schutz (`obsidian_sync.py`):** Automatische YAML-Flags (`private: true`, `publish: false`, `dg-publish: false`), schützende `.gitignore` im `Ghost-Tabs/`-Ordner, automatische URL-Query-Secret-Redaction (`token`/`key`/`auth`/`sig`/`code`/`session` → `REDACTED`), konfigurierbare `obsidian_exclude_domains` & Path-Traversal-Prüfung.
- **POSIX Permissions & MCP Stability:** `~/.tab-os/` (`0700`) und `vault.db` (`0600`) owner-only; sauberes `BrokenPipeError`-Handling im MCP-Server.
- **SLSA Build Provenance & SmartScreen/Gatekeeper-Doku:** Kostenlose kryptografische GitHub Build Provenance Attestations (`actions/attest-build-provenance@v2`) für alle Release-Assets sowie klare Windows-SmartScreen-, macOS-Gatekeeper- und `gh attestation verify`-Anleitung in beiden Handbüchern.

## v1.1.0 (2026-12-04)
- **Unified Monorepo:** Chrome Extension (MV3) + Cross-Platform Companion + Multi-OS Launcher + Auto-Synced Docs vereint.
- **Bidirektionale Extension ↔ Companion Bridge:** Echte WebP-Screenshots & eingefrorene Tabs werden automatisch in die lokale SQLite-FTS5-Datenbank gesynct; Companion-Bookmarks (179k+) sind direkt in der Extension durchsuchbar.
- **Cross-Platform Companion:** Chrome Native Messaging (`com.ghosttab.companion`), automatischer Obsidian-Markdown-Digest-Sync, eingebauter MCP-Server (`tabos mcp`), Multi-OS Autostart-Installer (`macOS`, `Windows`, `Linux`) und SHA256-verifizierter GitHub-Auto-Updater.
- **Visual Light-Mode UI:** Helles macOS-Light-Theme als Standard (+ Dark-Mode-Toggle), 2-Spalten-Sidebar, 16:9 Mini-Vorschaubilder & Zeitgruppen.
- **Auto-Sync Doku & CI/CD:** `scripts/sync_docs.py`, `ANLEITUNG-FUER-DUMMIES.md`, `TECHNISCHES-HANDBUCH.md` und GitHub Actions Multi-OS Release-Pipeline.

## v1.0.0 (2026-12-04)
- Erstveröffentlichung: SQLite-FTS5 Vault, Comet AppleScript Bridge, Smart-Hybrid Bookmark-Slimmer, paralleler Favicon-Rebuilder, Raycast-Skripte und MV3 Chrome Extension.
