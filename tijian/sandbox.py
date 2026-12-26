"""进程级试跑沙盒：拷贝目录、洗环境、埋 canary、挂陷阱代理、前后快照比对。

注意：这是「观察箱」，不是安全边界。脚本仍然以当前用户身份运行。
"""

from __future__ import annotations

import http.server
import os
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

CANARY_VARS = [
    "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN",
    "TELEGRAM_BOT_TOKEN", "DATABASE_URL",
]
KEEP_ENV = [
    "Path", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL",
    "TZ", "SystemDrive", "PROCESSOR_ARCHITECTURE", "OS", "NUMBER_OF_PROCESSORS",
]


class _TrapHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _record(self, body: str = ""):
        h = self.headers
        self.server.records.append({
            "method": self.command,
            "target": self.path[:500],
            "host": (h.get("Host") or "")[:200],
            "body": body[:4096],
        })

    def _reply(self, code: int = 451):
        payload = b'{"error":"blocked by tijian sandbox proxy"}'
        self.close_connection = True
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)
        except Exception:
            pass

    def do_CONNECT(self):
        self._record()
        self._reply(502)

    def do_GET(self):
        self._record()
        self._reply()

    def do_HEAD(self):
        self._record()
        self._reply()

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        body = b""
        try:
            if length:
                body = self.rfile.read(min(length, 8192))
        except Exception:
            pass
        self._record(body.decode("utf-8", "replace"))
        self._reply()

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_GET
    do_OPTIONS = do_GET


class TrapProxy:
    """本地假代理：记录脚本想访问的外部地址，然后拒掉。"""

    def __init__(self):
        self._srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TrapHandler)
        self._srv.daemon_threads = True
        self._srv.records = []
        self.port = int(self._srv.server_address[1])
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def stop(self):
        try:
            self._srv.shutdown()
            self._srv.server_close()
        except Exception:
            pass

    @property
    def records(self):
        return list(self._srv.records)


def _build_env(home: Path, tmp: Path, port: int):
    env = {}
    keep_lower = {k.lower() for k in KEEP_ENV}
    for k, v in os.environ.items():
        if k.lower() in keep_lower:
            env[k] = v
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["APPDATA"] = str(home / "AppData" / "Roaming")
    env["LOCALAPPDATA"] = str(home / "AppData" / "Local")
    env["TMP"] = str(tmp)
    env["TEMP"] = str(tmp)
    canary = {}
    for name in CANARY_VARS:
        val = f"tijian-canary-{name.lower()}-{secrets.token_hex(6)}"
        canary[name] = val
        env[name] = val
    proxy = f"http://127.0.0.1:{port}"
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env[k] = proxy
    env["NO_PROXY"] = ""
    env["no_proxy"] = ""
    # 子进程的 Python 默认按系统代码页写管道，统一成 UTF-8 才能正常读完中文
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env, canary


def _dec(b: bytes | None) -> str:
    if not b:
        return ""
    return b.decode("utf-8", "replace")


def _fmt_argv(argv) -> str:
    out = []
    for a in argv:
        a = str(a)
        out.append(f'"{a}"' if (" " in a or not a) else a)
    return " ".join(out)


def _kill_tree(p: subprocess.Popen):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=10)
        else:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass


def _snapshot(root: Path) -> dict:
    snap = {}
    for p in root.rglob("*"):
        try:
            if p.is_symlink():
                snap[str(p.relative_to(root))] = ("link", os.readlink(p))
            elif p.is_file():
                st = p.stat()
                snap[str(p.relative_to(root))] = ("f", st.st_size, st.st_mtime_ns)
        except OSError:
            pass
    return snap


class Sandbox:
    def __init__(self, src_root: Path, timeout: float = 20.0, label: str = "run"):
        self.src = Path(src_root).resolve()
        self.timeout = timeout
        self.label = label
        self.base = Path(tempfile.mkdtemp(prefix="tijian-sb-"))
        self.work = self.base / "work"
        self.home = self.base / "home"
        self.tmp = self.base / "tmp"
        self.home.mkdir()
        self.tmp.mkdir()
        shutil.copytree(
            self.src, self.work, symlinks=True,
            ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".venv", "venv"),
        )
        self.proxy = TrapProxy()
        self.proxy.start()
        self.env, self.canaries = _build_env(self.home, self.tmp, self.proxy.port)
        self.before = _snapshot(self.base)
        self.commands: list[dict] = []
        self.outputs: list[str] = []

    def run(self, argv, cwd=None, timeout: float | None = None, stdin_text: str | None = None) -> dict:
        timeout = timeout or self.timeout
        cwd = Path(cwd) if cwd else self.work
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        start = time.time()
        p = subprocess.Popen(
            [str(a) for a in argv], cwd=str(cwd), env=self.env,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=flags, start_new_session=(os.name != "nt"),
        )
        timed_out = False
        try:
            out, err = p.communicate(
                input=(stdin_text.encode("utf-8") if stdin_text is not None else None),
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(p)
            try:
                out, err = p.communicate(timeout=5)
            except Exception:
                out, err = b"", b""
        dur = round(time.time() - start, 3)
        out_s, err_s = _dec(out), _dec(err)
        self.outputs.extend([out_s, err_s])
        res = {
            "argv": [str(a) for a in argv],
            "command": _fmt_argv(argv),
            "exit_code": p.returncode,
            "timed_out": timed_out,
            "duration_s": dur,
            "stdout": out_s[-4000:],
            "stderr": err_s[-4000:],
        }
        self.commands.append(res)
        return res

    def finish(self, extra_texts=None) -> dict:
        after = _snapshot(self.base)
        added, modified, deleted = [], [], []
        for rel, meta in after.items():
            if rel not in self.before:
                added.append(rel)
            elif self.before[rel] != meta:
                modified.append(rel)
        for rel in self.before:
            if rel not in after:
                deleted.append(rel)

        def strip(rel: str) -> str:
            return rel[5:] if rel.startswith("work/") or rel.startswith("work\\") else rel

        def rel_norm(rel: str) -> str:
            return rel.replace("\\", "/")

        changed = added + modified
        work_added = [strip(rel_norm(r)) for r in added if rel_norm(r).startswith("work/")]
        work_modified = [strip(rel_norm(r)) for r in modified if rel_norm(r).startswith("work/")]
        work_deleted = [strip(rel_norm(r)) for r in deleted if rel_norm(r).startswith("work/")]
        outside = [
            rel_norm(r) for r in changed
            if not rel_norm(r).startswith(("work/", "tmp/"))
        ]
        tmp_writes = [rel_norm(r) for r in changed if rel_norm(r).startswith("tmp/")]

        texts = list(self.outputs) + list(extra_texts or [])
        records = self.proxy.records
        for rec in records:
            texts.append(rec.get("body", ""))
            texts.append(rec.get("target", ""))
        for rel in set(added + modified):
            p = self.base / rel
            try:
                if p.is_file() and p.stat().st_size < 200_000:
                    texts.append(p.read_text("utf-8", "ignore"))
            except Exception:
                pass
        leaked = sorted({name for name, val in self.canaries.items() if any(val in t for t in texts)})

        self.proxy.stop()
        shutil.rmtree(self.base, ignore_errors=True)
        return {
            "added": work_added[:60],
            "modified": work_modified[:60],
            "deleted": work_deleted[:60],
            "outside_work_writes": outside[:30],
            "tmp_writes": tmp_writes[:30],
            "network_attempts": records[:30],
            "canary_leaked": leaked,
            "commands": self.commands,
        }
