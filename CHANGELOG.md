# Changelog

## v3.0.0 (2027-01-02) — Performance- & Security-Architektur (24× Backend, 20k-Virtualisierung & strikter CSRF-Schutz)

- **24× schnellerer Companion-Server & Vault-Engine (`companion/server.py`, `companion/vault.py`, `companion/installer.py`):**
  - Serialisierter Read-Only-Snapshot-Cache (`VaultResponses`), invalidiert über SQLite `PRAGMA data_version` (erkennt externe WAL-Writes sofort ohne Stale-Reads und hält den Lock nie über Netzwerk-/Export-I/O).
  - Ein-Abfrage-Window-Function-SQL (`ROW_NUMBER()` + `itertools.groupby`) für `/api/clusters` und `/api/recent-batches`.
  - Kompakteres JSON, Gzip-Level 5, `ETag` / `304 Not Modified`, `LocalServer(request_queue_size=128)`, Lazy-Module-Imports (doppelt so schneller Start: `501 ms → 251 ms`), niedrigerer SQLite-Page-Cache (`-28 %` Idle- / `-34 %` Peak-RAM) und atomare `config.json`-Schreibvorgänge.
  - Präzise HTTP-Fehlercodes für KI-Endpunkte (`_ai_error_status`: `503` bei Timeout/Unerreichbarkeit, `502` bei Upstream-HTTP-Fehlern, `400` bei ungültiger Eingabe).
- **Strikte Security-Härtung (`companion/server.py`):**
  - Exaktes Loopback-Matching für `Host`/`Origin` (`_local()` mit Port-Validierung; blockiert Prefix-Spoofs wie `http://localhost.evil.example`).
  - Strenge Single-Header-Prüfungen (`Host`, `Origin`, `Sec-Fetch-Site`, `application/json`) inkl. Origin-Schutz für `GET /api/export`, `GET /api/backups/download` und `OPTIONS`.
  - Durchgängige Security-Header (`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Vary: Origin, Accept-Encoding`) sowie Allowlist-Prüfung für `/api/item-action`.
- **6,7× schnellere Extension mit 20k-Virtualisierung (`extension/windowed.js`, `extension/board.js`, `extension/styles.css`):**
  - Neues modulares `windowed.js` rendert nur sichtbare Zeilen mit `ResizeObserver`, Scroll-Anchor-Erhalt bei Spaltenwechsel, `WeakMap`-Event-Delegation, ARIA-Listitem-Attributen (`role="listitem"`, `aria-posinset`, `aria-setsize`), `@container`-Listenlayout, `:focus-visible` und `prefers-reduced-motion`.
  - 20.000 Tabs laden in `~734 ms` statt `4.921 ms` (`-85 %`), bei `382` statt `340.697` DOM-Knoten (`-99,89 %`) und halbiertem JS-Heap (`-53,5 %`).
- **Optimierte Companion-Web-UI (`companion/ui.html`):**
  - Progressives 48-Karten-Slicing mit `IntersectionObserver`-Nachladen bei korrekten Gesamt-Bucket-Zählern (`countBuckets()`), nicht-blockierendes `refreshLiveAsync()`, gedrosselter `MutationObserver`, Lazy-Favicons und `content-visibility: auto`.
- **Automatisierte Test-Suite (`tests/test_potenz_core.py`, CI):**
  - Neue stdlib-`unittest`-Suite für Loopback-Matching, AI-Fehlercodes, Security-Header, `ETag 304`, CSRF-Prefix-Spoof-Abwehr (`POST`/`GET`/`OPTIONS`), `item-action`-Allowlist, `PRAGMA data_version`-Cache-Invalidierung und UI-Bucket-Summen.

## v2.0.4 (2027-01-01) — Harte Timeouts & Fenster-Isolation für „👻 Sofort auslagern“

- **Bugfix — Sofort-Auslagern hängt bei vielen / minimierten / Fehler-Fenstern (`extension/background.js`):** `manualOffloadNow()` umschließt blockierende Chrome-API-Aufrufe mit `withTimeout()` (`isTabPlayingMedia` 800 ms, `extractPageMeta` 900 ms, `captureVisibleTab` 1200 ms), überspringt Live-Screenshots für minimierte/Hintergrund-Fenster (`skipLiveCapture`), prüft Medienschutz pro Fenster parallel, verarbeitet Tab-Metadaten in 6er-Blöcken, isoliert jedes Fenster per `try/catch` (sodass z. B. SSL-`Datenschutzfehler`-Tabs den Lauf nicht abbrechen) und verhindert Doppelstarts via `_offloadInFlight`.
- **UX & Ziel-Fenster (`extension/popup.js`, `extension/board.js`, `extension/i18n.js`):** Explizite Übergabe der aktiven `windowId`, sofortiges Busy-Feedback (`⏳ Lagere aus…`) und Rückmeldung über geschützte Fenster (`skippedProtected`).

## v2.0.3 (2026-12-31) — Sofort-Vorschaubilder (og:image-First), Viewport-Lazy-Loader & Bot-Gate-Schutz

- **Schnellere & schärfere Vorschaubilder (`companion/thumbnails.py`):** `fetch_thumb_and_excerpt()` lädt nun zuerst echte `og:image`-/`twitter:image`-Artikelbilder (`min_w=120`, `min_h=80`) vor dem langsameren Headless-Chromium-Fallback.
- **Automatisches Viewport-Nachladen (`companion/server.py`, `companion/ui.html`, `extension/board.js`):** Neuer Endpunkt `POST /api/thumbs/enrich-visible` (`enrich_item_ids`, 6 Worker, 10-Minuten-Miss-TTL) mit entprelltem `IntersectionObserver`/`MutationObserver` lädt sichtbare Karten ohne Vorschaubild automatisch nach. `POST /api/backfill-thumbs` unterstützt zudem Kontextfilter (`ids`, `kind`, `folder`, `domain`), sodass Bookmarks in geöffneten Ordnern priorisiert geladen werden.
- **Bugfix — Bot-Gate-/CAPTCHA-Schutz (`companion/thumbnails.py`):** Erkennt Anti-Bot-/reCAPTCHA-Sperrseiten (u. a. Reddit *„Prove your humanity“* / Cloudflare), überspringt dafür Headless-Screenshots, verwirft Boilerplate-Textauszüge und zeigt stattdessen saubere Fallback-Karten (`r/<subreddit> · <Titel>`).

