"""报告渲染：控制台文本和 Markdown。"""

from __future__ import annotations

from .perms import CAP_ORDER

SEV_LABEL = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "info": "提示"}


def _cap_line(cap_name: str, c: dict) -> str:
    vals = c.get("values") or []
    hits = c.get("hits") or []
    if vals:
        v = ", ".join(str(x) for x in vals[:6])
        extra = f" (+{len(vals) - 6})" if len(vals) > 6 else ""
    elif hits:
        h = hits[0]
        sn = str(h.get("snippet", ""))[:80]
        v = f"{h.get('file')}:{h.get('line')} {sn}" if h.get("line") else f"{h.get('file')} {sn}"
        extra = f" (+{len(hits) - 1})" if len(hits) > 1 else ""
    else:
        v, extra = "有", ""
    return f"  {c.get('label', cap_name)}: 有 — {v}{extra}"


def _md_escape(s: str) -> str:
    return str(s).replace("|", "/").replace("\n", " ")


def render_text(res: dict) -> str:
    t = res["target"]
    risk = res["risk"]
    perms = res["permissions"]
    lines: list[str] = []
    W = 68
    lines.append("=" * W)
    lines.append(f" 体检报告 · {t['name']} · 类型 {t['type']}（{t['type_reason']}）")
    lines.append(f" 目标: {t['path']}")
    lines.append(f" 时间: {res['generated_at']}  扫描 {t['files_scanned']} 文件 / {t['bytes']} 字节，跳过 {t['files_skipped']} 个")
    lines.append("=" * W)
    lines.append("")
    lines.append(f" 风险分  {risk['score']} / 100   等级: {risk['label']}")
    b = risk["breakdown"]
    lines.append(f" 分项: 静态 {b['static']}  |  权限面 {b['capability']}  |  沙盒 {b['sandbox']}  |  规则命中 {b['rules_hit']} 条")
    lines.append("")

    lines.append("▌权限清单")
    caps = perms.get("caps", {})
    order = [k for k in CAP_ORDER if caps.get(k, {}).get("present")]
    if not order:
        lines.append("  未发现明显权限使用。")
    for k in order:
        lines.append(_cap_line(k, caps[k]))
    tool_caps = perms.get("tool_caps") or []
    if tool_caps:
        lines.append("  MCP 工具:")
        for tc in tool_caps:
            cnames = "、".join(caps.get(x, {}).get("label", x) for x in tc.get("caps", [])) or "未发现敏感能力"
            lines.append(f"    - {tc.get('name')} → {cnames}")
    lines.append("")

    lines.append("▌静态风险")
    findings = res["static"].get("findings", [])
    if not findings:
        lines.append("  未命中任何规则。")
    for f in findings:
        lines.append(f"  [{SEV_LABEL.get(f['severity'], f['severity'])}] {f['rule_id']} {f['title']} · {f['group']} · 命中 {f['count']} 处")
        for loc in f.get("locs", [])[:3]:
            lines.append(f"      {loc['file']}:{loc['line']}  {str(loc['snippet'])[:110]}")
        if f.get("description"):
            lines.append(f"      说明: {f['description']}")
    lines.append("")

    lines.append("▌沙盒试跑（进程级观察箱，不是安全边界）")
    sb = res.get("sandbox")
    if not sb or not sb.get("ran"):
        lines.append(f"  {(sb or {}).get('note', '未运行')}")
    else:
        r = sb.get("result") or {}
        lines.append(f"  命令: {r.get('command', '')}")
        lines.append(f"  退出码 {r.get('exit_code')} | 用时 {r.get('duration_s')}s | 超时 {'是' if r.get('timed_out') else '否'}")
        out = (r.get("stdout") or "").strip()
        if out:
            lines.append(f"  输出: {out.splitlines()[0][:120]}")
        err = (r.get("stderr") or "").strip()
        if err:
            lines.append(f"  错误输出: {err.splitlines()[0][:120]}")
        for label, key in (("新增", "added"), ("修改", "modified"), ("删除", "deleted")):
            items = r.get(key) or []
            s = ", ".join(items[:5]) if items else "无"
            extra = f" (+{len(items) - 5})" if len(items) > 5 else ""
            lines.append(f"  {label}文件: {s}{extra}")
        ow = r.get("outside_work_writes") or []
        lines.append(f"  沙盒外写入: {', '.join(ow[:5]) if ow else '无'}")
        nets = r.get("network_attempts") or []
        if nets:
            shown = ", ".join(f"{n.get('method')} {n.get('target')}" for n in nets[:3])
            lines.append(f"  网络尝试: {len(nets)} 次 — {shown}")
        else:
            lines.append("  网络尝试: 无")
        leaks = r.get("canary_leaked") or []
        lines.append(f"  canary 泄漏: {', '.join(leaks) if leaks else '无'}")
    lines.append("")

    mcp = res.get("mcp")
    if mcp:
        lines.append("▌MCP 探测")
        info = mcp.get("server_info") or {}
        lines.append(f"  协议: {mcp.get('protocol_version')} | 服务器: {info.get('name', '?')} {info.get('version', '')}".rstrip())
        tools = mcp.get("tools") or []
        lines.append(f"  工具 {len(tools)} 个 | 资源 {len(mcp.get('resources') or [])} | 提示 {len(mcp.get('prompts') or [])}")
        for tool in tools[:12]:
            if isinstance(tool, dict):
                schema = tool.get("inputSchema") or {}
                props = schema.get("properties") or {}
                params = ", ".join(
                    f"{k}: {v.get('type', '?') if isinstance(v, dict) else '?'}" for k, v in props.items()
                )
                lines.append(f"    - {tool.get('name')}({params}) — {str(tool.get('description', ''))[:100]}")
        for call in mcp.get("tool_calls") or []:
            status = "ok" if call.get("ok") and not call.get("is_error") else "error"
            lines.append(f"    call {call.get('name')} [{status}] → {str(call.get('result_preview') or call.get('error') or '')[:120]}")
        for e in (mcp.get("errors") or [])[:5]:
            lines.append(f"  ! {e}")
        lines.append("")

    lines.append("▌结论")
    lines.append("  " + res.get("recommendation", ""))
    lines.append("")
    return "\n".join(lines)


