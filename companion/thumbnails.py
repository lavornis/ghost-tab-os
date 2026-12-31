#!/usr/bin/env python3
"""
Ghost-Tab OS — Visual Thumbnail, Real Headless Screenshot & Domain Favicon Engine
Creates crisp 16:9 (480x270) real preview images for Ghost-Tabs on macOS, Windows & Linux:
  1. YouTube (watch, shorts, youtu.be)  -> direct HD thumbnail (hqdefault/mqdefault)
  2. X / Twitter status URLs            -> X Syndication API media/poster + tweet text
  3. General Webpages                   -> REAL rendered webpage screenshot via local Headless Chromium
                                           (auto-detected Chrome / Brave / Edge / Chromium) with
                                           blank/error-page quality gate + og:image fallback!
  4. Chrome Extension Bridge            -> receives 100% live pixel-exact WebP screenshots directly
                                           from chrome.tabs.captureVisibleTab() (even behind logins!).
"""

from __future__ import annotations

import concurrent.futures
import glob
import html
import io
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, ImageStat

from vault import DATA_DIR, extract_domain, get_conn, url_hash

THUMBS_DIR = DATA_DIR / "thumbs"
FAV_CACHE_DIR = DATA_DIR / "favicons"

_INSECURE_SSL = ssl.create_default_context()
_INSECURE_SSL.check_hostname = False
_INSECURE_SSL.verify_mode = ssl.CERT_NONE

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
_CHROMIUM_BIN_CACHE: str | None = None
_GARBAGE_EXCERPT_RE = re.compile(
    r"(javascript is (?:not available|disabled)|please enable javascript|you need to enable javascript|"
    r"enable cookies|just a moment\.\.\.|checking your browser|attention required!\s*\|\s*cloudflare|"
    r"access denied|403 forbidden|something went wrong\.\s*try reloading|"
    r"prove your humanity|not for bots|complete the challenge below|verify you are human|"
    r"ich bin kein roboter|blocked by network security|whoa there,\s*pardner)",
    re.I,
)


def _is_garbage_excerpt(text: str) -> bool:
    return bool(text and _GARBAGE_EXCERPT_RE.search(text))


def ensure_thumb_dirs() -> None:
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    FAV_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def find_chromium_binary() -> str:
    """Auto-detects an installed Chromium-based browser on macOS, Windows, or Linux."""
    global _CHROMIUM_BIN_CACHE
    if _CHROMIUM_BIN_CACHE is not None:
        return _CHROMIUM_BIN_CACHE

    sys_name = platform.system().lower()
    candidates: list[str] = []

    if sys_name == "darwin":
        # Prefer standalone Chromium for Testing if present (avoids any profile lock with running Chrome)
        candidates.extend(
            sorted(
                glob.glob(str(Path.home() / ".hermes/tools/chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing")),
                reverse=True,
            )
        )
        candidates.extend(
            sorted(
                glob.glob(str(Path.home() / "Library/Caches/ms-playwright/chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium")),
                reverse=True,
            )
        )
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    elif sys_name == "windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        candidates.extend(
            [
                rf"{prog_files}\Google\Chrome\Application\chrome.exe",
                rf"{prog_x86}\Google\Chrome\Application\chrome.exe",
                rf"{local_app}\Google\Chrome\Application\chrome.exe",
                rf"{prog_files}\Microsoft\Edge\Application\msedge.exe",
                rf"{prog_x86}\Microsoft\Edge\Application\msedge.exe",
                rf"{prog_files}\BraveSoftware\Brave-Browser\Application\brave.exe",
            ]
        )
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "brave-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    _CHROMIUM_BIN_CACHE = next((c for c in candidates if c and Path(c).is_file()), "")
    return _CHROMIUM_BIN_CACHE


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


