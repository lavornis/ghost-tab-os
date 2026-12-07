# Ghost-Tab OS — Design System (`DESIGN.md`)

> Single source of truth for Ghost-Tab OS visual identity, tokens, and UI engineering rules across the Chrome Extension (`extension/`) and Local Companion Web UI (`companion/ui.html`).

---

## 1. Brand Identity & Logo („Phantom Cut“ — Kobalt, Reinweiß & Smaragd-Mint)

Ghost-Tab OS combines **high-visibility clarity** with **weightless zero-RAM relief** — engineered in pure vector geometry so the mark remains razor-sharp down to `16×16 px` browser toolbars.

- **Iconic Motif:** Bold geometric Ghost-Tab silhouette in pure white (`#FFFFFF`) with crisp pill eyes (`13 px` equivalent — sharp even at `16 px`), topped by an Emerald-Mint (`#10B981`) zero-RAM status dot on a high-contrast Cobalt (`#1D4ED8`) squircle.
- **Phantom Cut Brand Palette:**
  - Cobalt Primary: `#1D4ED8` (Dark Mode Accent: `#3B82F6`)
  - Pure Crisp White: `#FFFFFF`
  - Emerald Mint Status: `#10B981`
  - Light Surface Tint: `#F5F7FC`
  - Deep Midnight Navy: `#090F1D`
- **Squircle Geometry:** Rounded square (`4..124` on `128×128` grid, `rx="28"` ≈ `22 %`), pure SVG paths (`docs/store-assets/logo.svg`) with zero micro-details or blurry gradients.
- **Canonical Logo Assets:**
  - Vector Master SVG: `docs/store-assets/logo.svg`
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
| `--bg` | `#f5f7fc` | Canvas / app background |
| `--surface` | `#ffffff` | Cards, topbar, sidebar, modals |
| `--surface-soft` | `#f8fafc` | Browser tab strips, inset headers |
| `--hover` | `#eef3fb` | Interactive hover surface |
| `--border` | `#dce4f2` | Hairline borders & card frames |
| `--border-strong` | `#c4d2e8` | Focused inputs & active separators |
| `--text` | `#0f172a` | Primary headings & body text |
| `--text-2` | `#475569` | Secondary labels |
| `--muted` | `#5b6b82` | Counts, metadata, hints |
| `--accent` | `#1d4ed8` | Primary CTA, active nav (`--accent-soft: #e8efff`) |
| `--emerald` | `#10b981` | Healthy RAM status & success (`--emerald-soft: #dcfce7`) |
| `--purple` | `#7c3aed` | Constellations & sessions (`--purple-soft: #f5f3ff`) |
| `--amber` | `#d97706` | Warnings & pre-restore snapshots (`--amber-soft: #fffbeb`) |
| `--danger` | `#dc2626` | Destructive actions & alerts (`--danger-soft: #fef2f2`) |

### Dark Mode (`[data-theme="dark"]`)
| Token | Value | Role |
|---|---|---|
| `--bg` | `#090f1d` | Deep midnight navy canvas |
| `--surface` | `#111a2e` | Elevated card & sidebar surface |
| `--surface-soft` | `#17233b` | Inset header / tab strip |
| `--hover` | `#1e2d4a` | Hover state |
| `--border` | `#21304e` | Subtle dark border (`--border-strong: #32466d`) |
| `--text` | `#f8fafc` | Primary text (`--text-2: #cbd5e1`, `--muted: #93a3bc`) |
| `--accent` | `#3b82f6` | Primary accent (`--accent-soft: rgba(59,130,246,0.16)`) |
| `--emerald` | `#10b981` | Success & healthy telemetry |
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

1. **Topbar (`58px` fixed):** Left brand lockup (`28×28` / `26×26` Phantom Cut logo image + `Ghost-Tab OS`) → instant FTS5 search bar (`⌘K`) → live RAM/Tab pill → `❄️ Freeze Inactive` → `Cards | List` segmented control → `DE`/`EN` language toggle → `🌙`/`☀️` theme toggle.
2. **Sidebar (`248px` fixed):** Primary navigation (`Ghost-Tabs`, `Live in Comet`, `Sessions`, `By Domain`, `Bookmarks`, `Backup & Export`, `Settings`), dynamic top `#topics` and top domains with cached 16/32 px favicons, pinned footer actions (`Snapshot all tabs`, `Fetch thumbnails`, `Auto-Reaper` toggle).
3. **Window Constellations:** Related tabs parked from the same window/group render with a macOS-style browser tab strip and a `Browser Window ↔ All Thumbnails` toggle. Hovering any tab previews its local WebP/JPEG thumbnail without opening a live tab.
4. **Bookmark Folder Precision Trigger:** Hover previews only open on intentional hover over the small `🪟` action icon (~220 ms delay), keeping the full folder tile calm for clicking and URL drag-and-drop.
5. **Backup & Export Center (`?tab=backup`):** Responsive `.backup-grid` (`minmax(360px, 1fr)`) with 3 self-contained cards: **Automatic & Manual Backups**, **Selective / Full 5-Format Export**, and **Universal Auto-Detect Dropzone Import**.

---

## 5. Hard UI Engineering Rules

- **MV3 Content Security Policy:** Never use inline event handlers (`onclick=`, `onchange=`, `oninput=`) in `extension/*.html`. Always bind listeners cleanly inside ES module `.js` files.
- **Full DE/EN Bilingual Parity:** Every new user-facing string must have both German (`de`) and English (`en`) entries in `extension/i18n.js` and `companion/ui.html` (`I18N`), and Store-visible keys must respect `_locales/{en,de}/messages.json` character limits (`extName <= 75`, `extDescription <= 132`).
- **Zero External Requests:** Never load remote Google Fonts, CDNs, third-party icons, or analytics scripts from any extension page or Companion HTML page. Everything must work offline at `127.0.0.1:4884`.