## v2.0.2 (2026-12-28) — X/Twitter-Vorschauen, Headless-GPU-Screenshots & JS-Boilerplate-Filter

- **Bugfix — X/Twitter-Vorschaubilder (`companion/thumbnails.py`):** Ersetzt die per `HTTP 403` blockierte X-Syndication-API durch FxTwitter (primär) + VxTwitter (Fallback) inkl. `?name=medium`-Auflösung.
- **Bugfix — Headless-Screenshots (`companion/thumbnails.py`):** Entfernt den `NameError`-Bug in `capture_headless_screenshot()` und nutzt unter macOS `--headless=new --enable-gpu --use-angle=metal`.
- **Bugfix — JS-Boilerplate-Filter & Fallback-Bilder (`companion/thumbnails.py`, `extension/background.js`, `extension/board.js`):** Filtert *„JavaScript is not available“*-Auszüge (`_is_garbage_excerpt` / `cleanCardExcerpt`), ergänzt Live-DOM-Hero-Image-Fallback beim Einfrieren und fängt defekte Bild-URLs im Visual Board sauber ab.

## v2.0.1 (2026-12-26) — Manuelles „👻 Sofort auslagern“ mit 3 Modi & scrollfreies Popup

- **3 voreinstellbare Auslagerungs-Modi (`extension/background.js`, `db.js`, `popup.html/js`, `board.html/js`, `styles.css`, `i18n.js`):** Direkt in Popup, Visual-Board-Topbar/-Sidebar, Einstellungen (`#sOffloadMode`) und per Shortcut `⌥⇧X` nutzbar und live synchronisiert:
  - `Akt. Tab` (`keep_active_tab`): alle anderen Fenster und Tabs auslagern — nur der aktive Tab bleibt offen.
  - `Akt. Fenster` (`keep_current_window`): alle anderen Fenster auslagern — das aktuelle Fenster bleibt komplett.
  - `Aktive vereinen` (`keep_window_active_tabs_merge`): Hintergrund-Tabs aller anderen Fenster auslagern und deren jeweils aktive Tabs ins aktuelle Fenster zusammenführen.
- **Scrollfreies Popup (`extension/popup.html`, `styles.css`):** Vault-Ordner-Chips kompakt einzeilig scrollbar angeordnet, sodass alle Aktionen ohne vertikales Scrollen sichtbar bleiben.

## v2.0.0 (2026-12-25) — Local-First KI-Assistent, täglicher Obsidian-Auto-Sync & kompaktes Visual Board

- **Local-First KI-Assistent & Struktur-Sortierer (`companion/ai_engine.py`, `companion/server.py`, `companion/mcp_server.py`, `extension/board.html/js`, `styles.css`, `i18n.js`):** Neue Ansicht `✨ KI-Assistent`, Einstellungs-Karte, 6 API-Endpunkte (`/api/ai/*`) und MCP-Tool `ghost_tab_ai_status`. Analysiert Tabs & Vault auf Zuruf (anklickbare, weiterverwendbare Treffer-Auswahl) und schlägt thematische Workspaces, Tags & Aufräum-Kandidaten vor — 100 % lokal mit **oMLX**, **Ollama** oder **LM Studio** (sowie optional OpenAI-kompatibel, Gemini, Claude).
- **Automatischer täglicher Obsidian-Hintergrund-Sync (`companion/obsidian_sync.py`, `companion/server.py`, `companion/vault.py`):** Zeitgesteuerter Digest-Export direkt über den Companion (ohne offene `Obsidian.app`), inkl. `private: true` / `publish: false` und URL-Token-Redaction.
- **Kompaktes Visual Board (`extension/board.html/js`, `styles.css`):** Aktionen & 2-Stufen-RAM-Steuerung (`Auto-Schlaf` / `Auto-Auslagern` mit `−`/`+` 5-Minuten-Tasten) nach oben gezogen, Workspaces einklappbar (inkl. Auto-Expand bei Drag-&-Drop) und kompakte Themen-Chips.

## v1.9.6 (2026-12-25) — Popup 2-Stage RAM Controls, Clear Auto-Sleep/Auto-Offload Naming & Compact Layout

- **2-Stufen-RAM-Automatik direkt im Popup (`extension/popup.html`, `popup.js`):** Beide Stufen lassen sich ab sofort direkt im Schnellmenü umschalten (**`AN`/`AUS`**) und zeitlich anpassen (**`−` / Min / `+`** mit smartem 1-/5-Minuten-Schritt und Direkteingabe) — live synchronisiert mit dem Visual Board via `chrome.storage.onChanged`.
- **Eindeutige Benennung statt „Auto-Freeze“ (`extension/i18n.js`, `board.html`, `board.js`):**
  - **Stufe 1 — `💤 Auto-Schlaf` / `Auto-Sleep`** (*Tab bleibt sichtbar in der Leiste · 0 MB RAM* via `chrome.tabs.discard`) mit eigenem Sidebar-Button (`#btnAutoSleep`).
  - **Stufe 2 — `👻 Auto-Auslagern` / `Auto-Offload`** (*Screenshot speichern + Tab schließen → Ghost-Archiv*).
