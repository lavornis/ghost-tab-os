# Ghost-Tab OS — Technisches Handbuch für Experten ⚙️

<!-- AUTO:VERSION_BADGE:START -->
> **Aktuelle Version:** `v3.0.0` · **Stand:** 02.01.2027 · **Repository:** `https://github.com/lavornis/ghost-tab-os` *(wird automatisch über `scripts/sync_docs.py` & GitHub Actions aktuell gehalten)*
<!-- AUTO:VERSION_BADGE:END -->

Dieses Handbuch dokumentiert die vollständige Systemarchitektur, Speicher-Schemata, Browser- und OS-Schnittstellen, Sicherheitsgrenzen, MCP-Protokoll-Spezifikation sowie die automatisierte Multi-OS-Release- & Auto-Update-Pipeline.

---

## 1. Systemarchitektur (Progressive 2-Layer-Modell)

Ghost-Tab OS trennt **Tab-Präsenz** (visueller Index + Metadaten + Screenshots) strikt von **Tab-Ausführung** (Chromium-Renderer-Prozesse). Die Architektur ist zweischichtig aufgebaut, sodass Schicht 1 völlig eigenständig läuft und Schicht 2 nahtlos OS-tiefe Fähigkeiten zuschaltet:

```
┌────────────────────────────────────────────────────────────────────┐
│ LAYER 1: Chrome Extension (Manifest V3 — extension/)               │
│ • Service Worker (background.js): Event-Hooks, 2-Stufen RAM-Guard  │
│ • Screenshot Pipeline: captureVisibleTab -> OffscreenCanvas WebP   │
│ • Storage: IndexedDB (tabs, workspaces, snapshots, liveThumbs)     │
│ • UI: board.html (Fullscreen + Side Panel), popup.html, Omnibox    │
└───────────────────────────┬────────────────────────────────────────┘
                            │ Optionale Bridge (auto-detected):
                            │ 1) Loopback HTTP (127.0.0.1:4884, CORS-locked)
                            │ 2) Chrome Native Messaging (stdio length-prefixed JSON)
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│ LAYER 2: Cross-Platform Companion (companion/ — Mac/Win/Linux)     │
│ • Vault Engine (vault.py): SQLite WAL + FTS5 (unicode61 + BM25)    │
│ • HTTP/Bridge Server (server.py): UI + JSON API + Thumbnail Cache  │
│ • Native Messaging Host (native_host.py): com.ghosttab.companion   │
│ • Obsidian Sync (obsidian_sync.py): YAML Frontmatter + Auto-Timer  │
│ • AI Engine (ai_engine.py): Local-First LLM Analyse & Clustering   │
│ • MCP Server (mcp_server.py): JSON-RPC 2.0 stdio für KI-Agenten    │
│ • Chromium Maintenance: Smart-Hybrid Bookmark-Slimmer + Favicons   │
│ • Installer & Updater (installer.py): OS-Autostart + SHA256 Update │
└────────────────────────────────────────────────────────────────────┘
```

### Plattform-Matrix

