#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kb.py — shared-memory 共享经验库工具。

命令:
  init / search / get / upsert / keys / stats / compact / index

库根解析优先级: --root > SHARED_MEMORY_ROOT > 平台默认。
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ENCODING = "utf-8"
LOCK_TIMEOUT = 5.0
LOCK_RETRY = 0.1
LOCK_STALE = 60.0
DEFAULT_TYPES = ("pitfall", "decision", "command", "progress", "preference", "note")
TYPES = DEFAULT_TYPES
REQUIRED = ("title", "project", "type", "key", "verified_at", "verified_by")
KEY_RE = re.compile(
    r"^[a-z0-9\u4e00-\u9fff][a-z0-9\u4e00-\u9fff_-]*/[a-z0-9\u4e00-\u9fff][a-z0-9\u4e00-\u9fff_-]*$"
)

TAXONOMY_HEADER = """# 主题词表

## 主题键

## 类型
"""


class KbError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def die(code: int, message: str) -> None:
    raise KbError(code, message)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_stamp() -> str:
    return datetime.now().strftime("%Y%m%d")


def month_stamp() -> str:
    return datetime.now().strftime("%Y-%m")


def resolve_root(args_root: Optional[str]) -> Path:
    if args_root:
        return Path(args_root).expanduser().resolve()
    env = os.environ.get("SHARED_MEMORY_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    cfg = load_config()
    cfg_root = cfg.get("root")
    if cfg_root:
        candidate = Path(cfg_root).expanduser()
        if candidate.exists():
            return candidate.resolve()
    return Path("~/knowledge/_shared-memory").expanduser().resolve()


def known_roots() -> List[str]:
    """常见已有库位置，用于避免静默新建第二份真相。"""
    candidates = [
        Path(r"D:\knowledge\_shared-memory"),
        Path.home() / "knowledge" / "_shared-memory",
    ]
    return [str(c) for c in candidates if (c / "index.json").exists()]


def config_path() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "shared-memory" / "config.json"
    return Path.home() / ".config" / "shared-memory" / "config.json"


def load_config() -> dict:
    try:
        return json.loads(config_path().read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding=ENCODING, newline="\n")
    if os.name == "nt":
        user = os.environ.get("USERNAME", "")
        if user:
            try:
                subprocess.run(
                    ["icacls", str(path), "/inheritance:r", "/grant:r", user + ":F"],
                    capture_output=True, timeout=10,
                )
            except (OSError, subprocess.SubprocessError):
                pass
    else:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def remote_config() -> Optional[Tuple[str, str]]:
    server = os.environ.get("SHARED_MEMORY_SERVER")
    token = os.environ.get("SHARED_MEMORY_TOKEN")
    if not server:
        cfg = load_config()
        server = cfg.get("server")
        token = token or cfg.get("token")
    if not server:
        return None
    return str(server).rstrip("/"), str(token or "")


def layout(root: Path) -> Dict[str, Path]:
    return {
        "root": root,
        "entries": root / "entries",
        "archive": root / "archive",
        "index": root / "index.json",
        "taxonomy": root / "taxonomy.md",
        "lock": root / "_lock",
    }


# ---------------------------------------------------------------- 读写

def read_text(path: Path) -> str:
    with open(path, "r", encoding=ENCODING, newline="") as f:
        # 统一换行：任何 agent 写进来的 CRLF 都按 LF 处理
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding=ENCODING, newline="\n") as f:
        f.write(content)
    os.replace(tmp, path)


def load_index(p: Dict[str, Path]) -> dict:
    if not p["index"].exists():
        hint = ""
        found = known_roots()
        if found:
            hint = "；检测到已有库: %s。请用 --root 或 SHARED_MEMORY_ROOT 指定它，勿重复 init" % ", ".join(found)
        die(3, "库未初始化: %s (先运行 init)%s" % (p["root"], hint))
    try:
        data = json.loads(read_text(p["index"]))
    except json.JSONDecodeError as exc:
        die(5, "index.json 损坏: %s" % exc)
    data.setdefault("version", 1)
    data.setdefault("entries", {})
    data.setdefault("keys", [])
    return data


def save_index(p: Dict[str, Path], data: dict) -> None:
    data["updated"] = now_iso()
    write_text_atomic(p["index"], json.dumps(data, ensure_ascii=False, indent=2) + "\n")


# ---------------------------------------------------------------- frontmatter

def split_front(text: str) -> Tuple[dict, str]:
    if not text.startswith("---\n"):
        die(5, "缺少 frontmatter (文件必须以 --- 开头)")
    end = text.find("\n---\n", 4)
    if end == -1:
        die(5, "frontmatter 未闭合")
    raw = text[4:end]
    body = text[end + 5:]
    meta: dict = {}
    for line in raw.splitlines():
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            die(5, "frontmatter 行格式错误: %r" % line)
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            meta[k] = (
                [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()]
                if inner
                else []
            )
        elif v.lower() in ("null", "~"):
            meta[k] = None
        else:
            meta[k] = v.strip('"').strip("'")
    return meta, body


def dump_front(meta: dict) -> str:
    order = (
        "id", "title", "project", "type", "key", "status", "tags",
        "supersedes", "supersedes_ref", "superseded_by", "verified_at", "verified_by",
    )
    lines = ["---"]
    for k in order:
        v = meta.get(k)
        if v in (None, "", []):
            continue
        if isinstance(v, list):
            lines.append("%s: [%s]" % (k, ", ".join(str(x) for x in v)))
        else:
            lines.append("%s: %s" % (k, v))
    lines.append("---")
    return "\n".join(lines) + "\n"


def validate_meta(meta: dict, types: Sequence[str] = TYPES) -> None:
    for k in REQUIRED:
        if not meta.get(k):
            die(5, "缺少必填字段: %s" % k)
    if meta["type"] not in types:
        die(5, "type 必须是默认类型 %s 或库自定义类型（taxonomy.md 的 ## 类型 段），收到 %r"
            % (list(types), meta["type"]))
    if not KEY_RE.match(str(meta["key"])):
        die(5, "key 格式错误: %r；只能用小写字母/数字/中文/下划线/连字符（不能大写），形如 project/topic" % meta["key"])
    if meta.get("tags") is not None and not isinstance(meta["tags"], list):
        die(5, "tags 必须是列表, 如 [a, b]")


