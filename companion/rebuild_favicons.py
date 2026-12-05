#!/usr/bin/env python3
"""
Comet Bookmark Favicon Rebuilder
Re-populates missing favicons in Comet's SQLite `Favicons` DB cleanly:
  1. Reuses existing icons already in Comet's DB for the same host/origin (0 network)
  2. Fetches real favicons directly for local/LAN/Tailscale/VPS hosts (TLS-tolerant)
  3. Falls back to public brand icons for known offline/auth-gated self-hosted apps
  4. Fetches crisp 32x32 PNGs via Google S2 / DuckDuckGo for public domains (filtering default globes)
  5. Normalizes every icon to crisp 16x16 & 32x32 PNG bytes (exact Chromium format)
  6. Backs up Favicons DB, gracefully quits Comet, injects atomically, restarts Comet.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import io
import ipaddress
import json
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

COMET_DIR = Path.home() / "Library/Application Support/Comet/Default"
BOOKMARKS_PATH = COMET_DIR / "Bookmarks"
FAVICONS_PATH = COMET_DIR / "Favicons"
BACKUP_DIR = Path.home() / ".tab-os/backups"

# Brand fallbacks ONLY if direct fetch from a private/auth-gated self-hosted server fails
SELFHOSTED_BRAND_HINTS: list[tuple[str, str]] = [
    ("portainer", "portainer.io"),
    ("netdata", "netdata.cloud"),
    ("casaos", "casaos.io"),
    ("cockpit", "cockpit-project.org"),
    ("nextcloud", "nextcloud.com"),
    ("synology", "synology.com"),
    ("cloudflare", "cloudflare.com"),
    ("opencode", "opencode.ai"),
    ("n8n", "n8n.io"),
    ("open-webui", "openwebui.com"),
    ("grafana", "grafana.com"),
    ("proxmox", "proxmox.com"),
    ("home assistant", "home-assistant.io"),
    ("karakeep", "karakeep.app"),
    ("obsidian", "obsidian.md"),
]

# Known SHA256 hashes of Google S2's generic grey default globe icon (so we skip fake globes)
_GOOGLE_GLOBE_HASHES: set[str] = set()

_INSECURE_SSL = ssl.create_default_context()
_INSECURE_SSL.check_hostname = False
_INSECURE_SSL.verify_mode = ssl.CERT_NONE


def make_vault_icon_pngs() -> tuple[bytes, bytes]:
    """Generates crisp 32x32 and 16x16 PNG favicons from companion/logo.png (with geometric fallback)."""
    logo_path = Path(__file__).resolve().parent / "logo.png"
    if logo_path.exists():
        try:
            img = Image.open(logo_path).convert("RGBA")
        except Exception:
            img = None
    else:
        img = None

    if img is None:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([2, 2, 61, 61], radius=14, fill=(17, 24, 39, 255), outline=(96, 165, 250, 255), width=3)
        bolt = [(36, 10), (18, 35), (31, 35), (27, 54), (47, 28), (34, 28)]
        draw.polygon(bolt, fill=(110, 231, 183, 255))

    b32, b16 = io.BytesIO(), io.BytesIO()
    img.resize((32, 32), Image.LANCZOS).save(b32, format="PNG", optimize=True)
    img.resize((16, 16), Image.LANCZOS).save(b16, format="PNG", optimize=True)
    return b16.getvalue(), b32.getvalue()


def to_16_32_pngs(raw_bytes: bytes) -> tuple[bytes, bytes] | None:
    """Decodes ICO/PNG/JPG/WEBP/GIF into exact Chromium 16x16 and 32x32 PNG bytes."""
    if not raw_bytes or len(raw_bytes) < 20:
        return None
    # Skip XML/HTML error pages or raw SVG (PIL can't rasterize SVG)
    head = raw_bytes[:32].lstrip().lower()
    if head.startswith((b"<html", b"<!doctype", b"<svg", b"<?xml")):
        return None
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        im.load()
        if im.width < 8 or im.height < 8:
            return None
        rgba = im.convert("RGBA")
        # Reject fully transparent or single-color blank squares
        extrema = rgba.getextrema()
        if extrema[3][1] == 0:  # alpha max == 0
            return None
        b16, b32 = io.BytesIO(), io.BytesIO()
        rgba.resize((16, 16), Image.LANCZOS).save(b16, format="PNG", optimize=True)
        rgba.resize((32, 32), Image.LANCZOS).save(b32, format="PNG", optimize=True)
        return b16.getvalue(), b32.getvalue()
    except Exception:
        return None


def _http_get(url: str, timeout: float = 4.0, insecure: bool = False) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/png,image/x-icon,image/*,*/*;q=0.8",
        },
    )
    ctx = _INSECURE_SSL if insecure else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        data = resp.read(512_000)
        return data, ctype


def _is_private_or_ip_host(hostname: str) -> bool:
    if not hostname:
        return True
    h = hostname.lower()
    if h in ("localhost", "127.0.0.1") or h.endswith((".local", ".lan", ".internal", ".ts.net")):
        return True
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def _detect_google_default_globes() -> None:
    """Captures the hash of Google S2's generic grey globe icon so we never inject placeholder globes."""
    for bogus in ("nonexistent-domain-xyz-99887766.invalid", "0.0.0.0"):
        try:
            data, _ = _http_get(f"https://www.google.com/s2/favicons?domain={bogus}&sz=32", timeout=4.0)
            if data:
                _GOOGLE_GLOBE_HASHES.add(hashlib.sha256(data).hexdigest())
        except Exception:
            pass