def _save_thumb_jpeg(
    raw: bytes,
    dest: Path,
    top_biased: bool = False,
    min_kb: float = 1.5,
    min_w: int = 60,
    min_h: int = 40,
) -> bool:
    if not raw or len(raw) < 400:
        return False
    head = raw[:32].lstrip().lower()
    if head.startswith((b"<html", b"<!doctype", b"<svg", b"<?xml")):
        return False
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        if im.width < min_w or im.height < min_h:
            return False
        rgb = im.convert("RGB")
        centering = (0.5, 0.0) if top_biased else (0.5, 0.35)
        fitted = ImageOps.fit(rgb, (480, 270), method=Image.LANCZOS, centering=centering)

        # Quality gate for headless screenshots: reject mostly blank/white error pages
        if min_kb >= 6.0:
            stat = ImageStat.Stat(fitted.convert("L"))
            # Uniform white/black/grey error screen has very low std-dev or tiny JPEG payload
            if stat.stddev[0] < 16.0:
                return False

        buf = io.BytesIO()
        fitted.save(buf, format="JPEG", quality=84, optimize=True)
        out_bytes = buf.getvalue()
        if len(out_bytes) < int(min_kb * 1024):
            return False

        tmp = dest.with_suffix(".tmp")
        tmp.write_bytes(out_bytes)
        tmp.replace(dest)
        return True
    except Exception:
        return False