def first_summary(body: str, limit: int = 120) -> str:
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(">"):
            continue
        return re.sub(r"[*_`]", "", s)[:limit]
    return ""


BODY_SECTIONS = {
    "pitfall": ("症状", "根因", "解法"),
    "decision": ("背景", "决定", "理由"),
    "command": ("命令",),
}


def warn_body(body: str, kind: str) -> None:
    missing = [
        s for s in BODY_SECTIONS.get(kind, ())
        if not re.search(r"^##\s*" + re.escape(s), body, re.M)
    ]
    if missing:
        print(
            "warning: 正文缺少小节: %s（结构不完整会降低检索质量）" % "、".join(missing),
            file=sys.stderr,
        )


# ---------------------------------------------------------------- 锁

class Lock(object):
    def __init__(self, path: Path, timeout: float = LOCK_TIMEOUT):
        self.path = path
        self.timeout = timeout
        self.acquired = False

    def __enter__(self) -> "Lock":
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                os.mkdir(self.path)
                self.acquired = True
                try:
                    (self.path / "owner").write_text(
                        "%d %.0f" % (os.getpid(), time.time()), encoding=ENCODING
                    )
                except OSError:
                    pass
                return self
            except FileExistsError:
                if self._stale():
                    shutil.rmtree(self.path, ignore_errors=True)
                    continue
                if time.monotonic() >= deadline:
                    die(4, "获取锁超时: %s" % self.path)
                time.sleep(LOCK_RETRY)

    def _stale(self) -> bool:
        try:
            return (time.time() - self.path.stat().st_mtime) > LOCK_STALE
        except FileNotFoundError:
            return False

    def __exit__(self, *exc) -> bool:
        if self.acquired:
            shutil.rmtree(self.path, ignore_errors=True)
        return False


# ---------------------------------------------------------------- 词表 / id

def read_taxonomy(p: Dict[str, Path]) -> List[str]:
    if not p["taxonomy"].exists():
        return []
    keys = []
    for line in read_text(p["taxonomy"]).splitlines():
        s = line.strip()
        if not s.startswith("- "):
            continue
        token = s[2:].strip().split()[0]
        if "/" in token and not token.startswith("（"):
            keys.append(token)
    return keys


VERSION = "6.3.1"


def _insert_into_section(text: str, section: str, entry: str) -> str:
    """把 entry 插到 `## <section>` 段末尾（下一个 `## ` 标题之前）。"""
    lines = text.splitlines()
    out: List[str] = []
    in_section = False
    inserted = False
    for line in lines:
        if inserted:
            out.append(line)
            continue
        if line.strip().startswith("## "):
            if in_section:
                out.append(entry)
                if out and out[-1] != "":
                    out.append("")
                inserted = True
                in_section = False
            out.append(line)
            in_section = line.strip()[3:].strip() == section
            continue
        out.append(line)
    if not inserted:
        out.append("")
        out.append("## " + section)
        out.append(entry)
    return "\n".join(out).rstrip("\n") + "\n"


def append_taxonomy(p: Dict[str, Path], key: str) -> None:
    text = read_text(p["taxonomy"]) if p["taxonomy"].exists() else TAXONOMY_HEADER
    marker = "（%s 自动新增）" % datetime.now().strftime("%Y-%m-%d")
    write_text_atomic(p["taxonomy"], _insert_into_section(text, "主题键", "- %s %s" % (key, marker)))


TYPE_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]*$")


def read_custom_types(p: Dict[str, Path]) -> List[str]:
    """读 taxonomy.md 的 `## 类型` 段：`- name` 或 `- name: 描述`。

    过滤非法/污染行：类型名必须匹配 TYPE_NAME_RE（不含 `/`），且不含"自动新增"标记。
    """
    if not p["taxonomy"].exists():
        return []
    names: List[str] = []
    in_section = False
    for line in read_text(p["taxonomy"]).splitlines():
        s = line.strip()
        if s.startswith("## "):
            in_section = s[3:].strip() == "类型"
            continue
        if not in_section or not s.startswith("- "):
            continue
        token = s[2:].strip()
        if not token or "自动新增" in token:
            continue
        name = token.split(":", 1)[0].strip().split()[0].strip()
        if not name or "/" in name or not TYPE_NAME_RE.match(name):
            continue
        if name not in DEFAULT_TYPES and name not in names:
            names.append(name)
    return names


def available_types(p: Dict[str, Path]) -> List[str]:
    return list(DEFAULT_TYPES) + read_custom_types(p)


def append_type(p: Dict[str, Path], name: str, desc: str = "") -> None:
    text = read_text(p["taxonomy"]) if p["taxonomy"].exists() else TAXONOMY_HEADER
    if "## 类型" not in text:
        text = text.rstrip("\n") + "\n\n## 类型\n"
    entry = "- %s" % name
    if desc.strip():
        entry += ": " + desc.strip()
    write_text_atomic(p["taxonomy"], _insert_into_section(text, "类型", entry))


def repair_taxonomy(p: Dict[str, Path]) -> List[str]:
    """把误入 `## 类型` 段的 key 行搬回 `## 主题键` 段，返回搬回的行。"""
    if not p["taxonomy"].exists():
        return []
    lines = read_text(p["taxonomy"]).splitlines()
    moved: List[str] = []
    kept: List[str] = []
    in_types = False
    for line in lines:
        s = line.strip()
        if s.startswith("## "):
            in_types = s[3:].strip() == "类型"
            kept.append(line)
            continue
        if in_types and s.startswith("- "):
            token = s[2:].strip()
            name = token.split(":", 1)[0].strip().split()[0].strip()
            if "/" in name or "自动新增" in token:
                moved.append(line)
                continue
        kept.append(line)
    if not moved:
        return []
    text = "\n".join(kept)
    for line in moved:
        text = _insert_into_section(text, "主题键", line)
    write_text_atomic(p["taxonomy"], text)
    return moved


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _same_without_version(a: str, b: str) -> bool:
    """去掉数字后相同：v3验收 / v4验收 属正常版本迭代，不算拼错。"""
    return re.sub(r"\d+", "#", a) == re.sub(r"\d+", "#", b)


