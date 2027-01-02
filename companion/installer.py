#!/usr/bin/env python3
"""
Ghost-Tab OS — Cross-Platform Installer, Native Messaging Registrar & GitHub Auto-Updater
Supports macOS (LaunchAgent), Windows (Registry Run + HKCU NativeMessagingHosts), and Linux (systemd --user).
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATA_DIR = Path.home() / ".tab-os"
EXT_DIR = DATA_DIR / "extension"
DEFAULT_GITHUB_REPO = "lavornis/ghost-tab-os"
NATIVE_HOST_NAME = "com.ghosttab.companion"
FIREFOX_ADDON_ID = "ghost-tab-os@lavornis.dev"


def current_version() -> str:
    for p in (HERE.parent / "VERSION", HERE / "VERSION"):
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    return "1.1.0"


def _parse_semver(v: str) -> tuple[int, ...]:
    nums = []
    for part in v.lstrip("v").split("."):
        try:
            nums.append(int("".join(ch for ch in part if ch.isdigit()) or "0"))
        except ValueError:
            nums.append(0)
    return tuple(nums)


def check_github_update(repo: str = DEFAULT_GITHUB_REPO, timeout: float = 4.0) -> dict[str, Any]:
    """Queries GitHub Releases API for the latest Ghost-Tab OS release."""
    import urllib.request
    cur = current_version()
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"Ghost-Tab-OS/{cur}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        latest = str(data.get("tag_name") or "").lstrip("v")
        has_update = bool(latest) and _parse_semver(latest) > _parse_semver(cur)
        assets = [
            {"name": a.get("name"), "url": a.get("browser_download_url"), "size": a.get("size")}
            for a in (data.get("assets") or [])
        ]
        return {
            "ok": True,
            "repo": repo,
            "current": cur,
            "latest": latest or cur,
            "update_available": has_update,
            "release_url": data.get("html_url") or f"https://github.com/{repo}/releases",
            "notes": (data.get("body") or "")[:600],
            "assets": assets,
        }
    except Exception as exc:
        return {
            "ok": False,
            "repo": repo,
            "current": cur,
            "latest": cur,
            "update_available": False,
            "error": str(exc),
        }


def _platform_asset_keyword() -> str:
    import platform
    sys_name = platform.system().lower()
    mach = platform.machine().lower()
    if sys_name == "darwin":
        return "macos-arm64" if "arm" in mach or "aarch64" in mach else "macos-x64"
    if sys_name == "windows":
        return "windows-x64.exe"
    return "linux-arm64" if "aarch64" in mach or "arm" in mach else "linux-x64"


def extension_disk_info(ext_dir: Path = EXT_DIR) -> dict[str, Any]:
    """
    Returns version and lightweight content fingerprint of the unpacked extension
    living in ~/.tab-os/extension/ so the browser extension can detect disk updates
    and trigger chrome.runtime.reload() automatically.
    """
    import hashlib
    man_path = ext_dir / "manifest.json"
    if not man_path.exists():
        return {"installed": False, "dir": str(ext_dir), "version": "", "fingerprint": ""}
    try:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        ver = str(man.get("version") or "").strip()
    except Exception:
        ver = ""
    h = hashlib.sha256()
    for p in sorted(ext_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".json", ".js", ".html", ".css"):
            rel = p.relative_to(ext_dir).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(b"\x00")
            h.update(p.read_bytes())
    digest = h.hexdigest()[:16]
    return {
        "installed": True,
        "dir": str(ext_dir),
        "version": ver,
        "fingerprint": f"{ver}:{digest}" if ver else digest,
    }


def _sync_dir_in_place(src_dir: Path, dst_dir: Path) -> int:
    """Copies files from src_dir into dst_dir in-place without deleting dst_dir itself."""
    import shutil
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    src_rels: set[Path] = set()
    for p in src_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(src_dir)
        src_rels.add(rel)
        target = dst_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        shutil.copy2(p, tmp)
        tmp.replace(target)
        copied += 1
    # Clean stale files removed in newer extension version
    for existing in list(dst_dir.rglob("*")):
        if existing.is_file() and existing.relative_to(dst_dir) not in src_rels:
            try:
                existing.unlink()
            except OSError:
                pass
    return copied


def update_extension_from_github(
    repo: str = DEFAULT_GITHUB_REPO,
    force: bool = False,
    release_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Downloads the latest ghost-tab-os-extension-*.zip from GitHub Releases,
    verifies SHA256 against SHA256SUMS.txt, prevents Zip-Slip traversal, and
    updates ~/.tab-os/extension/ in-place so Comet/Chrome can auto-reload it.
    """
    import hashlib
    import shutil
    import tempfile
    import urllib.request
    import zipfile
    info = release_info or check_github_update(repo=repo, timeout=8.0)
    disk = extension_disk_info(EXT_DIR)
    latest = str(info.get("latest") or "").lstrip("v")

    if not info.get("ok"):
        return {"ok": False, "updated": False, "error": info.get("error", "GitHub check failed"), "disk": disk}

    if not force and disk["installed"] and disk["version"] and latest:
        if _parse_semver(latest) <= _parse_semver(disk["version"]):
            return {"ok": True, "updated": False, "message": f"Extension bereits aktuell (v{disk['version']})", "disk": disk}

    ext_asset = next(
        (a for a in info.get("assets", []) if "extension" in (a.get("name") or "").lower() and (a.get("name") or "").lower().endswith(".zip")),
        None,
    )
    if not ext_asset:
        return {"ok": False, "updated": False, "error": "Kein Extension-ZIP im Release gefunden", "disk": disk}

    asset_url = str(ext_asset.get("url") or "")
    if not asset_url.startswith("https://"):
        return {"ok": False, "updated": False, "error": "Unsichere Asset-URL abgelehnt", "disk": disk}

    sums_asset = next((a for a in info.get("assets", []) if "SHA256SUMS" in (a.get("name") or "")), None)

    with tempfile.TemporaryDirectory(prefix="gtos-ext-") as tmpdir:
        tmp_root = Path(tmpdir)
        zip_path = tmp_root / "extension.zip"
        urllib.request.urlretrieve(asset_url, zip_path)

        if sums_asset and str(sums_asset.get("url") or "").startswith("https://"):
            sums_txt = urllib.request.urlopen(sums_asset["url"], timeout=8).read().decode("utf-8", errors="ignore")
            actual = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            expected = ""
            for line in sums_txt.splitlines():
                if ext_asset["name"] in line:
                    expected = line.split()[0].strip()
                    break
            if expected and actual.lower() != expected.lower():
                return {"ok": False, "updated": False, "error": "SHA256-Prüfsumme des Extension-ZIPs ungültig!"}

        stage = tmp_root / "stage"
        stage.mkdir()
        stage_resolved = stage.resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                dest = (stage / member.filename).resolve()
                if stage_resolved not in dest.parents:
                    return {"ok": False, "updated": False, "error": f"Zip-Slip blockiert: {member.filename}"}
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_m, dest.open("wb") as dst_m:
                    shutil.copyfileobj(src_m, dst_m)

        # Support ZIPs with either root manifest.json or single top-level extension/ folder
        src_ext = stage
        if not (src_ext / "manifest.json").exists():
            nested = [p.parent for p in stage.rglob("manifest.json")]
            if not nested:
                return {"ok": False, "updated": False, "error": "manifest.json im Extension-ZIP fehlt"}
            src_ext = nested[0]

        copied = _sync_dir_in_place(src_ext, EXT_DIR)

    new_disk = extension_disk_info(EXT_DIR)
    return {
        "ok": True,
        "updated": True,
        "from": disk["version"] or "none",
        "to": new_disk["version"] or latest,
        "files": copied,
        "disk": new_disk,
    }


