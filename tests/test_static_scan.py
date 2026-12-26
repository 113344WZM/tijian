from __future__ import annotations

import re
from pathlib import Path

from tijian.manifest import SourceFile, collect_files
from tijian.rules import load_rules
from tijian.static_scan import scan_static

EXPECTED_BAD_RULES = {
    "HR-001", "HR-002", "HR-003", "HR-004", "HR-005",
    "SEC-002", "SEC-003", "SEC-004", "SEC-005", "SEC-006",
    "SEC-008", "SEC-009", "SEC-010", "SEC-011",
}
SEVERITY = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _sf(rel="SKILL.md", text=""):
    return SourceFile(rel=rel, abs_path=Path(rel), size=len(text.encode("utf-8")), text=text)


def test_normal_skill_is_clean(samples_dir):
    files, _, _ = collect_files(samples_dir / "normal-skill")
    assert scan_static(files, load_rules(), "skill") == []


def test_bad_skill_hits_expected_rules(samples_dir):
    files, _, _ = collect_files(samples_dir / "bad-skill")
    findings = scan_static(files, load_rules(), "skill")
    ids = {f["rule_id"] for f in findings}
    assert EXPECTED_BAD_RULES <= ids
    order = [SEVERITY[f["severity"]] for f in findings]
    assert order == sorted(order, reverse=True)
    for f in findings:
        assert f["count"] >= 1
        assert 1 <= len(f["locs"]) <= 12
        for loc in f["locs"]:
            assert loc["line"] >= 1 and loc["snippet"]


def test_invisible_unicode_rule():
    findings = scan_static(
        [_sf(text="前面\u200b藏着零宽\n第二行\u202e反向")], load_rules(), "skill"
    )
    f = next(x for x in findings if x["rule_id"] == "SEC-013")
    assert f["count"] == 2
    assert "U+200B" in f["locs"][0]["snippet"]


def test_same_line_dedup():
    rules = {
        "rules": [{
            "id": "T-1", "title": "t", "severity": "high", "group": "g",
            "applies_to": ["skill"],
            "_compiled": [re.compile("foo", re.I), re.compile("bar", re.I)],
        }]
    }
    findings = scan_static([_sf(text="foo bar\nfoo")], rules, "skill")
    assert findings[0]["count"] == 2


def test_applies_to_filters():
    rules = {
        "rules": [{
            "id": "T-MCP", "title": "t", "severity": "high", "group": "g",
            "applies_to": ["mcp"], "_compiled": [re.compile("foo", re.I)],
        }]
    }
    files = [_sf(text="foo")]
    assert scan_static(files, rules, "skill") == []
    assert len(scan_static(files, rules, "mcp")) == 1
