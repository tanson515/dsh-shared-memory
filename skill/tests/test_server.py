#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kb_server.py 集成测试：真实起服务、真发 HTTP。"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
KB = HERE.parent / "scripts" / "kb.py"
SERVER = HERE.parent / "scripts" / "kb_server.py"
PY = sys.executable
WRITE_TOKEN = "write-token-0123456789"
READ_TOKEN = "read-token-0123456789"


def call(base, method, path, token, payload=None):
    headers = {"Authorization": "Bearer " + token}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "kb"
        env = os.environ.copy()
        cfg_home = str(Path(cls.tmp.name) / "config_home")
        env["APPDATA"] = cfg_home
        env["XDG_CONFIG_HOME"] = cfg_home
        env["HOME"] = cfg_home
        env["USERPROFILE"] = cfg_home
        for key in ("SHARED_MEMORY_ROOT", "SHARED_MEMORY_SERVER", "SHARED_MEMORY_TOKEN",
                    "SHARED_MEMORY_READ_TOKEN", "SHARED_MEMORY_AGENT", "SHARED_MEMORY_NO_GIT"):
            env.pop(key, None)
        subprocess.run(
            [PY, str(KB), "--root", str(cls.root), "init", "--no-git", "--examples"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=env,
        )
        cls.proc = subprocess.Popen(
            [PY, str(SERVER), "--root", str(cls.root), "--host", "127.0.0.1",
             "--port", "0", "--token", WRITE_TOKEN, "--read-token", READ_TOKEN],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        line = cls.proc.stdout.readline().strip()
        if not line.startswith("listening:"):
            err = cls.proc.stderr.read()
            raise RuntimeError("server failed: %r %s" % (line, err))
        cls.base = line.split("listening:", 1)[1].strip()
        for _ in range(50):
            try:
                urllib.request.urlopen(cls.base + "/health", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.tmp.cleanup()

    def test_health(self):
        with urllib.request.urlopen(self.base + "/health", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])

    def test_read_token_can_search(self):
        code, data = call(self.base, "GET", "/search?limit=5", READ_TOKEN)
        self.assertEqual(code, 200)
        self.assertGreaterEqual(data["total"], 3)

    def test_read_token_cannot_write(self):
        draft = "---\ntitle: x\nproject: demo\ntype: pitfall\nkey: demo/x\nverified_at: 2026-11-27\nverified_by: test\n---\n\n## 症状\nx\n"
        code, data = call(self.base, "POST", "/upsert", READ_TOKEN, {"content": draft})
        self.assertEqual(code, 403)

    def test_write_token_upsert_and_search(self):
        draft = "---\ntitle: 服务端写入\nproject: demo\ntype: command\nkey: demo/server\nverified_at: 2026-11-27\nverified_by: test\n---\n\n## 场景\n测试\n"
        code, data = call(self.base, "POST", "/upsert", WRITE_TOKEN, {"content": draft})
        self.assertEqual(code, 200)
        self.assertIn("id", data)
        code, found = call(self.base, "GET", "/search?project=demo", READ_TOKEN)
        self.assertEqual(code, 200)
        self.assertTrue(any(e["title"] == "服务端写入" for e in found["entries"]))

    def test_types_route(self):
        status, data = call(self.base, "GET", "/types", READ_TOKEN)
        self.assertEqual(status, 200)
        for name in ("pitfall", "decision", "command", "progress", "preference", "note"):
            self.assertIn(name, data["types"])

    def test_health_hides_root(self):
        with urllib.request.urlopen(self.base + "/health", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertNotIn("root", data)

    def test_connect_returns_root(self):
        env = os.environ.copy()
        cfg_home = str(Path(self.tmp.name) / "config_home_connect2")
        env["APPDATA"] = cfg_home
        env["XDG_CONFIG_HOME"] = cfg_home
        env["HOME"] = cfg_home
        env["USERPROFILE"] = cfg_home
        for key in ("SHARED_MEMORY_ROOT", "SHARED_MEMORY_SERVER", "SHARED_MEMORY_TOKEN",
                    "SHARED_MEMORY_READ_TOKEN", "SHARED_MEMORY_AGENT", "SHARED_MEMORY_NO_GIT"):
            env.pop(key, None)
        proc = subprocess.run(
            [PY, str(KB), "connect", "--server", self.base, "--token", WRITE_TOKEN],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["root"], str(self.root))

    def test_remote_search_includes_consistency(self):
        code, data = call(self.base, "GET", "/search?limit=5", WRITE_TOKEN)
        self.assertEqual(code, 200)
        self.assertIn("index_consistent", data)

    def test_remote_dry_run_does_not_write(self):
        before = call(self.base, "GET", "/stats", WRITE_TOKEN)[1]["active"]
        draft = "---\ntitle: dry-run 不写\nproject: demo\ntype: pitfall\nkey: demo/dry\nverified_at: 2026-11-27\nverified_by: test\n---\n\n## 症状\nx\n"
        code, data = call(self.base, "POST", "/upsert", WRITE_TOKEN, {"content": draft, "dry_run": True})
        self.assertEqual(code, 200)
        self.assertIn("id", data)
        after = call(self.base, "GET", "/stats", WRITE_TOKEN)[1]["active"]
        self.assertEqual(before, after)

    def test_remote_no_replace_keeps_both(self):
        d1 = "---\ntitle: 旧条不打\nproject: demo\ntype: pitfall\nkey: demo/nr\nverified_at: 2026-11-27\nverified_by: test\n---\n\n## 症状\nx\n"
        code, first = call(self.base, "POST", "/upsert", WRITE_TOKEN, {"content": d1})
        self.assertEqual(code, 200)
        d2 = d1.replace("旧条不打", "新条不打")
        code, second = call(self.base, "POST", "/upsert", WRITE_TOKEN, {"content": d2, "no_replace": True})
        self.assertEqual(code, 200)
        self.assertEqual(second["replaced"], [])
        code, found = call(self.base, "GET", "/search?key=demo/nr", WRITE_TOKEN)
        ids = [e["id"] for e in found["entries"]]
        self.assertIn(first["id"], ids)
        self.assertIn(second["id"], ids)

    def test_remote_strict_returns_409(self):
        extra = self.root / "entries" / "exp-20261127-997.md"
        extra.write_text(
            "---\ntitle: 外部投放\nproject: demo\ntype: pitfall\nkey: demo/extra\nverified_at: 2026-11-27\nverified_by: test\n---\n\n## 症状\nx\n",
            encoding="utf-8", newline="\n",
        )
        try:
            code, _ = call(self.base, "GET", "/search?strict=1", WRITE_TOKEN)
            self.assertEqual(code, 409)
            code, _ = call(self.base, "GET", "/stats?strict=1", WRITE_TOKEN)
            self.assertEqual(code, 409)
        finally:
            extra.unlink()

    def test_remote_legacy_ok(self):
        code, data = call(self.base, "GET", "/search?legacy=1&text=shared", WRITE_TOKEN)
        self.assertEqual(code, 200)

    def test_bad_token_connect_rejected(self):
        env = os.environ.copy()
        cfg_home = str(Path(self.tmp.name) / "config_home_connect")
        env["APPDATA"] = cfg_home
        env["XDG_CONFIG_HOME"] = cfg_home
        env["HOME"] = cfg_home
        env["USERPROFILE"] = cfg_home
        for key in ("SHARED_MEMORY_ROOT", "SHARED_MEMORY_SERVER", "SHARED_MEMORY_TOKEN",
                    "SHARED_MEMORY_READ_TOKEN", "SHARED_MEMORY_AGENT", "SHARED_MEMORY_NO_GIT"):
            env.pop(key, None)
        proc = subprocess.run(
            [PY, str(KB), "connect", "--server", self.base, "--token", "wrong-token-0123456789"],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
        self.assertEqual(proc.returncode, 5)
        self.assertIn("token", proc.stderr)

    def test_no_token_rejected(self):
        code, _ = call(self.base, "GET", "/search", "")
        self.assertEqual(code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
