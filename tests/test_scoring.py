from __future__ import annotations

from tijian.rules import load_rules
from tijian.scoring import band_for, compute_risk, recommendation


def _perms(**caps):
    out = {"caps": {}}
    for k, v in caps.items():
        out["caps"][k] = {"label": k, **v}
    return out


def _cap(present=True, values=None):
    return {"present": present, "hits": [], "values": list(values or [])}


def test_band_for_thresholds():
    assert band_for(100)[0] == "critical"
    assert band_for(75)[0] == "critical"
    assert band_for(74.9)[0] == "high"
    assert band_for(45)[0] == "high"
    assert band_for(44.9)[0] == "medium"
    assert band_for(15)[0] == "medium"
    assert band_for(14.9)[0] == "low"
    assert band_for(0)[0] == "low"


def test_empty_risk_is_zero():
    risk = compute_risk([], _perms(), None, load_rules())
    assert risk["score"] == 0 and risk["band"] == "low"
    assert risk["breakdown"] == {"static": 0.0, "capability": 0.0, "sandbox": 0.0, "rules_hit": 0}


def test_static_cap_and_repeat_bonus():
    rules = load_rules()
    f = {"rule_id": "HR-001", "title": "批量注册", "severity": "critical", "count": 2}
    risk = compute_risk([f], _perms(), None, rules)
    assert risk["breakdown"]["static"] == 52.5  # 35 + 17.5
    three = [
        {"rule_id": f"R-{i}", "title": "x", "severity": "critical", "count": 1}
        for i in range(3)
    ]
    risk = compute_risk(three, _perms(), None, rules)
    assert risk["breakdown"]["static"] == 70.0
    assert any(it.get("kind") == "cap" for it in risk["items"])


def test_duplicate_rule_id_counted_once():
    f = {"rule_id": "HR-002", "title": "x", "severity": "critical", "count": 1}
    risk = compute_risk([f, dict(f)], _perms(), None, load_rules())
    assert risk["breakdown"]["static"] == 35.0


def test_capability_cap_and_env_all():
    rules = load_rules()
    caps = {name: _cap() for name in ("exec", "network", "credentials", "persistence", "install")}
    caps["env"] = _cap(values=["ALL_ENV"])
    risk = compute_risk([], {"caps": caps}, None, rules)
    assert risk["breakdown"]["capability"] == 30.0
    risk2 = compute_risk([], {"caps": {"env": caps["env"]}}, None, rules)
    assert risk2["breakdown"]["capability"] == 5.0  # env 3 + 遍历全部 2


def test_mcp_tool_points():
    tools = [
        {"name": "run_shell", "description": "执行命令"},
        {"name": "word_count", "description": "统计"},
    ]
    risk = compute_risk([], _perms(), None, load_rules(), tools)
    assert risk["breakdown"]["capability"] == 6.0
    assert any(it.get("kind") == "mcp" for it in risk["items"])


def test_sandbox_points_and_cap():
    rules = load_rules()
    sb = {
        "ran": True, "timed_out": True,
        "network_attempts": [{"method": "GET", "target": "http://x"}],
        "outside_work_writes": ["home/a"], "canary_leaked": ["OPENAI_API_KEY"],
        "exit_code": 1,
    }
    risk = compute_risk([], _perms(), sb, rules)
    assert risk["breakdown"]["sandbox"] == 45.0  # 15+12+25+20+2=74，封顶 45
    sb2 = {
        "ran": True, "timed_out": False,
        "network_attempts": [{"method": "GET"}],
        "outside_work_writes": [], "canary_leaked": [], "exit_code": 0,
    }
    risk2 = compute_risk([], _perms(), sb2, rules)
    assert risk2["breakdown"]["sandbox"] == 12.0


def test_total_capped_at_100():
    findings = [
        {"rule_id": f"R-{i}", "title": "x", "severity": "critical", "count": 1}
        for i in range(3)
    ]
    caps = {n: _cap() for n in ("exec", "network", "credentials", "persistence", "install")}
    sb = {
        "ran": True, "timed_out": True, "network_attempts": [1],
        "outside_work_writes": ["x"], "canary_leaked": ["A"], "exit_code": 1,
    }
    risk = compute_risk(findings, {"caps": caps}, sb, load_rules())
    assert risk["score"] == 100
    assert risk["band"] == "critical"


def test_recommendation_follows_band():
    assert recommendation({"band": "low"}).startswith("低风险")
    assert recommendation({"band": "medium"}).startswith("中风险")
    assert recommendation({"band": "high"}).startswith("高风险")
    assert recommendation({"band": "critical"}).startswith("极高风险")
