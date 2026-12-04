#!/usr/bin/env python3
"""
Ghost-Tab OS CLI (`tabos`)
Usable interactively, from Raycast Script Commands, or directly by Hermes!
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import comet_bridge as cb
import vault


def main() -> None:
    parser = argparse.ArgumentParser(prog="tabos", description="Ghost-Tab OS — Zero-RAM Tab & Bookmark Vault for Comet")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stats", help="Show vault & Comet telemetry stats")
    sub.add_parser("open", help="Open the Spatial Tab Canvas in browser")
    sub.add_parser("live", help="List all currently open Comet tabs")

    p_search = sub.add_parser("search", help="Instant FTS5 search over ghost tabs & bookmarks")
    p_search.add_argument("query", nargs="*", help="Search query")
    p_search.add_argument("--kind", choices=["all", "ghost_tab", "bookmark", "archive"], default="all")
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--json", action="store_true", dest="as_json")
    p_search.add_argument("--open-first", action="store_true", help="Immediately open top match in Comet")

    sub.add_parser("snapshot", help="Non-destructive snapshot of all open Comet tabs")
    sub.add_parser("freeze-inactive", help="Freeze & close all Comet windows except Window 1")
    sub.add_parser("freeze-all", help="Freeze & close ALL Comet windows")

    p_fw = sub.add_parser("freeze-window", help="Freeze & close a specific Comet window")
    p_fw.add_argument("window_idx", type=int, default=1, nargs="?")
    p_fw.add_argument("--name", default="")

    p_thaw = sub.add_parser("thaw", help="Open a frozen item by ID in Comet")
    p_thaw.add_argument("id", type=int)
    p_thaw.add_argument("--new-window", action="store_true")

    p_swap = sub.add_parser("swap", help="Context-swap current Comet window with a saved session ID")
    p_swap.add_argument("session_id")
    p_swap.add_argument("--keep-current", action="store_true")

    p_imp = sub.add_parser("import-bookmarks", help="Migrate Comet Bookmarks JSON into Ghost-Tab OS vault")
    p_imp.add_argument("--path", default=str(cb.COMET_BOOKMARKS_PATH))

    sub.add_parser("slim-comet-bookmarks", help="Backup & shrink Comet's 163MB Bookmarks file to <2KB")
    sub.add_parser("rebuild-favicons", help="Fetch & rebuild all missing Comet bookmark favicons cleanly")
    sub.add_parser("serve", help="Run the local HTTP Companion server (127.0.0.1:4884)")
    sub.add_parser("mcp", help="Run the built-in MCP JSON-RPC stdio server for AI agents")
    sub.add_parser("native-host", help="Run as Chrome Native Messaging host (stdio)")
    p_obs = sub.add_parser("obsidian-sync", help="Export recent Ghost-Tabs to Obsidian Markdown digest")
    p_obs.add_argument("--days", type=int, default=14)
    p_inst = sub.add_parser("install-companion", help="Install autostart + Chrome Native Messaging (macOS/Win/Linux)")
    p_inst.add_argument("--extension-id", action="append", default=[])
    sub.add_parser("update", help="Check & apply Ghost-Tab OS update from GitHub Releases")
    sub.add_parser("update-extension", help="Download & verify latest Extension ZIP into ~/.tab-os/extension")
    sub.add_parser("version", help="Print Ghost-Tab OS version")

    p_reap = sub.add_parser("reaper", help="Toggle or run auto-reaper")
    p_reap.add_argument("action", choices=["on", "off", "tick", "status"])
    p_reap.add_argument("--minutes", type=int, default=None)
    p_reap.add_argument("--max-tabs", type=int, default=None)
    p_reap.add_argument("--max-ram", type=float, default=None)

    args = parser.parse_args()
    vault.init_db()

    if args.cmd == "stats":
        s = vault.get_stats()
        t = cb.get_comet_telemetry()
        cfg = vault.load_config()
        print(f"Comet:      {'aktiv' if t['running'] else 'aus'} | {t['procs']} Prozesse ({t['renderers']} Renderer) | {t['rss_gb']} GB RAM | {t['cpu_pct']}% CPU")
        print(f"Vault:      {s['ghost_tabs']} Ghost-Tabs | {s['bookmarks']:,} Bookmarks | {s['sessions_count']} Sessions | DB: {s['db_mb']} MB")
        print(
            f"AutoReaper: {'AN' if cfg.get('auto_reaper_enabled') else 'AUS'} "
            f"(Idle: {cfg.get('idle_minutes')} Min · Tab-Cap: {cfg.get('max_live_tabs', 15)} · RAM-Bremse: {cfg.get('max_comet_ram_gb', 6.5)} GB)"
        )
        return

    if args.cmd == "open":
        port = vault.load_config().get("port", 4884)
        subprocess.run(["open", f"http://127.0.0.1:{port}"], check=False)
        return

    if args.cmd == "live":
        tabs = cb.list_live_tabs()
        print(f"Offene Comet-Tabs: {len(tabs)}")
        for t in tabs:
            mark = "*" if t["active"] else " "
            print(f"  [W{t['window_idx']:02d}:T{t['tab_idx']:02d}]{mark} {t['title'][:65]}  ({t['domain']})")
        return

    if args.cmd == "search":
        q = " ".join(args.query)
        items, ms = vault.search_items(q, kind=args.kind, limit=args.limit)
        if args.as_json:
            print(json.dumps({"elapsed_ms": ms, "items": items}, ensure_ascii=False))
            return
        print(f"Treffer: {len(items)} in {ms} ms")
        for it in items:
            badge = "👻" if it["kind"] == "ghost_tab" else "🔖"
            print(f"  [{it['id']:>6d}] {badge} {it['title'][:65]}  |  {it['domain']}  ({it['folder'][:35]})")
        if args.open_first and items:
            cb.thaw_item(items[0]["id"])
            print(f"→ Geöffnet in Comet: {items[0]['url']}")
        return

    if args.cmd == "snapshot":
        res = cb.snapshot_all_live_tabs(close_after=False, keep_window_1=False)
        print(f"Snapshot gespeichert: {res['saved']} Tabs aus {res['windows']} Fenstern.")
        return

    if args.cmd == "freeze-inactive":
        res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=True)
        print(f"Eingefroren: {res['saved']} Tabs aus {res['closed_windows']} inaktiven Fenstern (Fenster 1 blieb offen).")
        return

    if args.cmd == "freeze-all":
        res = cb.snapshot_all_live_tabs(close_after=True, keep_window_1=False)
        print(f"Alle eingefroren: {res['saved']} Tabs aus {res['closed_windows']} Fenstern.")
        return

    if args.cmd == "freeze-window":
        res = cb.freeze_window(args.window_idx, name=args.name, close_after=True)
        print(f"Fenster {args.window_idx} eingefroren ({res['saved']} Tabs) → Session {res['session_id']}")
        return

    if args.cmd == "thaw":
        res = cb.thaw_item(args.id, new_window=args.new_window)
        print(json.dumps(res, ensure_ascii=False))
        return

    if args.cmd == "swap":
        res = cb.context_swap_session(args.session_id, freeze_current_window=not args.keep_current)
        print(json.dumps(res, ensure_ascii=False))
        return

    if args.cmd == "import-bookmarks":
        bkp = cb.backup_comet_bookmarks()
        res = vault.bulk_import_comet_bookmarks(Path(args.path))
        print(f"Backup: {bkp}")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if args.cmd == "slim-comet-bookmarks":
        res = cb.slim_comet_bookmarks(restart_comet=True)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if args.cmd == "rebuild-favicons":
        import rebuild_favicons
        res = rebuild_favicons.rebuild_comet_favicons(restart_comet=True)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if args.cmd == "serve":
        import server
        server.main()
        return

    if args.cmd == "mcp":
        import mcp_server
        mcp_server.serve_stdio()
        return

    if args.cmd == "native-host":
        import native_host
        native_host.main()
        return

    if args.cmd == "obsidian-sync":
        import obsidian_sync
        print(json.dumps(obsidian_sync.sync_ghost_tabs_to_obsidian(days=args.days), ensure_ascii=False, indent=2))
        return

    if args.cmd == "install-companion":
        import installer
        auto = installer.install_autostart()
        nm = installer.register_native_messaging(args.extension_id)
        print(json.dumps({"autostart": auto, "native_messaging": nm}, ensure_ascii=False, indent=2))
        return

    if args.cmd == "update":
        import installer
        print(json.dumps(installer.self_update_from_github(), ensure_ascii=False, indent=2))
        return

    if args.cmd == "update-extension":
        import installer
        print(json.dumps(installer.update_extension_from_github(), ensure_ascii=False, indent=2))
        return

    if args.cmd == "version":
        import installer
        print(installer.current_version())
        return

    if args.cmd == "reaper":
        cfg = vault.load_config()
        if args.action in ("on", "off"):
            cfg["auto_reaper_enabled"] = args.action == "on"
            if args.minutes:
                cfg["idle_minutes"] = args.minutes
            if args.max_tabs:
                cfg["max_live_tabs"] = args.max_tabs
            if args.max_ram:
                cfg["max_comet_ram_gb"] = args.max_ram
            vault.save_config(cfg)
            print(
                f"Auto-Reaper: {'AN' if cfg['auto_reaper_enabled'] else 'AUS'} "
                f"(Idle: {cfg['idle_minutes']}m · Tab-Cap: {cfg.get('max_live_tabs', 15)} · RAM: {cfg.get('max_comet_ram_gb', 6.5)} GB)"
            )
        elif args.action == "tick":
            print(json.dumps(cb.run_reaper_tick(), ensure_ascii=False))
        else:
            print(
                f"Auto-Reaper: {'AN' if cfg.get('auto_reaper_enabled') else 'AUS'} "
                f"(Idle: {cfg.get('idle_minutes')}m · Tab-Cap: {cfg.get('max_live_tabs', 15)} · RAM: {cfg.get('max_comet_ram_gb', 6.5)} GB)"
            )


if __name__ == "__main__":
    main()
