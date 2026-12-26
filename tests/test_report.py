from __future__ import annotations

from tijian.report import render_md, render_text


def _result(**over):
    result = {
        "tool": "tijian",
        "version": "0.1.0",
        "generated_at": "2026-01-01 00:00:00",
        "target": {
            "path": "samples/demo", "type": "skill", "type_reason": "发现 SKILL.md",
            "name": "demo", "files_scanned": 1, "files_skipped": 0,
            "bytes": 10, "skipped": [],
        },
        "manifest": {},
        "risk": {
            "score": 3, "band": "low", "label": "低风险",
            "breakdown": {"static": 0, "capability": 3, "sandbox": 0, "rules_hit": 0},
            "items": [],
        },
        "permissions": {"caps": {}, "tool_caps": []},
        "static": {"findings": []},
        "sandbox": {"ran": False, "note": "已跳过（--no-run）", "result": {}},
        "mcp": None,
        "recommendation": "低风险：可以使用。",
    }
    result.update(over)
    return result


def test_render_text_basics():
    txt = render_text(_result())
    assert "体检报告" in txt and "demo" in txt
    assert "3 / 100" in txt
    assert "未命中任何规则" in txt
    assert "已跳过" in txt
    assert "未发现明显权限使用" in txt


def test_render_md_with_findings_sandbox_mcp():
    res = _result(
        static={"findings": [{
            "rule_id": "HR-001", "title": "批量注册", "group": "高危模式",
            "severity": "critical", "description": "说明", "count": 2,
            "locs": [{"file": "SKILL.md", "line": 3, "snippet": "a|b"}],
        }]},
        sandbox={"ran": True, "note": "", "result": {
            "command": "python x.py", "exit_code": 0, "duration_s": 0.1,
            "timed_out": False, "stdout": "ok", "stderr": "",
            "added": ["out.txt"], "modified": [], "deleted": [],
            "outside_work_writes": [], "network_attempts": [], "canary_leaked": [],
        }},
        mcp={
            "transport": "stdio", "ok": True, "protocol_version": "2024-11-05",
            "server_info": {"name": "srv", "version": "1"},
            "tools": [{"name": "t1", "description": "d", "inputSchema": {"properties": {"x": {"type": "string"}}}}],
            "resources": [], "prompts": [],
            "tool_calls": [{"name": "t1", "ok": True, "is_error": False, "result_preview": "words=1"}],
            "errors": [],
        },
    )
    md = render_md(res)
    assert md.startswith("# 体检报告：demo")
    assert "## 风险分 3 / 100 — 低风险" in md
    assert "HR-001" in md and "批量注册" in md
    assert "python x.py" in md
    assert "srv" in md and "words=1" in md


def test_render_md_escapes_pipes():
    res = _result()
    res["permissions"]["caps"]["fs_read"] = {
        "label": "读取文件", "present": True, "values": ["a|b|c"], "hits": [],
    }
    md = render_md(res)
    assert "a/b/c" in md
    assert "a|b|c" not in md
