#!/usr/bin/env python3
"""
Ghost-Tab OS — Visual Thumbnail & Domain Favicon Cache
Fetches crisp 16:9 preview images (360x202 JPEG, ~12-18 KB each) for Ghost-Tabs:
  - YouTube (watch, shorts, youtu.be) -> direct mqdefault.jpg / hqdefault.jpg
  - X / Twitter status URLs           -> X Syndication API media/avatar preview
  - Articles / News / Shops / General -> og:image / twitter:image + readable excerpt
  - Local disk cache in ~/.tab-os/thumbs/ & ~/.tab-os/favicons/ -> loads in < 2ms!
"""

from __future__ import annotations

import concurrent.futures
import html
import io
import json
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from vault import DATA_DIR, extract_domain, get_conn, url_hash

THUMBS_DIR = DATA_DIR / "thumbs"
FAV_CACHE_DIR = DATA_DIR / "favicons"

_INSECURE_SSL = ssl.create_default_context()
_INSECURE_SSL.check_hostname = False
_INSECURE_SSL.verify_mode = ssl.CERT_NONE

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def ensure_thumb_dirs() -> None:
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    FAV_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _get(url: str, timeout: float = 5.0, max_bytes: int = 1_500_000, insecure: bool = False) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
        },
    )
    ctx = _INSECURE_SSL if insecure else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        return resp.read(max_bytes), ctype


def _save_thumb_jpeg(raw: bytes, dest: Path) -> bool:
    if not raw or len(raw) < 400:
        return False
    head = raw[:32].lstrip().lower()
    if head.startswith((b"<html", b"<!doctype", b"<svg", b"<?xml")):
        return False
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        if im.width < 60 or im.height < 40:
            return False
        rgb = im.convert("RGB")
        # Smart 16:9 center-crop to 384x216 (~14 KB crisp JPEG)
        fitted = ImageOps.fit(rgb, (384, 216), method=Image.LANCZOS, centering=(0.5, 0.35))
        tmp = dest.with_suffix(".tmp")
        fitted.save(tmp, format="JPEG", quality=80, optimize=True)
        tmp.replace(dest)
        return True
    except Exception:
        return False


def _extract_youtube_id(url: str) -> str | None:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if "youtu.be" in host:
        vid = p.path.strip("/").split("/")[0]
        return vid if len(vid) == 11 else None
    if "youtube.com" in host:
        qs = urllib.parse.parse_qs(p.query)
        if "v" in qs and len(qs["v"][0]) == 11:
            return qs["v"][0]
        m = re.match(r"^/(?:shorts|embed|live)/([A-Za-z0-9_-]{11})", p.path)
        if m:
            return m.group(1)
    return None


def _extract_x_status_id(url: str) -> str | None:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"):
        m = re.search(r"/status/(\d+)", p.path)
        if m:
            return m.group(1)
    return None


def _parse_html_meta(raw_html: str, base_url: str) -> tuple[str | None, str]:
    """Returns (image_url, readable_excerpt)."""
    img_url = None
    meta_desc = ""

    # og:image / twitter:image
    for pat in (
        r'<meta[^>]+(?:property|name)=["\'](?:og:image|og:image:secure_url|twitter:image|twitter:image:src)["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|og:image:secure_url|twitter:image|twitter:image:src)["\']',
    ):
        m = re.search(pat, raw_html, re.I)
        if m:
            cand = html.unescape(m.group(1)).strip()
            if cand and not cand.startswith("data:") and not cand.endswith(".svg"):
                img_url = urllib.parse.urljoin(base_url, cand)
                break

    # meta description
    for pat in (
        r'<meta[^>]+(?:name|property)=["\'](?:description|og:description|twitter:description)["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\'](?:description|og:description|twitter:description)["\']',
    ):
        m = re.search(pat, raw_html, re.I)
        if m:
            meta_desc = html.unescape(m.group(1)).strip()
            break

    # Clean visible excerpt fallback
    cleaned = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    excerpt = (f"{meta_desc} — {cleaned}" if meta_desc else cleaned)[:2500]
    return img_url, excerpt