| Komponente | macOS (`arm64` / `x64`) | Windows (`x64`) | Linux (`x64` / `arm64`) |
|---|---|---|---|
| MV3 Extension | Chrome, Comet, Brave, Edge, Arc, Vivaldi | Chrome, Brave, Edge, Vivaldi | Chrome, Chromium, Brave, Edge |
| Companion Binary | PyInstaller onefile (`macos-arm64/x64`) | PyInstaller onefile (`windows-x64.exe`) | PyInstaller onefile (`linux-x64`) |
| Autostart | `~/Library/LaunchAgents/com.ghosttab.companion.plist` | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` | `~/.config/systemd/user/ghost-tab-os.service` |
| Native Messaging | `~/Library/Application Support/*/NativeMessagingHosts/` | `HKCU\Software\*\NativeMessagingHosts\` | `~/.config/*/NativeMessagingHosts/` |
| Launcher Adapter | Raycast (`launchers/macos-raycast/`) | PowerShell / Flow Launcher (`launchers/windows/`) | Rofi / Wofi / dmenu (`launchers/linux/`) |

---

## 2. Datenmodelle & Speicher-Interna

### 2.1 Extension IndexedDB (`ghost_tab_os_v1`)
Definiert in [extension/db.js](../extension/db.js), geschützt durch `unlimitedStorage`:
- **`tabs`**: `{ id, url, title, domain, favIconUrl, screenshot (data:image/webp;base64,...), excerpt, notes, scrollY, workspaceId, workspaceName, groupTitle, groupColor, tags[], pinned, createdAt, frozenAt, lastOpenedAt, visitCount }` — Indizes: `url`, `domain`, `workspaceId`, `frozenAt`. URL-Deduplizierung bei `putGhostTab()`.
- **`workspaces`**: `{ id, name, tabCount, createdAt }` — dient als Container für 1-Klick-Context-Swap und Drag-&-Drop.
- **`snapshots`**: Rollierende 12 Voll-Snapshots aller offenen Fenster (alle 10 Min via `chrome.alarms`).
- **`liveThumbs`**: Temporärer Screenshot-Cache pro `tabId`, damit auch Hintergrund-Tabs beim späteren Einfrieren ihr letztes echtes Vorschaubild besitzen.

### 2.2 Companion SQLite-FTS5 Vault (`~/.tab-os/vault.db`)
Definiert in [companion/vault.py](../companion/vault.py) mit `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `temp_store=MEMORY`, `cache_size=-32000`:
- **`items`**: Vereinheitlichter Speicher für `ghost_tab`, `bookmark` und `archive` inkl. `url_hash` (SHA256[:32], `UNIQUE`), `folder`, `session_id`, `thumb` (Dateiname in `~/.tab-os/thumbs/`), `excerpt`, `notes`, `tags`, `pinned`, `status`.
- **`sessions`**: Gespeicherte Fenster-/Workspace-Snapshots für Context-Swap.
- **`items_fts` (FTS5)**: External-Content-Virtual-Table (`tokenize='unicode61 remove_diacritics 2'`) über `title`, `url`, `domain`, `folder`, `tags`, `excerpt` mit Trigger-Sync (`items_ai`, `items_ad`, `items_au`).
- **Ranking:** `bm25(items_fts, 10.0, 2.0, 5.0, 4.0, 6.0, 3.0)` mit Priorisierung aktiver `ghost_tab`-Treffer vor historischen Bookmarks. Typische Suchlatenz über ~180.000 Datensätze: **4–12 ms**.
- **URL-Unwrapper (`unwrap_url`):** Entpackt beim Bookmark-Import automatisch verschachtelte Legacy-Suspender-URLs (`chrome-extension://.../suspend.html`, `park.html`, uBlock `document-blocked.html`) und entfernt eingebettete Base64-Favicons.

---

## 3. Screenshot-Pipeline & 2-Stufen-RAM-Guard (MV3)

### 3.1 Screenshot-Erfassung (`extension/background.js`)
1. Event-Trigger: `chrome.tabs.onActivated` (+600 ms Debounce) und `chrome.tabs.onUpdated` (`status === 'complete'`, +800 ms), Rate-Limit min. 900 ms zwischen Aufrufen (vermeidet `MAX_CAPTURE_VISIBLE_TAB_CALLS_PER_SECOND`).
2. `chrome.tabs.captureVisibleTab(windowId, { format: 'jpeg', quality: 65 })` → `OffscreenCanvas(384, 216)` mit top-biased Cover-Crop → `convertToBlob({ type: 'image/webp', quality: 0.72 })` (~12–18 KB/Tab).
3. Parallele Extraktion von `<meta description>`, ersten 600 Zeichen `document.body.innerText` und `window.scrollY` via `chrome.scripting.executeScript`.
4. Beim Thaw (`thawGhostTab`): `onUpdated`-Listener stellt `window.scrollTo(0, scrollY)` nach dem Laden wieder her.