def suggest_key(taxonomy: List[str], key: str) -> Optional[str]:
    """同域近似 key 提示；只在主题长度 >= 4 且编辑距离 1 时提示，不改写。"""
    if "/" not in key:
        return None
    domain, topic = key.split("/", 1)
    if len(topic) < 4:
        return None
    for k in taxonomy:
        if "/" not in k:
            continue
        d, t = k.split("/", 1)
        if d != domain:
            continue
        if _same_without_version(topic, t):
            continue
        if _edit_distance(topic, t) == 1:
            return k
    return None


def next_id(p: Dict[str, Path], index: dict) -> str:
    prefix = "exp-%s-" % today_stamp()
    maxn = 0
    for eid in index["entries"]:
        if eid.startswith(prefix):
            try:
                maxn = max(maxn, int(eid.rsplit("-", 1)[1]))
            except ValueError:
                pass
    if p["entries"].exists():
        for f in p["entries"].glob(prefix + "*.md"):
            try:
                maxn = max(maxn, int(f.stem.rsplit("-", 1)[1]))
            except ValueError:
                pass
    return "%s%03d" % (prefix, maxn + 1)


# ---------------------------------------------------------------- git

GITIGNORE = "index.json\n_lock/\n*.tmp\n"


def today_date() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _git(cwd, *args) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd)] + list(args),
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def git_commit(p: Dict[str, Path], message: str) -> str:
    """提交经验库范围内的改动；失败不阻断写入。"""
    if os.environ.get("SHARED_MEMORY_NO_GIT") == "1":
        return "disabled"
    code, out, err = _git(p["root"], "rev-parse", "--show-toplevel")
    if code != 0:
        return "not-a-git-repo"
    lines = [x for x in out.strip().splitlines() if x.strip()]
    if not lines:
        return "not-a-git-repo"
    repo = lines[-1].strip()
    try:
        rel = Path(p["root"]).resolve().relative_to(Path(repo).resolve()).as_posix()
    except ValueError:
        rel = "."
    candidates = [
        (rel + "/entries") if rel != "." else "entries",
        (rel + "/archive") if rel != "." else "archive",
        (rel + "/taxonomy.md") if rel != "." else "taxonomy.md",
        (rel + "/.gitignore") if rel != "." else ".gitignore",
        (rel + "/.gitattributes") if rel != "." else ".gitattributes",
    ]
    def _has_files(path: Path) -> bool:
        if path.is_file():
            return True
        return path.is_dir() and any(x.is_file() for x in path.rglob("*"))

    base = Path(repo)
    paths = [
        x for x in candidates
        if (base / x).exists() and _has_files(base / x)
    ]
    if not paths:
        return "no-paths"
    _git(repo, "add", "--", *paths)
    code, _, _ = _git(repo, "diff", "--cached", "--quiet", "--", *paths)
    if code == 0:
        return "no-change"
    code, _, err = _git(repo, "commit", "-m", message, "--no-gpg-sign", "--", *paths)
    if code != 0:
        return "commit-failed: " + (err.strip().splitlines()[-1] if err.strip() else "unknown")
    return "committed"


# ---------------------------------------------------------------- init

EXAMPLES = [
    (
        {
            "title": "示例：报错先查经验库",
            "project": "example",
            "type": "pitfall",
            "key": "example/pitfall",
            "tags": ["example"],
            "verified_at": today_date(),
            "verified_by": "kb.py",
        },
        """## 症状
命令报错或结果异常。

## 根因
同类问题以前有人修过。

## 解法
先 `kb.py search --text "<报错关键词>" --type pitfall`，命中就按条目的「解法」执行。

## 错误判断（已否决）
不要先猜、不要先重装、不要跳过检索直接改配置。

## 验证
按解法执行后命令通过。
""",
    ),
    (
        {
            "title": "示例：同 key 新经验替代旧经验",
            "project": "example",
            "type": "decision",
            "key": "example/decision",
            "tags": ["example"],
            "verified_at": today_date(),
            "verified_by": "kb.py",
        },
        """## 背景
同一件事的结论会变。

## 选项
追加一条，或替换旧结论。

## 决定
用同一个 `key` 写新条目，旧条目自动标 superseded 并归档。

## 理由
默认检索只看新结论，库不会无限膨胀；`kb.py get --id <旧id>` 仍能查到历史。

## 影响
写新经验前先确认 `key` 与旧条目一致。
""",
    ),
    (
        {
            "title": "示例：可复制的检索命令",
            "project": "example",
            "type": "command",
            "key": "example/command",
            "tags": ["example"],
            "verified_at": today_date(),
            "verified_by": "kb.py",
        },
        """## 场景
开工或遇错时查经验。

## 命令
```bash
python "<skill>/scripts/kb.py" search --project <项目> --limit 10
python "<skill>/scripts/kb.py" search --text "<关键词>" --type pitfall
```

## 前置条件
库已 init；团队库已 connect。

## 验证
有输出且条目能 `get --id` 取到全文。
""",
    ),
]


def _write_examples(p: Dict[str, Path]) -> None:
    index = load_index(p)
    existing = {e.get("key") for e in index["entries"].values() if e.get("status") == "active"}
    old = os.environ.get("SHARED_MEMORY_NO_GIT")
    os.environ["SHARED_MEMORY_NO_GIT"] = "1"
    try:
        for meta, body in EXAMPLES:
            if meta.get("key") in existing:
                continue
            with tempfile.NamedTemporaryFile(
                "w", suffix=".md", delete=False, encoding=ENCODING, newline="\n",
            ) as fh:
                fh.write(dump_front(meta) + "\n" + body)
                tmp = fh.name
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    cmd_upsert(argparse.Namespace(
                        root=str(p["root"]), file=tmp, dry_run=False, no_replace=False,
                    ))
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    finally:
        if old is None:
            os.environ.pop("SHARED_MEMORY_NO_GIT", None)
        else:
            os.environ["SHARED_MEMORY_NO_GIT"] = old