def capture_headless_screenshot(url: str, dest: Path, timeout: float = 11.0) -> bool:
    """
    Captures a real rendered webpage screenshot via local Headless Chromium.
    Uses a temporary isolated user-data-dir so it never conflicts with active browser profiles,
    and rejects blank/bot-block error screens via the quality gate.
    """
    chrome_bin = find_chromium_binary()
    if not chrome_bin:
        return False
    if not url.startswith(("http://", "https://")):
        return False

    dom = extract_domain(url)
    if dom in ("127.0.0.1", "localhost"):
        return False

    gpu_flags = ["--enable-gpu", "--use-angle=metal"] if platform.system().lower() == "darwin" else ["--disable-gpu"]
    with tempfile.TemporaryDirectory(prefix="gtos_shot_") as tmpdir:
        raw_png = Path(tmpdir) / "shot.png"
        profile_dir = Path(tmpdir) / "prof"
        cmd = [
            chrome_bin,
            "--headless=new",
            *gpu_flags,
            "--no-sandbox",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-extensions",
            "--hide-scrollbars",
            "--mute-audio",
            "--window-size=1280,760",
            f"--user-data-dir={profile_dir}",
            f"--user-agent={_UA}",
            f"--screenshot={raw_png}",
            url,
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            return False

        if raw_png.exists() and raw_png.stat().st_size > 2000:
            return _save_thumb_jpeg(raw_png.read_bytes(), dest, top_biased=True, min_kb=3.5)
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


def _is_x_domain(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com")


def _extract_x_status_parts(url: str) -> tuple[str, str] | None:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"):
        m = re.search(r"/([^/]+)/status/(\d+)", p.path)
        if m:
            return m.group(1), m.group(2)
        m2 = re.search(r"/status/(\d+)", p.path)
        if m2:
            return "i", m2.group(1)
    return None


def _rewrite_x_media_url(img_u: str) -> str:
    if not img_u:
        return ""
    if "pbs.twimg.com/media/" in img_u:
        if "name=orig" in img_u:
            return img_u.replace("name=orig", "name=medium")
        if "name=" not in img_u:
            sep = "&" if "?" in img_u else "?"
            return f"{img_u}{sep}name=medium"
    return img_u


def _fetch_x_preview(url: str, dest: Path) -> tuple[bool, str]:
    """Fetches X/Twitter post media + clean text via FxTwitter (primary) and VxTwitter (fallback)."""
    parts = _extract_x_status_parts(url)
    if not parts:
        return False, ""
    user_part, x_id = parts
    excerpt = ""
    cand_imgs: list[str] = []

    def _add_img(u: str) -> None:
        cu = _rewrite_x_media_url((u or "").strip())
        if cu and cu.startswith(("http://", "https://")) and cu not in cand_imgs:
            cand_imgs.append(cu)

    # Primary: FxTwitter API
    try:
        raw_json, _ = _get(f"https://api.fxtwitter.com/{user_part}/status/{x_id}", timeout=6.0, max_bytes=800_000)
        data = json.loads(raw_json.decode("utf-8", errors="ignore"))
        tw = data.get("tweet") or {}
        if isinstance(tw, dict):
            author = tw.get("author") or {}
            screen = (author.get("screen_name") or user_part).strip()
            name = (author.get("name") or "").strip()
            text = (tw.get("text") or "").strip()
            qt = tw.get("quote") or {}
            qt_text = (qt.get("text") or "").strip() if isinstance(qt, dict) else ""
            if text or qt_text:
                prefix = f"@{screen} ({name}): " if name and screen != "i" else (f"@{screen}: " if screen != "i" else "")
                excerpt = f"{prefix}{text}" + (f" [Quote: {qt_text}]" if qt_text else "")

            media = tw.get("media") or {}
            for ph in media.get("photos") or []:
                if isinstance(ph, dict):
                    _add_img(ph.get("url") or "")
            for vd in media.get("videos") or []:
                if isinstance(vd, dict):
                    _add_img(vd.get("thumbnail_url") or "")
            mosaic = ((media.get("mosaic") or {}).get("formats") or {}).get("jpeg") or ""
            _add_img(mosaic)
            if isinstance(qt, dict):
                qmedia = qt.get("media") or {}
                for ph in qmedia.get("photos") or []:
                    if isinstance(ph, dict):
                        _add_img(ph.get("url") or "")
                for vd in qmedia.get("videos") or []:
                    if isinstance(vd, dict):
                        _add_img(vd.get("thumbnail_url") or "")
            _add_img(author.get("banner_url") or "")
            avatar = (author.get("avatar_url") or "").replace("_normal", "_400x400")
            _add_img(avatar)
    except Exception:
        pass

    # Fallback 1: VxTwitter API
    if not cand_imgs or not excerpt:
        try:
            raw_json, _ = _get(f"https://api.vxtwitter.com/{user_part}/status/{x_id}", timeout=6.0, max_bytes=800_000)
            vd = json.loads(raw_json.decode("utf-8", errors="ignore"))
            if isinstance(vd, dict):
                if not excerpt and vd.get("text"):
                    scr = (vd.get("user_screen_name") or user_part).strip()
                    uname = (vd.get("user_name") or "").strip()
                    prefix = f"@{scr} ({uname}): " if uname and scr != "i" else ""
                    excerpt = f"{prefix}{vd.get('text').strip()}"
                for me in vd.get("media_extended") or []:
                    if isinstance(me, dict):
                        _add_img(me.get("thumbnail_url") or me.get("url") or "")
                for mu in vd.get("mediaURLs") or []:
                    if isinstance(mu, str):
                        _add_img(mu)
                _add_img(vd.get("combinedMediaUrl") or "")
                _add_img((vd.get("user_profile_image_url") or "").replace("_normal", "_400x400"))
        except Exception:
            pass

    for img_u in cand_imgs:
        try:
            iraw, _ = _get(img_u, timeout=6.0, max_bytes=5_000_000)
            if _save_thumb_jpeg(iraw, dest):
                return True, excerpt[:2000]
        except Exception:
            continue
    return False, excerpt[:2000]


def _fetch_reddit_preview(url: str, dest: Path) -> tuple[bool, str]:
    """Fetch preview image + selftext excerpt from Reddit's public JSON endpoint."""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if not (host == "reddit.com" or host.endswith(".reddit.com")):
        return False, ""
    clean_path = p.path.rstrip("/")
    if not re.search(r"/comments/[a-z0-9]+", clean_path, re.I):
        return False, ""
    try:
        json_url = f"https://www.reddit.com{clean_path}.json?raw_json=1"
        raw, _ = _get(json_url, timeout=5.0, max_bytes=600_000)
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        post = None
        if isinstance(data, list) and data:
            children = (data[0].get("data") or {}).get("children") or []
            if children and isinstance(children[0], dict):
                post = children[0].get("data") or {}
        if not isinstance(post, dict):
            return False, ""
        title = (post.get("title") or "").strip()
        body = (post.get("selftext") or "").strip()
        excerpt = (f"{title} — {body}" if title and body else (body or title))[:2000]

        cand_imgs: list[str] = []
        preview = post.get("preview") or {}
        for img in preview.get("images") or []:
            src = (img.get("source") or {}).get("url")
            if src:
                cand_imgs.append(html.unescape(src))
        override = post.get("url_overridden_by_dest") or ""
        if override.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            cand_imgs.append(override)
        thumb = post.get("thumbnail") or ""
        if thumb.startswith("http"):
            cand_imgs.append(html.unescape(thumb))

        for iu in cand_imgs:
            try:
                iraw, _ = _get(iu, timeout=4.5)
                if _save_thumb_jpeg(iraw, dest):
                    return True, excerpt
            except Exception:
                continue
        return False, excerpt
    except Exception:
        return False, ""


def _parse_html_meta(raw_html: str, base_url: str) -> tuple[str | None, str]:
    """Returns (image_url, readable_excerpt)."""
    img_url = None
    meta_desc = ""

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

    for pat in (
        r'<meta[^>]+(?:name|property)=["\'](?:description|og:description|twitter:description)["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\'](?:description|og:description|twitter:description)["\']',
    ):
        m = re.search(pat, raw_html, re.I)
        if m:
            meta_desc = html.unescape(m.group(1)).strip()
            break

    cleaned = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    excerpt = (f"{meta_desc} — {cleaned}" if meta_desc else cleaned)[:2500]
    if _is_garbage_excerpt(excerpt):
        excerpt = ""
    return img_url, excerpt


def fetch_thumb_and_excerpt(url: str, allow_headless: bool = True) -> tuple[str, str]:
    """
    Fetches and caches a local 16:9 preview thumbnail JPEG for `url`.
    Returns (thumb_filename_or_empty, excerpt_or_empty).
    """
    ensure_thumb_dirs()
    if not url or not url.startswith(("http://", "https://")):
        return "", ""

    h = url_hash(url)
    fname = f"{h}.jpg"
    dest = THUMBS_DIR / fname
    # Also respect existing WebP screenshot captured live by Chrome Extension!
    if (THUMBS_DIR / f"{h}.webp").exists():
        return f"{h}.webp", ""
    if dest.exists() and dest.stat().st_size > 1500:
        return fname, ""

    # 1. YouTube -> instant crisp video thumbnail!
    yt_id = _extract_youtube_id(url)
    if yt_id:
        for qual in ("hqdefault.jpg", "mqdefault.jpg"):
            try:
                raw, _ = _get(f"https://i.ytimg.com/vi/{yt_id}/{qual}", timeout=4.0)
                if _save_thumb_jpeg(raw, dest):
                    return fname, ""
            except Exception:
                continue

    # 2. X / Twitter -> FxTwitter (primary) + VxTwitter (fallback); never scrape JS-blocked X HTML
    if _is_x_domain(url):
        ok_x, x_exc = _fetch_x_preview(url, dest)
        if ok_x:
            return fname, x_exc
        return "", x_exc

    # 2.5. Reddit post -> public JSON preview / selftext excerpt (never fall through to CAPTCHA screenshot!)
    _r_host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if _r_host == "reddit.com" or _r_host.endswith(".reddit.com"):
        ok_red, red_exc = _fetch_reddit_preview(url, dest)
        if ok_red:
            return fname, "" if _is_garbage_excerpt(red_exc) else red_exc
        return "", "" if _is_garbage_excerpt(red_exc) else red_exc

    dom = extract_domain(url)
    if dom in ("127.0.0.1", "localhost"):
        return "", ""

    # 3. Fetch page HTML once -> try fast, crisp og:image / twitter:image FIRST (no cookie walls!)
    excerpt = ""
    og_img_url = None
    bot_gated = False
    try:
        body, ctype = _get(url, timeout=5.0, max_bytes=260_000, insecure=True)
        if "image/" in ctype:
            if _save_thumb_jpeg(body, dest, min_w=120, min_h=80):
                return fname, ""
            return "", ""
        if "html" in ctype or b"<html" in body[:600].lower():
            raw_html = body.decode("utf-8", errors="ignore")
            if _is_garbage_excerpt(raw_html):
                bot_gated = True
            else:
                og_img_url, excerpt = _parse_html_meta(raw_html, url)
    except Exception:
        pass

    if bot_gated:
        return "", ""

    if og_img_url:
        try:
            iraw, _ = _get(og_img_url, timeout=5.0, max_bytes=5_000_000, insecure=True)
            if _save_thumb_jpeg(iraw, dest, min_w=120, min_h=80):
                return fname, excerpt
        except Exception:
            pass

    # 4. Fallback to real rendered webpage screenshot via local Headless Chromium
    if allow_headless and capture_headless_screenshot(url, dest, timeout=10.0):
        return fname, excerpt

    return "", excerpt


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


_ENRICH_LOCK = threading.Lock()
_ENRICH_EXECUTOR: concurrent.futures.ThreadPoolExecutor | None = None
_INFLIGHT_IDS: set[int] = set()


def _enrich_worker(item_id: int, url: str, existing_excerpt: str) -> None:
    try:
        fname, exc = fetch_thumb_and_excerpt(url, allow_headless=True)
        _persist_single_enrichment(item_id, fname, exc, existing_excerpt)
    except Exception:
        pass
    finally:
        with _ENRICH_LOCK:
            _INFLIGHT_IDS.discard(int(item_id))


def queue_enrich_item(item_id: int, url: str, existing_excerpt: str = "") -> bool:
    """Queues background thumbnail + excerpt enrichment for a newly synced Ghost-Tab without blocking sync_tab."""
    global _ENRICH_EXECUTOR
    if not item_id or not url or not url.startswith(("http://", "https://")):
        return False
    iid = int(item_id)
    with _ENRICH_LOCK:
        if iid in _INFLIGHT_IDS:
            return False
        if _ENRICH_EXECUTOR is None:
            _ENRICH_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="gto-thumb")
        _INFLIGHT_IDS.add(iid)
        _ENRICH_EXECUTOR.submit(_enrich_worker, iid, url, existing_excerpt)
    return True


_BACKFILL_LOCK = threading.Lock()
_BACKFILL_STATE: dict[str, Any] = {
    "running": False,
    "total": 0,
    "checked": 0,
    "thumbs_added": 0,
    "excerpts_added": 0,
    "started_at": 0,
    "finished_at": 0,
    "headless_browser": "",
}


def get_backfill_status() -> dict[str, Any]:
    with _BACKFILL_LOCK:
        return dict(_BACKFILL_STATE)


def cleanup_garbage_excerpts() -> int:
    """Clears JS-disabled & CAPTCHA/bot-wall excerpts and removes bogus CAPTCHA .jpg screenshots."""
    ensure_thumb_dirs()
    conn = get_conn()
    removed_thumbs = 0
    with conn:
        bad_rows = conn.execute(
            """
            SELECT id, thumb
            FROM items
            WHERE (excerpt LIKE '%Prove your humanity%'
               OR excerpt LIKE '%not for bots%'
               OR excerpt LIKE '%Complete the challenge below%'
               OR excerpt LIKE '%Verify you are human%'
               OR excerpt LIKE '%blocked by network security%')
            """
        ).fetchall()
        for r in bad_rows:
            th = (r["thumb"] or "").strip()
            if th.endswith(".jpg"):
                try:
                    (THUMBS_DIR / Path(th).name).unlink(missing_ok=True)
                except OSError:
                    pass
                conn.execute("UPDATE items SET thumb = '', excerpt = '' WHERE id = ?", (int(r["id"]),))
                removed_thumbs += 1
            else:
                conn.execute("UPDATE items SET excerpt = '' WHERE id = ?", (int(r["id"]),))

        cur = conn.execute(
            """
            UPDATE items
            SET excerpt = ''
            WHERE excerpt LIKE '%JavaScript is not available%'
               OR excerpt LIKE '%JavaScript is disabled%'
               OR excerpt LIKE '%Please enable JavaScript%'
               OR excerpt LIKE '%You need to enable JavaScript%'
               OR excerpt LIKE '%Prove your humanity%'
               OR excerpt LIKE '%not for bots%'
               OR excerpt LIKE '%Complete the challenge below%'
               OR excerpt LIKE '%Verify you are human%'
               OR excerpt LIKE '%blocked by network security%'
            """
        )
        cleaned = int(cur.rowcount or 0) + removed_thumbs
    conn.close()
    return cleaned


def _persist_single_enrichment(item_id: int, fname: str, exc: str, old_exc: str) -> tuple[bool, bool]:
    added_thumb = bool(fname)
    old_bad = _is_garbage_excerpt(old_exc or "")
    exc_clean = "" if _is_garbage_excerpt(exc or "") else (exc or "").strip()
    replace_exc = False
    new_exc_val = ""
    if exc_clean and (not (old_exc or "").strip() or old_bad or len(exc_clean) > len(old_exc or "")):
        replace_exc = True
        new_exc_val = exc_clean
    elif old_bad:
        replace_exc = True
        new_exc_val = ""
    added_exc = bool(replace_exc and new_exc_val)
    if added_thumb or replace_exc:
        conn = get_conn()
        with conn:
            if added_thumb and replace_exc:
                conn.execute(
                    "UPDATE items SET thumb = ?, excerpt = ? WHERE id = ?",
                    (fname, new_exc_val, int(item_id)),
                )
            elif added_thumb:
                conn.execute("UPDATE items SET thumb = ? WHERE id = ?", (fname, int(item_id)))
            elif replace_exc:
                conn.execute("UPDATE items SET excerpt = ? WHERE id = ?", (new_exc_val, int(item_id)))
        conn.close()
    return added_thumb, added_exc


_RECENT_MISS_TS: dict[int, float] = {}
_MISS_TTL_SEC = 600.0


def enrich_item_ids(item_ids: list[Any], allow_headless: bool = False) -> dict[str, Any]:
    """On-demand thumbnail enrichment for currently visible cards (Ghost-Tabs OR Bookmarks)."""
    ensure_thumb_dirs()
    clean_ids: list[int] = []
    seen: set[int] = set()
    for raw in item_ids or []:
        try:
            iid = int(raw)
        except Exception:
            continue
        if iid > 0 and iid not in seen:
            seen.add(iid)
            clean_ids.append(iid)
        if len(clean_ids) >= 24:
            break
    if not clean_ids:
        return {"ok": True, "items": {}, "checked": 0, "thumbs_added": 0}

    placeholders = ",".join("?" for _ in clean_ids)
    conn = get_conn()
    rows = conn.execute(
        f"SELECT id, url, excerpt, thumb FROM items WHERE status != 'trashed' AND id IN ({placeholders})",
        clean_ids,
    ).fetchall()
    conn.close()

    now = time.time()
    results: dict[str, dict[str, Any]] = {}
    to_fetch: list[Any] = []
    with _ENRICH_LOCK:
        for r in rows:
            iid = int(r["id"])
            if r["thumb"]:
                results[str(iid)] = {
                    "thumb": r["thumb"],
                    "thumb_url": f"/thumbs/{urllib.parse.quote(r['thumb'])}",
                    "excerpt": "" if _is_garbage_excerpt(r["excerpt"] or "") else (r["excerpt"] or ""),
                }
                continue
            if iid in _INFLIGHT_IDS:
                continue
            last_miss = _RECENT_MISS_TS.get(iid, 0.0)
            if last_miss and (now - last_miss) < _MISS_TTL_SEC:
                continue
            _INFLIGHT_IDS.add(iid)
            to_fetch.append(r)

    if not to_fetch:
        return {"ok": True, "items": results, "checked": 0, "thumbs_added": 0}

    added = 0

    def work(row: Any) -> tuple[int, str, str, str]:
        fname, exc = fetch_thumb_and_excerpt(row["url"], allow_headless=allow_headless)
        return int(row["id"]), fname, exc, row["excerpt"] or ""

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(work, row) for row in to_fetch]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    iid, fname, exc, old_exc = fut.result()
                    got_t, _ = _persist_single_enrichment(iid, fname, exc, old_exc)
                    if got_t and fname:
                        added += 1
                        clean_exc = "" if _is_garbage_excerpt(exc or "") else (exc or "")
                        results[str(iid)] = {
                            "thumb": fname,
                            "thumb_url": f"/thumbs/{urllib.parse.quote(fname)}",
                            "excerpt": clean_exc if len(clean_exc) >= len(old_exc) or _is_garbage_excerpt(old_exc) else old_exc,
                        }
                        with _ENRICH_LOCK:
                            _RECENT_MISS_TS.pop(iid, None)
                    else:
                        with _ENRICH_LOCK:
                            _RECENT_MISS_TS[iid] = time.time()
                except Exception:
                    pass
    finally:
        with _ENRICH_LOCK:
            for r in to_fetch:
                _INFLIGHT_IDS.discard(int(r["id"]))

    return {"ok": True, "items": results, "checked": len(to_fetch), "thumbs_added": added}