### 3.2 2-Stufen-RAM-Schutz (`chrome.alarms`, 1-Minuten-Takt)
- **Stufe 1 (`softDiscardEnabled`, Default 15 Min):** Ruft natives `chrome.tabs.discard(tabId)` auf → 0 MB Renderer-RAM, Tab bleibt ohne URL-Umschreibung in der Tab-Leiste.
- **Stufe 2 (`autoFreezeEnabled`, Default 45 Min):** Speichert Tab inkl. Screenshot, Excerpt, `scrollY` und Chrome-Tab-Gruppe (`chrome.tabGroups.get`) in IndexedDB, synct asynchron zur Companion-Bridge und schließt den Tab.
- **Schutzregeln:** Aktiver Tab, `pinned` (`keepPinned`), `audible` (`keepAudible`), interne Browser-URLs und `whitelistDomains` werden niemals verworfen oder geschlossen.

---

## 4. Schnittstellen-Referenz (Auto-Synchronisiert)

### 4.1 Tastenkürzel & Omnibox
<!-- AUTO:SHORTCUTS:START -->
| Tastenkürzel | Funktion |
|---|---|
| `Alt+Shift+G` | Ghost-Tab Visual Board öffnen |
| `Alt+Shift+F` | Aktuellen Tab sofort mit Screenshot einfrieren |
| `Alt+Shift+X` | Alle inaktiven Fenster einfrieren & RAM freigeben |
| `gt <suchbegriff>` *(Adressleiste)* | Blitzsuche über Live-Tabs & Ghost-Tabs |
<!-- AUTO:SHORTCUTS:END -->

### 4.2 Companion HTTP & Bridge API (`http://127.0.0.1:4884`)
CORS ist strikt auf `chrome-extension://`, `moz-extension://`, `http://127.0.0.1` und `http://localhost` begrenzt.