def _try_direct_origin(origin: str, sample_url: str) -> tuple[str, tuple[bytes, bytes]] | None:
    """Tries direct /favicon.ico, /favicon.png, and HTML <link rel='icon'> parsing."""
    candidates = [
        f"{origin}/favicon.ico",
        f"{origin}/favicon.png",
        f"{origin}/apple-touch-icon.png",
    ]
    # Try HTML parse on sample_url first to discover custom icon paths (Portainer, Cockpit, CasaOS, Netdata, etc.)
    try:
        body, ctype = _http_get(sample_url, timeout=3.5, insecure=True)
        if "html" in ctype or b"<html" in body[:500].lower():
            txt = body[:60_000].decode("utf-8", errors="ignore")
            for m in re.finditer(r"<link\b[^>]+>", txt, re.I):
                tag = m.group(0)
                if re.search(r'rel=["\'][^"\']*(?:icon|apple-touch-icon)[^"\']*["\']', tag, re.I):
                    hm = re.search(r'href=["\']([^"\']+)["\']', tag, re.I)
                    if hm:
                        href = hm.group(1).strip()
                        if not href.endswith(".svg") and not href.startswith("data:image/svg"):
                            abs_url = urllib.parse.urljoin(sample_url, href)
                            if abs_url not in candidates:
                                candidates.insert(0, abs_url)
    except Exception:
        pass

    for cu in candidates[:5]:
        try:
            if cu.startswith("data:image/"):
                import base64
                _, b64 = cu.split(",", 1)
                raw = base64.b64decode(b64)
            else:
                raw, _ = _http_get(cu, timeout=3.5, insecure=True)
            pngs = to_16_32_pngs(raw)
            if pngs:
                return cu, pngs
        except Exception:
            continue
    return None


def _try_public_icon_services(host: str) -> tuple[str, tuple[bytes, bytes]] | None:
    """Fetches crisp 32x32 PNG via Google S2 or DuckDuckGo ip3 (filtering out default grey globes)."""
    # Strip port if present
    clean_host = host.split(":")[0].lower()
    if not clean_host or _is_private_or_ip_host(clean_host):
        return None

    # 1. Google S2 (fast, clean 32x32 PNGs)
    try:
        gurl = f"https://www.google.com/s2/favicons?domain={urllib.parse.quote(clean_host)}&sz=32"
        raw, _ = _http_get(gurl, timeout=4.5)
        if raw and hashlib.sha256(raw).hexdigest() not in _GOOGLE_GLOBE_HASHES:
            pngs = to_16_32_pngs(raw)
            if pngs:
                return f"https://{clean_host}/favicon.ico", pngs
    except Exception:
        pass

    # 2. DuckDuckGo ip3 fallback
    try:
        durl = f"https://icons.duckduckgo.com/ip3/{urllib.parse.quote(clean_host)}.ico"
        raw, _ = _http_get(durl, timeout=4.5)
        pngs = to_16_32_pngs(raw)
        if pngs:
            return f"https://{clean_host}/favicon.ico", pngs
    except Exception:
        pass

    return None


