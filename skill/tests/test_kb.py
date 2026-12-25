#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kb.py 验收测试：用 subprocess 走真实 CLI。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

KB = Path(__file__).resolve().parent.parent / "scripts" / "kb.py"
PY = sys.executable


def run(root, *args, check=True, timeout=60):
    env = os.environ.copy()
    home = str(Path(root).parent / "_config_home")
    env["APPDATA"] = home
    env["XDG_CONFIG_HOME"] = home
    env["HOME"] = home
    env["USERPROFILE"] = home
    for key in ("SHARED_MEMORY_ROOT", "SHARED_MEMORY_SERVER", "SHARED_MEMORY_TOKEN",
                "SHARED_MEMORY_READ_TOKEN", "SHARED_MEMORY_AGENT", "SHARED_MEMORY_NO_GIT"):
        env.pop(key, None)
    cmd = [PY, str(KB), "--root", str(root)] + [str(a) for a in args]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            "command failed: %s\ncode=%s\nstdout=%s\nstderr=%s"
            % (" ".join(cmd), proc.returncode, proc.stdout, proc.stderr)
        )
    return proc


def run_no_root(root, *args, check=True, timeout=60):
    env = os.environ.copy()
    home = str(Path(root).parent / "_config_home")
    env["APPDATA"] = home
    env["XDG_CONFIG_HOME"] = home
    env["HOME"] = home
    env["USERPROFILE"] = home
    for key in ("SHARED_MEMORY_ROOT", "SHARED_MEMORY_SERVER", "SHARED_MEMORY_TOKEN",
                "SHARED_MEMORY_READ_TOKEN", "SHARED_MEMORY_AGENT", "SHARED_MEMORY_NO_GIT"):
        env.pop(key, None)
    cmd = [PY, str(KB)] + [str(a) for a in args]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            "command failed: %s\ncode=%s\nstdout=%s\nstderr=%s"
            % (" ".join(cmd), proc.returncode, proc.stdout, proc.stderr)
        )
    return proc


def write_remote_config(root):
    home = Path(root).parent / "_config_home"
    if os.name == "nt":
        cfg = home / "shared-memory" / "config.json"
    else:
        cfg = home / ".config" / "shared-memory" / "config.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        json.dumps({"server": "http://127.0.0.1:9", "token": "tok-1234567890123456"}),
        encoding="utf-8",
        newline="\n",
    )
    return cfg


def make_draft(root, name, title, key, body="## 症状\nOOM\n", project="demo", type="pitfall", verified_at=None):
    path = Path(root) / ".." / ("draft-%s.md" % name)
    path = path.resolve()
    path.write_text(
        "---\n"
        "title: %s\n"
        "project: %s\n"
        "type: %s\n"
        "key: %s\n"
        "tags: [demo, oom]\n"
        "verified_at: %s\n"
        "verified_by: tester\n"
        "---\n\n%s" % (title, project, type, key, verified_at or date.today().isoformat(), body),
        encoding="utf-8",
        newline="\n",
    )
    return path


class KbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "kb"
        run(self.root, "init", "--no-git")

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_layout(self):
        self.assertTrue((self.root / "index.json").exists())
        self.assertTrue((self.root / "taxonomy.md").exists())
        self.assertTrue((self.root / "entries").is_dir())
        self.assertTrue((self.root / "archive").is_dir())

    def test_upsert_and_search(self):
        draft = make_draft(self.root, "a", "H3 OOM 处置", "h3/oom")
        out = json.loads(run(self.root, "upsert", "--file", draft).stdout)
        self.assertEqual(out["key"], "h3/oom")
        self.assertTrue(out["taxonomy_added"])
        hit = run(self.root, "search", "--project", "demo", "--text", "OOM")
        self.assertIn("H3 OOM 处置", hit.stdout)
        got = run(self.root, "get", "--key", "h3/oom")
        self.assertIn("H3 OOM 处置", got.stdout)

    def test_replace_and_archive(self):
        d1 = make_draft(self.root, "1", "旧结论", "h3/oom")
        first = json.loads(run(self.root, "upsert", "--file", d1).stdout)["id"]
        d2 = make_draft(self.root, "2", "新结论", "h3/oom")
        second = json.loads(run(self.root, "upsert", "--file", d2).stdout)
        self.assertEqual(second["replaced"], [first])

        active = run(self.root, "search", "--project", "demo").stdout
        self.assertIn("新结论", active)
        self.assertNotIn("旧结论", active)

        old = run(self.root, "get", "--id", first).stdout
        self.assertIn("superseded", old)
        archived = list((self.root / "archive").rglob("%s.md" % first))
        self.assertEqual(len(archived), 1)

        index = json.loads((self.root / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["entries"][first]["status"], "superseded")
        self.assertEqual(index["entries"][first]["superseded_by"], second["id"])

    def test_dry_run_no_change(self):
        d = make_draft(self.root, "dry", "Dry", "demo/dry")
        before = (self.root / "index.json").read_text(encoding="utf-8")
        out = json.loads(run(self.root, "upsert", "--file", d, "--dry-run").stdout)
        after = (self.root / "index.json").read_text(encoding="utf-8")
        self.assertEqual(before, after)
        self.assertEqual(out["replaced"], [])

    def test_missing_field_exit_5(self):
        bad = Path(self.tmp.name) / "bad.md"
        bad.write_text("---\ntitle: x\n---\nbody\n", encoding="utf-8", newline="\n")
        proc = run(self.root, "upsert", "--file", bad, check=False)
        self.assertEqual(proc.returncode, 5)

    def test_not_initialized_exit_3(self):
        empty = Path(self.tmp.name) / "empty"
        proc = run(empty, "search", "--project", "demo", check=False)
        self.assertEqual(proc.returncode, 3)

    def test_chinese_key(self):
        d = make_draft(self.root, "cn", "中文主题", "dsh/插件开发")
        out = json.loads(run(self.root, "upsert", "--file", d).stdout)
        self.assertEqual(out["key"], "dsh/插件开发")
        tax = (self.root / "taxonomy.md").read_text(encoding="utf-8")
        self.assertIn("dsh/插件开发", tax)

    def test_concurrent_upsert(self):
        d = make_draft(self.root, "c", "并发", "demo/concurrent")
        cmd = [PY, str(KB), "--root", str(self.root), "upsert", "--file", str(d)]
        procs = [
            subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
            for _ in range(2)
        ]
        results = [p.communicate(timeout=60) for p in procs]
        self.assertTrue(all(p.returncode == 0 for p in procs), results)
        index = json.loads((self.root / "index.json").read_text(encoding="utf-8"))
        ids = list(index["entries"])
        self.assertEqual(len(ids), len(set(ids)))
        active = [e for e in index["entries"].values() if e.get("status") == "active"]
        self.assertEqual(len(active), 1)
        self.assertFalse((self.root / "_lock").exists())

    def test_short_key_not_hijacked(self):
        d1 = make_draft(self.root, "h1", "设计", "shared-memory/设计", project="dsh-ops")
        first = json.loads(run(self.root, "upsert", "--file", d1).stdout)["id"]
        d2 = make_draft(self.root, "h2", "安装", "shared-memory/安装", project="hermes")
        out = json.loads(run(self.root, "upsert", "--file", d2).stdout)
        self.assertEqual(out["key"], "shared-memory/安装")
        self.assertEqual(out["replaced"], [])
        # 原条目仍然 active，检索可见
        self.assertIn("设计", run(self.root, "search", "--project", "dsh-ops").stdout)
        self.assertIn("安装", run(self.root, "search", "--project", "hermes").stdout)
        old = run(self.root, "get", "--id", first).stdout
        self.assertIn("(active)", old)

    def test_cross_project_same_key_not_replaced(self):
        d1 = make_draft(self.root, "x1", "项目一", "demo/shared", project="p1")
        d2 = make_draft(self.root, "x2", "项目二", "demo/shared", project="p2")
        run(self.root, "upsert", "--file", d1)
        out = json.loads(run(self.root, "upsert", "--file", d2).stdout)
        self.assertEqual(out["replaced"], [])
        all_active = run(self.root, "search", "--limit", "10").stdout
        self.assertIn("项目一", all_active)
        self.assertIn("项目二", all_active)

    def test_init_git_flag_accepted(self):
        root = Path(self.tmp.name) / "kb-git"
        proc = run(root, "init", "--git", check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_index_rebuild_without_index(self):
        (self.root / "index.json").unlink()
        out = json.loads(run(self.root, "index", "--rebuild").stdout)
        self.assertEqual(out["entries"], 0)
        self.assertEqual(out["keys"], 0)

    def test_search_include_archived(self):
        d1 = make_draft(self.root, "ar1", "旧条", "demo/ar")
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "ar2", "新条", "demo/ar")
        run(self.root, "upsert", "--file", d2)
        self.assertNotIn("旧条", run(self.root, "search", "--key", "demo/ar").stdout)
        self.assertIn("旧条", run(self.root, "search", "--key", "demo/ar", "--include-archived").stdout)

    def test_get_includes_superseded_body(self):
        d1 = make_draft(self.root, "gb1", "旧条", "demo/gb", body="## 症状\n旧症状甲\n")
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "gb2", "新条", "demo/gb")
        second = json.loads(run(self.root, "upsert", "--file", d2).stdout)["id"]
        out = run(self.root, "get", "--id", second).stdout
        self.assertIn("旧条目正文", out)
        self.assertIn("旧症状甲", out)

    def test_suggest_key_warning(self):
        d1 = make_draft(self.root, "sk1", "完整主题", "demo/完整主题")
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "sk2", "近似主题", "demo/完整主题词")
        proc = run(self.root, "upsert", "--file", d2)
        self.assertIn("疑似拼错", proc.stderr)

    def test_body_section_warning(self):
        d = make_draft(self.root, "bs1", "缺小节", "demo/缺小节", body="## 症状\n只有症状\n")
        proc = run(self.root, "upsert", "--file", d)
        self.assertIn("缺少小节", proc.stderr)

    def test_init_does_not_override_default_root(self):
        root1 = Path(self.tmp.name) / "kb1"
        root2 = Path(self.tmp.name) / "kb2"
        run(root1, "init", "--no-git")
        proc = run(root2, "init", "--no-git")
        self.assertIn("未设为默认", proc.stderr)
        proc2 = run(root2, "init", "--no-git", "--set-default")
        self.assertIn("default root set", proc2.stdout)

    def test_strict_fails_on_inconsistent_index(self):
        draft = make_draft(self.root, "strict", "严格", "demo/strict")
        content = draft.read_text(encoding="utf-8")
        (self.root / "entries" / "exp-20261127-901.md").write_text(
            content, encoding="utf-8", newline="\n",
        )
        proc = run(self.root, "search", "--strict", check=False)
        self.assertEqual(proc.returncode, 7)

    def test_taxonomy_has_no_domain_section(self):
        text = (self.root / "taxonomy.md").read_text(encoding="utf-8")
        self.assertNotIn("## 域", text)

    def test_stats_reports_inconsistent_index(self):
        draft = make_draft(self.root, "st2", "统计", "demo/stat")
        content = draft.read_text(encoding="utf-8")
        (self.root / "entries" / "exp-20261127-902.md").write_text(
            content, encoding="utf-8", newline="\n",
        )
        out = json.loads(run(self.root, "stats").stdout)
        self.assertFalse(out["index_consistent"])

    def test_get_falls_back_to_disk(self):
        draft = make_draft(self.root, "fb", "磁盘条", "demo/fallback")
        content = draft.read_text(encoding="utf-8")
        (self.root / "entries" / "exp-20261127-903.md").write_text(
            content, encoding="utf-8", newline="\n",
        )
        proc = run(self.root, "get", "--id", "exp-20261127-903")
        self.assertIn("磁盘条", proc.stdout)
        self.assertIn("索引可能过期", proc.stderr)

    def test_versioned_key_not_flagged(self):
        d1 = make_draft(self.root, "vn1", "v3", "demo/v3验收")
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "vn2", "v4", "demo/v4验收")
        proc = run(self.root, "upsert", "--file", d2)
        self.assertNotIn("疑似拼错", proc.stderr)

    def test_compact(self):
        d1 = make_draft(self.root, "cm1", "旧", "demo/c")
        first = json.loads(run(self.root, "upsert", "--file", d1).stdout)["id"]
        d2 = make_draft(self.root, "cm2", "新", "demo/c")
        run(self.root, "upsert", "--file", d2)
        out = json.loads(run(self.root, "compact").stdout)
        self.assertGreaterEqual(out["moved"], 0)
        got = run(self.root, "get", "--id", first)
        self.assertIn("旧", got.stdout)

    def test_get_missing_file_exit_5(self):
        draft = make_draft(self.root, "mf", "缺文件条目", "demo/missing-file")
        eid = json.loads(run(self.root, "upsert", "--file", draft).stdout)["id"]
        (self.root / "entries" / ("%s.md" % eid)).unlink()
        proc = run(self.root, "get", "--id", eid, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("条目文件缺失", proc.stderr)

    def test_get_key_falls_back_to_disk(self):
        draft = make_draft(self.root, "kf", "按 key 磁盘回落", "demo/key-fallback")
        content = draft.read_text(encoding="utf-8")
        (self.root / "entries" / "exp-20261127-904.md").write_text(
            content, encoding="utf-8", newline="\n",
        )
        proc = run(self.root, "get", "--key", "demo/key-fallback")
        self.assertIn("(disk)", proc.stdout)
        self.assertIn("索引可能过期", proc.stderr)

    def test_tags_filter(self):
        draft = make_draft(self.root, "tg", "标签测试", "demo/tags")
        run(self.root, "upsert", "--file", draft)
        self.assertIn("标签测试", run(self.root, "search", "--tags", "demo").stdout)
        self.assertIn("标签测试", run(self.root, "search", "--tags", "demo,oom").stdout)
        self.assertNotIn("标签测试", run(self.root, "search", "--tags", " nope ").stdout)

    def test_get_rejects_glob_id(self):
        proc = run(self.root, "get", "--id", "*", check=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("非法 id", proc.stderr)

    def test_index_rebuild_uninitialized_exit_3(self):
        empty = Path(self.root).parent / "empty-kb"
        proc = run(empty, "index", "--rebuild", check=False)
        self.assertEqual(proc.returncode, 3)

    def test_duplicate_warning_on_stderr(self):
        d1 = make_draft(self.root, "d1", "重复一", "demo/dup")
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "d2", "重复二", "demo/dup")
        run(self.root, "upsert", "--file", d2, "--no-replace")
        proc = run(self.root, "get", "--key", "demo/dup")
        self.assertIn("duplicate-active", proc.stderr)
        self.assertNotIn("duplicate-active", proc.stdout)

    def test_upsert_bom_hint(self):
        draft = make_draft(self.root, "bom", "BOM", "demo/bom")
        content = draft.read_text(encoding="utf-8")
        draft.write_text("\ufeff" + content, encoding="utf-8", newline="\n")
        proc = run(self.root, "upsert", "--file", draft, check=False)
        self.assertEqual(proc.returncode, 5)
        self.assertIn("BOM", proc.stderr)

    def test_compact_rebuilds_missing_index(self):
        draft = make_draft(self.root, "ci", "索引缺失归档", "demo/ci")
        run(self.root, "upsert", "--file", draft)
        (self.root / "index.json").unlink()
        proc = run(self.root, "compact")
        self.assertEqual(proc.returncode, 0)
        self.assertTrue((self.root / "index.json").exists())

    def test_keys_includes_index_keys(self):
        draft = make_draft(self.root, "ik", "索引key", "demo/index-key")
        run(self.root, "upsert", "--file", draft)
        (self.root / "taxonomy.md").write_text(
            "# 主题词表\n\n## 主题键\n", encoding="utf-8", newline="\n",
        )
        self.assertIn("demo/index-key", run(self.root, "keys").stdout)

    def test_init_examples_idempotent(self):
        run(self.root, "init", "--examples")
        run(self.root, "init", "--examples")
        self.assertEqual(json.loads(run(self.root, "stats").stdout)["active"], 3)

    def test_stats_bytes_excludes_git(self):
        draft = make_draft(self.root, "by", "字节", "demo/bytes")
        run(self.root, "upsert", "--file", draft)
        before = json.loads(run(self.root, "stats").stdout)["bytes"]
        gitdir = self.root / ".git"
        gitdir.mkdir(exist_ok=True)
        (gitdir / "big.bin").write_bytes(b"x" * 200000)
        after = json.loads(run(self.root, "stats").stdout)["bytes"]
        self.assertEqual(before, after)

    def test_no_root_uses_remote(self):
        write_remote_config(self.root)
        proc = run_no_root(self.root, "search", check=False)
        self.assertEqual(proc.returncode, 6)

    def test_local_flag_ignores_remote(self):
        write_remote_config(self.root)
        proc = run_no_root(self.root, "--local", "search", check=False)
        self.assertEqual(proc.returncode, 3)

    def test_stats_new_this_month_only_active(self):
        last_month = (date.today().replace(day=1) - timedelta(days=1)).isoformat()
        d1 = make_draft(self.root, "nm1", "旧条", "demo/nm", verified_at=last_month)
        run(self.root, "upsert", "--file", d1)
        d2 = make_draft(self.root, "nm2", "新条", "demo/nm")
        run(self.root, "upsert", "--file", d2)
        out = json.loads(run(self.root, "stats").stdout)
        self.assertEqual(out["active"], 1)
        self.assertEqual(out["new_this_month"], 1)

    def test_search_total_is_match_count(self):
        for i in range(2):
            draft = make_draft(self.root, "tc%d" % i, "总数%d" % i, "demo/total%d" % i)
            run(self.root, "upsert", "--file", draft)
        out = json.loads(run(self.root, "search", "--limit", "1", "--json").stdout)
        self.assertEqual(out["total"], 2)
        self.assertEqual(len(out["entries"]), 1)

    def test_keys_dedupes_taxonomy(self):
        draft = make_draft(self.root, "kd", "去重", "demo/kd")
        run(self.root, "upsert", "--file", draft)
        (self.root / "taxonomy.md").write_text(
            "# 主题词表\n\n## 主题键\n\n- demo/kd\n- demo/kd\n",
            encoding="utf-8", newline="\n",
        )
        self.assertEqual(run(self.root, "keys").stdout.count("demo/kd"), 1)

    def test_types_lists_defaults_and_custom(self):
        proc = run(self.root, "types", "--json")
        data = json.loads(proc.stdout)
        for expected in ("pitfall", "decision", "command", "progress", "preference", "note"):
            self.assertIn(expected, data["types"])

    def test_custom_type_add_and_use(self):
        run(self.root, "types", "--add", "team-note", "--desc", "团队笔记")
        self.assertIn("team-note", json.loads(run(self.root, "types", "--json").stdout)["types"])
        draft = make_draft(self.root, "ct1", "自定义类型", "demo/ct",
                           body="## 内容\n\n自定义类型正文\n", type="team-note")
        run(self.root, "upsert", "--file", draft)
        data = json.loads(run(self.root, "search", "--type", "team-note", "--json").stdout)
        self.assertEqual(data["total"], 1)

    def test_unknown_type_rejected(self):
        draft = make_draft(self.root, "bad", "坏类型", "demo/bad", type="bogus")
        proc = run(self.root, "upsert", "--file", draft, check=False)
        self.assertEqual(proc.returncode, 5)
        self.assertIn("type 必须是", proc.stderr)

    def test_taxonomy_keeps_keys_in_keys_section(self):
        draft = make_draft(self.root, "ts1", "普通键", "demo/fresh-key")
        run(self.root, "upsert", "--file", draft)
        data = json.loads(run(self.root, "types", "--json").stdout)
        self.assertEqual(data["custom"], [])
        taxonomy = (self.root / "taxonomy.md").read_text(encoding="utf-8")
        self.assertIn("demo/fresh-key", taxonomy.split("## 类型")[0])
        self.assertNotIn("demo/fresh-key", taxonomy.split("## 类型")[1])

    def test_custom_type_and_new_key_coexist(self):
        run(self.root, "types", "--add", "team-note", "--desc", "团队笔记")
        draft = make_draft(self.root, "ts2", "普通键2", "demo/fresh-key2")
        run(self.root, "upsert", "--file", draft)
        data = json.loads(run(self.root, "types", "--json").stdout)
        self.assertIn("team-note", data["custom"])
        self.assertNotIn("demo/fresh-key2", data["custom"])
        taxonomy = (self.root / "taxonomy.md").read_text(encoding="utf-8")
        self.assertIn("demo/fresh-key2", taxonomy.split("## 类型")[0])

    def test_repair_moves_polluted_keys(self):
        (self.root / "taxonomy.md").write_text(
            "# 主题词表\n\n## 主题键\n\n## 类型\n"
            "- demo/old-key （2026-12-03 自动新增）\n- team-note: 笔记\n",
            encoding="utf-8", newline="\n",
        )
        data = json.loads(run(self.root, "types", "--json").stdout)
        self.assertIn("team-note", data["custom"])
        self.assertNotIn("demo/old-key", data["custom"])
        run(self.root, "types", "--repair")
        taxonomy = (self.root / "taxonomy.md").read_text(encoding="utf-8")
        self.assertIn("demo/old-key", taxonomy.split("## 类型")[0])
        self.assertNotIn("demo/old-key", taxonomy.split("## 类型")[1])

    def test_new_rejects_unknown_type(self):
        proc = run(self.root, "new", "--type", "bogus", check=False)
        self.assertEqual(proc.returncode, 5)
        self.assertIn("type 必须是", proc.stderr)

    def test_export_creates_wiki(self):
        draft = make_draft(self.root, "ex1", "导出条目", "demo/export")
        run(self.root, "upsert", "--file", draft)
        out = Path(self.root).parent / "wiki-out"
        run(self.root, "export", "--out", out)
        self.assertTrue((out / "README.md").exists())
        self.assertTrue((out / "index.md").exists())
        self.assertTrue((out / "projects" / "demo.md").exists())
        self.assertEqual(len(list((out / "entries").glob("*.md"))), 1)
        self.assertIn("导出条目", (out / "index.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