<!-- AUTO:HTTP_API:START -->
| Methode | Endpoint | Beschreibung |
|---|---|---|
| `GET` | `/api/ai/config` | Liest/speichert die Local-First-KI-Konfiguration (API-Key immer maskiert) |
| `GET` | `/api/backfill-status` | Live-Fortschritt des laufenden Thumbnail-Backfills |
| `GET` | `/api/backups` | Listet gespeicherte lokale Vault-Backups & Zielordner |
| `GET` | `/api/backups/download` | Lädt ein Backup-Archiv direkt herunter |
| `GET` | `/api/bridge/check-update` | GitHub-Releases Auto-Update-Prüfung (6 h Cache) |
| `GET` | `/api/bridge/status` | Status & Version für die Chrome-Extension-Bridge |
| `GET` | `/api/clusters` | Domain-Cluster mit Vorschau-Items |
| `GET` | `/api/constellation` | Verwandte Tabs desselben Domains/Ordners/Sessions als Konstellation |
| `GET` | `/api/domain-stats` | Liefert nach Basis-Domain (eTLD+1) gruppierte Besuchsstatistiken |
| `GET` | `/api/domain-stats/urls` | Liefert die konkreten URLs hinter einer Top-Domain-Gruppe |
| `GET` | `/api/export` | Selektiver/Voll-Export als Netscape HTML, JSON, Markdown, CSV oder TXT |
| `GET` | `/api/favicon` | Gecachtes 32×32 PNG-Favicon (`domain`) |
| `GET` | `/api/folder-preview` | Schnell-Vorschau der Links eines Bookmark-Ordners |
| `GET` | `/api/folders` | Hierarchischer Bookmark-Ordnerbaum (`prefix`, `limit`) |
| `GET` | `/api/folders/search` | Schnellsuche über alle Vault-Ordner & Unterordner nach Relevanz (`q`, `limit`) |
| `GET` | `/api/health` | Health-Check & Companion-Version |
| `GET` | `/api/live` | Aktuelle Live-Tabs & Browser-Telemetrie |
| `GET` | `/api/overview` | Vault-Statistiken, Comet-Telemetrie & Konfiguration |
| `GET` | `/api/recent-batches` | Listet zuletzt eingefrorene Batch-Gruppen |
| `GET` | `/api/search` | SQLite-FTS5 Volltextsuche (`q`, `kind`, `domain`, `folder`, `tag`, `limit`) |
| `POST` | `/api/ai/analyze` | Analysiert Tabs/Vault per LLM und liefert anklickbare Treffer-Auswahl |
| `POST` | `/api/ai/apply-organization` | Wendet bestätigte Workspace-/Tag-Zuordnungen im Companion-Vault an |
| `POST` | `/api/ai/config` | Liest/speichert die Local-First-KI-Konfiguration (API-Key immer maskiert) |
| `POST` | `/api/ai/models` | Listet verfügbare Modelle vom lokalen/externen LLM-Server |
| `POST` | `/api/ai/organize` | Schlägt thematische Workspace-Cluster, Tags & Aufräum-Kandidaten vor |
| `POST` | `/api/ai/test` | Testet Verbindung & Latenz zum konfigurierten KI-Modell |
| `POST` | `/api/backfill-thumbs` | Lädt fehlende 16:9-Vorschaubilder kontextuell & inkrementell (inkl. Bookmarks, optional asynchron) nach |
| `POST` | `/api/backups/create` | Erstellt manuelles SQLite- oder JSON-Backup (`.db.gz` / `.json.gz`) |
| `POST` | `/api/backups/delete` | Löscht ein bestimmtes Backup-Archiv |
| `POST` | `/api/backups/restore` | Prüft & stellt Backup sicher wieder her (inkl. Pre-Restore-Snapshot) |
| `POST` | `/api/bookmarks/add` | Fügt Link direkt per API/Drag&Drop in einen Bookmark-Ordner ein |
| `POST` | `/api/bridge/obsidian-sync` | Schreibt Markdown-Tab-Digest direkt in den Obsidian-Vault |
| `POST` | `/api/bridge/protected-tabs` | Übermittelt geschützte Tabs (Audio/Video/Whitelist) von der Extension an den Reaper |
| `POST` | `/api/bridge/sync-tab` | Nimmt eingefrorene Tabs inkl. WebP-Screenshot aus der Extension entgegen |
| `POST` | `/api/bridge/update` | Startet Self-Update über GitHub Releases / Git |
| `POST` | `/api/bridge/update-extension` | Aktualisiert die lokale Extension aus GitHub Releases |
| `POST` | `/api/config` | Aktualisiert Companion-Einstellungen (`config.json`) |
| `POST` | `/api/context-swap` | Tauscht aktives Fenster gegen gespeicherte Session |
| `POST` | `/api/focus` | Fokussiert einen Live-Tab |
| `POST` | `/api/freeze-all` | Friert alle offenen Fenster ein |
| `POST` | `/api/freeze-inactive` | Friert alle inaktiven Fenster ein & schließt sie |
| `POST` | `/api/freeze-tab` | Friert einen einzelnen Tab ein |
| `POST` | `/api/freeze-window` | Friert ein bestimmtes Fenster als Workspace-Session ein |
| `POST` | `/api/import` | Universeller Auto-Detect-Import (Netscape HTML, JSON, Session Buddy, CSV, MD, TXT) |
| `POST` | `/api/item-action` | Pin / Archive / Trash auf einem Item |
| `POST` | `/api/merge-windows` | Fasst alle offenen Fenster unter Schutz laufender Medien in einem Fenster zusammen |
| `POST` | `/api/open-folder` | Öffnet alle Links eines Bookmark-Ordners in einem Browser-Fenster |
| `POST` | `/api/open-url` | Öffnet eine beliebige URL im Browser |
| `POST` | `/api/reaper/tick` | Führt sofort einen Idle/RAM-Reaper-Prüflauf aus |
| `POST` | `/api/slim-bookmarks` | Smart-Hybrid-Slimmer für Chromium-Bookmarks |
| `POST` | `/api/snapshot-all` | Nicht-destruktiver Snapshot aller offenen Fenster |
| `POST` | `/api/thaw` | Taut einen Ghost-Tab oder Bookmark im Browser auf |
| `POST` | `/api/thaw-batch` | Taut mehrere Items gebündelt wieder auf |
| `POST` | `/api/thaw-constellation` | Stellt eine gesamte Tab-Konstellation im neuen Fenster wieder her |
| `POST` | `/api/thumbs/enrich-visible` | Lädt fehlende Vorschaubilder für gerade sichtbare Karten (Ghost-Tabs & Bookmarks) live on-demand nach |
<!-- AUTO:HTTP_API:END -->

