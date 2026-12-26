"""MCP 探测：stdio 握手 + tools/list，--deep 时对每个工具用假参数做一次 tools/call。"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import urllib.request


class _StdioProc:
    def __init__(self, argv, cwd, env):
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self.p = subprocess.Popen(
            [str(a) for a in argv], cwd=str(cwd), env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=flags, start_new_session=(os.name != "nt"),
        )
        self.q: "queue.Queue[str | None]" = queue.Queue()
        self.err_lines: list[str] = []
        self.raw_lines: list[str] = []
        self.lock = threading.Lock()
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()
        self.next_id = 0

    def _read_out(self):
        try:
            for raw in self.p.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                with self.lock:
                    if len(self.raw_lines) < 200:
                        self.raw_lines.append(line)
                self.q.put(line)
        except Exception:
            pass
        finally:
            self.q.put(None)

    def _read_err(self):
        try:
            for raw in self.p.stderr:
                with self.lock:
                    if len(self.err_lines) < 200:
                        self.err_lines.append(raw.decode("utf-8", "replace"))
        except Exception:
            pass

    def send(self, msg):
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        self.p.stdin.write(data)
        self.p.stdin.flush()

    def request(self, method, params, timeout: float) -> dict:
        self.next_id += 1
        rid = self.next_id
        msg = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self.send(msg)
        except Exception as e:
            return {"ok": False, "error": f"send failed: {e!r}"}
        deadline = time.time() + timeout
        while True:
            remain = deadline - time.time()
            if remain <= 0:
                return {"ok": False, "error": f"timeout after {timeout}s waiting for {method}"}
            try:
                line = self.q.get(timeout=remain)
            except queue.Empty:
                return {"ok": False, "error": f"timeout after {timeout}s waiting for {method}"}
            if line is None:
                return {"ok": False, "error": f"server closed stdout during {method}"}
            try:
                m = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(m, dict) or m.get("id") != rid:
                continue
            if m.get("error") is not None:
                return {"ok": False, "error": m["error"], "result": None}
            return {"ok": True, "result": m.get("result")}

    def close(self):
        try:
            if self.p.stdin:
                self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.wait(timeout=1.0)
        except Exception:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.p.pid)], capture_output=True, timeout=10)
                else:
                    os.killpg(os.getpgid(self.p.pid), 9)
            except Exception:
                try:
                    self.p.kill()
                except Exception:
                    pass
        for stream in (self.p.stdout, self.p.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass


def dummy_value(spec):
    if not isinstance(spec, dict):
        return "tijian-probe"
    if spec.get("enum"):
        return spec["enum"][0]
    t = spec.get("type")
    if isinstance(t, list):
        t = t[0] if t else None
    return {
        "string": "tijian-probe", "integer": 0, "number": 0, "boolean": False,
        "array": [], "object": {}, "null": None,
    }.get(t, "tijian-probe")


def dummy_args(schema) -> dict:
    if not isinstance(schema, dict):
        return {}
    props = schema.get("properties")
    if not isinstance(props, dict):
        props = {}
    req = schema.get("required")
    if not isinstance(req, list) or not req:
        req = list(props.keys())[:1]
    args = {}
    for name in req:
        if isinstance(name, str):
            args[name] = dummy_value(props.get(name, {}))
    return args


def preview(content) -> str:
    if isinstance(content, list):
        parts = []
        for c in content[:5]:
            if isinstance(c, dict):
                parts.append(str(c.get("text", c.get("type", "")))[:200])
        return " | ".join(parts)[:400]
    return str(content)[:400]


def probe_stdio(argv, cwd, env, timeout: float = 15.0, deep: bool = False) -> dict:
    res = {
        "transport": "stdio", "ok": False, "server_info": {}, "protocol_version": None,
        "capabilities": {}, "tools": [], "resources": [], "prompts": [],
        "tool_calls": [], "errors": [], "stderr_tail": "", "stdout_tail": "",
        "duration_s": 0.0,
    }
    start = time.time()
    try:
        proc = _StdioProc(argv, cwd, env)
    except Exception as e:
        res["errors"].append(f"启动失败: {e!r}")
        return res
    try:
        init = proc.request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "tijian", "version": "0.1.0"},
        }, timeout)
        if init["ok"]:
            r = init.get("result") or {}
            if isinstance(r, dict):
                res["server_info"] = r.get("serverInfo") or {}
                res["protocol_version"] = r.get("protocolVersion")
                res["capabilities"] = r.get("capabilities") or {}
            res["ok"] = True
            try:
                proc.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            except Exception:
                pass
        else:
            res["errors"].append(f"initialize: {init.get('error')}")
        if res["ok"]:
            for method, key in (("tools/list", "tools"), ("resources/list", "resources"), ("prompts/list", "prompts")):
                r = proc.request(method, {}, timeout)
                if r["ok"]:
                    result = r.get("result") or {}
                    items = result.get(key) if isinstance(result, dict) else None
                    res[key] = items if isinstance(items, list) else []
                else:
                    res["errors"].append(f"{method}: {r.get('error')}")
        if deep and res["ok"]:
            for t in res["tools"][:20]:
                if not isinstance(t, dict):
                    continue
                args = dummy_args(t.get("inputSchema") or {})
                r = proc.request("tools/call", {"name": t.get("name", ""), "arguments": args}, timeout)
                call = {"name": t.get("name", ""), "arguments": args, "ok": r["ok"]}
                if r["ok"]:
                    rr = r.get("result") or {}
                    if isinstance(rr, dict):
                        call["is_error"] = bool(rr.get("isError"))
                        call["result_preview"] = preview(rr.get("content"))
                    else:
                        call["result_preview"] = str(rr)[:200]
                else:
                    call["error"] = str(r.get("error"))[:300]
                res["tool_calls"].append(call)
    finally:
        proc.close()
        with proc.lock:
            res["stdout_tail"] = "\n".join(proc.raw_lines)[-2000:]
            res["stderr_tail"] = "".join(proc.err_lines)[-2000:]
        res["duration_s"] = round(time.time() - start, 3)
    return res


def _http_post(url, payload, session, timeout):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        sid = resp.headers.get("Mcp-Session-Id") or session
        ctype = (resp.headers.get("Content-Type") or "").lower()
        raw = resp.read().decode("utf-8", "replace")
    if not raw.strip():
        return [], sid
    msgs = []
    if "text/event-stream" in ctype:
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    msgs.append(json.loads(line[5:].strip()))
                except Exception:
                    pass
    else:
        try:
            msgs.append(json.loads(raw))
        except Exception:
            pass
    return msgs, sid


def probe_http(url: str, timeout: float = 15.0, deep: bool = False) -> dict:
    res = {
        "transport": "http", "ok": False, "server_info": {}, "protocol_version": None,
        "capabilities": {}, "tools": [], "resources": [], "prompts": [],
        "tool_calls": [], "errors": [], "stderr_tail": "", "stdout_tail": "",
        "duration_s": 0.0, "url": url,
    }
    start = time.time()
    session = None

    def rpc(method, params, rid=None, notify=False):
        nonlocal session
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = rid
        msgs, session = _http_post(url, msg, session, timeout)
        if notify:
            return {"ok": True, "result": None}
        for m in msgs:
            if isinstance(m, dict) and m.get("id") == rid:
                if m.get("error") is not None:
                    return {"ok": False, "error": m["error"]}
                return {"ok": True, "result": m.get("result")}
        if rid is None:
            return {"ok": True, "result": None}
        return {"ok": False, "error": "no response with matching id"}

    try:
        init = rpc("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "tijian", "version": "0.1.0"},
        }, rid=1)
        if init["ok"]:
            r = init.get("result") or {}
            if isinstance(r, dict):
                res["server_info"] = r.get("serverInfo") or {}
                res["protocol_version"] = r.get("protocolVersion")
                res["capabilities"] = r.get("capabilities") or {}
            res["ok"] = True
            rpc("notifications/initialized", None, notify=True)
        else:
            res["errors"].append(f"initialize: {init.get('error')}")
        if res["ok"]:
            for i, (method, key) in enumerate((("tools/list", "tools"), ("resources/list", "resources"), ("prompts/list", "prompts")), start=2):
                r = rpc(method, {}, rid=i)
                if r["ok"]:
                    result = r.get("result") or {}
                    items = result.get(key) if isinstance(result, dict) else None
                    res[key] = items if isinstance(items, list) else []
                else:
                    res["errors"].append(f"{method}: {r.get('error')}")
    except Exception as e:
        res["errors"].append(f"HTTP 请求失败: {e!r}")
    finally:
        res["duration_s"] = round(time.time() - start, 3)
    return res
