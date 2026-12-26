from __future__ import annotations

import json

import pytest

from tijian.rules import default_rules_path, load_rules


def _write_rules(tmp_path, rules):
    p = tmp_path / "rules.json"
    p.write_text(
        json.dumps({"version": 1, "weights": {"high": 18}, "rules": rules}, ensure_ascii=False),
        encoding="utf-8",
    )
    return p


def test_default_rules_load():
    data = load_rules()
    assert data["_path"] == str(default_rules_path())
    ids = [r["id"] for r in data["rules"]]
    for expected in ("HR-001", "HR-002", "HR-003", "HR-004", "HR-005"):
        assert expected in ids
    assert len(ids) == len(set(ids))
    assert data["weights"]["critical"] == 35
    for r in data["rules"]:
        assert r["applies_to"] == ["skill", "mcp"]
        assert r["severity"] in data["weights"]
        if r.get("special") != "invisible_unicode":
            assert r["_compiled"]


def test_custom_rules_default_applies_to(tmp_path):
    p = _write_rules(tmp_path, [{"id": "T-1", "title": "t", "severity": "high", "patterns": ["foo"]}])
    data = load_rules(p)
    rule = data["rules"][0]
    assert rule["applies_to"] == ["skill", "mcp"]
    assert rule["_compiled"][0].search("xxFOOyy")


def test_bad_regex_raises_with_rule_id(tmp_path):
    p = _write_rules(tmp_path, [{"id": "T-BAD", "title": "t", "severity": "high", "patterns": ["("]}])
    with pytest.raises(ValueError, match="T-BAD"):
        load_rules(p)