### 4.3 CLI-Befehle (`tabos` / `ghost-tab-companion`)
<!-- AUTO:CLI_COMMANDS:START -->
| CLI-Befehl | Beschreibung |
|---|---|
| `tabos stats` | Show vault & Comet telemetry stats |
| `tabos open` | Open the Spatial Tab Canvas in browser |
| `tabos live` | List all currently open Comet tabs |
| `tabos search` | Instant FTS5 search over ghost tabs & bookmarks |
| `tabos snapshot` | Non-destructive snapshot of all open Comet tabs |
| `tabos freeze-inactive` | Freeze & close all Comet windows except Window 1 |
| `tabos freeze-all` | Freeze & close ALL Comet windows |
| `tabos freeze-window` | Freeze & close a specific Comet window |
| `tabos thaw` | Open a frozen item by ID in Comet |
| `tabos swap` | Context-swap current Comet window with a saved session ID |
| `tabos import-bookmarks` | Migrate Comet Bookmarks JSON into Ghost-Tab OS vault |
| `tabos slim-comet-bookmarks` | Backup & shrink Comet's 163MB Bookmarks file to <2KB |
| `tabos rebuild-favicons` | Fetch & rebuild all missing Comet bookmark favicons cleanly |
| `tabos serve` | Run the local HTTP Companion server (127.0.0.1:4884) |
| `tabos mcp` | Run the built-in MCP JSON-RPC stdio server for AI agents |
| `tabos native-host` | Run as Chrome Native Messaging host (stdio) |
| `tabos obsidian-sync` | Export recent Ghost-Tabs to Obsidian Markdown digest |
| `tabos install-companion` | Install autostart + Chrome Native Messaging (macOS/Win/Linux) |
| `tabos update` | Check & apply Ghost-Tab OS update from GitHub Releases |
| `tabos update-extension` | Download & verify latest Extension ZIP into ~/.tab-os/extension |
| `tabos version` | Print Ghost-Tab OS version |
| `tabos reaper` | Toggle or run auto-reaper |
<!-- AUTO:CLI_COMMANDS:END -->

### 4.4 Eingebauter MCP-Server (`tabos mcp` — JSON-RPC 2.0 over stdio)
Protokollversion `2024-11-05`. Direkt einbindbar in Claude Desktop, Cursor, Antigravity oder Hermes:

```json
{
  "mcpServers": {
    "ghost-tab-os": {
      "command": "tabos",
      "args": ["mcp"]
    }
  }
}
```