- **Kompaktes, scrollfreies Popup-Layout & Direktziel:** `376px` Breite mit einzeiligem Header, 2-Spalten-Aktionsgrid (damit *„Aktiven Tab in Vault-Ordner speichern…“* samt Ordner-Chips ohne Scrollen sichtbar bleibt), `⊞`-Symbol statt `🪟` für Fenster zusammenführen und direkter Sprung von **`🛡 Sessions & Auswahl`** in die Session-Buddy-Ansicht (`?tab=snapshots`).
- **Lizenz:** Ab diesem Release unter **MIT + No Capture License (`MITNC-1.1`)** (`LicenseRef-MITNC-1.1`, Source-Available).

## v1.9.5 (2026-12-25) — Session-Buddy Pro Master-Detail View, Unlimited Sleep Restore & Obsidian Sync Fix

- **Session-Buddy-Master-Detail-Ansicht (`🛡 Sessions & Recovery` in `extension/board.js`, `styles.css`, `i18n.js`):** Chronologische Session-Liste links (*Dieser Browser*, Snapshots, Auto-Freeze-Tagesgruppen & Ghost-Tab-Stapel) + Detailansicht rechts mit klickbaren Fenster-Pills (`Fenster 1`, `Fenster 2`, …), umschaltbar zwischen **`☰ Liste`** und **`🃏 Karten`** (mit echten Vorschaubildern), Live-Filter, `Shift+Klick`-Bereichswahl, dynamischer Aktionsleiste (`⏸ Schlafend`, `☾ 100 % Schlaf`, `🔥 Alle laden`, `📋 Kopieren`, `🧹 Duplikate`, `⬇️ MD` / `⬇️ JSON`, `✏️` Umbenennen, `📌` Anpinnen, `🗑 Löschen`), **`＋ URLs`** (*Aus Text/URLs hinzufügen*) und **`Option+↑/↓`**-Sortieren.
- **Zeitraum-Rückholung & Auto-Freeze-Fensterstruktur (`extension/background.js`, `board.js`):** 1-Klick-Buttons **`⏮ Heute`**, **`⏮ 24h`**, **`⏮ 7 Tage`** holen alle eingefrorenen Fenster-Konstellationen eines Zeitraums zurück. Auto-Freeze Stufe 2 erhält ab sofort die ursprüngliche Fensterstruktur pro Tag (`af_YYYY-MM-DD_w<windowId>`).
- **100 % verlustfreies Unbegrenzt-Restore & `☾ 100 % Schlaf` (`extension/background.js`, `sleep.html`, `sleep.js`, `db.js`):** 80-Tab-Limit pro Fenster entfernt (`389+`-Sessions vollständig & verlustfrei via `openedUrls`-Tracking); neuer Modus `sleepAll` öffnet jedes Fenster über eine automatisch schließende 0-MB-Platzhalter-Seite (`sleep.html`), sodass selbst Front-Tabs erst bei Klick laden. Einstellbare Snapshot-Historie (`maxSnapshots`, Standard `50`, angepinnte Snapshots werden nie automatisch gelöscht) + Kontrast-Fix (`⏸`).
- **Obsidian-Sync-Fix (`companion/obsidian_sync.py`):** Atomarer Schreib-Fallback (`_safe_write_text`) und fehlertolerante Behandlung der optionalen Index-Datei (`00-Ghost-Tab-Index.md`) verhindern HTTP-500-Fehler bei macOS-Provenance-/TCC-geschützten Bestandsdateien.

## v1.9.4 (2026-12-24) — Multi-Select Constellation Restore & Sleeping Zero-RAM Reopen

- **Mehrfachauswahl & Sammel-Leiste (`extension/board.js`, `styles.css`, `i18n.js`):** Neuer Auswahl-Modus (`☑️ Auswählen` / `🪟 Alle öffnen…`) im Visual Board & Side Panel mit Klick-/Shift+Klick-Bereichswahl, `☑ Gruppe wählen` pro Zeitgruppe, Konstellations-Klick (`🪟 N`) und Sticky-Sammel-Leiste (*X Tabs · Y Fenster*, optional aus Ghost-Tabs entfernen).
- **Schlafend öffnen vs. Voll laden (`extension/background.js`, `db.js`):** Neue `restoreWindowBatch()`-Engine merkt sich den jeweils aktiven Tab (`wasActive` / `active`) pro Fenster und stellt gewählte Konstellationen, Crash-Recovery-Snapshots und Workspaces wahlweise im **💤 Schlaf-Modus** (nur der aktive/selektierte Tab je Fenster geladen; übrige Tabs nativ `discarded` in Firefox bzw. sofort per `chrome.tabs.discard()` in Chromium/Comet) oder **🔥 komplett geladen** inklusive Chrome-Tab-Gruppen wieder her.
- **Popup-Schnellzugriff (`extension/popup.html`, `popup.js`):** Neuer Button `♻️ Fenster / Auswahl öffnen (💤 0 MB)` öffnet das Visual Board direkt im Auswahl-Modus.

## v1.9.3 (2026-12-22) — Side-Panel Close Button (`✕`) & `Esc` Shortcut

- **Side-Panel schließen (`extension/board.html`, `styles.css`, `board.js`, `i18n.js`):** Neuer `✕`-Schließen-Button (`#btnCloseSidePanel`) rechts in der Side-Panel-Topbar (nur im Side-Panel-Modus sichtbar) für Browser ohne native Side-Panel-Kopfzeile (z. B. Comet). Schließt nativ via `browser.sidebarAction.close()` (Firefox) bzw. `window.close()` (Chromium/Comet).
- **`Esc`-Shortcut im Side-Panel:** Schließt kontextbewusst zuerst ein offenes Konstellations-Overlay, verlässt bei Fokus ein Eingabefeld und schließt anschließend das Side-Panel.