def cmd_init(args) -> None:
    root = resolve_root(args.root)
    p = layout(root)
    for d in (p["entries"], p["archive"]):
        d.mkdir(parents=True, exist_ok=True)
    if not p["index"].exists():
        save_index(p, {"version": 1, "keys": [], "entries": {}})
    if not p["taxonomy"].exists():
        write_text_atomic(p["taxonomy"], TAXONOMY_HEADER)
    if not (p["root"] / ".gitignore").exists():
        write_text_atomic(p["root"] / ".gitignore", GITIGNORE)
    if not (p["root"] / ".gitattributes").exists():
        write_text_atomic(p["root"] / ".gitattributes", "* text=auto eol=lf\n")
    if not args.no_git:
        code, _, _ = _git(p["root"], "rev-parse", "--show-toplevel")
        if code != 0:
            _git(p["root"], "init")
        _git(p["root"], "add", "--", ".gitignore", ".gitattributes", "taxonomy.md")
        _git(p["root"], "commit", "-m", "kb: init shared-memory", "--no-gpg-sign")
    if args.examples:
        _write_examples(p)
    cfg = load_config()
    current = cfg.get("root")
    if current and Path(current).expanduser().resolve() != root:
        if args.set_default:
            cfg["root"] = str(root)
            save_config(cfg)
            print("default root set: %s" % root)
        else:
            print(
                "warning: 默认库根仍是 %s；本次 --root %s 未设为默认（需要改默认根请加 --set-default）"
                % (current, root),
                file=sys.stderr,
            )
    elif current != str(root):
        cfg["root"] = str(root)
        save_config(cfg)
    print("initialized: %s" % root)
    print("next: python kb.py new --type pitfall   # 生成草稿")
    if not args.no_git:
        print("git: %s" % git_commit(p, "kb: add example entries"))


# ---------------------------------------------------------------- search

def check_consistency(p: Dict[str, Path], index: dict, strict: bool = False) -> bool:
    active = sum(1 for e in index["entries"].values() if e.get("status") == "active")
    files = len(list(p["entries"].glob("*.md"))) if p["entries"].exists() else 0
    if files != active:
        message = (
            "索引与 entries 不一致（entries %d / index active %d），可能被外部写入或索引过期；"
            "运行 kb.py index --rebuild" % (files, active)
        )
        if strict:
            die(7, message)
        print("warning: " + message, file=sys.stderr)
        return False
    return True


def _legacy_search(p: Dict[str, Path], needle: str, limit: int, project: Optional[str] = None) -> List[str]:
    if not needle:
        return []
    base = p["root"].parent
    files: List[Path] = []
    if project:
        d = base / project
        if d.exists():
            files = list(d.rglob("*.md"))
    elif base.exists():
        # 无 project 时只扫一级项目目录的根文档，不递归临时草稿
        for d in base.iterdir():
            if d.is_dir() and d.resolve() != p["root"].resolve():
                files.extend(d.glob("*.md"))
    hits = []
    for f in files:
        try:
            text = read_text(f)
        except OSError:
            continue
        if needle.lower() in text.lower():
            hits.append(str(f))
            if len(hits) >= limit:
                break
    return hits


def cmd_search(args) -> None:
    p = layout(resolve_root(args.root))
    if args.type:
        types = available_types(p)
        if args.type not in types:
            die(2, "type 必须是默认类型 %s 或库自定义类型（taxonomy.md 的 ## 类型 段），收到 %r"
                % (types, args.type))
    index = load_index(p)
    check_consistency(p, index, getattr(args, "strict", False))
    results = []
    for eid, e in index["entries"].items():
        if e.get("status") != "active" and not args.include_archived:
            continue
        if args.project and e.get("project") != args.project:
            continue
        if args.type and e.get("type") != args.type:
            continue
        if args.key and e.get("key") != args.key:
            continue
        if args.tags:
            wanted = {t.strip() for t in str(args.tags).split(",") if t.strip()}
            tags = set(e.get("tags") or [])
            if not (wanted & tags):
                continue
        path = p["root"] / e["path"]
        body = ""
        if path.exists():
            try:
                _, body = split_front(read_text(path))
            except KbError:
                body = ""
        hay = " ".join([
            str(e.get("title", "")), str(e.get("key", "")),
            " ".join(str(t) for t in (e.get("tags") or [])), body,
        ]).lower()
        if args.text and args.text.lower() not in hay:
            continue
        results.append(dict(e, id=eid, summary=first_summary(body)))
    results.sort(key=lambda x: (str(x.get("verified_at", "")), x["id"]), reverse=True)
    total = len(results)
    results = results[: max(1, args.limit)]

    legacy = []
    if args.legacy:
        legacy = _legacy_search(p, args.text or args.project or "", args.limit, args.project)
    if args.json:
        payload = {"entries": results, "total": total}
        if legacy:
            payload["legacy"] = legacy
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print("%s | %s | %s | %s" % (
                r["id"], r.get("title", ""), r.get("key", ""), r.get("summary", "")
            ))
        for hit in legacy:
            print("LEGACY | %s" % hit)


# ---------------------------------------------------------------- get

def disk_entries_by_key(p: Dict[str, Path], key: str) -> list:
    """磁盘回退：返回 frontmatter key 匹配且 status=active 的条目文件。"""
    hits = []
    candidates = list(p["entries"].glob("*.md")) if p["entries"].exists() else []
    if p["archive"].exists():
        candidates.extend(p["archive"].rglob("*.md"))
    for path in candidates:
        try:
            meta, _ = split_front(read_text(path))
        except KbError:
            continue
        if meta.get("key") == key and str(meta.get("status", "active")) == "active":
            hits.append(path)
    return hits


