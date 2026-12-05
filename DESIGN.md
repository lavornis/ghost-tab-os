# Ghost-Tab OS — Design System (`DESIGN.md`)

> Single source of truth for Ghost-Tab OS visual identity, tokens, and UI engineering rules across the Chrome Extension (`extension/`) and Local Companion Web UI (`companion/ui.html`).

---

## 1. Brand Identity & Logo (`5C` — Abendgold, Amethyst & Seiden-Koralle)

Ghost-Tab OS symbolizes **weightless relief**: lifting heavy browser-tab clutter off the computer's RAM so the user can breathe and work freely.

- **Iconic Motif:** Stylized sculpted hot-air balloon lifting a clean frosted-glass browser tab above soft clouds.
- **5C Brand Accent Palette:**
  - Deep Velvet Indigo: `#312E81`
  - Royal Amethyst: `#6D28D9`
  - Silk Rose / Coral: `#DB2777`
  - Antique Champagne Gold: `#FDE68A` / `#D97706`
  - Silk Cream White: `#FFFBEB` / `#FFFFFF`
- **Squircle Geometry:** Rounded square with corner radius **22.5 %** of side length, rendered with **4× supersampling** for silky edges at every resolution.
- **Canonical Logo Assets:**
  - Master Squircle (`1024×1024` RGBA): `docs/store-assets/logo-1024x1024.png`
  - Chrome Web Store Händlersymbol (`128×128` RGBA, `104×104` centered + soft shadow): `docs/store-assets/store-icon-128x128.png`
  - Chrome Web Store Small Promo Tile (`440×280` 24-bit RGB, zero alpha): `docs/store-assets/store-promo-440x280.png`
  - Extension Icons: `extension/icons/icon{16,32,48,128}.png`
  - Companion Web UI & Favicon Master (`128×128` RGBA): `companion/logo.png` (served via `GET /logo.png` and downsampled to 16/32 px in `GET /favicon.png`)

---

## 2. Color Tokens (CSS Custom Properties)

Both `extension/styles.css` and `companion/ui.html` share the exact same **Light-first** default tokens and `[data-theme="dark"]` palette:

### Light Mode (Default — crisp, airy macOS feel)
| Token | Value | Role |
|---|---|---|
| `--bg` | `#f3f5f9` | Canvas / app background |
| `--surface` | `#ffffff` | Cards, topbar, sidebar, modals |
| `--surface-soft` | `#f8fafc` | Browser tab strips, inset headers |
| `--hover` | `#eff4fb` | Interactive hover surface |
| `--border` | `#e2e8f0` | Hairline borders & card frames |
| `--border-strong` | `#cbd5e1` | Focused inputs & active separators |
| `--text` | `#0f172a` | Primary headings & body text |
| `--text-2` | `#475569` | Secondary labels |
| `--muted` | `#64748b` | Counts, metadata, hints |
| `--accent` | `#2563eb` | Primary CTA, active nav (`--accent-soft: #eff6ff`) |
| `--emerald` | `#059669` | Healthy RAM status & success (`--emerald-soft: #ecfdf5`) |
| `--purple` | `#7c3aed` | Constellations & sessions (`--purple-soft: #f5f3ff`) |
| `--amber` | `#d97706` | Warnings & pre-restore snapshots (`--amber-soft: #fffbeb`) |
| `--danger` | `#dc2626` | Destructive actions & alerts (`--danger-soft: #fef2f2`) |

### Dark Mode (`[data-theme="dark"]`)
| Token | Value | Role |
|---|---|---|
| `--bg` | `#0f141e` | Deep navy canvas |
| `--surface` | `#171e2c` | Elevated card & sidebar surface |
| `--surface-soft` | `#1d2638` | Inset header / tab strip |
| `--hover` | `#243046` | Hover state |
| `--border` | `#2a364d` | Subtle dark border (`--border-strong: #3c4d6b`) |
| `--text` | `#eef2f8` | Primary text (`--text-2: #b4c0d4`, `--muted: #8b9bb4`) |
| `--accent` | `#60a5fa` | Primary accent (`--accent-soft: rgba(96,165,250,0.14)`) |
| `--emerald` | `#34d399` | Success & healthy telemetry |
| `--purple` | `#a78bfa` | Brand & constellation highlight |
| `--amber` | `#fbbf24` | Attention / notice |
| `--danger` | `#f87171` | Destructive action |

---

## 3. Typography, Radii & Elevation

- **UI Sans Stack (`--sans`):** `-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "Inter", system-ui, sans-serif` — zero remote font requests.
- **Monospace Stack (`--mono`):** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` — used strictly for tab counts, timestamps, search latency (`ms`), file sizes, and backup filenames.
- **Corner Radii:** Cards & panels `--radius: 13px`; modal frames `16px`; inputs & buttons `8px–10px`; status pills `999px`; thumbnails `8px–10px`.
- **Elevation:** `--shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.05)` for flat surfaces; `--shadow-md: 0 8px 24px rgba(15, 23, 42, 0.08)` for popovers and preview overlays.

---

## 4. Layout Architecture & Interaction Invariants

1. **Topbar (`58px` fixed):** Left brand lockup (`28×28` / `26×26` 5C logo image + `Ghost-Tab OS`) → instant FTS5 search bar (`⌘K`) → live RAM/Tab pill → `❄️ Freeze Inactive` → `Cards | List` segmented control → `DE`/`EN` language toggle → `🌙`/`☀️` theme toggle.
2. **Sidebar (`248px` fixed):** Primary navigation (`Ghost-Tabs`, `Live in Comet`, `Sessions`, `By Domain`, `Bookmarks`, `Backup & Export`, `Settings`), dynamic top `#topics` and top domains with cached 16/32 px favicons, pinned footer actions (`Snapshot all tabs`, `Fetch thumbnails`, `Auto-Reaper` toggle).
3. **Window Constellations:** Related tabs parked from the same window/group render with a macOS-style browser tab strip and a `Browser Window ↔ All Thumbnails` toggle. Hovering any tab previews its local WebP/JPEG thumbnail without opening a live tab.
4. **Bookmark Folder Precision Trigger:** Hover previews only open on intentional hover over the small `🪟` action icon (~220 ms delay), keeping the full folder tile calm for clicking and URL drag-and-drop.
5. **Backup & Export Center (`?tab=backup`):** Responsive `.backup-grid` (`minmax(360px, 1fr)`) with 3 self-contained cards: **Automatic & Manual Backups**, **Selective / Full 5-Format Export**, and **Universal Auto-Detect Dropzone Import**.

---

## 5. Hard UI Engineering Rules

- **MV3 Content Security Policy:** Never use inline event handlers (`onclick=`, `onchange=`, `oninput=`) in `extension/*.html`. Always bind listeners cleanly inside ES module `.js` files.
- **Full DE/EN Bilingual Parity:** Every new user-facing string must have both German (`de`) and English (`en`) entries in `extension/i18n.js` and `companion/ui.html` (`I18N`), and Store-visible keys must respect `_locales/{en,de}/messages.json` character limits (`extName <= 75`, `extDescription <= 132`).
- **Zero External Requests:** Never load remote Google Fonts, CDNs, third-party icons, or analytics scripts from any extension page or Companion HTML page. Everything must work offline at `127.0.0.1:4884`.
