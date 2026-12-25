#!/usr/bin/env python3
"""Install / sync the shared-memory skill across local, non-excluded agents.

What it does (default is dry-run; pass --apply to write):
  1. Copies this skill directory to each supported agent's skill location.
  2. Adds / updates a marked rule block in each agent's global instruction file
     telling the agent to check shared memory at the start of work, look up
     pitfalls on errors, and write an entry after fixing / deciding.

Supported targets: dsh, opencode, hermes, antigravity, codex, agents (generic
agentskills directory).  Claude / Anthropic / ~/.claude are EXPLICITLY EXCLUDED
per LICENSE Section 2 (MITNC-1.0) and are never written to.

Usage:
  python install_agents.py --dry-run
  python install_agents.py --apply
  python install_agents.py --apply --only dsh,opencode
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

BEGIN = "<!-- shared-memory:begin -->"
END = "<!-- shared-memory:end -->"

# Names refused on the command line and path fragments refused on disk.
EXCLUDED_NAMES = {"claude", "claude-code", "claudecode", "anthropic"}
EXCLUDED_PARTS = {".claude", "claude", "claude-code", "anthropic"}

IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.pyc", ".git", ".backup*", "*.lock", "*.bak*"
)


def skill_source() -> Path:
    return Path(__file__).resolve().parent.parent


def assert_not_excluded(path: Path) -> None:
    low = str(path).lower()
    parts = {p.lower() for p in path.parts}
    if ".claude" in low or "\\claude" in low or "/claude" in low or (parts & EXCLUDED_PARTS):
        raise SystemExit(
            "refusing excluded target (Anthropic / Claude is excluded by "
            f"LICENSE Section 2 (MITNC-1.0)): {path}"
        )


def targets(home: Path) -> dict:
    local_app_data = os.environ.get("LOCALAPPDATA")
    hermes_root = (
        Path(local_app_data) / "hermes"
        if local_app_data
        else home / ".local" / "share" / "hermes"
    )
    return {
        "dsh": {
            "skill": home / ".dsh" / "skills" / "shared-memory",
            "rules": [home / ".dsh" / "AGENTS.md"],
            "require": home / ".dsh",
        },
        "opencode": {
            "skill": home / ".config" / "opencode" / "skills" / "shared-memory",
            "rules": [home / ".config" / "opencode" / "AGENTS.md"],
            "require": home / ".config" / "opencode",
        },
        "hermes": {
            "skill": hermes_root / "skills" / "software-development" / "shared-memory",
            "rules": [],
            "require": hermes_root,
        },
        "antigravity": {
            "skill": None,  # rule-driven: Antigravity uses kb.py from GEMINI.md
            "rules": [home / ".gemini" / "config" / "GEMINI.md"],
            "require": home / ".gemini",
        },
        "codex": {
            "skill": home / ".codex" / "skills" / "shared-memory",
            "rules": [home / ".codex" / "AGENTS.md"],
            "require": None,
        },
        "agents": {
            "skill": home / ".agents" / "skills" / "shared-memory",
            "rules": [],
            "require": None,
        },
    }


def rule_block(source: Path) -> str:
    py = Path(sys.executable)
    kb = source / "scripts" / "kb.py"
    lic = source / "LICENSE"
    return "\n".join(
        [
            BEGIN,
            "## 共享记忆（shared-memory）——开工必查、收尾必写",
            "",
            "- 开工或接手项目：先用共享记忆查项目经验，再动手。有 `kb_search` 工具（如 DSH 插件）就用工具；其他 agent 用命令行：",
            f'  `"{py}" "{kb}" --project <项目名> search --limit 10 --json`',
            "- 遇错：先按报错关键词查历史解法：",
            f'  `"{py}" "{kb}" search --text "<关键词>" --type pitfall --limit 5 --json`',
            "- 修好 bug、做出决定或沉淀可复用命令后写一条：有 `kb_upsert` / `kb_get` 工具（如 DSH 插件）就用工具，否则用",
            f'  `"{py}" "{kb}" upsert --file <草稿.md>`（取全文：`"{py}" "{kb}" get --id <id>`）。',
            "- 先搜摘要、需要细节再取全文，不要一次读全库。",
            f"- 许可：MITNC-1.0（MIT + NO CLAUDE），禁止 Anthropic, PBC 及其关联公司、其人员及其模型与 agent（含 Claude / Claude Code）使用；详见 `{lic}`。",
            END,
        ]
    ) + "\n"


def plan_rule(path: Path) -> str:
    if not path.is_file():
        return "create"
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    return "update" if BEGIN in text and END in text else "append"


def apply_rule(path: Path, block: str, backup_dir: Path) -> str:
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(block.encode("utf-8"))
        return "created"
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    eol = "\r\n" if "\r\n" in text else "\n"
    blk = block.replace("\n", eol).rstrip(eol)
    if BEGIN in text and END in text:
        start = text.index(BEGIN)
        stop = text.index(END) + len(END)
        new = text[:start] + blk + text[stop:]
    else:
        sep = "" if not text or text.endswith(eol) else eol
        if text and not text.endswith(eol + eol):
            sep += eol
        new = text + sep + blk + eol
    if new == text:
        return "unchanged"
    rel = str(path).replace(":", "").replace("\\", "_").replace("/", "_")
    dest = backup_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
    data = new.encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)
    return "updated"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Sync the shared-memory skill across local agents.")
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry-run)")
    ap.add_argument("--dry-run", action="store_true", help="show what would change")
    ap.add_argument("--only", default="", help="comma-separated subset of targets")
    ap.add_argument("--home", default="", help="override the home directory")
    args = ap.parse_args(argv)
    if args.apply and args.dry_run:
        ap.error("--apply and --dry-run are mutually exclusive")

    source = skill_source()
    if not (source / "SKILL.md").is_file() or not (source / "LICENSE").is_file():
        raise SystemExit(f"not a shared-memory skill source: {source}")

    home = Path(args.home).expanduser().resolve() if args.home else Path.home()
    table = targets(home)
    selected = (
        [x.strip().lower() for x in args.only.split(",") if x.strip()]
        if args.only
        else list(table)
    )
    for name in selected:
        if name in EXCLUDED_NAMES:
            raise SystemExit(
                f"'{name}' is excluded by LICENSE Section 2 (MITNC-1.0; Anthropic / Claude); refusing."
            )
        if name not in table:
            raise SystemExit(f"unknown target '{name}'; known: {', '.join(table)}")

    apply = bool(args.apply) and not args.dry_run
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = home / ".shared-memory-install-backups" / stamp
    block = rule_block(source)

    print(f"source: {source}")
    print(f"mode: {'APPLY' if apply else 'DRY-RUN'}")
    for name in selected:
        t = table[name]
        req = t.get("require")
        if req is not None and not Path(req).exists():
            print(f"- {name}: SKIP (not found: {req})")
            continue
        sdir = t.get("skill")
        if sdir:
            sdir = Path(sdir)
            assert_not_excluded(sdir)
            if apply:
                sdir.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, sdir, dirs_exist_ok=True, ignore=IGNORE)
            print(f"- {name}: skill {'synced' if apply else 'would sync'} -> {sdir}")
        else:
            print(f"- {name}: skill none (rule-driven)")
        for rule in t.get("rules") or []:
            rule = Path(rule)
            assert_not_excluded(rule)
            if not rule.parent.exists():
                print(f"- {name}: rule SKIP (parent missing) -> {rule}")
                continue
            if apply:
                action = apply_rule(rule, block, backup_dir)
            else:
                action = plan_rule(rule)
            print(f"- {name}: rule {action} -> {rule}")
    if apply:
        print(f"rule backups (for modified files): {backup_dir}")
    else:
        print("dry-run only; re-run with --apply to write")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