def cmd_get(args) -> None:
    p = layout(resolve_root(args.root))
    index = load_index(p)
    if args.id:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", args.id):
            die(2, "非法 id: %s" % args.id)
        if args.id not in index["entries"]:
            # 索引可能过期：磁盘上存在就回退读文件，而不是误报“不存在”
            fallback = p["entries"] / ("%s.md" % args.id)
            if not fallback.exists():
                for cand in p["archive"].rglob("*.md"):
                    if cand.stem == args.id:
                        fallback = cand
                        break
            if fallback.exists():
                print(
                    "warning: 索引中无该条目，但磁盘存在；索引可能过期，运行 kb.py index --rebuild",
                    file=sys.stderr,
                )
                print("# %s (disk)" % args.id)
                print(read_text(fallback).rstrip("\n"))
                return
            die(5, "未找到条目: %s（entries/ 与 archive/ 也没有）" % args.id)
        targets = [args.id]
    elif args.key:
        targets = [
            eid for eid, e in index["entries"].items()
            if e.get("key") == args.key and e.get("status") == "active"
        ]
        if not targets:
            disk_hits = disk_entries_by_key(p, args.key)
            if disk_hits:
                print(
                    "warning: 索引中无该 key 的 active 条目，但磁盘存在；索引可能过期，运行 kb.py index --rebuild",
                    file=sys.stderr,
                )
                for path in disk_hits:
                    try:
                        meta, body = split_front(read_text(path))
                    except KbError:
                        continue
                    print("# %s (disk)" % meta.get("id", path.stem))
                    print(body.rstrip("\n"))
                return
            die(5, "未找到 active 条目: %s（entries/ 与 archive/ 也没有）" % args.key)
        if len(targets) > 1:
            print(
                "warning: duplicate-active key=%s ids=%s" % (args.key, ",".join(targets)),
                file=sys.stderr,
            )
    else:
        die(2, "需要 --id 或 --key")
    for eid in targets:
        e = index["entries"][eid]
        path = p["root"] / e["path"]
        print("# %s (%s)" % (eid, e.get("status")))
        if path.exists():
            print(read_text(path).rstrip("\n"))
        else:
            die(5, "条目文件缺失: %s" % path)
        for old in e.get("supersedes") or []:
            oe = index["entries"].get(old, {})
            print("SUPERSEDED: %s | %s | %s" % (old, oe.get("title", ""), oe.get("path", "")))
            old_path = p["root"] / str(oe.get("path", ""))
            if old_path.exists():
                try:
                    _, old_body = split_front(read_text(old_path))
                    print("--- 旧条目正文 ---")
                    print(old_body.strip())
                    print("--- 旧条目正文结束 ---")
                except KbError:
                    pass


# ---------------------------------------------------------------- upsert

def verify_upsert(p: Dict[str, Path], index: dict, new_id: str) -> None:
    entry = index["entries"].get(new_id)
    if not entry:
        die(5, "写入后索引缺少条目 %s" % new_id)
    path = p["root"] / entry["path"]
    if not path.exists():
        die(5, "写入后条目文件缺失: %s" % path)
    meta, _ = split_front(read_text(path))
    if meta.get("id") != new_id or meta.get("status") != "active":
        die(5, "写入后回读校验失败: %s" % new_id)


def cmd_upsert(args) -> None:
    draft_path = Path(args.file)
    if not draft_path.exists():
        die(2, "草稿不存在: %s" % draft_path)
    raw = read_text(draft_path)
    if raw.startswith("\ufeff"):
        die(5, "草稿带 UTF-8 BOM，请保存为 UTF-8 无 BOM 后重试")
    meta, body = split_front(raw)
    p = layout(resolve_root(args.root))
    validate_meta(meta, available_types(p))
    warn_body(body, str(meta["type"]))
    with Lock(p["lock"]):
        index = load_index(p)
        taxonomy = read_taxonomy(p)
        project = str(meta["project"])
        # 只认精确 key，不做模糊匹配：拼错就新增，绝不误顶别人的条目。
        key = str(meta["key"])
        meta["key"] = key
        if key not in taxonomy:
            hint = suggest_key(taxonomy, key)
            if hint:
                print(
                    "warning: 同域已有近似 key %r，疑似拼错；如要追加到它请改用该 key（不会自动改写）" % hint,
                    file=sys.stderr,
                )
        active = [
            eid for eid, e in index["entries"].items()
            if e.get("key") == key
            and e.get("status") == "active"
            and str(e.get("project")) == project
        ]
        replaced = [] if args.no_replace else active
        new_id = next_id(p, index)
        changes = {
            "id": new_id,
            "key": key,
            "replaced": replaced,
            "taxonomy_added": key not in taxonomy,
        }

        if args.dry_run:
            print(json.dumps(changes, ensure_ascii=False))
            return

        new_meta = dict(meta)
        new_meta.update({
            "id": new_id,
            "status": "active",
            "supersedes": replaced,
            "superseded_by": None,
        })
        content = dump_front(new_meta) + "\n" + body.lstrip("\n")
        if not content.endswith("\n"):
            content += "\n"
        write_text_atomic(p["entries"] / ("%s.md" % new_id), content)

        for old in replaced:
            old_entry = index["entries"][old]
            old_path = p["root"] / old_entry["path"]
            if old_path.exists():
                old_meta, old_body = split_front(read_text(old_path))
                old_meta.update({"status": "superseded", "superseded_by": new_id})
                dest = p["archive"] / month_stamp() / ("%s.md" % old)
                dest.parent.mkdir(parents=True, exist_ok=True)
                write_text_atomic(dest, dump_front(old_meta) + "\n" + old_body.lstrip("\n"))
                old_path.unlink(missing_ok=True)
                old_entry["path"] = str(dest.relative_to(p["root"]))
            old_entry["status"] = "superseded"
            old_entry["superseded_by"] = new_id

        index["entries"][new_id] = {
            "title": str(new_meta["title"]),
            "project": str(new_meta["project"]),
            "type": str(new_meta["type"]),
            "key": key,
            "status": "active",
            "tags": new_meta.get("tags") or [],
            "verified_at": str(new_meta["verified_at"]),
            "verified_by": str(new_meta["verified_by"]),
            "supersedes": replaced,
            "superseded_by": None,
            "path": "entries/%s.md" % new_id,
        }
        if key not in index["keys"]:
            index["keys"].append(key)
        save_index(p, index)
        if changes["taxonomy_added"]:
            append_taxonomy(p, key)
        verify_upsert(p, index, new_id)
        changes["git"] = git_commit(p, "kb: upsert %s (%s)" % (new_id, key))

    print(json.dumps(changes, ensure_ascii=False))


# ---------------------------------------------------------------- keys / stats / compact / index

def cmd_new(args) -> None:
    p = layout(resolve_root(args.root))
    types = available_types(p)
    if args.type not in types:
        die(5, "type 必须是默认类型 %s 或库自定义类型（taxonomy.md 的 ## 类型 段），收到 %r"
            % (types, args.type))
    meta = {
        "title": "<一句话标题>",
        "project": "<项目>",
        "type": args.type,
        "key": "<域>/<主题>",
        "tags": [],
        "verified_at": today_date(),
        "verified_by": args.agent,
    }
    body = {
        "pitfall": "## 症状\n\n## 根因\n\n## 解法\n\n## 错误判断（已否决）\n\n## 验证\n",
        "decision": "## 背景\n\n## 选项\n\n## 决定\n\n## 理由\n\n## 影响\n",
        "command": "## 场景\n\n## 命令\n\n## 前置条件\n\n## 验证\n",
        "progress": "## 当前进度\n\n## 已完成\n\n## 进行中\n\n## 下一步\n\n## 阻塞\n",
        "preference": "## 偏好\n\n## 原因\n\n## 适用场景\n",
        "note": "## 场景\n\n## 内容\n\n## 验证\n",
    }.get(args.type, "## 场景\n\n## 内容\n\n## 验证\n")
    text = dump_front(meta) + "\n" + body
    if args.out:
        write_text_atomic(Path(args.out), text)
        print("draft: %s" % args.out)
    else:
        print(text, end="")


