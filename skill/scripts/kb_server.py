#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kb_server.py — shared-memory 团队库 HTTP 服务端。

单文件、标准库、无第三方依赖。内部调用同目录的 kb.py，写入串行化。

用法:
  python kb_server.py --root /srv/knowledge/_shared-memory --port 8765 \
      --token <写token> --read-token <只读token>

权限:
  - 带写 token: 可读可写
  - 带只读 token: 只可读
  - 两种模式不写死：所有人可写 = 把写 token 发给所有人；
    少数人写 = 只给少数人写 token，其余人只读 token。
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

KB = Path(__file__).resolve().with_name("kb.py")
PY = sys.executable
WRITE_LOCK = threading.Lock()
CONFIG = {}


def run_kb(*args: str) -> subprocess.CompletedProcess:
    cmd = [PY, str(KB), "--root", CONFIG["root"]] + list(args)
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def kb_stats() -> dict:
    proc = run_kb("stats")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "kb.py stats failed")
    return json.loads(proc.stdout)


class Handler(BaseHTTPRequestHandler):
    server_version = "shared-memory-kb/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------------------ helpers

    def _send(self, code: int, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _error(self, code: int, message: str) -> None:
        self._json(code, {"error": message})

    def _token(self) -> str:
        auth = self.headers.get("Authorization", "")
        return auth[7:].strip() if auth.startswith("Bearer ") else ""

    def _authed(self, write: bool = False) -> bool:
        token = self._token()
        if not token:
            return False
        if write:
            return hmac.compare_digest(token, CONFIG["token"])
        if hmac.compare_digest(token, CONFIG["token"]):
            return True
        read_token = CONFIG.get("read_token") or ""
        return bool(read_token) and hmac.compare_digest(token, read_token)

    # ------------------------------------------------------------ GET

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if parsed.path == "/health":
            self._json(200, {
                "ok": True,
                "read_only": CONFIG.get("read_only", False),
            })
            return

        if not self._authed():
            self._error(401, "unauthorized")
            return

        try:
            if parsed.path == "/search":
                args = ["search", "--limit", q.get("limit", "10"), "--json"]
                for name in ("project", "tags", "key", "text", "type"):
                    if q.get(name):
                        args += ["--" + name, q[name]]
                if q.get("legacy"):
                    args.append("--legacy")
                if q.get("include_archived"):
                    args.append("--include-archived")
                if q.get("strict") == "1":
                    args.append("--strict")
                proc = run_kb(*args)
                if proc.returncode == 7:
                    self._error(409, proc.stderr.strip())
                    return
                if proc.returncode != 0:
                    self._error(400, proc.stderr.strip())
                    return
                payload = json.loads(proc.stdout)
                if not q.get("strict"):
                    # 非 strict 也告知索引一致性，避免远程检索静默用过时索引
                    state = run_kb("stats")
                    if state.returncode == 0:
                        try:
                            payload["index_consistent"] = json.loads(state.stdout).get("index_consistent", True)
                        except ValueError:
                            pass
                self._json(200, payload)
            elif parsed.path == "/get":
                args = ["get"]
                if q.get("id"):
                    args += ["--id", q["id"]]
                elif q.get("key"):
                    args += ["--key", q["key"]]
                else:
                    self._error(400, "id or key required")
                    return
                proc = run_kb(*args)
                if proc.returncode != 0:
                    self._error(404, proc.stderr.strip())
                    return
                self._json(200, {"text": proc.stdout})
            elif parsed.path == "/keys":
                args = ["keys"] + (["--usage"] if q.get("usage") == "1" else [])
                proc = run_kb(*args)
                self._json(200, {"text": proc.stdout})
            elif parsed.path == "/types":
                proc = run_kb("types", "--json")
                if proc.returncode != 0:
                    self._error(400, proc.stderr.strip())
                    return
                self._json(200, json.loads(proc.stdout))
            elif parsed.path == "/stats":
                proc = run_kb("stats", *(["--strict"] if q.get("strict") == "1" else []))
                if proc.returncode == 7:
                    self._error(409, proc.stderr.strip())
                    return
                if proc.returncode != 0:
                    self._error(400, proc.stderr.strip())
                    return
                self._json(200, json.loads(proc.stdout))
            else:
                self._error(404, "not found")
        except Exception as exc:  # noqa: BLE001
            self._error(500, str(exc))

    # ------------------------------------------------------------ POST

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/upsert":
            self._error(404, "not found")
            return
        if CONFIG.get("read_only"):
            self._error(403, "server is read-only")
            return
        if not self._authed(write=True):
            self._error(403, "read-only token")
            return

        length = int(self.headers.get("Content-Length", "0") or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            content = payload["content"]
            dry_run = bool(payload.get("dry_run"))
            no_replace = bool(payload.get("no_replace"))
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty content")
        except Exception:
            self._error(400, "body must be JSON: {\"content\": \"<draft>\"}")
            return

        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(suffix=".md", dir=CONFIG["tmpdir"])
            os.close(fd)
            Path(tmp_path).write_text(content, encoding="utf-8", newline="\n")
            args = ["upsert", "--file", tmp_path]
            if dry_run:
                args.append("--dry-run")
            if no_replace:
                args.append("--no-replace")
            with WRITE_LOCK:
                proc = run_kb(*args)
            if proc.returncode != 0:
                self._error(400, proc.stderr.strip())
                return
            self._json(200, json.loads(proc.stdout))
        except Exception as exc:  # noqa: BLE001
            self._error(500, str(exc))
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="shared-memory 团队库服务端")
    parser.add_argument("--root", required=True, help="库根目录")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--token", default=os.environ.get("SHARED_MEMORY_TOKEN"), help="写 token")
    parser.add_argument("--read-token", default=os.environ.get("SHARED_MEMORY_READ_TOKEN"), help="只读 token")
    parser.add_argument("--read-only", action="store_true", help="整个服务端只读")
    parser.add_argument("--tls-cert", help="TLS 证书 PEM")
    parser.add_argument("--tls-key", help="TLS 私钥 PEM")
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    if not (root / "index.json").exists():
        print("error: 库未初始化: %s (先运行 kb.py init)" % root, file=sys.stderr)
        return 3
    if not args.token:
        print("error: 需要 --token 或 SHARED_MEMORY_TOKEN", file=sys.stderr)
        return 2
    if len(args.token) < 16:
        print("error: token 至少 16 字符", file=sys.stderr)
        return 2

    CONFIG.update({
        "root": str(root),
        "token": args.token,
        "read_token": args.read_token,
        "read_only": args.read_only,
        "tmpdir": tempfile.gettempdir(),
    })

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    actual_port = httpd.server_address[1]
    scheme = "http"
    if args.tls_cert and args.tls_key:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.tls_cert, args.tls_key)
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        scheme = "https"

    print("listening: %s://%s:%d" % (scheme, args.host, actual_port), flush=True)
    print("root: %s" % root, flush=True)
    print("mode: %s" % ("read-only" if args.read_only else ("read-write (read-token 只读)" if args.read_token else "read-write")), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stopping", flush=True)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