def fetch_thumb_and_excerpt(url: str) -> tuple[str, str]:
    """
    Fetches and caches a local 16:9 thumbnail JPEG for `url`.
    Returns (thumb_filename_or_empty, excerpt_or_empty).
    """
    ensure_thumb_dirs()
    if not url or not url.startswith(("http://", "https://")):
        return "", ""

    h = url_hash(url)
    fname = f"{h}.jpg"
    dest = THUMBS_DIR / fname
    if dest.exists() and dest.stat().st_size > 400:
        return fname, ""

    # 1. YouTube -> instant crisp video thumbnail!
    yt_id = _extract_youtube_id(url)
    if yt_id:
        for qual in ("mqdefault.jpg", "hqdefault.jpg"):
            try:
                raw, _ = _get(f"https://i.ytimg.com/vi/{yt_id}/{qual}", timeout=4.0)
                if _save_thumb_jpeg(raw, dest):
                    return fname, ""
            except Exception:
                continue

    # 2. X / Twitter -> X Syndication API (public, no auth, returns tweet text + photos/video poster!)
    x_id = _extract_x_status_id(url)
    if x_id:
        try:
            syn_url = f"https://cdn.syndication.twimg.com/tweet-result?id={x_id}&lang=de&token=4c2mmul6mnh"
            raw_json, _ = _get(syn_url, timeout=4.5)
            td = json.loads(raw_json.decode("utf-8", errors="ignore"))
            user_name = (td.get("user") or {}).get("name") or ""
            screen = (td.get("user") or {}).get("screen_name") or ""
            text = (td.get("text") or "").strip()
            excerpt = f"@{screen} ({user_name}): {text}" if screen else text

            # Try media photo, video poster, card image, or high-res profile banner/avatar
            cand_imgs = []
            for ph in td.get("photos") or []:
                if ph.get("url"):
                    cand_imgs.append(ph["url"])
            vid = td.get("video") or {}
            if vid.get("poster"):
                cand_imgs.append(vid["poster"])
            for md in td.get("mediaDetails") or []:
                if md.get("media_url_https"):
                    cand_imgs.append(md["media_url_https"])
            avatar = ((td.get("user") or {}).get("profile_image_url_https") or "").replace("_normal", "_400x400")
            if avatar:
                cand_imgs.append(avatar)

            for img_u in cand_imgs:
                try:
                    iraw, _ = _get(img_u, timeout=4.5)
                    if _save_thumb_jpeg(iraw, dest):
                        return fname, excerpt[:2000]
                except Exception:
                    continue
            return "", excerpt[:2000]
        except Exception:
            pass

    # 3. General webpage -> og:image / twitter:image + readable excerpt
    dom = extract_domain(url)
    if dom in ("127.0.0.1", "localhost"):
        return "", ""
    try:
        body, ctype = _get(url, timeout=5.0, max_bytes=240_000, insecure=True)
        if "image/" in ctype:
            if _save_thumb_jpeg(body, dest):
                return fname, ""
            return "", ""
        if "html" in ctype or b"<html" in body[:600].lower():
            txt = body.decode("utf-8", errors="ignore")
            img_u, excerpt = _parse_html_meta(txt, url)
            if img_u:
                try:
                    iraw, _ = _get(img_u, timeout=4.5, insecure=True)
                    if _save_thumb_jpeg(iraw, dest):
                        return fname, excerpt
                except Exception:
                    pass
            return "", excerpt
    except Exception:
        pass
    return "", ""


def get_cached_domain_favicon(domain: str) -> bytes | None:
    """Returns crisp 32x32 PNG favicon bytes for any domain, cached on disk."""
    ensure_thumb_dirs()
    clean = re.sub(r"[^a-z0-9.-]", "", (domain or "").lower())
    if not clean:
        return None
    f = FAV_CACHE_DIR / f"{clean}.png"
    if f.exists() and f.stat().st_size > 40:
        return f.read_bytes()
    try:
        raw, _ = _get(f"https://www.google.com/s2/favicons?domain={urllib.parse.quote(clean)}&sz=32", timeout=3.5)
        if raw and len(raw) > 40:
            f.write_bytes(raw)
            return raw
    except Exception:
        pass
    return None


def backfill_ghost_thumbnails(limit: int = 300) -> dict[str, Any]:
    """Fetches thumbnails + excerpts in parallel for all Ghost-Tabs missing a thumbnail."""
    ensure_thumb_dirs()
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT id, url, excerpt, thumb
        FROM items
        WHERE status != 'trashed' AND kind = 'ghost_tab' AND (thumb IS NULL OR thumb = '')
        ORDER BY frozen_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()

    if not rows:
        return {"checked": 0, "thumbs_added": 0, "excerpts_added": 0}

    thumbs_added = 0
    excerpts_added = 0
    updates: list[tuple[str, str, int]] = []

    def work(row: Any) -> tuple[int, str, str, str]:
        fname, exc = fetch_thumb_and_excerpt(row["url"])
        return row["id"], fname, exc, row["excerpt"] or ""

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        for item_id, fname, exc, old_exc in pool.map(work, rows):
            new_exc = exc if len(exc) > len(old_exc) else old_exc
            if fname:
                thumbs_added += 1
            if len(new_exc) > len(old_exc):
                excerpts_added += 1
            if fname or len(new_exc) > len(old_exc):
                updates.append((fname, new_exc, item_id))

    if updates:
        conn = get_conn()
        with conn:
            conn.executemany(
                "UPDATE items SET thumb = CASE WHEN ? != '' THEN ? ELSE thumb END, excerpt = ? WHERE id = ?",
                [(fn, fn, ex, iid) for fn, ex, iid in updates],
            )
        conn.close()

    return {"checked": len(rows), "thumbs_added": thumbs_added, "excerpts_added": excerpts_added}


if __name__ == "__main__":
    print(json.dumps(backfill_ghost_thumbnails(), indent=2))
