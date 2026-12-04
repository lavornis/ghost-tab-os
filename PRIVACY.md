# Privacy Policy — Ghost-Tab OS

*Last updated: 2026-12-04*

**TL;DR:** Ghost-Tab OS runs **100% locally on your device**. It collects **zero telemetry**, requires **no account**, contains **no analytics or ads**, and **never uploads** your tabs, browsing history, screenshots, or bookmarks to any external server.

---

## 1. Data Stored Locally on Your Device

Ghost-Tab OS stores the following data **exclusively on your own machine** (inside your browser's local `IndexedDB` / `chrome.storage.local` and, if you optionally install the local Companion, in your local `~/.tab-os/vault.db` SQLite database):

- **Tab metadata** (page title, URL, favicon, tab group name/color, window order, optional user notes, scroll position) when you freeze or snapshot tabs.
- **Compressed webpage preview thumbnails** (WebP) captured locally so you can visually recognize parked tabs without keeping them open in RAM.
- **User preferences** (theme, idle timeout, domain whitelist).

You have full control over this data at all times and can inspect, export, or delete it directly inside the extension or by uninstalling it.

## 2. Network Requests

Ghost-Tab OS does **not** send your browsing data to any third-party cloud service. The only optional network requests are:

- **Localhost Companion Bridge (`http://127.0.0.1:4884`):** Strictly loopback communication on your own machine when you choose to enable the optional local Companion app.
- **GitHub Releases Update Check (`api.github.com/repos/lavornis/ghost-tab-os/releases/latest`):** Optional read-only check for newer open-source releases; transmits no user data.

## 3. Permissions Used by the Chrome Extension

- `tabs` & `tabGroups`: Read open tabs, discard inactive tabs natively (`chrome.tabs.discard`) to free RAM while keeping them visible, and restore saved tab constellations/groups.
- `storage` & `unlimitedStorage`: Save your visual Ghost-Tabs, thumbnails, and settings locally in IndexedDB.
- `alarms`: Run periodic idle-tab discard/freeze checks and local crash-recovery snapshots.
- `sidePanel`: Display your parked Ghost-Tabs directly alongside your active webpage.
- `scripting` & `<all_urls>`: Capture a local visible-tab screenshot and short readable text excerpt on demand so parked tabs remain visually recognizable and searchable offline.

## 4. Data Sharing & Sale

We **never** sell, rent, transfer, or share user data with third parties. All source code is publicly auditable at:
https://github.com/lavornis/ghost-tab-os

---

# Datenschutzerklärung (Deutsch)

**Kurzfassung:** Ghost-Tab OS arbeitet zu **100 % lokal auf deinem Gerät**. Es gibt **kein Tracking**, **kein Benutzerkonto**, **keine Werbung** und **keine Cloud-Übertragung** deiner Tabs, Vorschaubilder oder Lesezeichen.

- Alle gespeicherten Tab-Titel, URLs, Vorschaubilder und Einstellungen liegen ausschließlich lokal in der browser-internen `IndexedDB` (sowie optional lokal in `~/.tab-os/vault.db` beim Companion auf `127.0.0.1`).
- Es werden keinerlei personenbezogene Daten erhoben, weitergegeben oder verkauft.
- Der vollständige Quellcode ist öffentlich einsehbar unter: https://github.com/lavornis/ghost-tab-os
