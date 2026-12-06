#!/usr/bin/env python3
"""Build the Firefox MV3 extension package from extension/ without duplicating source files.

Transforms extension/manifest.json into Firefox MV3:
  - Adds browser_specific_settings.gecko (addon id + strict_min_version 121.0)
  - Converts background.service_worker -> background.scripts
  - Converts side_panel -> sidebar_action
  - Strips Chromium-only permissions (sidePanel, tabGroups) and keys

Usage:
  python3 scripts/build_firefox.py --check
  python3 scripts/build_firefox.py --out-dir /path/to/extension-firefox
  python3 scripts/build_firefox.py --out-zip /path/to/ghost-tab-os-firefox-vX.Y.Z.zip
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_EXT = ROOT / "extension"

FIREFOX_ADDON_ID = "ghost-tab-os@lavornis.dev"
FIREFOX_MIN_VERSION = "121.0"
CHROMIUM_ONLY_PERMISSIONS = {"sidePanel", "tabGroups"}
EXCLUDED_NAMES = {".DS_Store", "__pycache__", "Thumbs.db"}


def transform_manifest(src_manifest: dict) -> dict:
    """Convert a Chromium MV3 manifest dict to a Firefox MV3 manifest dict."""
    mf = copy.deepcopy(src_manifest)

    mf["browser_specific_settings"] = {
        "gecko": {
            "id": FIREFOX_ADDON_ID,
            "strict_min_version": FIREFOX_MIN_VERSION,
        }
    }

    bg = mf.get("background")
    if isinstance(bg, dict) and bg.get("service_worker"):
        sw = bg["service_worker"]
        mf["background"] = {"scripts": [sw]}

    side_panel = mf.pop("side_panel", None)
    if isinstance(side_panel, dict) and side_panel.get("default_path"):
        clean_panel = side_panel["default_path"].split("?", 1)[0].split("#", 1)[0]
        action = mf.get("action") or {}
        mf["sidebar_action"] = {
            "default_panel": clean_panel,
            "default_title": action.get("default_title") or mf.get("name", "Ghost-Tab OS"),
            "default_icon": action.get("default_icon") or mf.get("icons", {}),
        }

    perms = mf.get("permissions")
    if isinstance(perms, list):
        mf["permissions"] = [p for p in perms if p not in CHROMIUM_ONLY_PERMISSIONS]

    opt_perms = mf.get("optional_permissions")
    if isinstance(opt_perms, list):
        mf["optional_permissions"] = [p for p in opt_perms if p not in CHROMIUM_ONLY_PERMISSIONS]

    mf.pop("minimum_chrome_version", None)
    mf.pop("key", None)

    war = mf.get("web_accessible_resources")
    if isinstance(war, list):
        for entry in war:
            if isinstance(entry, dict):
                entry.pop("use_dynamic_url", None)

    return mf


def validate_firefox_manifest(mf: dict, src_dir: Path = SRC_EXT) -> list[str]:
    """Return a list of schema/asset validation errors (empty when valid)."""
    errors: list[str] = []
    if mf.get("manifest_version") != 3:
        errors.append("manifest_version must be 3")

    gecko = mf.get("browser_specific_settings", {}).get("gecko", {})
    if gecko.get("id") != FIREFOX_ADDON_ID:
        errors.append(f"gecko.id mismatch: {gecko.get('id')!r}")
    if not gecko.get("strict_min_version"):
        errors.append("missing gecko.strict_min_version")

    bg = mf.get("background", {})
    if "service_worker" in bg:
        errors.append("background.service_worker must be removed for Firefox MV3")
    scripts = bg.get("scripts")
    if not isinstance(scripts, list) or not scripts:
        errors.append("background.scripts must be a non-empty list")
    else:
        for rel in scripts:
            if not (src_dir / rel).is_file():
                errors.append(f"missing background script: {rel}")

    if "side_panel" in mf:
        errors.append("side_panel key must be removed for Firefox")
    sa = mf.get("sidebar_action", {})
    panel = sa.get("default_panel")
    if not panel:
        errors.append("sidebar_action.default_panel is required")
    elif "?" in panel or "#" in panel:
        errors.append(f"sidebar_action.default_panel must not contain query/hash for Firefox: {panel}")
    elif not (src_dir / panel).is_file():
        errors.append(f"missing sidebar_action panel: {panel}")

    bad_perms = set(mf.get("permissions", [])) & CHROMIUM_ONLY_PERMISSIONS
    if bad_perms:
        errors.append(f"Chromium-only permissions remain: {sorted(bad_perms)}")

    return errors


def _iter_extension_files(src_dir: Path):
    """Yield (source_path, posix_rel_path) for every distributable asset in src_dir."""
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_NAMES and not d.startswith("."))
        for fname in sorted(files):
            if fname in EXCLUDED_NAMES or fname.startswith("."):
                continue
            fpath = Path(root) / fname
            rel = fpath.relative_to(src_dir).as_posix()
            yield fpath, rel


def build_firefox(out_dir: Path | None = None, out_zip: Path | None = None, src_dir: Path = SRC_EXT) -> dict:
    """Transform extension/ and emit unpacked dir and/or installable ZIP archive."""
    src_manifest = json.loads((src_dir / "manifest.json").read_text(encoding="utf-8"))
    ff_manifest = transform_manifest(src_manifest)
    errors = validate_firefox_manifest(ff_manifest, src_dir=src_dir)
    if errors:
        raise ValueError("Invalid Firefox manifest:\n  - " + "\n  - ".join(errors))

    manifest_bytes = (json.dumps(ff_manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if out_dir is not None:
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for fpath, rel in _iter_extension_files(src_dir):
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rel == "manifest.json":
                dest.write_bytes(manifest_bytes)
            else:
                shutil.copy2(fpath, dest)

    if out_zip is not None:
        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fpath, rel in _iter_extension_files(src_dir):
                if rel == "manifest.json":
                    zf.writestr(rel, manifest_bytes)
                else:
                    zf.write(fpath, arcname=rel)

    return ff_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Firefox MV3 extension package from extension/.")
    parser.add_argument("--out-dir", type=Path, help="Output directory for unpacked Firefox extension.")
    parser.add_argument("--out-zip", type=Path, help="Output .zip path (directly uploadable/loadable in Firefox).")
    parser.add_argument("--check", action="store_true", help="Validate transformed Firefox manifest without writing files.")
    args = parser.parse_args()

    try:
        mf = build_firefox(
            out_dir=None if args.check else args.out_dir,
            out_zip=None if args.check else args.out_zip,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(
        f"Firefox MV3 OK: v{mf.get('version')} | id={mf['browser_specific_settings']['gecko']['id']}"
        f" | perms={len(mf.get('permissions', []))}"
    )
    if args.out_dir and not args.check:
        print(f"  dir -> {args.out_dir}")
    if args.out_zip and not args.check:
        print(f"  zip -> {args.out_zip} ({args.out_zip.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