<!-- AUTO:MCP_TOOLS:START -->
| MCP-Tool | Zweck |
|---|---|
| `ghost_tab_search` | Search Ghost-Tabs and Bookmarks in the local SQLite-FTS5 vault (<15ms). Returns title, URL, domain, folder, excerpt, and notes. |
| `ghost_tab_stats` | Return vault statistics: ghost tab count, bookmark count, saved sessions, top domains, and DB size. |
| `ghost_tab_list_sessions` | List saved frozen browser window sessions (workspaces) with tab counts and timestamps. |
| `ghost_tab_browse_folder` | Browse bookmark folder hierarchy (subfolders and direct bookmarks) starting from an optional folder prefix. |
| `ghost_tab_export_obsidian` | Export recent frozen Ghost-Tabs as a structured Markdown digest into the configured Obsidian Vault. |
| `ghost_tab_get_constellation` | Return all related tabs belonging to the same frozen window session, folder, or domain constellation. |
| `ghost_tab_list_backups` | List local compressed vault backup archives (.db.gz and .json.gz) and the active backup folder path. |
| `ghost_tab_create_backup` | Create a manual compressed local backup of the vault in sqlite_gz or json_gz format. |
| `ghost_tab_export` | Export all items or a selected scope (ghost_tabs, sessions, bookmarks, folder) in md, json, html, csv, or txt. |
| `ghost_tab_ai_status` | Return configured local-first AI provider status (keys masked) and automatic Obsidian daily sync schedule. |
<!-- AUTO:MCP_TOOLS:END -->

### 4.5 Chrome Native Messaging (`com.ghosttab.companion`)
Implementiert in [companion/native_host.py](../companion/native_host.py) nach Chromes offiziellem 4-Byte-uint32-Little-Endian-Framing. Unterstützte Actions: `ping`, `sync_tab`, `search`, `obsidian_sync`. Registrierung auf allen 3 OS erfolgt über `tabos install-companion --extension-id <ID>`.

---

## 5. Sicherheits- & Datenschutzmodell (Hardened v1.2+)

- **100 % Local-First:** Keine Telemetrie, kein Cloud-Konto, keine externen API-Keys erforderlich.
- **Loopback-Only + Anti-DNS-Rebinding + Anti-CSRF (`companion/server.py`):**
  - Bindet ausschließlich auf `127.0.0.1` (nie `0.0.0.0`).
  - **Host-Header-Whitelist:** Lehnt jede Anfrage mit anderem `Host` als `127.0.0.1`, `localhost` oder `[::1]` mit `403 Forbidden` ab (schützt gegen DNS-Rebinding).
  - **Strikter POST-CSRF-Schutz:** Alle `POST`-Endpunkte erzwingen `Content-Type: application/json` (triggert Browser-Preflight), prüfen `Origin` gegen `chrome-extension://` / `moz-extension://` / `127.0.0.1` / `localhost` und blockieren `Sec-Fetch-Site: cross-site` von regulären Websites.
  - **URL-Scheme-Filter:** `/api/open-url` und `thaw_item` akzeptieren ausschließlich `http://` und `https://` (blockiert `file://`, `javascript:`, `smb://`).
- **AppleScript-Injection-Schutz (`companion/comet_bridge.py`):** Sämtliche dynamischen URLs werden strikt über `osascript -e 'on run argv' -- <url>` als Prozess-Argumente statt per String-Interpolation übergeben.
- **Dateisystem-Isolation (`companion/vault.py`):** Auf POSIX-Systemen werden `~/.tab-os/` und `backups/` mit `0700` und `vault.db` mit `0600` (owner-only) geschützt.
- **Obsidian-Privacy-Schutz (`companion/obsidian_sync.py`):**
  - Alle erzeugten Digests enthalten `private: true`, `publish: false`, `dg-publish: false` im YAML-Frontmatter sowie eine schützende `.gitignore` im Ordner `Ghost-Tabs/` (verhindert versehentliche Veröffentlichung bei geteilten/Git-gesyncten Vaults).
  - Automatische **URL-Secret-Redaction** für sensible Query-Parameter (`token`, `key`, `auth`, `sig`, `code`, `session`, `jwt`, `password` → `REDACTED`).
  - Optionaler Hintergrund-Intervall-Sync (`obsidian_auto_sync_enabled`, Default `false`, `24 h`, konfigurierbar in Einstellungen & `~/.tab-os/config.json`).
  - Konfigurierbare Ausschlussliste `obsidian_exclude_domains` in `~/.tab-os/config.json` + Path-Traversal-Prüfung auf `subfolder`.
