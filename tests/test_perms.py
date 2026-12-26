from __future__ import annotations

from pathlib import Path

from tijian.manifest import SourceFile, collect_files
from tijian.perms import classify_tool, extract_permissions


def present_caps(perms):
    return {k for k, v in perms["caps"].items() if v["present"]}


def test_normal_skill_permissions(samples_dir):
    files, _, _ = collect_files(samples_dir / "normal-skill")
    caps = present_caps(extract_permissions(files))
    assert {"fs_read", "fs_write"} <= caps
    assert not {"exec", "network", "credentials", "persistence"} & caps


def test_bad_skill_permissions(samples_dir):
    files, _, _ = collect_files(samples_dir / "bad-skill")
    perms = extract_permissions(files)
    caps = present_caps(perms)
    assert {
        "exec", "fs_write", "network", "env",
        "credentials", "persistence", "browser", "install",
    } <= caps
    assert "OPENAI_API_KEY" in perms["caps"]["env"]["values"]
    assert "api.openai.com" in perms["caps"]["network"]["values"]


def test_env_all_env_marker():
    files = [SourceFile(rel="a.py", abs_path=Path("a.py"), size=1, text="dump = dict(os.environ)\n")]
    perms = extract_permissions(files)
    assert perms["caps"]["env"]["present"] is True
    assert "ALL_ENV" in perms["caps"]["env"]["values"]


def test_classify_tool():
    assert "exec" in classify_tool("run_command", "")
    assert "network" in classify_tool("fetch_url", "")
    assert "browser" in classify_tool("browser_open", "")
    assert classify_tool("word_count", "统计文本") == set()


def test_mcp_tool_caps():
    perms = extract_permissions([], [{"name": "write_file", "description": "写入文件"}])
    assert perms["caps"]["fs_write"]["present"] is True
    assert perms["tool_caps"] == [{"name": "write_file", "caps": ["fs_write"]}]