def fetch_icon_for_origin(origin: str, sample_url: str, sample_title: str) -> tuple[str, str, tuple[bytes, bytes]] | None:
    """Returns (origin, icon_url, (png16, png32)) or None."""
    parsed = urllib.parse.urlsplit(origin)
    hostname = (parsed.hostname or "").lower()
    netloc = parsed.netloc.lower()

    # Special case: Ghost-Tab OS itself
    if hostname in ("127.0.0.1", "localhost") and parsed.port == 4884:
        return origin, f"{origin}/favicon.png", make_vault_icon_pngs()

    is_priv = _is_private_or_ip_host(hostname) or (parsed.port not in (None, 80, 443))

    if is_priv:
        # Try live server first (LAN / Tailscale / VPS / localhost)
        res = _try_direct_origin(origin, sample_url)
        if res:
            return origin, res[0], res[1]
        # Fallback for offline/auth-gated self-hosted apps by title/host hint
        hay = f"{sample_title} {sample_url}".lower()
        for kw, brand_dom in SELFHOSTED_BRAND_HINTS:
            if kw in hay:
                bres = _try_public_icon_services(brand_dom)
                if bres:
                    return origin, bres[0], bres[1]
        return None

    # Public domain: try Google S2 / DuckDuckGo first (fast, reliable even behind Cloudflare/login walls)
    res = _try_public_icon_services(netloc)
    if res:
        return origin, res[0], res[1]

    # Try direct origin fetch if public icon services had no icon for this subdomain
    dres = _try_direct_origin(origin, sample_url)
    if dres:
        return origin, dres[0], dres[1]

    hay = f"{sample_title} {sample_url}".lower()
    for kw, brand_dom in SELFHOSTED_BRAND_HINTS:
        if kw in hay:
            bres = _try_public_icon_services(brand_dom)
            if bres:
                return origin, bres[0], bres[1]

    return None


def is_comet_running() -> bool:
    try:
        return bool(subprocess.check_output(["pgrep", "-x", "Comet"], stderr=subprocess.DEVNULL).strip())
    except Exception:
        return False