- **Local-First KI-Datenschutz (`companion/ai_engine.py`):**
  - Reine stdlib-Implementierung ohne Telemetrie oder Drittanbieter-SDKs; ausgelegt auf lokale OpenAI-kompatible Server (**oMLX**, **Ollama**, **LM Studio**) sowie optional Gemini, OpenAI, Anthropic & Custom Endpoints.
  - Standard-Modus `ai_privacy_mode: "metadata"` sendet ausschließlich Titel, Domain, Ordner, Tags und kurzes Excerpt — keine Voll-URLs.
  - `ai_api_key` verlässt `~/.tab-os/config.json` niemals im Klartext (in `/api/ai/config`, `/api/overview`, `/api/config` und MCP `ghost_tab_ai_status` stets maskiert/entfernt).
  - Ergebnis-IDs werden über Integer-Indizes deterministisch gegen die Kandidatenliste zurückgemappt; Struktur-Vorschläge laufen strikt im Preview-then-Apply-Modus.
- **Strict MV3 CSP:** Zero Inline-Scripts, zero `eval()`, zero Remote-Code-Execution — vollständig konform mit den Chrome-Web-Store-Richtlinien.
- **Supply-Chain- & Binary-Integrität (Unsigned Binaries & Attestation):**
  - Da Open-Source-Releases zunächst ohne kommerzielles EV-Code-Signing-Zertifikat ausgeliefert werden (SmartScreen / Gatekeeper), generiert die Release-Pipeline neben `SHA256SUMS.txt` kryptografische **SLSA Build Provenance Attestations** (`actions/attest-build-provenance@v2`).
  - Verifikation jeder Binary durch Endnutzer: `gh attestation verify <binary> --owner lavornis`.
  - Alternativ kann der Companion auf restriktiven Enterprise-Rechnern direkt aus dem lesbaren Python-Quellcode gestartet werden (`python3 companion/cli.py serve`).
  - `installer.py` prüft beim Self-Update heruntergeladene Binaries vor dem atomaren Ersetzen gegen `SHA256SUMS.txt`.

---

## 6. CI/CD, Multi-OS-Builds & Dynamisches Auto-Doc-Sync

Das Repository nutzt eine **Single-Source-of-Truth-Pipeline**:
1. **`VERSION`** hält die zentrale SemVer-Version.
2. **`python3 scripts/sync_docs.py`** liest `VERSION`, `extension/manifest.json`, `companion/server.py`, `companion/cli.py` und `companion/mcp_server.py` aus und aktualisiert alle `<!-- AUTO:* -->`-Blöcke in `README.md`, `ANLEITUNG-FUER-DUMMIES.md` und `TECHNISCHES-HANDBUCH.md` sowie das `version`-Feld in `manifest.json`.
3. **`.github/workflows/docs-sync.yml`** führt bei jedem Push auf `main` `scripts/sync_docs.py` automatisch aus, validiert Python/JS-Syntax & MV3-CSP und committet aktualisierte Docs bei Bedarf zurück.
4. **`.github/workflows/release.yml`** baut bei jedem Git-Tag `v*.*.*` vollautomatisch:
   - PyInstaller `--onefile` Standalone-Binaries für **macOS arm64**, **macOS x64**, **Windows x64** und **Linux x64**
   - Chrome-Web-Store-Paket `ghost-tab-os-extension-vX.Y.Z.zip`
   - `SHA256SUMS.txt` + GitHub Release (dient direkt als Auto-Update-Endpunkt für alle Clients!).
