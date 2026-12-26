from __future__ import annotations

import sys

from tijian.manifest import (
    build_manifest,
    collect_files,
    decode_bytes,
    detect_target_type,
    parse_allowed,
    parse_frontmatter,
    resolve_mcp_command,
    split_command,
)


def test_decode_bytes_rejects_binary():
    assert decode_bytes(b"\x00\x01\x02") is None
    assert decode_bytes("中文 utf8".encode("utf-8")) == "中文 utf8"
    assert decode_bytes("中文 gbk".encode("gbk")) == "中文 gbk"


def test_collect_files_skips_binary_and_cache(tmp_path):
    (tmp_path / "a.md").write_text("hello", encoding="utf-8")
    (tmp_path / "bin.png").write_bytes(b"\x89PNG\r\n" + b"\x00" * 10)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("should skip", encoding="utf-8")
    (tmp_path / "nul.txt").write_bytes(b"abc\x00def")
    files, skipped, total = collect_files(tmp_path)
    assert [f.rel for f in files] == ["a.md"]
    reasons = {s["rel"]: s["reason"] for s in skipped}
    assert reasons["bin.png"] == "二进制文件"
    assert reasons["nul.txt"] == "二进制内容"
    assert total == 5


def test_frontmatter_parsing():
    text = (
        "---\nname: demo\ndescription: 一个 demo\n"
        "allowed-tools: [Read, Write, Bash]\nsmoke: python run.py\n---\n\n# body\n"
    )
    fm, body = parse_frontmatter(text)
    assert fm["name"] == "demo"
    assert fm["description"] == "一个 demo"
    assert parse_allowed(fm) == ["Read", "Write", "Bash"]
    assert fm["smoke"] == "python run.py"
    assert body.strip() == "# body"


def test_frontmatter_list_items():
    text = "---\nname: x\nallowed-tools:\n  - Read\n  - Bash\n---\nbody"
    fm, _ = parse_frontmatter(text)
    assert parse_allowed(fm) == ["Read", "Bash"]


def test_frontmatter_no_frontmatter():
    fm, body = parse_frontmatter("# just body")
    assert fm == {} and body == "# just body"


def test_detect_type_of_samples(samples_dir):
    for name, expected in (("normal-skill", "skill"), ("bad-skill", "skill"), ("normal-mcp", "mcp")):
        root = samples_dir / name
        files, _, _ = collect_files(root)
        typ, reason = detect_target_type(root, files)
        assert typ == expected, (name, reason)
    typ, reason = detect_target_type(samples_dir / "normal-skill", [], force="mcp")
    assert typ == "mcp" and "指定" in reason


def test_build_manifest_skill(samples_dir):
    root = samples_dir / "normal-skill"
    files, _, _ = collect_files(root)
    m = build_manifest(root, files, "skill")
    assert m["name"] == "notes-summary"
    assert m["skill_md"] == "SKILL.md"
    assert m["smoke"] == "python scripts/summarize.py sample_notes.md"
    assert m["allowed_tools"] == ["Read", "Write"]


def test_resolve_mcp_command(samples_dir):
    root = samples_dir / "normal-mcp"
    argv, src = resolve_mcp_command(root)
    assert argv == [sys.executable, "server.py"]
    assert src == "mcp.json:tijian-demo"
    argv2, src2 = resolve_mcp_command(root, "python other.py")
    assert argv2[0] == sys.executable and argv2[1:] == ["other.py"]
    assert src2 == "命令行 --mcp-cmd"


def test_split_command_replaces_python():
    parts = split_command("python -m foo bar")
    assert parts[0] == sys.executable
    assert parts[1:] == ["-m", "foo", "bar"]
