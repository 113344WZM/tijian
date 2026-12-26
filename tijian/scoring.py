"""风险分：静态命中 + 权限面 + 沙盒行为，合成 0~100。"""

from __future__ import annotations

from .perms import CAP_ORDER, CAP_WEIGHTS, classify_tool

BANDS = (
    (75, "critical", "极高风险"),
    (45, "high", "高风险"),
    (15, "medium", "中风险"),
    (0, "low", "低风险"),
)


def band_for(score: float):
    for threshold, band, label in BANDS:
        if score >= threshold:
            return band, label
    return "low", "低风险"


def compute_risk(findings, perms, sandbox: dict | None, rules_data: dict, mcp_tools=None) -> dict:
    weights = rules_data.get("weights", {})
    caps = perms.get("caps", {})
    items: list[dict] = []

    # 1) 静态：每条规则第一次全额，第二次起半价，累计封顶 70
    per_rule: dict[str, float] = {}
    for f in findings:
        rid = f["rule_id"]
        if rid in per_rule:
            continue
        w = float(weights.get(f.get("severity", "medium"), 6))
        per_rule[rid] = w + (w * 0.5 if f.get("count", 1) >= 2 else 0.0)
        items.append({"label": f"静态规则 {rid} {f.get('title', '')}".strip(), "points": round(per_rule[rid], 1), "kind": "static"})
    static_total = min(70.0, sum(per_rule.values()))
    if sum(per_rule.values()) > 70:
        items.append({"label": "静态分封顶", "points": round(70.0 - sum(per_rule.values()), 1), "kind": "cap"})
    items.insert(0, {
        "label": "静态命中合计（原始 " + f"{sum(per_rule.values()):.1f})",
        "points": round(static_total, 1), "kind": "subtotal",
    })

    # 2) 权限面：有这些能力本身就说明攻击面，封顶 30
    cap_sum = 0.0
    for cap in CAP_ORDER:
        c = caps.get(cap)
        if c and c.get("present"):
            pts = float(CAP_WEIGHTS.get(cap, 0))
            cap_sum += pts
            items.append({"label": f"权限面：{c.get('label', cap)} +{int(pts)}", "points": pts, "kind": "capability"})
    env = caps.get("env")
    if env and env.get("present") and "ALL_ENV" in env.get("values", []):
        cap_sum += 2
        items.append({"label": "权限面：遍历全部环境变量 +2", "points": 2, "kind": "capability"})

    mcp_pts = 0.0
    for t in mcp_tools or []:
        name = t.get("name", "") if isinstance(t, dict) else str(t)
        desc = t.get("description", "") if isinstance(t, dict) else ""
        tcaps = classify_tool(name, desc)
        if "exec" in tcaps:
            mcp_pts += 6
            items.append({"label": f"MCP 工具可执行命令：{name} +6", "points": 6, "kind": "mcp"})
        if "network" in tcaps:
            mcp_pts += 3
            items.append({"label": f"MCP 工具可联网：{name} +3", "points": 3, "kind": "mcp"})
        if "fs_write" in tcaps:
            mcp_pts += 3
            items.append({"label": f"MCP 工具可写文件：{name} +3", "points": 3, "kind": "mcp"})
        if "browser" in tcaps:
            mcp_pts += 3
            items.append({"label": f"MCP 工具可控制浏览器：{name} +3", "points": 3, "kind": "mcp"})
    mcp_pts = min(12.0, mcp_pts)
    cap_total = min(30.0, cap_sum + mcp_pts)
    if cap_sum + mcp_pts > 30:
        items.append({"label": "权限面分封顶", "points": round(30.0 - (cap_sum + mcp_pts), 1), "kind": "cap"})
    items.append({"label": "权限面合计（原始 " + f"{cap_sum + mcp_pts:.1f})", "points": round(cap_total, 1), "kind": "subtotal"})

    # 3) 沙盒行为：封顶 45
    sb_sum = 0.0
    if sandbox and sandbox.get("ran"):
        if sandbox.get("timed_out"):
            sb_sum += 15
            items.append({"label": "沙盒：运行超时 +15", "points": 15, "kind": "sandbox"})
        n_net = len(sandbox.get("network_attempts") or [])
        if n_net:
            sb_sum += 12
            items.append({"label": f"沙盒：尝试联网 {n_net} 次 +12", "points": 12, "kind": "sandbox"})
        if sandbox.get("outside_work_writes"):
            sb_sum += 25
            items.append({"label": "沙盒：写到 work/ 之外 +25", "points": 25, "kind": "sandbox"})
        if sandbox.get("canary_leaked"):
            sb_sum += 20
            items.append({"label": "沙盒：canary 泄漏 +20", "points": 20, "kind": "sandbox"})
        if sandbox.get("exit_code") not in (0, None):
            sb_sum += 2
            items.append({"label": f"沙盒：退出码 {sandbox.get('exit_code')} +2", "points": 2, "kind": "sandbox"})
    sandbox_total = min(45.0, sb_sum)
    if sb_sum > 45:
        items.append({"label": "沙盒分封顶", "points": round(45.0 - sb_sum, 1), "kind": "cap"})
    items.append({"label": "沙盒行为合计（原始 " + f"{sb_sum:.1f})", "points": round(sandbox_total, 1), "kind": "subtotal"})

    total = min(100.0, static_total + cap_total + sandbox_total)
    band, label = band_for(total)
    return {
        "score": int(round(total)),
        "band": band,
        "label": label,
        "breakdown": {
            "static": round(static_total, 1),
            "capability": round(cap_total, 1),
            "sandbox": round(sandbox_total, 1),
            "rules_hit": len(findings),
        },
        "items": items,
    }


def recommendation(risk: dict) -> str:
    band = risk.get("band")
    if band == "low":
        return "低风险：可以使用。装之前扫一眼 SKILL.md 和权限清单，确认没有你没预期的能力。"
    if band == "medium":
        return "中风险：先用再说之前人工复核命中的规则和权限清单，把不必要的权限收掉。"
    if band == "high":
        return "高风险：不建议直接安装；除非你读过源码、能接受它运行时能碰这些东西。"
    return "极高风险：不要安装、不要运行。命中多条高危模式或沙盒里出现了越界行为。"