def cmd_keys(args) -> None:
    p = layout(resolve_root(args.root))
    index = load_index(p)
    usage: dict = {}
    if args.usage:
        for e in index["entries"].values():
            if e.get("status") == "active":
                usage[e.get("key")] = usage.get(e.get("key"), 0) + 1
    keys = list(read_taxonomy(p))
    for k in index["keys"]:
        if str(k) not in keys:
            keys.append(str(k))
    keys = list(dict.fromkeys(keys))
    for k in keys:
        print("%s %s" % (k, usage.get(k, 0)) if args.usage else k)


def cmd_stats(args) -> None:
    p = layout(resolve_root(args.root))
    index = load_index(p)
    consistent = check_consistency(p, index, getattr(args, "strict", False))
    entries = list(index["entries"].values())
    active = sum(1 for e in entries if e.get("status") == "active")
    month = datetime.now().strftime("%Y-%m")
    new = sum(
        1 for e in entries
        if e.get("status") == "active" and str(e.get("verified_at", "")).startswith(month)
    )
    size = sum(
        f.stat().st_size for f in p["root"].rglob("*")
        if f.is_file() and ".git" not in f.parts
    )
    arch = len(list(p["archive"].rglob("*.md"))) if p["archive"].exists() else 0
    print(json.dumps({
        "root": str(p["root"]),
        "active": active,
        "superseded": len(entries) - active,
        "archived_files": arch,
        "keys": len(set(e.get("key") for e in entries if e.get("key"))),
        "new_this_month": new,
        "bytes": size,
        "index_consistent": consistent,
    }, ensure_ascii=False, indent=2))


def cmd_compact(args) -> None:
    p = layout(resolve_root(args.root))
    if not (p["root"] / "index.json").exists():
        # 文档承诺“重建索引”：索引丢失时先按磁盘重建，再归档
        if not p["entries"].exists():
            die(3, "库未初始化: %s（先运行 kb.py init）" % p["root"])
        with Lock(p["lock"]):
            entries = {}
            for f in sorted(p["entries"].glob("*.md")):
                eid, entry = _entry_from_file(f, p)
                entries[eid] = entry
            for f in sorted(p["archive"].rglob("*.md")):
                eid, entry = _entry_from_file(f, p)
                entries.setdefault(eid, entry)
            index = {"version": 1, "updated": now_iso(), "keys": [], "entries": entries}
            index["keys"] = sorted({e["key"] for e in entries.values() if e.get("key")})
            save_index(p, index)
    moved = 0
    pruned = 0
    with Lock(p["lock"]):
        index = load_index(p)
        for eid, e in index["entries"].items():
            if e.get("status") != "superseded":
                continue
            path = p["root"] / e["path"]
            if not path.exists():
                continue
            try:
                rel = path.relative_to(p["archive"])
                del rel
                continue
            except ValueError:
                pass
            dest = p["archive"] / month_stamp() / ("%s.md" % eid)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest))
            e["path"] = str(dest.relative_to(p["root"]))
            moved += 1
        if args.days and args.days > 0:
            cutoff = time.time() - args.days * 86400
            by_path = {str(e.get("path", "")): eid for eid, e in index["entries"].items()}
            for f in list(p["archive"].rglob("*.md")):
                if f.stat().st_mtime < cutoff:
                    rel = str(f.relative_to(p["root"]))
                    eid = by_path.get(rel)
                    if eid is not None:
                        index["entries"].pop(eid, None)
                    f.unlink()
                    pruned += 1
        save_index(p, index)
    print(json.dumps({"moved": moved, "pruned": pruned}, ensure_ascii=False))


def _entry_from_file(f: Path, p: Dict[str, Path]) -> Tuple[str, dict]:
    meta, _ = split_front(read_text(f))
    eid = str(meta.get("id") or f.stem)
    return eid, {
        "title": str(meta.get("title", "")),
        "project": str(meta.get("project", "")),
        "type": str(meta.get("type", "")),
        "key": str(meta.get("key", "")),
        "status": str(meta.get("status", "active")),
        "tags": meta.get("tags") or [],
        "verified_at": str(meta.get("verified_at", "")),
        "verified_by": str(meta.get("verified_by", "")),
        "supersedes": meta.get("supersedes") or [],
        "superseded_by": meta.get("superseded_by"),
        "path": str(f.relative_to(p["root"])),
    }


def cmd_index(args) -> None:
    p = layout(resolve_root(args.root))
    if args.rebuild:
        if not p["entries"].exists():
            die(3, "库未初始化: %s（先运行 kb.py init）" % p["root"])
        # 自愈：索引缺失时也能重建（git clone / index.json 被删后必须能跑）
        with Lock(p["lock"]):
            entries = {}
            for f in sorted(p["entries"].glob("*.md")):
                eid, entry = _entry_from_file(f, p)
                entries[eid] = entry
            for f in sorted(p["archive"].rglob("*.md")):
                eid, entry = _entry_from_file(f, p)
                entries.setdefault(eid, entry)
            index = {"version": 1, "updated": now_iso(), "keys": [], "entries": entries}
            index["keys"] = sorted({e["key"] for e in entries.values() if e.get("key")})
            save_index(p, index)
    else:
        index = load_index(p)
    print(json.dumps({"entries": len(index["entries"]), "keys": len(index["keys"])}, ensure_ascii=False))


def _safe_name(name: str) -> str:
    return "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in name) or "untitled"