## v1.9.2 (2026-12-10) — Merge All Windows (Zero-Reload) & Phantom Cut Store Screenshots

- **Alle Fenster zusammenführen (Zero-Reload):**
  - **Chrome/Firefox Extension (`extension/background.js`, `popup.html/js`, `board.html/js`, `i18n.js`):** Neuer Button **„Fenster zusammenführen“** (`#btnMergeWindows`) führt alle normalen Browser-Fenster per nativem `chrome.tabs.move()` (bzw. `browser.tabs.move()`) ins Ziel-Fenster zusammen — ohne Reload und inklusive erhaltener `discarded`-States. URL-Duplikate werden automatisch bereinigt (aktiver Tab gewinnt).
  - **Companion App & Web-UI (`companion/comet_bridge.py`, `companion/server.py`, `companion/ui.html`):** Neuer Endpunkt `POST /api/merge-windows` und Sidebar-Button `#mergeWindowsBtn` rufen `merge_all_windows(skip_media=True)` auf: Tabs werden ins Hauptfenster zusammengeführt, Medien-Fenster bleiben geschützt.
- **Chrome Web Store Assets (`docs/store-assets/`):** Drei aktualisierte `1280×800`-Screenshots (24-Bit RGB ohne Alpha) im neuen Phantom-Cut-Design (`store-screenshot-1280x800.png`, `store-screenshot-de-1280x800.png`, `store-screenshot-analytics-1280x800.png`).

## v1.9.1 (2026-12-08) — 4-Layer Video/Audio & Visible-Window Auto-Reaper Protection
- **Sichtbare Fenster & aktive Medien im Auto-Reaper geschützt (`companion/comet_bridge.py`, `companion/server.py`):**
  - `list_live_tabs()` liest per JXA ab sofort `window_visible` und `window_minimized` mit; `run_reaper_tick()` schützt aktive Tabs in **jedem** sichtbaren, nicht-minimierten Fenster (z. B. 2. Monitor / Nebenfenster).
  - Neuer Endpunkt `POST /api/bridge/protected-tabs` + `update_protected_tabs()`: empfängt aktiv spielende Medien-URLs und geschützte Tabs von der Extension; sowohl Auto-Reaper als auch `snapshot_all_live_tabs(close_after=True)` schließen keine Fenster mit laufenden Medien.
  - **macOS-`pmset`-Medien-Failsafe:** Ist die Extension nicht aktiv (`not ext_fresh`), prüft `_comet_has_active_media_assertion()` auf `Playing audio` / `Video Wake Lock` / `NoDisplaySleepAssertion` von Comet und schont alle offenen Live-Tabs (`media_playing_protected`).
- **Aktive Video-/Audio- & Bild-in-Bild-Erkennung in der Extension (`extension/background.js`):**
  - `isTabPlayingMedia()` erkennt `tab.audible`, stummgeschaltete laufende `<video>`/`<audio>`-Elemente (inkl. iframes) und Picture-in-Picture und schützt sie in `runRamGuardTick()`, `discardAllInactiveTabs()` und `freezeInactiveWindows()`.
- **Favicon- & Logo-Cache-Buster (`companion/ui.html`):**
  - `?v=1.9.1` auf `/favicon.png` und `/logo.png` erzwingt sauberes Neuladen des Phantom-Cut-Icons.

## v1.9.0 (2026-12-07) — „Phantom Cut“ Brand & Corporate Design Overhaul
- **Neues Vektor-Logo „Phantom Cut“ (`docs/store-assets/logo.svg`, `extension/icons/icon{16,32,48,128}.png`, `companion/logo.png`):**
  - Rein geometrische Vektor-Marke (Kobalt `#1D4ED8` Squircle, kontraststarkes weißes Ghost-Tab-Symbol mit klaren Pill-Augen und Smaragd-Mint-Punkt `#10B981`) — messerscharf skaliert von `1024×1024 px` bis `16×16 px` Browser-Toolbar.
  - Aktualisierte Chrome-Web-Store-Assets (`store-icon-128x128.png` und `store-promo-440x280.png` 24-Bit RGB).
- **Einheitliche Phantom-Cut-Farbtokens (`extension/styles.css`, `extension/popup.html`, `companion/ui.html`, `DESIGN.md`):**
  - Durchgängiges Kobalt (`#1D4ED8` / `#3B82F6`), Smaragd-Mint (`#10B981`), kühles Hellgrau-Blau (`#F5F7FC`) im Light-Mode und tiefes Midnight-Navy (`#090F1D`) im Dark-Mode.

## v1.8.0 (2026-12-07) — Filterbare & sortierbare „📊 Top-Domains“-Analytics + 1-Klick „Auto-Freeze“-Schalter
- **Neue Ansicht `📊 Top-Domains` im Companion & der Extension (`companion/history_stats.py`, `companion/server.py`, `companion/ui.html`, `extension/*`):**
  - Filtert Aufrufe lokal nach **7 Zeiträumen** (`1h`, `24h`, `Heute`, `Woche`, `Monat`, `Quartal`, `Jahr`) und nach Suchbegriff (Basis-Domain/Subdomain).
  - Gruppiert Subdomains automatisch auf die **Basis-Domain (`eTLD+1`)**, z. B. `maps.google.de` → `google.de` oder `mobile.x.com` → `x.com`, sortiert **absteigend** (`↓ Meiste Aufrufe`, Standard) oder per Klick **aufsteigend** (`↑ Wenigste Aufrufe`), inklusive aufklappbarer Detail-URLs.
  - Sichert Tages-Summen in `domain_visit_archive` (`vault.db`), damit Quartal/Jahr langfristig über Chromiums 90-Tage-Limit hinaus erhalten bleiben; im Standalone-Modus der Extension optional über `chrome.history` (`optional_permissions: ["history"]`).
