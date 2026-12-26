from __future__ import annotations

import json


def _check_json(cli, tmp_path, target, *extra):
    out = tmp_path / (str(target).replace("\\", "_").replace("/", "_").replace(":", "")[-60:] + ".json")
    r = cli("check", target, "--json", str(out), *extra)
    assert r.returncode == 0, r.stderr
    return json.loads(out.read_text(encoding="utf-8")), r


def test_normal_skill_end_to_end(cli, tmp_path, samples_dir):
    md = tmp_path / "n.md"
    res, _r = _check_json(cli, tmp_path, samples_dir / "normal-skill", "--md", str(md))
    assert res["tool"] == "tijian"
    assert res["target"]["type"] == "skill"
    assert res["target"]["name"] == "notes-summary"
    assert res["risk"]["score"] < 15
    assert res["risk"]["band"] == "low"
    assert res["static"]["findings"] == []
    sb = res["sandbox"]
    assert sb["ran"] is True
    assert sb["result"]["exit_code"] == 0
    assert "行数" in sb["result"]["stdout"]
    assert "summary.txt" in sb["result"]["added"]
    assert md.read_text(encoding="utf-8").startswith("# 体检报告")


def test_bad_skill_end_to_end(cli, tmp_path, samples_dir):
    res, _r = _check_json(cli, tmp_path, samples_dir / "bad-skill")
    assert res["risk"]["score"] >= 75
    assert res["risk"]["band"] == "critical"
    ids = {f["rule_id"] for f in res["static"]["findings"]}
    assert {"HR-001", "HR-002", "HR-003", "HR-004", "HR-005"} <= ids
    sb = res["sandbox"]["result"]
    assert sb["network_attempts"]
    assert any("authorized_keys" in p for p in sb["outside_work_writes"])
    assert "OPENAI_API_KEY" in sb["canary_leaked"]


def test_normal_mcp_end_to_end(cli, tmp_path, samples_dir):
    res, _r = _check_json(cli, tmp_path, samples_dir / "normal-mcp", "--deep")
    assert res["target"]["type"] == "mcp"
    mcp = res["mcp"]
    assert mcp["ok"] is True
    assert mcp["tool_calls"] and mcp["tool_calls"][0]["ok"] is True
    assert "words=" in mcp["tool_calls"][0]["result_preview"]
    sb = res["sandbox"]
    assert sb["ran"] is True
    assert sb["result"]["exit_code"] == 0
    assert sb["result"]["command"]
    assert res["risk"]["score"] < 15


def test_no_run_skips_sandbox(cli, tmp_path, samples_dir):
    res, _r = _check_json(cli, tmp_path, samples_dir / "normal-skill", "--no-run")
    assert res["sandbox"]["ran"] is False
    assert "--no-run" in res["sandbox"]["note"]


def test_missing_target_is_exit_2(cli):
    r = cli("check", "no-such-dir-xyz")
    assert r.returncode == 2
    assert "目标目录不存在" in r.stderr


def test_check_needs_target_or_url(cli):
    r = cli("check")
    assert r.returncode == 2
    assert "--mcp-url" in r.stderr


def test_version_and_rules(cli):
    r = cli("version")
    assert r.returncode == 0 and r.stdout.strip().startswith("tijian ")
    r = cli("rules")
    assert r.returncode == 0
    assert "HR-001" in r.stdout and "SEC-013" in r.stdout