def self_update_from_github(repo: str = DEFAULT_GITHUB_REPO) -> dict[str, Any]:
    """
    Auto-updater:
    - Always updates ~/.tab-os/extension/ when a newer GitHub Release extension ZIP exists (SHA256 verified).
    - If running inside a Git checkout: runs `git pull --ff-only` and syncs ~/.tab-os/extension/.
    - If running as a standalone frozen binary: downloads latest OS binary from GitHub Releases,
      verifies SHA256 against SHA256SUMS.txt, and replaces the binary atomically.
    """
    import hashlib
    import subprocess
    import urllib.request
    info = check_github_update(repo=repo, timeout=8.0)

    # Case 1: Frozen standalone binary (PyInstaller)
    if getattr(sys, "frozen", False):
        ext_res = update_extension_from_github(repo=repo, release_info=info)
        if not info.get("update_available"):
            return {"ok": True, "updated": bool(ext_res.get("updated")), "message": f"Companion aktuell (v{info['current']})", "extension": ext_res}
        kw = _platform_asset_keyword()
        asset = next((a for a in info.get("assets", []) if kw in (a.get("name") or "")), None)
        if not asset:
            return {"ok": False, "error": f"Kein Binary-Asset für {kw} im Release gefunden", "extension": ext_res}
        sums_asset = next((a for a in info.get("assets", []) if "SHA256SUMS" in (a.get("name") or "")), None)

        target_bin = Path(sys.executable)
        tmp_bin = target_bin.with_suffix(".new")
        urllib.request.urlretrieve(asset["url"], tmp_bin)

        if sums_asset:
            sums_txt = urllib.request.urlopen(sums_asset["url"], timeout=8).read().decode("utf-8", errors="ignore")
            actual = hashlib.sha256(tmp_bin.read_bytes()).hexdigest()
            expected = ""
            for line in sums_txt.splitlines():
                if asset["name"] in line:
                    expected = line.split()[0].strip()
                    break
            if expected and actual.lower() != expected.lower():
                tmp_bin.unlink(missing_ok=True)
                return {"ok": False, "error": "SHA256-Prüfsumme stimmt nicht überein — Update abgebrochen!"}

        tmp_bin.chmod(tmp_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        backup = target_bin.with_suffix(".old")
        if backup.exists():
            backup.unlink(missing_ok=True)
        target_bin.replace(backup)
        tmp_bin.replace(target_bin)
        return {"ok": True, "updated": True, "from": info["current"], "to": info["latest"], "extension": ext_res}

    # Case 2: Source / Git checkout
    git_dir = HERE.parent / ".git"
    if git_dir.exists():
        res = subprocess.run(["git", "-C", str(HERE.parent), "pull", "--ff-only"], capture_output=True, text=True)
        local_ext = HERE.parent / "extension"
        ext_copied = _sync_dir_in_place(local_ext, EXT_DIR) if local_ext.exists() else 0
        return {
            "ok": res.returncode == 0,
            "mode": "git",
            "stdout": res.stdout.strip(),
            "stderr": res.stderr.strip(),
            "version": current_version(),
            "extension_files_synced": ext_copied,
            "extension": extension_disk_info(EXT_DIR),
        }

    # Case 3: Deployed standalone Python scripts (~/.tab-os/app/) — update extension ZIP from GitHub Releases
    ext_res = update_extension_from_github(repo=repo, release_info=info)
    return {**info, "extension": ext_res}


def register_native_messaging(extension_ids: list[str] | None = None) -> list[str]:
    """
    Registers Chrome Native Messaging manifest for Chrome, Comet, Brave, Edge, and Chromium
    on macOS, Windows, and Linux.
    """
    import platform
    sys_name = platform.system().lower()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if getattr(sys, "frozen", False):
        host_path = str(Path(sys.executable).resolve())
    else:
        # Small wrapper script invoking native_host.py
        if sys_name == "windows":
            wrapper = DATA_DIR / "ghost-tab-native-host.bat"
            wrapper.write_text(f'@echo off\r\n"{sys.executable}" "{HERE / "native_host.py"}" %*\r\n', encoding="utf-8")
        else:
            wrapper = DATA_DIR / "ghost-tab-native-host.sh"
            wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HERE / "native_host.py"}" "$@"\n', encoding="utf-8")
            wrapper.chmod(0o755)
        host_path = str(wrapper)

    allowed = [f"chrome-extension://{eid}/" for eid in (extension_ids or []) if eid]
    if not allowed:
        # Wildcard placeholder note — user adds their unpacked or Web Store extension ID
        allowed = ["chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/"]

    manifest = {
        "name": NATIVE_HOST_NAME,
        "description": "Ghost-Tab OS Companion Native Messaging Host",
        "path": host_path,
        "type": "stdio",
        "allowed_origins": allowed,
    }
    manifest_json = json.dumps(manifest, indent=2)

    firefox_manifest = {
        "name": NATIVE_HOST_NAME,
        "description": "Ghost-Tab OS Companion Native Messaging Host",
        "path": host_path,
        "type": "stdio",
        "allowed_extensions": [FIREFOX_ADDON_ID],
    }
    firefox_manifest_json = json.dumps(firefox_manifest, indent=2)
    written: list[str] = []

    def _write_targets(targets: list[tuple[Path, bool]], payload: str) -> None:
        for d, force in targets:
            if force or d.parent.exists():
                d.mkdir(parents=True, exist_ok=True)
                f = d / f"{NATIVE_HOST_NAME}.json"
                f.write_text(payload, encoding="utf-8")
                written.append(str(f))

    if sys_name == "darwin":
        app_support = Path.home() / "Library/Application Support"
        chromium_targets = [
            (app_support / "Google/Chrome/NativeMessagingHosts", False),
            (app_support / "Comet/NativeMessagingHosts", False),
            (app_support / "BraveSoftware/Brave-Browser/NativeMessagingHosts", False),
            (app_support / "Microsoft Edge/NativeMessagingHosts", False),
        ]
        ff_present = (app_support / "Firefox").exists() or Path("/Applications/Firefox.app").exists()
        firefox_targets = [
            (app_support / "Mozilla/NativeMessagingHosts", ff_present),
            (app_support / "LibreWolf/NativeMessagingHosts", False),
        ]
        _write_targets(chromium_targets, manifest_json)
        _write_targets(firefox_targets, firefox_manifest_json)

    elif sys_name == "linux":
        chromium_targets = [
            (Path.home() / ".config/google-chrome/NativeMessagingHosts", False),
            (Path.home() / ".config/chromium/NativeMessagingHosts", False),
            (Path.home() / ".config/BraveSoftware/Brave-Browser/NativeMessagingHosts", False),
            (Path.home() / ".config/microsoft-edge/NativeMessagingHosts", False),
        ]
        firefox_targets = [
            (Path.home() / ".mozilla/native-messaging-hosts", (Path.home() / ".mozilla").exists()),
            (Path.home() / ".var/app/org.mozilla.firefox/.mozilla/native-messaging-hosts", False),
        ]
        _write_targets(chromium_targets, manifest_json)
        _write_targets(firefox_targets, firefox_manifest_json)

    elif sys_name == "windows":
        manifest_file = DATA_DIR / f"{NATIVE_HOST_NAME}.json"
        manifest_file.write_text(manifest_json, encoding="utf-8")
        firefox_manifest_file = DATA_DIR / f"{NATIVE_HOST_NAME}.firefox.json"
        firefox_manifest_file.write_text(firefox_manifest_json, encoding="utf-8")
        try:
            import winreg  # type: ignore

            reg_entries = [
                (rf"Software\Google\Chrome\NativeMessagingHosts\{NATIVE_HOST_NAME}", manifest_file),
                (rf"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\{NATIVE_HOST_NAME}", manifest_file),
                (rf"Software\Microsoft\Edge\NativeMessagingHosts\{NATIVE_HOST_NAME}", manifest_file),
                (rf"Software\Mozilla\NativeMessagingHosts\{NATIVE_HOST_NAME}", firefox_manifest_file),
            ]
            for reg_path, target_file in reg_entries:
                key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path)
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(target_file))
                winreg.CloseKey(key)
                written.append(f"HKCU\\{reg_path}")
        except Exception:
            written.append(str(manifest_file))
            written.append(str(firefox_manifest_file))

    return written