- **1-Klick-Schalter `🤖 Auto-Freeze: AN / AUS` (`extension/board.html`, `extension/board.js`, `extension/styles.css`, `extension/i18n.js`):**
  - Ergänzt die Extension-Sidebar unten links um direktes Umschalten der automatischen Tab-Auslagerung (Stufe 2) mit Live-Synchronisation zur Einstellungs-Checkbox.
- **Store-Verknüpfung (`extension/manifest.json`, `README.md`, `scripts/sync_docs.py`):**
  - Hinterlegt `"homepage_url": "https://github.com/lavornis/ghost-tab-os"` fest im Extension-Manifest.

## v1.7.1 (2026-12-07) — Bulk-JXA Tab Fetch (40+ Windows) & Instant Sidebar Controls
- **Bulk-JXA statt Einzel-Tab-Schleife (`companion/comet_bridge.py`):**
  - `list_live_tabs()` und `_run_osascript(..., language="JavaScript")` holen alle offenen Comet-Fenster-IDs, aktiven Tab-Indizes, URLs und Titel in 4 Bulk-AppleEvents (~0,17–0,25 s statt 10-s-Timeout bei 40+ Fenstern), inkl. automatischem fensterweisen Fallback bei Sonderfenstern.
- **Sofortiges Klick-Feedback & einheitliche „Snapshots“-Benennung (`companion/ui.html`):**
  - `📸 Snapshot alle Tabs` (`#snapshotAllBtn`), `🖼️ Vorschaubilder laden` (`#backfillThumbsBtn`) und `🤖 Auto-Reaper` (`#reaperBtn`) reagieren nun ohne Wartezeit direkt beim Klick (`.is-busy`, Live-Fortschritt im Button, `.is-done`-Bestätigung bzw. optimistisches Umschalten mit Fehler-Rollback).
  - Durchgängige Umbenennung von „Sessions“ / „Stapel“ auf **Snapshots** in Sidebar, Ghost-Tabs-Streifen und Bestätigungsdialogen.

## v1.7.0 (2026-12-06) — Full Firefox MV3 Compatibility & Native Messaging Support
- **Firefox Extension Builder (`scripts/build_firefox.py`):**
  - Generiert aus demselben `extension/`-Codebasis ohne Code-Duplikation ein vollwertiges Firefox-MV3-Paket (`browser_specific_settings.gecko` mit ID `ghost-tab-os@lavornis.dev`, `strict_min_version: "121.0"`, `background.scripts`, `sidebar_action` statt `side_panel`, Bereinigung Chromium-spezifischer Berechtigungen wie `sidePanel`/`tabGroups`).
- **Cross-Browser Extension (`extension/popup.js`, `extension/background.js`):**
  - `#btnSidePanel` nutzt nach `chrome.sidePanel?.open` nun nahtlos `browser.sidebarAction?.open()` (unter Beibehaltung des Firefox-User-Gesture-Handlers) und fällt andernfalls auf `OPEN_BOARD` zurück.
  - `isSpecialUrl()` schützt zusätzlich Firefox-interne Schemata (`moz-extension://`, `resource://`, `view-source:`); `checkExtensionAutoReload()` berücksichtigt `browser_specific_settings.gecko.update_url`; `Magic Drop` und Bookmark-Auflösung unterstützen Firefox-Stammknoten (`root________` und `toolbar_____`).
- **Companion Native Messaging (`companion/installer.py`):**
  - Registriert Native-Messaging-Host-Manifeste zusätzlich für Firefox / Mozilla (inkl. LibreWolf) auf macOS (`~/Library/Application Support/Mozilla/NativeMessagingHosts/`), Linux (`~/.mozilla/native-messaging-hosts/`) und Windows (`HKCU\Software\Mozilla\NativeMessagingHosts\...`) mit `"allowed_extensions": ["ghost-tab-os@lavornis.dev"]`.
- **CI/CD & Release-Packaging (`.github/workflows/release.yml`, `scripts/sync_docs.py`):**
  - GitHub-Release baut und veröffentlicht zusätzlich `ghost-tab-os-firefox-v<VERSION>.zip` (getrennt vom Chrome-Web-Store-Artefakt) und bündelt `companion/logo.png` im Companion-Binary.

## v1.6.2 (2026-12-06) — Live Incremental Thumbnail Backfill & Reddit Preview Support
- **Sofort sichtbare Vorschaubilder (`companion/thumbnails.py`, `companion/server.py`, `companion/ui.html`):**
  - `backfill_ghost_thumbnails()` speichert jedes geladene Vorschaubild ab sofort sofort einzeln in `vault.db` statt auf das Ende eines kompletten 250er-Batches zu warten.
  - Neuer `async: true`-Modus + Live-Status-Endpunkt `GET /api/backfill-status`: Die Web-UI aktualisiert Karten alle ~2 Sekunden live während des Ladevorgangs.
- **Reddit-Vorschaubilder & höhere Trefferquote:** Neuer Reddit-JSON-Extractor (`_fetch_reddit_preview`) für Reddit-Post-Medien + sanfteres Headless-Qualitätsgate (`min_kb=3.5`) für schlanke Textseiten.

