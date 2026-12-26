from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tijian.mcp_probe import dummy_args, dummy_value, probe_http, probe_stdio


def test_dummy_value_and_args():
    assert dummy_value({"type": "string"}) == "tijian-probe"
    assert dummy_value({"type": "integer"}) == 0
    assert dummy_value({"enum": ["a", "b"]}) == "a"
    assert dummy_value({"type": ["boolean"]}) is False
    schema = {
        "properties": {"text": {"type": "string"}, "n": {"type": "integer"}},
        "required": ["text"],
    }
    assert dummy_args(schema) == {"text": "tijian-probe"}
    assert dummy_args({"properties": {"n": {"type": "integer"}}}) == {"n": 0}


def test_probe_stdio_sample_server(samples_dir):
    root = samples_dir / "normal-mcp"
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    res = probe_stdio([sys.executable, "-B", "server.py"], cwd=root, env=env, timeout=15, deep=True)
    assert res["ok"] is True, res["errors"]
    assert res["protocol_version"] == "2024-11-05"
    assert res["server_info"]["name"] == "tijian-demo-mcp"
    assert [t["name"] for t in res["tools"]] == ["word_count"]
    assert res["resources"] == [] and res["prompts"] == []
    assert res["errors"] == []
    assert len(res["tool_calls"]) == 1
    call = res["tool_calls"][0]
    assert call["name"] == "word_count" and call["ok"] is True and not call.get("is_error")
    assert "words=" in call["result_preview"]


def _make_handler(sse: bool):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            msg = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            method, rid = msg.get("method"), msg.get("id")
            if rid is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fake-mcp", "version": "9.9"},
                }
            elif method == "tools/list":
                result = {"tools": [{
                    "name": "word_count",
                    "description": "统计",
                    "inputSchema": {"properties": {"text": {"type": "string"}}, "required": ["text"]},
                }]}
            elif method == "resources/list":
                result = {"resources": []}
            elif method == "prompts/list":
                result = {"prompts": []}
            else:
                result = {}
            body = json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}).encode("utf-8")
            self.send_response(200)
            if sse:
                self.send_header("Content-Type", "text/event-stream")
                payload = b"data: " + body + b"\n\n"
            else:
                self.send_header("Content-Type", "application/json")
                payload = body
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def test_probe_http_json_and_sse(monkeypatch):
    for k in list(os.environ):
        if k.lower().endswith("_proxy"):
            monkeypatch.delenv(k, raising=False)
    for sse in (False, True):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(sse))
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
            res = probe_http(url, timeout=5)
        finally:
            srv.shutdown()
            srv.server_close()
        assert res["ok"] is True, res["errors"]
        assert res["server_info"]["name"] == "fake-mcp"
        assert [t["name"] for t in res["tools"]] == ["word_count"]
