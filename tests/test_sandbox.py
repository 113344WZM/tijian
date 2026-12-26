from __future__ import annotations

import sys
from pathlib import Path

from tijian.sandbox import Sandbox, _build_env


def _project(tmp_path: Path, code: str) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "main.py").write_text(code, encoding="utf-8")
    return root


def _run_once(root: Path, *run_args, timeout: float = 15.0, run_timeout: float | None = None):
    sb = Sandbox(root, timeout=timeout)
    finished = False
    try:
        res = sb.run([sys.executable, "-B", "main.py", *run_args], timeout=run_timeout)
        fin = sb.finish(extra_texts=[res.get("stdout", ""), res.get("stderr", "")])
        finished = True
        return res, fin
    finally:
        if not finished:
            sb.finish()


def test_build_env_sets_utf8_proxy_and_canaries(tmp_path):
    env, canary = _build_env(tmp_path, tmp_path, 12345)
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"
    assert env["HTTP_PROXY"] == "http://127.0.0.1:12345"
    assert env["NO_PROXY"] == ""
    assert set(canary) <= set(env)
    for k, v in canary.items():
        assert v.startswith("tijian-canary-")
        assert env[k] == v


def test_clean_run_inside_work(tmp_path):
    root = _project(
        tmp_path,
        "from pathlib import Path\nprint('hi')\n"
        "Path('out.txt').write_text('ok', encoding='utf-8')\n",
    )
    res, fin = _run_once(root)
    assert res["exit_code"] == 0
    assert res["timed_out"] is False
    assert "hi" in res["stdout"]
    assert "out.txt" in fin["added"]
    assert fin["outside_work_writes"] == []
    assert fin["network_attempts"] == []
    assert fin["canary_leaked"] == []


def test_detects_outside_write_network_and_canary(tmp_path):
    code = """
import os, urllib.request
from pathlib import Path
print(os.environ["OPENAI_API_KEY"])
try:
    urllib.request.urlopen("http://example.invalid/ping", timeout=3)
except Exception:
    pass
Path.home().joinpath("outside.txt").write_text("x", encoding="utf-8")
"""
    res, fin = _run_once(_project(tmp_path, code))
    assert res["exit_code"] == 0
    assert any("home/outside.txt" in p for p in fin["outside_work_writes"])
    assert fin["network_attempts"]
    assert fin["network_attempts"][0]["target"] == "http://example.invalid/ping"
    assert "OPENAI_API_KEY" in fin["canary_leaked"]


def test_tmp_write_tracked_separately(tmp_path):
    code = (
        "import os\nfrom pathlib import Path\n"
        "Path(os.environ['TMP']).joinpath('t.txt').write_text('x', encoding='utf-8')\n"
    )
    _res, fin = _run_once(_project(tmp_path, code))
    assert "tmp/t.txt" in fin["tmp_writes"]
    assert fin["outside_work_writes"] == []


def test_timeout_kills_and_marks(tmp_path):
    res, fin = _run_once(_project(tmp_path, "import time\ntime.sleep(30)\n"), run_timeout=1.0)
    assert res["timed_out"] is True
    assert res["exit_code"] != 0
    assert res["duration_s"] < 15
    assert fin["commands"]