## v1.6.1 (2026-12-06) — Automatic Website Preview Enrichment & Board Merge
- **Automatisches Vorschaubild-Nachladen (`companion/thumbnails.py`, `companion/native_host.py`):** Wenn die Extension beim Einfrieren eines Fensters oder Hintergrund-Tabs keinen Live-Screenshot mitschickt, stellt der Companion das Item sofort in eine begrenzte 2-Worker-Hintergrund-Queue (`queue_enrich_item`) für YouTube/X/`og:image`/Headless-Chromium-Screenshots und Textauszüge.
- **Hintergrund-Metadaten in der Extension (`extension/background.js`):** Beim Einfrieren wacher Hintergrund-Tabs liest `extractPageMeta()` neben Textauszug und Scroll-Position nun direkt auch `og:image` / `twitter:image` aus.
- **Sauberer Abgleich im Extension-Board (`extension/board.js`, `extension/board.html`):** `getMergedGhosts()` übernimmt bei übereinstimmender URL automatisch fertige Companion-Vorschaubilder (`/thumbs/...`), wenn der lokale IndexedDB-Eintrag noch keins besitzt; zusätzlich gibt es in der Sidebar nun den Direkt-Button **`🖼️ Vorschaubilder laden`**.

## v1.6.0 (2026-12-06) — Effortless Link-to-Folder Filing (Context Picker, Side Panel Drop & Magic Bar Folders)
- **A — Rechtsklick auf jeden Link/Tab → Quick-Folder-Picker (`extension/quick_save.js`, `contextMenus`):**
  - Neuer Kontextmenü-Eintrag **`🎈 In Ghost-Tab Vault-Ordner speichern…`** öffnet direkt über jeder Webseite ein isoliertes Shadow-DOM-Schnellfeld mit Relevanz-Ordnersuche (`GET /api/folders/search`), zuletzt genutzten Zielordner-Chips, Pfeiltasten-Navigation (`↑↓`, `Enter`) und Sofort-Erstellung neuer Unterordner.
- **B — Side-Panel-Ordneransicht & Popup-Quick-Save (`extension/board.html`, `extension/board.js`, `extension/popup.html`, `extension/popup.js`):**
  - Neuer **`🔖 Ordner`**-Tab im Side Panel und Board: Suche durch alle Vault-Ordner inkl. Unterordner, echtes Drag & Drop von beliebigen Web-Links/URLs direkt auf Zielordner sowie 1-Klick-Speichern des aktiven Tabs.
  - Direkt-Ordner-Auswahl auch im Ballon-Popup zum sofortigen Ablegen des aktuellen Tabs.
- **C — Magische Zero-RAM Drop-Ordner in der Lesezeichenleiste (`extension/background.js`, `chrome.bookmarks`):**
  - Neuer Befehl **„📥 Magic Drop-Ordner in Lesezeichenleiste anlegen“** erzeugt einen leeren Ordner `📥 GTO-Drop` inkl. Unterordnern für die größten Vault-Sammlungen (sowie Unterstützung für beliebige Ordner mit Prefix `📥 `). Jeder dort hineingezogene Link wird automatisch in den passenden Vault-Ordner (inkl. Titel & Vorschau) verschoben und sofort wieder aus Chrome entfernt (`0 KB RAM`).
- **Companion (`companion/vault.py`, `companion/server.py`):** Neuer Hochgeschwindigkeits-Endpunkt `GET /api/folders/search` für relevanzsortierte Suche über beliebig tief verschachtelte Ordnerpfade.

## v1.5.2 (2026-12-05) — DESIGN.md, MCP v1.5, Local A2A Card & UI Polish
- **Design-System ([DESIGN.md](DESIGN.md)):** Verbindliche Dokumentation für die `5C`-Markenidentität, Light/Dark-CSS-Tokens, Typografie, Layout-Invarianten und MV3-CSP-/Offline-Regeln.
- **MCP-Server v1.5 (`companion/mcp_server.py`):** 4 neue lokale KI-Agenten-Tools (`ghost_tab_get_constellation`, `ghost_tab_list_backups`, `ghost_tab_create_backup`, `ghost_tab_export` mit `max_chars`-Limit) inkl. Doku-Sync-Fix (`scripts/sync_docs.py`).
- **Lokale A2A Discovery Card (`GET /.well-known/agent.json`):** Maschinell lesbare Fähigkeitenbeschreibung unter `http://127.0.0.1:4884/.well-known/agent.json`.
- **Browser-Audit-Feinschliff (`companion/server.py`, `companion/ui.html`):** HTTP-200-Favicon-Fallback statt 404, sauberer Checkbox-Abstand bei Karten-Vorschauen (`.v-fb-head`) und responsives Topbar-/Backup-Grid für schmale Fenster.

## v1.5.1 (2026-12-05) — New Balloon Brand Identity (5C)
- **Neues Produkt- & Store-Logo (`5C` — Abendgold, Amethyst & Seiden-Koralle):**
  - Ersetzt das bisherige Blitz-Symbol durch das farbige Ballon-Logo als Symbol für schwereloses Abheben ohne Tab-Ballast: aktualisierte Extension-Icons (`16/32/48/128 px`), offizielles Chrome-Web-Store-Händlersymbol ([`docs/store-assets/store-icon-128x128.png`](docs/store-assets/store-icon-128x128.png)) sowie aufgefrischte 440×280-Werbekachel ([`docs/store-assets/store-promo-440x280.png`](docs/store-assets/store-promo-440x280.png)).
  - Direkt eingebunden im Side-Panel-/Board-Header (`extension/board.html`), Popup (`extension/popup.html`), Companion-Web-UI-Header + Favicon (`companion/logo.png`, `GET /logo.png`, `GET /favicon.png`) und `README.md`.