def cmd_export(args) -> None:
    """导出为标准 wiki 目录：README.md + index.md + projects/ + entries/。"""
    p = layout(resolve_root(args.root))
    index = load_index(p)
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    entries_dir = out / "entries"
    projects_dir = out / "projects"
    entries_dir.mkdir(exist_ok=True)
    projects_dir.mkdir(exist_ok=True)

    rows = []
    for eid, e in index["entries"].items():
        if e.get("status") != "active" and not args.include_archived:
            continue
        if args.project and str(e.get("project")) != args.project:
            continue
        path = p["root"] / e["path"]
        if not path.exists():
            continue
        meta, body = split_front(read_text(path))
        meta = dict(meta)
        meta["id"] = eid
        meta["status"] = e.get("status", "active")
        write_text_atomic(entries_dir / ("%s.md" % eid), dump_front(meta) + "\n" + body.lstrip("\n"))
        rows.append((eid, e))

    by_project: Dict[str, list] = {}
    for eid, e in rows:
        project = str(e.get("project") or "未分类")
        by_project.setdefault(project, []).append((eid, e))

    for project, items in sorted(by_project.items()):
        safe = _safe_name(project)
        lines = ["# %s" % project, "", "共 %d 条经验。" % len(items), ""]
        for eid, e in sorted(items):
            lines.append(
                "- [%s](../entries/%s.md) — `%s` · %s · %s"
                % (e.get("title", eid), eid, e.get("key", ""), e.get("type", ""), e.get("verified_at", ""))
            )
        write_text_atomic(projects_dir / (safe + ".md"), "\n".join(lines) + "\n")

    lines = ["# 共享经验库导出", "", "条目 %d 条。" % len(rows), ""]
    for project, items in sorted(by_project.items()):
        safe = _safe_name(project)
        lines.append("## %s" % project)
        lines.append("")
        lines.append("项目页：[%s](projects/%s.md)" % (project, safe))
        lines.append("")
        for eid, e in sorted(items):
            lines.append("- [%s](entries/%s.md) — `%s`" % (e.get("title", eid), eid, e.get("key", "")))
        lines.append("")
    write_text_atomic(out / "index.md", "\n".join(lines))

    active = sum(1 for e in index["entries"].values() if e.get("status") == "active")
    readme = "\n".join([
        "# 共享经验库",
        "",
        "由 shared-memory 导出。标准 Markdown + YAML frontmatter，可直接被 Obsidian / Logseq / 任意 agent 读取。",
        "",
        "## 统计",
        "",
        "- 导出条目：%d" % len(rows),
        "- 生效条目：%d" % active,
        "- 项目数：%d" % len(by_project),
        "",
        "## 入口",
        "",
        "- [全库索引](index.md)",
        "- 项目页：`projects/`",
        "- 条目全文：`entries/`",
        "",
    ])
    write_text_atomic(out / "README.md", readme)
    print(json.dumps({"out": str(out), "entries": len(rows), "projects": len(by_project)}, ensure_ascii=False))


def cmd_types(args) -> None:
    p = layout(resolve_root(args.root))
    if args.add:
        name = args.add.strip()
        if not TYPE_NAME_RE.match(name):
            die(2, "类型名只能用英文小写字母/数字/下划线/连字符，且以字母开头，如 team-note")
        if name in DEFAULT_TYPES:
            die(2, "默认类型已存在: %s" % name)
        append_type(p, name, args.desc or "")
        if args.json:
            print(json.dumps({"types": available_types(p), "added": name}, ensure_ascii=False))
        else:
            print("已添加类型: %s" % name)
        return
    if getattr(args, "repair", False):
        moved = repair_taxonomy(p)
        if args.json:
            print(json.dumps({"moved": moved, "types": available_types(p)}, ensure_ascii=False))
        elif moved:
            for line in moved:
                print("已搬回主题键: %s" % line)
        else:
            print("无需修复")
        return
    types = available_types(p)
    if args.json:
        print(json.dumps({
            "default": list(DEFAULT_TYPES),
            "custom": read_custom_types(p),
            "types": types,
        }, ensure_ascii=False))
    else:
        for t in types:
            print(t)


# ---------------------------------------------------------------- remote

def remote_request(server: str, token: str, method: str, path: str, payload=None):
    url = server + path
    headers = {"Authorization": "Bearer " + token}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        if exc.code == 409:
            die(7, "服务端索引不一致: %s" % body[:300])
        if exc.code == 400 and "type 必须是" in body:
            # 服务端 400 里 type 非法属于参数错误，与本地 exit 2 对齐
            die(2, "type 非法: %s" % body[:300])
        die(5, "服务端 %s: %s" % (exc.code, body[:300]))
    except (urllib.error.URLError, OSError) as exc:
        die(6, "连不上共享库服务端 %s: %s" % (server, exc))
    try:
        return json.loads(raw)
    except ValueError:
        return {"text": raw}


def remote_dispatch(remote: Tuple[str, str], args) -> int:
    server, token = remote
    try:
        from urllib.parse import urlencode
    except ImportError:  # pragma: no cover
        urlencode = None
    if args.command == "search":
        q = {}
        for name in ("project", "tags", "key", "text", "type"):
            value = getattr(args, name, None)
            if value:
                q[name] = value
        q["limit"] = str(getattr(args, "limit", 10))
        if getattr(args, "legacy", False):
            q["legacy"] = "1"
        if getattr(args, "include_archived", False):
            q["include_archived"] = "1"
        if getattr(args, "strict", False):
            q["strict"] = "1"
        data = remote_request(server, token, "GET", "/search?" + urlencode(q))
        if data.get("index_consistent") is False:
            print(
                "warning: 服务端索引与 entries 不一致（索引可能过期）；必要时让服务端运行 kb.py index --rebuild",
                file=sys.stderr,
            )
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            for e in data.get("entries", []):
                print("%s | %s | %s | %s" % (
                    e.get("id"), e.get("title"), e.get("key"), e.get("summary", ""),
                ))
        if data.get("legacy"):
            for hit in data["legacy"]:
                print("LEGACY | %s" % hit)
    elif args.command == "get":
        q = {"id": args.id} if args.id else {"key": args.key}
        data = remote_request(server, token, "GET", "/get?" + urlencode(q))
        print(data.get("text", ""))
    elif args.command == "upsert":
        content = Path(args.file).read_text(encoding=ENCODING)
        payload = {"content": content}
        if getattr(args, "dry_run", False):
            payload["dry_run"] = True
        if getattr(args, "no_replace", False):
            payload["no_replace"] = True
        data = remote_request(server, token, "POST", "/upsert", payload)
        print(json.dumps(data, ensure_ascii=False))
    elif args.command == "keys":
        data = remote_request(server, token, "GET", "/keys?usage=%d" % (1 if args.usage else 0))
        print(data.get("text", ""))
    elif args.command == "stats":
        q = {}
        if getattr(args, "strict", False):
            q["strict"] = "1"
        data = remote_request(server, token, "GET", "/stats" + ("?" + urlencode(q) if q else ""))
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.command == "types":
        if getattr(args, "add", None) or getattr(args, "repair", False):
            die(2, "远程模式不支持添加/修复类型；请在服务端库根执行 kb.py types --add / --repair")
        data = remote_request(server, token, "GET", "/types")
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            for name in data.get("types", []):
                print(name)
    else:
        die(2, "远程模式不支持命令: %s" % args.command)
    return 0