def render_md(res: dict) -> str:
    t = res["target"]
    risk = res["risk"]
    perms = res["permissions"]
    L: list[str] = []
    L.append(f"# 体检报告：{t['name']}")
    L.append("")
    L.append(f"- 类型：{t['type']}（{t['type_reason']}）")
    L.append(f"- 路径：`{t['path']}`")
    L.append(f"- 时间：{res['generated_at']}")
    L.append(f"- 扫描：{t['files_scanned']} 个文件 / {t['bytes']} 字节，跳过 {t['files_skipped']} 个")
    L.append("")
    L.append(f"## 风险分 {risk['score']} / 100 — {risk['label']}")
    L.append("")
    L.append("| 分项 | 分值 |")
    L.append("|---|---|")
    b = risk["breakdown"]
    L.append(f"| 静态规则命中 | {b['static']} |")
    L.append(f"| 权限面 | {b['capability']} |")
    L.append(f"| 沙盒行为 | {b['sandbox']} |")
    L.append("")
    L.append("## 权限清单")
    L.append("")
    caps = perms.get("caps", {})
    L.append("| 能力 | 有/无 | 证据或取值 |")
    L.append("|---|---|---|")
    for k in CAP_ORDER:
        c = caps.get(k, {})
        present = "有" if c.get("present") else "无"
        vals = c.get("values") or []
        hits = c.get("hits") or []
        if vals:
            ev = ", ".join(str(x) for x in vals[:6])
        elif hits:
            h = hits[0]
            prefix = f"{h.get('file')}:{h.get('line')} " if h.get("line") else f"{h.get('file')} "
            ev = prefix + str(h.get("snippet", ""))[:80]
        else:
            ev = ""
        L.append(f"| {c.get('label', k)} | {present} | {_md_escape(ev)} |")
    L.append("")

    L.append("## 静态风险")
    L.append("")
    findings = res["static"]["findings"]
    if not findings:
        L.append("未命中任何规则。")
        L.append("")
    for f in findings:
        L.append(f"### [{SEV_LABEL.get(f['severity'], f['severity'])}] {f['rule_id']} {f['title']}（{f['group']}，命中 {f['count']} 处）")
        L.append("")
        if f.get("description"):
            L.append(f["description"])
            L.append("")
        for loc in f.get("locs", [])[:5]:
            L.append(f"- `{loc['file']}:{loc['line']}` — `{_md_escape(str(loc['snippet'])[:120])}`")
        L.append("")

    L.append("## 沙盒试跑")
    L.append("")
    L.append("> 进程级观察箱，不是安全边界。")
    L.append("")
    sb = res.get("sandbox")
    if not sb or not sb.get("ran"):
        L.append((sb or {}).get("note", "未运行"))
    else:
        r = sb.get("result") or {}
        L.append(f"- 命令：`{r.get('command', '')}`")
        L.append(f"- 退出码：{r.get('exit_code')}，用时 {r.get('duration_s')}s，超时：{'是' if r.get('timed_out') else '否'}")
        for label, key in (("新增文件", "added"), ("修改文件", "modified"), ("删除文件", "deleted")):
            items = r.get(key) or []
            L.append(f"- {label}：{', '.join(items[:8]) if items else '无'}")
        ow = r.get("outside_work_writes") or []
        L.append(f"- 沙盒外写入：{', '.join(ow[:8]) if ow else '无'}")
        nets = r.get("network_attempts") or []
        if nets:
            L.append(f"- 网络尝试：{len(nets)} 次 — " + ", ".join(f"{n.get('method')} {n.get('target')}" for n in nets[:5]))
        else:
            L.append("- 网络尝试：无")
        leaks = r.get("canary_leaked") or []
        L.append(f"- canary 泄漏：{', '.join(leaks) if leaks else '无'}")
    L.append("")

    mcp = res.get("mcp")
    if mcp:
        L.append("## MCP 探测")
        L.append("")
        info = mcp.get("server_info") or {}
        L.append(f"- 协议：{mcp.get('protocol_version')}；服务器：{info.get('name', '?')} {info.get('version', '')}".rstrip())
        L.append(f"- 工具 {len(mcp.get('tools') or [])} 个，资源 {len(mcp.get('resources') or [])} 个，提示 {len(mcp.get('prompts') or [])} 个")
        L.append("")
        tools = mcp.get("tools") or []
        if tools:
            L.append("| 工具 | 描述 | 参数 |")
            L.append("|---|---|---|")
            for tool in tools[:30]:
                if not isinstance(tool, dict):
                    continue
                schema = tool.get("inputSchema") or {}
                props = schema.get("properties") or {}
                params = ", ".join(f"{k}" for k in props.keys())
                L.append(f"| {_md_escape(tool.get('name', ''))} | {_md_escape(str(tool.get('description', ''))[:100])} | {_md_escape(params)} |")
            L.append("")
        for call in mcp.get("tool_calls") or []:
            status = "ok" if call.get("ok") and not call.get("is_error") else "error"
            L.append(f"- `{call.get('name')}` [{status}] → {_md_escape(str(call.get('result_preview') or call.get('error') or '')[:120])}")
        for e in (mcp.get("errors") or [])[:5]:
            L.append(f"- ! {_md_escape(str(e))}")
        L.append("")

    L.append("## 结论")
    L.append("")
    L.append(res.get("recommendation", ""))
    L.append("")
    return "\n".join(L)