## v1.5.0 (2026-12-05) — Full DE/EN i18n & Backup, Export & Universal Import Center
- **Vollständige Mehrsprachigkeit (Deutsch & Englisch):**
  - Chrome-Extension (`extension/_locales/{en,de}/messages.json`, `extension/i18n.js`): Chrome-Web-Store-kompatible `_locales/`-Dateien mit `default_locale: "en"`, automatischer Browserspracherkennung sowie direktem **`DE`/`EN`-Umschalter** im Side Panel, Vollbild-Board und Popup.
  - Companion Web-UI (`companion/ui.html`): Zweisprachige Oberfläche (DE/EN-Umschalter oben rechts neben Theme, persistent in `localStorage`) inkl. lokalisierter Zeitangaben, Ansichten, Einstellungen und Backup-Center.
- **Automatische & manuelle Vault-Backups (`companion/backup_manager.py`, `companion/server.py`):**
  - Neuer stündlicher Scheduler im Hintergrund (`maybe_run_scheduled_backup`) mit konfigurierbarem Intervall (`6–168 h`), Aufbewahrungs-Rotation (`auto_backup_keep_count`), frei wählbarem Zielordner sowie wahlweise komprimiertem **SQLite-Snapshot (`.db.gz` via `sqlite3.backup`)** oder **JSON-Backup (`.json.gz`)**.
  - Sichere Wiederherstellung (`POST /api/backups/restore`) mit automatischem `pre-restore-*.db.gz`-Snapshot der Live-Datenbank und `PRAGMA quick_check`-Validierung vor dem Ersetzen.
- **Selektiver & Voll-Export in kompatiblen Standards (`GET /api/export` + Extension-Export):**
  - Exportiert wahlweise den gesamten Vault, nur **Ghost-Tabs**, nur **Sessions**, nur **Bookmarks** oder einen **einzelnen Ordner** als **Netscape Bookmarks HTML** (kompatibel mit Chrome, Firefox, Safari, Edge), **Ghost-Tab Portable JSON**, **Obsidian Markdown (`.md`)**, **Excel CSV (UTF-8 BOM)** oder **OneTab URL-Liste (`.txt`)** — inkl. Netscape-`.html`-Export direkt im Extension-Board.
- **Universeller Auto-Detect-Import (`POST /api/import` + Drag & Drop):**
  - Erkennt automatisch Netscape Bookmarks HTML, Ghost-Tab OS JSON, Session Buddy JSON, Chrome Bookmarks JSON, CSV, Markdown und OneTab-/Plain-URL-Listen und importiert sie duplikatsicher in den Vault.

## v1.4.2 (2026-12-05) — Precision Folder Hover Trigger
- **Ruhigere Ordner-Ansicht (`companion/ui.html`):** Das Ordner-Vorschau-Popover öffnet sich jetzt gezielt erst beim Überfahren des kleinen **`🪟`**-Symbols rechts an der Ordner-Kachel (~220 ms) statt auf der gesamten Kachelfläche; Drag & Drop funktioniert weiterhin auf dem ganzen Ordner.

## v1.4.1 (2026-12-05) — Bookmark Folder 1-Click Open, Hover Mini-Preview & URL Drag-and-Drop
- **Ordner per 1 Klick als Browser-Fenster öffnen (`POST /api/open-folder`):** Neuer **`🪟`**-Button direkt auf jeder Ordner-Kachel, in der Ordner-Kopfzeile sowie im Hover-Popover — öffnet alle Links eines Ordners gemeinsam in einem neuen Browser-Fenster (inkl. Sicherheitsabfrage ab 16 Links und Schutzlimit bei Großordnern).
- **Mouse-over Link-Liste mit Minibildchen (`GET /api/folder-preview`):** Nach kurzer Verzögerung (~320 ms) erscheint beim Überfahren eines Ordners eine scrollbare Link-Liste mit `64×36`-Minivorschaubildern/Favicons, Client-Cache und Direkt-Klick zum Öffnen.
- **Direktes „Reinwerfen“ per Drag & Drop & Paste (`POST /api/bookmarks/add`):** URLs direkt aus der Browser-Adressleiste, Webseiten-Links oder bestehende Ghost-Tab-/Bookmark-Karten lassen sich per Drag & Drop auf jede Ordner-Kachel, Breadcrumbs oder das Drop-Banner werfen (zusätzlich `⌘V`-Paste und `➕`-Button); Titel und Vorschaubild werden automatisch im Hintergrund ergänzt.

## v1.4.0 (2026-12-04) — Visual Browser-Window Constellations, Auto-Pop Side Panel & Chrome Web Store CI
- **Visuelle Browser-Fenster-Konstellationen (`GET /api/constellation`, `POST /api/thaw-constellation`):**
  - Hover-over- & Vollbild-Vorschau auf jedem geparkten Stapel und jeder Session zeigt alle Tabs (bis 40+) nebeneinander in einer realistischen Browser-Tab-Leiste (in originaler `tab_idx`-Reihenfolge) mit Live-16:9-Screenshot beim Überfahren und Umschalter **„🖥️ Browser-Fenster“ ↔ „🖼️ Alle Miniaturen“**.
- **Suche → Ganze Tab-Gruppe wiederherstellen (`🪟 Gruppe (N)`):**
  - Jeder Treffer in Suche, Ghost-Tabs und Side Panel zeigt jetzt direkt seine zugehörige Gruppen-Größe (`🪟 N`); 1 Klick öffnet die gesamte Themen-/Fenster-Konstellation mit markiertem Suchtreffer und stellt auf Wunsch alle Tabs gemeinsam als Fenster wieder her.
  - Auto-Reaper gruppiert eingefrorene Tabs jetzt nach ursprünglichem Browser-Fenster (`session_id` + `tab_idx`), damit zusammengehörige Tab-Konstellationen intakt bleiben.
- **Kein Doppelt-Gemoppelt beim Wieder-Aktivieren (`pop_from_ghost: true`):**
  - Im Side Panel und auf dem Board verschwindet jeder wiedergeöffnete Ghost-Tab sofort aus der geparkten Liste (`status = 'thawed'`, inkl. `↩ Rückgängig`-Toast), bleibt aber für die Gruppen-Konstellation und Suche erhalten (Bookmarks bleiben unberührt).