def cmd_connect(args) -> None:
    server = args.server.rstrip("/")
    token = args.token
    # 1) health 不鉴权，只用来确认在线与只读模式
    req = urllib.request.Request(server + "/health")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        die(5, "服务端拒绝: %s" % exc.code)
    except (urllib.error.URLError, OSError) as exc:
        die(6, "连不上服务端: %s" % exc)
    # 2) 受保护端点验证 token 并取库根（health 不返回 root，避免泄露路径）
    req = urllib.request.Request(server + "/stats", headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            stats = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        die(5, "token 无效或权限不足（/stats 返回 %s）" % exc.code)
    except (urllib.error.URLError, OSError) as exc:
        die(6, "连不上服务端: %s" % exc)
    cfg = load_config()
    cfg.update({"server": server, "token": token})
    if args.read_token:
        cfg["read_token"] = args.read_token
    save_config(cfg)
    print(json.dumps({
        "connected": server,
        "root": stats.get("root"),
        "read_only": data.get("read_only", False),
        "config": str(config_path()),
    }, ensure_ascii=False))


def cmd_disconnect(args) -> None:
    cfg = load_config()
    removed = [k for k in ("server", "token", "read_token") if k in cfg]
    for k in removed:
        cfg.pop(k, None)
    save_config(cfg)
    print(json.dumps({"disconnected": True, "removed": removed}, ensure_ascii=False))


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb.py", description="shared-memory 共享经验库工具")
    parser.add_argument("--version", action="version", version="kb.py %s" % VERSION)
    parser.add_argument("--root", help="库根目录 (默认 SHARED_MEMORY_ROOT 或平台默认)；显式传入时强制本地库")
    parser.add_argument("--local", action="store_true", help="强制本地库，忽略 connect 保存的远程配置")
    sub = parser.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="初始化库骨架")
    s.add_argument("--examples", action="store_true", help="写入 3 条示例经验")
    s.add_argument("--git", action="store_true", help="历史参数；git 默认开启，此开关不改变行为")
    s.add_argument("--no-git", action="store_true", help="不初始化/提交 git")
    s.add_argument("--set-default", action="store_true", help="把本次 --root 写成默认库根")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("new", help="生成空白草稿")
    s.add_argument("--type", default="pitfall", help="类型：默认 %s 或库自定义类型" % ", ".join(DEFAULT_TYPES))
    s.add_argument("--agent", default=os.environ.get("SHARED_MEMORY_AGENT", "unknown"))
    s.add_argument("--out")
    s.set_defaults(func=cmd_new)

    s = sub.add_parser("connect", help="连接团队共享库服务端")
    s.add_argument("--server", required=True)
    s.add_argument("--token", required=True)
    s.add_argument("--read-token")
    s.set_defaults(func=cmd_connect)

    s = sub.add_parser("disconnect", help="断开团队共享库（清除 connect 配置）")
    s.set_defaults(func=cmd_disconnect)

    s = sub.add_parser("search", help="检索 active 条目")
    s.add_argument("--project")
    s.add_argument("--tags")
    s.add_argument("--key")
    s.add_argument("--text")
    s.add_argument("--type", help="类型：默认类型或库自定义类型（taxonomy.md 的 ## 类型 段）")
    s.add_argument("--legacy", action="store_true", help="额外 grep 旧项目文档")
    s.add_argument("--include-archived", action="store_true", help="同时返回 superseded 条目")
    s.add_argument("--strict", action="store_true", help="索引与 entries 不一致时以退出码 7 失败")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("get", help="取条目全文")
    s.add_argument("--id")
    s.add_argument("--key")
    s.set_defaults(func=cmd_get)

    s = sub.add_parser("upsert", help="写入或替换条目")
    s.add_argument("--file", required=True)
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--no-replace", action="store_true")
    s.set_defaults(func=cmd_upsert)

    s = sub.add_parser("keys", help="列出主题词表")
    s.add_argument("--usage", action="store_true")
    s.set_defaults(func=cmd_keys)

    s = sub.add_parser("types", help="列出/添加类型（默认 + 库自定义）")
    s.add_argument("--add", help="添加自定义类型，如 team-note")
    s.add_argument("--desc", help="类型描述（可选）")
    s.add_argument("--repair", action="store_true", help="把误入 ## 类型 段的 key 搬回 ## 主题键")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_types)

    s = sub.add_parser("stats", help="库统计")
    s.add_argument("--strict", action="store_true", help="索引与 entries 不一致时以退出码 7 失败")
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("compact", help="归档 superseded 并重建索引")
    s.add_argument("--days", type=int, default=0)
    s.set_defaults(func=cmd_compact)

    s = sub.add_parser("index", help="索引维护")
    s.add_argument("--rebuild", action="store_true")
    s.set_defaults(func=cmd_index)

    s = sub.add_parser("export", help="导出为标准 wiki 目录（Markdown + frontmatter）")
    s.add_argument("--out", required=True, help="导出目录")
    s.add_argument("--project", help="只导出指定项目")
    s.add_argument("--include-archived", action="store_true", help="同时导出 superseded 条目")
    s.set_defaults(func=cmd_export)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "connect":
            cmd_connect(args)
            return 0
        if args.command == "disconnect":
            cmd_disconnect(args)
            return 0
        # 显式 --root / --local 强制本地，避免 connect 后误用远程库
        explicit_local = bool(getattr(args, "local", False)) or bool(getattr(args, "root", None))
        if not explicit_local:
            remote = remote_config()
            if remote and args.command in ("search", "get", "upsert", "keys", "stats", "types"):
                return remote_dispatch(remote, args)
        args.func(args)
    except KbError as exc:
        print("error: %s" % exc.message, file=sys.stderr)
        return exc.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