def _select_backfill_rows(
    limit: int,
    kind: str = "ghost_tab",
    folder: str = "",
    domain: str = "",
    item_ids: list[Any] | None = None,
) -> list[Any]:
    conn = get_conn()
    picked: list[Any] = []
    seen_ids: set[int] = set()

    if item_ids:
        clean_ids: list[int] = []
        for raw in item_ids:
            try:
                iid = int(raw)
                if iid > 0 and iid not in clean_ids:
                    clean_ids.append(iid)
            except Exception:
                continue
        if clean_ids:
            chunk = clean_ids[:limit]
            ph = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"SELECT id, url, excerpt, thumb FROM items WHERE status != 'trashed' AND (thumb IS NULL OR thumb = '') AND id IN ({ph})",
                chunk,
            ).fetchall()
            by_id = {int(r["id"]): r for r in rows}
            for iid in chunk:
                if iid in by_id:
                    picked.append(by_id[iid])
                    seen_ids.add(iid)

    rem = max(0, int(limit) - len(picked))
    if rem > 0:
        clauses = ["status != 'trashed'", "(thumb IS NULL OR thumb = '')"]
        params: list[Any] = []
        k_norm = (kind or "ghost_tab").strip().lower()
        if k_norm in ("ghost_tab", "bookmark"):
            clauses.append("kind = ?")
            params.append(k_norm)
        elif k_norm != "all":
            clauses.append("kind = 'ghost_tab'")
        f_clean = (folder or "").strip()
        if f_clean:
            clauses.append("(folder = ? OR folder LIKE ?)")
            params.extend([f_clean, f"{f_clean}/%"])
        d_clean = (domain or "").strip().lower()
        if d_clean:
            clauses.append("domain = ?")
            params.append(d_clean)
        sql = f"SELECT id, url, excerpt, thumb FROM items WHERE {' AND '.join(clauses)} ORDER BY pinned DESC, frozen_at DESC, created_at DESC LIMIT ?"
        params.append(rem + len(seen_ids))
        for r in conn.execute(sql, params).fetchall():
            if int(r["id"]) in seen_ids:
                continue
            picked.append(r)
            seen_ids.add(int(r["id"]))
            if len(picked) >= limit:
                break

    conn.close()
    return picked