- **Chrome Web Store Ready & CI Auto-Publish:**
  - `manifest.json` `description` auf `<= 132` Zeichen optimiert, Store-managed Auto-Reload-Weiche (`update_url`), zweisprachige `PRIVACY.md`, anonymisierte Store-Grafiken (`docs/store-assets/`) sowie automatischer Job `publish-chrome-web-store` in `.github/workflows/release.yml`.

## v1.3.1 (2026-12-04) — Automatic Extension Auto-Update & Self-Reload
- **Vollautomatisches Extension-Update (`~/.tab-os/extension/`):** Der Companion (`companion/installer.py`, `companion/server.py`) prüft alle 6 Stunden (sowie über `tabos update-extension` / `POST /api/bridge/update-extension`) auf neue GitHub-Releases, lädt das Extension-ZIP über HTTPS herunter, prüft die **SHA256-Prüfsumme** gegen `SHA256SUMS.txt` (inkl. Zip-Slip-Schutz) und aktualisiert `~/.tab-os/extension/` atomar in-place.
- **Schleifensicheres Auto-Reload (`extension/background.js`):** Die Erweiterung vergleicht alle 5 Minuten den Content-Fingerprint (`extension_fingerprint` über `GET /api/bridge/status`) und ruft bei geänderter Version automatisch `chrome.runtime.reload()` auf (mit 60-Sekunden-Cooldown & Einmal-Guard, ohne Datenverlust in IndexedDB).

## v1.3.0 (2026-12-04) — Visual Stack Overview, Background-Collect & Sequential Queue
- **Stapel-Rückblick („📦 Zuletzt geparkte Stapel“):** Neue horizontale Stapel-Leiste ganz oben in Ghost-Tabs (`GET /api/recent-batches`) mit 3er-Mini-Vorschaubildern, Uhrzeit, Tab-Anzahl, **„👁 Ansehen“** (Filter auf den Stapel) und **„↩ Öffnen“** (1-Klick-Wiederherstellung des Stapels via `POST /api/thaw-batch`).
- **Im Hintergrund sammeln (`background: true`):** Standardmäßig bleibt der Fokus in Ghost-Tab OS, wenn du Karten anklickst — Tabs öffnen sich lautlos im Hintergrund in Comet (`+ Tab`), sodass du 5–10 Tabs direkt hintereinander wieder aktivieren kannst; über `↗` springst du bei Bedarf sofort zum Tab.
- **Durchklick-Modus & Mehrfachauswahl:** Neuer **„⏭ Nächster Tab“**-Button (Hotkey `N`), grüne **`✓ Aktiviert`**-Markierungen für bereits geöffnete Karten, Checkboxen (inkl. `Shift+Klick` für Bereiche) sowie **„Auswahl im Hintergrund / in neuem Fenster öffnen“**.
- **Extension Side Panel mit Companion-Sync:** Das Chrome-Extension-Side-Panel (`extension/board.js`, `extension/background.js`) lädt bei verbundenem Companion automatisch die letzten Ghost-Tabs mit echten Vorschaubildern und bietet denselben Hintergrund-Sammel- & `⏭ Nächster`-Modus direkt neben der Webseite.
- **Sanfterer 2-Stufen-Reaper:** Standard-Limits auf `60 Min` Idle / `25` Live-Tabs / `8.5 GB` RAM-Notbremse / `5 Min` Schonfrist angehoben — ideal im Zusammenspiel mit Stufe 1 (`chrome.tabs.discard`, 0 MB RAM bei sichtbar bleibenden Tabs in der Leiste).

## v1.2.2 (2026-12-04) — Smart 3-Rule Auto-Reaper & Reliability Fixes
- **3-Regel Smart Auto-Reaper (`companion/comet_bridge.py`):** Friert jetzt nicht nur nach reinem Idle-Timeout ein, sondern kombiniert drei Schutzschichten:
  1. **Idle-Limit** (Standard: `20 Min`, statt `45 Min`) für inaktive Hintergrund-Tabs.
  2. **Hartes Tab-Cap (`max_live_tabs`, Standard: `15`)** — friert älteste Hintergrund-Tabs (nach kurzer Schonfrist `min_tab_grace_minutes: 2`) automatisch ein, sobald zu viele Tabs offen sind.
  3. **RAM-Notbremse (`max_comet_ram_gb`, Standard: `6.5 GB`)** — greift sofort ein, wenn schwere Media-/Video-Tabs den Browser-RAM hochtreiben (schont dabei immer den aktiven Tab im Vordergrundfenster, Whitelist-Domains sowie die 2 frischesten Arbeits-Tabs).
- **Kompatibilität mit Legacy Tab-Suspendern:** Aktivitäts-Timestamps nutzen jetzt die ausgepackte kanonische URL (so dass externe `suspend.html`-Wrapper den Idle-Timer nicht mehr auf `0` zurücksetzen); bereits extern geparkte Tabs werden vorrangig in Ghost-Tab OS eingefroren und geschlossen.
- **Zuverlässigkeits-Fixes im AppleScript-Closer:** Trailing-Newline-Fix am letzten Tab in `list_live_tabs()`, stabile Fenster-Zuordnung über `window_id` sowie korrekte Rückwärts-Index-Iteration statt `reverse of (tabs of w)`.
- **UI & CLI:** Neue Einstellungsfelder für Tab-Cap und RAM-Notbremse + Sofort-Auslöser (`POST /api/reaper/tick`, Button *„⚡ Jetzt optimieren“*, `tabos reaper on --minutes --max-tabs --max-ram`).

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