def rebuild_comet_favicons(restart_comet: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    if not BOOKMARKS_PATH.exists() or not FAVICONS_PATH.exists():
        return {"ok": False, "error": "Comet Bookmarks or Favicons DB not found"}

    # Step 1: Read all bookmarks & inspect existing Favicons on a read-only copy (while Comet is still running!)
    bm = json.loads(BOOKMARKS_PATH.read_text(encoding="utf-8", errors="ignore"))
    bookmarks: list[tuple[str, str]] = []

    def walk(n: dict[str, Any]) -> None:
        if n.get("type") == "url":
            u = (n.get("url") or "").strip()
            if u.startswith(("http://", "https://")):
                bookmarks.append((n.get("name") or "", u))
        for c in n.get("children") or []:
            if isinstance(c, dict):
                walk(c)

    for r in (bm.get("roots") or {}).values():
        if isinstance(r, dict):
            walk(r)

    tmp_copy = Path("/tmp/comet_favicons_work.sqlite")
    shutil.copy2(FAVICONS_PATH, tmp_copy)
    con = sqlite3.connect(str(tmp_copy))

    existing_mapped = {r[0] for r in con.execute("SELECT page_url FROM icon_mapping")}

    # Build origin -> existing icon_id map from Comet's own Favicons DB (preferring icons with valid bitmap data!)
    origin_to_existing_icon: dict[str, int] = {}
    for page_url, icon_id in con.execute(
        """
        SELECT m.page_url, m.icon_id
        FROM icon_mapping m
        JOIN favicon_bitmaps b ON b.icon_id = m.icon_id
        WHERE length(b.image_data) > 50
        GROUP BY m.page_url
        """
    ):
        sp = urllib.parse.urlsplit(page_url)
        if sp.scheme in ("http", "https") and sp.netloc:
            orig = f"{sp.scheme}://{sp.netloc.lower()}"
            if orig not in origin_to_existing_icon:
                origin_to_existing_icon[orig] = icon_id
    con.close()
    tmp_copy.unlink(missing_ok=True)

    # Identify missing bookmarks
    reusable_mappings: list[tuple[str, int]] = []
    need_fetch_by_origin: dict[str, list[tuple[str, str]]] = {}

    for title, url in bookmarks:
        if url in existing_mapped:
            continue
        sp = urllib.parse.urlsplit(url)
        if sp.scheme not in ("http", "https") or not sp.netloc:
            continue
        orig = f"{sp.scheme}://{sp.netloc.lower()}"
        # Always force our crisp custom icon for Ghost-Tab OS
        if sp.hostname in ("127.0.0.1", "localhost") and sp.port == 4884:
            need_fetch_by_origin.setdefault(orig, []).append((title, url))
        elif orig in origin_to_existing_icon:
            reusable_mappings.append((url, origin_to_existing_icon[orig]))
        else:
            need_fetch_by_origin.setdefault(orig, []).append((title, url))

    print(
        f"Bookmarks: {len(bookmarks)} | already mapped: {len(bookmarks) - len(reusable_mappings) - sum(len(v) for v in need_fetch_by_origin.values())} "
        f"| instant reuse from Comet DB: {len(reusable_mappings)} | origins to fetch: {len(need_fetch_by_origin)}",
        flush=True,
    )

    # Step 2: Parallel fetch across missing origins (while Comet is still undisturbed!)
    _detect_google_default_globes()
    fetched_icons: dict[str, tuple[str, tuple[bytes, bytes]]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
        futs = {
            pool.submit(fetch_icon_for_origin, orig, items[0][1], items[0][0]): orig
            for orig, items in need_fetch_by_origin.items()
        }
        for fut in concurrent.futures.as_completed(futs):
            try:
                res = fut.result()
                if res:
                    orig, icon_url, pngs = res
                    fetched_icons[orig] = (icon_url, pngs)
            except Exception:
                pass

    print(f"Fetched real icons for {len(fetched_icons)}/{len(need_fetch_by_origin)} origins in {time.perf_counter()-t0:.1f}s", flush=True)

    # Step 3: Backup Favicons DB, gracefully quit Comet, inject atomically, reopen Comet
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    bkp_path = BACKUP_DIR / f"comet-favicons-{ts}.sqlite"
    shutil.copy2(FAVICONS_PATH, bkp_path)

    was_running = is_comet_running()
    if was_running:
        subprocess.run(["osascript", "-e", 'tell application "Comet" to quit'], stderr=subprocess.DEVNULL, timeout=12)
        for _ in range(30):
            if not is_comet_running():
                break
            time.sleep(0.4)

    chrome_now = int((time.time() + 11644473600) * 1_000_000)
    con = sqlite3.connect(str(FAVICONS_PATH), timeout=15.0)
    inserted_icons = 0
    inserted_mappings = 0

    with con:
        cur_mapped = {r[0] for r in con.execute("SELECT page_url FROM icon_mapping")}

        # Pass 1: instant reuse mappings
        for page_url, icon_id in reusable_mappings:
            if page_url not in cur_mapped:
                con.execute(
                    "INSERT INTO icon_mapping(page_url, icon_id, page_url_type) VALUES (?, ?, 0)",
                    (page_url, icon_id),
                )
                cur_mapped.add(page_url)
                inserted_mappings += 1

        # Pass 2: newly fetched icons
        for orig, (icon_url, (png16, png32)) in fetched_icons.items():
            # Reuse or create favicon row
            row = con.execute("SELECT id FROM favicons WHERE url = ? AND icon_type = 1", (icon_url,)).fetchone()
            if row:
                icon_id = row[0]
                # Refresh bitmaps if missing
                has_bm = con.execute("SELECT COUNT(*) FROM favicon_bitmaps WHERE icon_id = ?", (icon_id,)).fetchone()[0]
                if not has_bm:
                    con.execute(
                        "INSERT INTO favicon_bitmaps(icon_id, last_updated, image_data, width, height, last_requested) VALUES (?, ?, ?, 16, 16, ?)",
                        (icon_id, chrome_now, sqlite3.Binary(png16), chrome_now),
                    )
                    con.execute(
                        "INSERT INTO favicon_bitmaps(icon_id, last_updated, image_data, width, height, last_requested) VALUES (?, ?, ?, 32, 32, ?)",
                        (icon_id, chrome_now, sqlite3.Binary(png32), chrome_now),
                    )
            else:
                cur = con.execute("INSERT INTO favicons(url, icon_type) VALUES (?, 1)", (icon_url,))
                icon_id = cur.lastrowid
                con.execute(
                    "INSERT INTO favicon_bitmaps(icon_id, last_updated, image_data, width, height, last_requested) VALUES (?, ?, ?, 16, 16, ?)",
                    (icon_id, chrome_now, sqlite3.Binary(png16), chrome_now),
                )
                con.execute(
                    "INSERT INTO favicon_bitmaps(icon_id, last_updated, image_data, width, height, last_requested) VALUES (?, ?, ?, 32, 32, ?)",
                    (icon_id, chrome_now, sqlite3.Binary(png32), chrome_now),
                )
                inserted_icons += 1

            for _, page_url in need_fetch_by_origin.get(orig, []):
                if page_url not in cur_mapped:
                    con.execute(
                        "INSERT INTO icon_mapping(page_url, icon_id, page_url_type) VALUES (?, ?, 0)",
                        (page_url, icon_id),
                    )
                    cur_mapped.add(page_url)
                    inserted_mappings += 1

    # Final coverage check
    final_mapped = {r[0] for r in con.execute("SELECT page_url FROM icon_mapping")}
    con.close()

    if was_running and restart_comet:
        subprocess.Popen(["open", "-a", "Comet"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    covered = sum(1 for _, u in bookmarks if u in final_mapped)
    return {
        "ok": True,
        "backup": str(bkp_path),
        "total_bookmarks": len(bookmarks),
        "covered_after": covered,
        "coverage_pct": round(100.0 * covered / max(1, len(bookmarks)), 1),
        "new_icons": inserted_icons,
        "new_mappings": inserted_mappings,
        "reused_mappings": len(reusable_mappings),
        "elapsed_s": round(time.perf_counter() - t0, 1),
    }


if __name__ == "__main__":
    res = rebuild_comet_favicons(restart_comet=True)
    print(json.dumps(res, indent=2, ensure_ascii=False))
