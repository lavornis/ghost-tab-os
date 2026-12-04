# Ghost-Tab OS — Visual Zero-RAM Chrome Extension (Manifest V3)

Eine 100 % lokale, kostenlose, Open-Source-fähige Chrome/Chromium-Erweiterung für **1.000+ Tabs mit echten Seiten-Vorschaubildern bei ~0 MB Browser-RAM** — ohne Account, ohne Cloud-Zwang, ohne Abo.

Funktioniert in **Google Chrome, Comet, Brave, Microsoft Edge, Arc, Vivaldi und Opera** (macOS, Windows, Linux).

## Features (Best-of aus Workona, TabExtend, Toby, TabXpert & Auto Tab Discard)
- **Echte Seiten-Vorschaubilder (WebP, ~15 KB/Tab):** Nimmt beim Surfen/Einfrieren echte Mini-Screenshots (`chrome.tabs.captureVisibleTab` + `OffscreenCanvas`) auf — funktioniert auch hinter Logins, Paywalls & Dashboards.
- **2-Stufen-RAM-Schutz:**
  - *Stufe 1 (Auto Soft-Sleep, z. B. 15 Min):* Natives `chrome.tabs.discard()` — 0 MB Renderer-RAM, ohne kaputte `suspend.html`-URLs.
  - *Stufe 2 (Auto Ghost-Freeze, z. B. 45 Min):* Speichert Screenshot, Seitentext, Scroll-Position und Chrome Tab-Gruppe (Name & Farbe!) lokal in `IndexedDB` und schließt den Tab.
- **Helles, luftiges 2-Spalten Visual Board + Side Panel:** Karten-Grid (`16:9` Screenshots) oder Kompakte Liste, Zeitgruppen (`Heute`/`Gestern`/`Woche`), Hell/Dunkel-Umschalter, Notizen pro Karte und Drag-&-Drop in Workspaces.
- **Context-Swap:** Tauscht ganze Browser-Fenster mit 1 Klick (inkl. Chrome Tab-Gruppen!).
- **Omnibox (`gt <suchbegriff>`):** Direkt aus der Browser-Adressleiste alle Live- und Ghost-Tabs durchsuchen.
- **Power-Extras:** 1-Klick-Duplikate schließen, Auto Crash-Recovery-Snapshots (alle 10 Min), JSON Backup/Restore & Obsidian Markdown-Export.

## Installation (sofort nutzbar — in 10 Sekunden)
1. Öffne `chrome://extensions` *(in Comet: `comet://extensions`)*
2. Oben rechts **Entwicklermodus (Developer mode)** einschalten
3. **Entpackte Erweiterung laden (Load unpacked)** klicken
4. Den entpackten Ordner `ghost-tab-os-extension` auswählen.

## Shortcuts
- `⌥⇧G` (`Alt+Shift+G`): Visual Board öffnen
- `⌥⇧F` (`Alt+Shift+F`): Aktuellen Tab sofort mit Screenshot einfrieren
- `⌥⇧X` (`Alt+Shift+X`): Alle inaktiven Fenster einfrieren
- `gt <suchbegriff>` in der Adressleiste: Instant-Suche

## Chrome Web Store Packaging
Eine fertige `.zip`-Datei zum direkten Hochladen im Chrome Web Store liegt im Elternordner (`ghost-tab-os-extension-v1.0.0.zip`).