def _run_backfill_sync(
    limit: int,
    kind: str = "ghost_tab",
    folder: str = "",
    domain: str = "",
    item_ids: list[Any] | None = None,
) -> dict[str, Any]:
    ensure_thumb_dirs()
    cleanup_garbage_excerpts()
    rows = _select_backfill_rows(limit, kind=kind, folder=folder, domain=domain, item_ids=item_ids)

    hb = find_chromium_binary() or "none"
    with _BACKFILL_LOCK:
        _BACKFILL_STATE.update(
            {
                "running": bool(rows),
                "total": len(rows),
                "checked": 0,
                "thumbs_added": 0,
                "excerpts_added": 0,
                "started_at": int(time.time()),
                "finished_at": 0 if rows else int(time.time()),
                "headless_browser": hb,
            }
        )

    if not rows:
        return {"checked": 0, "thumbs_added": 0, "excerpts_added": 0, "headless_browser": hb}

    def work(row: Any) -> tuple[int, str, str, str]:
        fname, exc = fetch_thumb_and_excerpt(row["url"], allow_headless=True)
        return row["id"], fname, exc, row["excerpt"] or ""

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(work, row) for row in rows]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    item_id, fname, exc, old_exc = fut.result()
                    got_t, got_e = _persist_single_enrichment(item_id, fname, exc, old_exc)
                except Exception:
                    got_t, got_e = False, False
                with _BACKFILL_LOCK:
                    _BACKFILL_STATE["checked"] += 1
                    if got_t:
                        _BACKFILL_STATE["thumbs_added"] += 1
                    if got_e:
                        _BACKFILL_STATE["excerpts_added"] += 1
    finally:
        with _BACKFILL_LOCK:
            _BACKFILL_STATE["running"] = False
            _BACKFILL_STATE["finished_at"] = int(time.time())

    st = get_backfill_status()
    return {
        "checked": st["checked"],
        "thumbs_added": st["thumbs_added"],
        "excerpts_added": st["excerpts_added"],
        "headless_browser": st["headless_browser"],
    }


def backfill_ghost_thumbnails(
    limit: int = 250,
    async_run: bool = False,
    kind: str = "ghost_tab",
    folder: str = "",
    domain: str = "",
    item_ids: list[Any] | None = None,
) -> dict[str, Any]:
    """Fetches og:image / real screenshots + excerpts for Ghost-Tabs or Bookmarks (contextual first!)."""
    if async_run:
        with _BACKFILL_LOCK:
            if _BACKFILL_STATE["running"]:
                return {"started": False, **dict(_BACKFILL_STATE)}
            _BACKFILL_STATE["running"] = True
        t = threading.Thread(
            target=_run_backfill_sync,
            args=(limit, kind, folder, domain, item_ids),
            daemon=True,
        )
        t.start()
        return {"started": True, **get_backfill_status()}
    return _run_backfill_sync(limit, kind=kind, folder=folder, domain=domain, item_ids=item_ids)


if __name__ == "__main__":
    print(json.dumps(backfill_ghost_thumbnails(), indent=2, ensure_ascii=False))