def install_autostart() -> dict[str, Any]:
    """Installs background autostart service cleanly on macOS, Windows, or Linux."""
    import platform
    import subprocess
    sys_name = platform.system().lower()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if getattr(sys, "frozen", False):
        cmd = [str(Path(sys.executable).resolve()), "serve"]
    else:
        cmd = [sys.executable, str(HERE / "server.py")]

    if sys_name == "darwin":
        plist = Path.home() / "Library/LaunchAgents/com.ghosttab.companion.plist"
        plist.parent.mkdir(parents=True, exist_ok=True)
        args_xml = "\n".join(f"        <string>{a}</string>" for a in cmd)
        plist.write_text(
            f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.ghosttab.companion</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>{DATA_DIR / "server.log"}</string>
    <key>StandardErrorPath</key><string>{DATA_DIR / "server.err.log"}</string>
</dict>
</plist>
""",
            encoding="utf-8",
        )
        return {"ok": True, "os": "macOS", "service": str(plist)}

    if sys_name == "linux":
        unit = Path.home() / ".config/systemd/user/ghost-tab-os.service"
        unit.parent.mkdir(parents=True, exist_ok=True)
        exec_str = " ".join(f'"{a}"' for a in cmd)
        unit.write_text(
            f"""[Unit]
Description=Ghost-Tab OS Companion Server
After=network.target

[Service]
ExecStart={exec_str}
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
""",
            encoding="utf-8",
        )
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "--user", "enable", "--now", "ghost-tab-os.service"], check=False)
        return {"ok": True, "os": "Linux", "service": str(unit)}

    if sys_name == "windows":
        try:
            import winreg  # type: ignore

            exec_str = " ".join(f'"{a}"' for a in cmd)
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key, "GhostTabOS", 0, winreg.REG_SZ, exec_str)
            winreg.CloseKey(key)
            return {"ok": True, "os": "Windows", "service": "HKCU\\...\\Run\\GhostTabOS"}
        except Exception as exc:
            return {"ok": False, "os": "Windows", "error": str(exc)}

    return {"ok": False, "error": f"Unsupported OS: {sys_name}"}
