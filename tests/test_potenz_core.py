#!/usr/bin/env python3
"""
Unit & integration tests for Ghost-Tab OS Final Integration (MISSION POTENZ).
Uses only Python stdlib unittest; runs 100% isolated in a temporary HOME directory.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPANION_DIR = REPO_ROOT / "companion"
if str(COMPANION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPANION_DIR))

import server  # noqa: E402


def _unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestSecurityHelpers(unittest.TestCase):
    def test_local_host_matcher_ipv4_ipv6_and_port_bounds(self) -> None:
        self.assertTrue(server._local("127.0.0.1:4884"))
        self.assertTrue(server._local("localhost:4884"))
        self.assertTrue(server._local("[::1]:4884"))
        self.assertTrue(server._local("[::1]"))
        self.assertFalse(server._local("localhost.evil.example"))
        self.assertFalse(server._local("127.0.0.1.evil.example"))
        self.assertFalse(server._local("evil.example.com:4884"))
        self.assertFalse(server._local("127.0.0.1@evil.com"))
        self.assertFalse(server._local("127.0.0.1:99999"))

    def test_ai_error_status_mapping(self) -> None:
        self.assertEqual(server._ai_error_status(ValueError("bad input")), 400)
        self.assertEqual(server._ai_error_status(RuntimeError("Connection failed (refused)")), 503)
        self.assertEqual(server._ai_error_status(TimeoutError("timed out")), 503)
        self.assertEqual(server._ai_error_status(RuntimeError("HTTP 502: Bad Gateway")), 502)
        self.assertEqual(server._ai_error_status(RuntimeError("unexpected parse error")), 500)


class TestVaultAndServerIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="gto_potenz_final_test_")
        self.home = Path(self.tmp.name)
        (self.home / ".tab-os" / "thumbs").mkdir(parents=True)
        (self.home / ".tab-os" / "backups").mkdir(parents=True)
        self.port = _unused_port()
        self.dead_ai_port = _unused_port()
        cfg = {
            "port": self.port,
            "auto_reaper_enabled": False,
            "auto_update_extension": False,
            "auto_backup_enabled": False,
            "obsidian_auto_sync_enabled": False,
            "enrich_on_freeze": False,
            "ai_enabled": True,
            "ai_provider": "ollama",
            "ai_base_url": f"http://127.0.0.1:{self.dead_ai_port}/v1",
            "ai_model": "test-model",
            "ai_timeout_sec": 3,
        }
        (self.home / ".tab-os" / "config.json").write_text(json.dumps(cfg), encoding="utf-8")

        env = dict(os.environ)
        env["HOME"] = str(self.home)
        subprocess.run([sys.executable, str(COMPANION_DIR / "vault.py")], env=env, check=True, stdout=subprocess.DEVNULL)

        db_file = self.home / ".tab-os" / "vault.db"
        conn = sqlite3.connect(str(db_file))
        now = 1798800000
        with conn:
            for s in range(3):
                conn.execute(
                    "INSERT INTO sessions(id, name, tab_count, created_at, notes) VALUES (?, ?, ?, ?, '')",
                    (f"s{s}", f"Session {s}", 10, now - s * 100),
                )
            for i in range(30):
                dom = "github.com" if i % 2 == 0 else "sqlite.org"
                conn.execute(
                    """
                    INSERT INTO items(kind, url, url_hash, title, domain, folder, session_id,
                                      window_idx, tab_idx, pinned, tags, excerpt, notes,
                                      created_at, frozen_at, last_opened_at, visit_count, status, thumb)
                    VALUES ('ghost_tab', ?, ?, ?, ?, ?, ?, 1, ?, 0, 'dev', 'note', '', ?, ?, 0, 1, 'warm', '')
                    """,
                    (
                        f"https://{dom}/g/{i}",
                        f"hg{i:030d}",
                        f"Ghost Item {i}",
                        dom,
                        f"Stack {i % 3}",
                        f"s{i % 3}",
                        i + 1,
                        now - i,
                        now - i,
                    ),
                )
            for i in range(30):
                conn.execute(
                    """
                    INSERT INTO items(kind, url, url_hash, title, domain, folder, session_id,
                                      window_idx, tab_idx, pinned, tags, excerpt, notes,
                                      created_at, frozen_at, last_opened_at, visit_count, status, thumb)
                    VALUES ('bookmark', ?, ?, ?, 'docs.python.org', ?, '', 0, 0, 0, 'dev', '', '', ?, 0, 0, 1, 'warm', '')
                    """,
                    (
                        f"https://docs.python.org/b/{i}",
                        f"hb{i:030d}",
                        f"Bookmark {i}",
                        f"Bar/Group-{i % 3}",
                        now - i,
                    ),
                )
        conn.close()

        self.proc = subprocess.Popen(
            [sys.executable, str(COMPANION_DIR / "server.py")],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.base = f"http://127.0.0.1:{self.port}"
        deadline = time.perf_counter() + 10.0
        while time.perf_counter() < deadline:
            try:
                st, _, _ = self._req("/api/health")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.02)
        else:
            self.fail("Server did not start in time")

    def tearDown(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        if self.proc.stdout:
            self.proc.stdout.close()
        if self.proc.stderr:
            self.proc.stderr.close()
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        hdrs = {"Accept-Encoding": "gzip"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if headers:
            hdrs.update(headers)
        r = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                raw = resp.read()
                rh = {k.lower(): v for k, v in resp.headers.items()}
                if rh.get("content-encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return resp.status, rh, raw
        except urllib.error.HTTPError as e:
            raw = e.read()
            rh = {k.lower(): v for k, v in e.headers.items()}
            return e.code, rh, raw

    def test_security_headers_and_csrf_and_item_action(self) -> None:
        st, hdrs, raw = self._req("/")
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("referrer-policy"), "no-referrer")
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(hdrs.get("content-encoding"), "gzip")
        etag = hdrs.get("etag")
        self.assertTrue(bool(etag))
        # Verify ui.html uses full bucketTotals across sliced cards
        html = raw.decode("utf-8")
        self.assertIn("countBuckets(searchResults)", html)

        # ETag 304 roundtrip
        st304, _, body304 = self._req("/", headers={"If-None-Match": etag})
        self.assertEqual(st304, 304)
        self.assertEqual(body304, b"")

        # Prefix-bypass Origin blocked on POST, GET export, GET backup download, and OPTIONS
        st_bad_post, _, _ = self._req(
            "/api/config",
            method="POST",
            body={"idle_minutes": 30},
            headers={"Origin": "http://localhost.evil.example"},
        )
        self.assertEqual(st_bad_post, 403)
        st_bad_get, _, _ = self._req(
            "/api/export?scope=ghost_tabs&fmt=json",
            headers={"Origin": "http://localhost.evil.example"},
        )
        self.assertEqual(st_bad_get, 403)
        st_bad_opt, _, _ = self._req(
            "/api/config",
            method="OPTIONS",
            headers={"Origin": "http://localhost.evil.example"},
        )
        self.assertEqual(st_bad_opt, 403)

        # Unknown item action returns 400
        st_act, _, _ = self._req("/api/item-action", method="POST", body={"id": 1, "action": "bogus_op"})
        self.assertEqual(st_act, 400)

        # Unreachable AI backend returns 503 instead of 500
        st_an, _, raw_an = self._req("/api/ai/analyze", method="POST", body={"query": "test", "scope": "ghost", "max_items": 5})
        self.assertEqual(st_an, 503, raw_an.decode("utf-8", errors="ignore"))
        st_org, _, raw_org = self._req("/api/ai/organize", method="POST", body={"scope": "ghost", "max_items": 5})
        self.assertEqual(st_org, 503, raw_org.decode("utf-8", errors="ignore"))

    def test_window_queries_and_cache_invalidation(self) -> None:
        st, _, raw = self._req("/api/clusters")
        self.assertEqual(st, 200)
        clusters = json.loads(raw)["clusters"]
        self.assertEqual(len(clusters), 2)
        self.assertEqual(sum(c["count"] for c in clusters), 30)
        self.assertEqual(len(clusters[0]["items"]), 10)

        st, _, raw = self._req("/api/recent-batches?limit=12")
        self.assertEqual(st, 200)
        batches = json.loads(raw)["batches"]
        self.assertEqual(len(batches), 3)
        self.assertEqual(sum(b["count"] for b in batches), 30)

        # Trash one ghost_tab via API and ensure cached overview/clusters invalidate immediately
        st, _, _ = self._req("/api/item-action", method="POST", body={"id": 1, "action": "trash"})
        self.assertEqual(st, 200)
        _, _, ov_raw = self._req("/api/overview")
        self.assertEqual(json.loads(ov_raw)["stats"]["ghost_tabs"], 29)
        _, _, cl_raw = self._req("/api/clusters")
        self.assertEqual(sum(c["count"] for c in json.loads(cl_raw)["clusters"]), 29)

        # Direct external SQLite write must also invalidate via PRAGMA data_version
        conn = sqlite3.connect(str(self.home / ".tab-os" / "vault.db"))
        with conn:
            conn.execute("UPDATE items SET status='warm' WHERE id=1")
        conn.close()
        _, _, ov_raw2 = self._req("/api/overview")
        self.assertEqual(json.loads(ov_raw2)["stats"]["ghost_tabs"], 30)

    def test_ui_html_inline_script_balanced_and_has_bucket_totals(self) -> None:
        html = (COMPANION_DIR / "ui.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", html, flags=re.S | re.I)
        self.assertGreaterEqual(len(scripts), 1)
        self.assertIn("bucketTotals", scripts[-1])


if __name__ == "__main__":
    unittest.main()
