"""体检器命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .manifest import build_manifest, collect_files, detect_target_type, split_command
from .mcp_probe import probe_http, probe_stdio
from .perms import extract_permissions
from .report import render_md, render_text
from .rules import load_rules
from .sandbox import Sandbox
from .scoring import compute_risk, recommendation
from .static_scan import scan_static


def cmd_check(args) -> int:
    rules_data = load_rules(args.rules)

    root: Path | None = None
    if args.target:
        root = Path(args.target).expanduser().resolve()
        if not root.is_dir():
            print(f"目标目录不存在: {root}", file=sys.stderr)
            return 2
    if root is None and not args.mcp_url:
        print("要么给一个目标目录，要么给 --mcp-url <url>。", file=sys.stderr)
        return 2

    files, skipped, total_bytes = ([], [], 0)
    if root is not None:
        files, skipped, total_bytes = collect_files(root)
        typ, reason = detect_target_type(root, files, None if args.type == "auto" else args.type)
        manifest = build_manifest(root, files, typ, mcp_cmd_override=args.mcp_cmd)
    else:
        typ, reason = "mcp", "命令行通过 --mcp-url 指定"
        manifest = {
            "name": args.mcp_url, "description": "", "declared_tools": [],
            "mcp_command": None, "mcp_command_source": None,
        }

    findings = scan_static(files, rules_data, typ) if files else []

    sandbox_result = None
    sandbox_note = None
    mcp_result = None

    if args.no_run:
        sandbox_note = "已跳过（--no-run）"
    elif args.mcp_url:
        mcp_result = probe_http(args.mcp_url, timeout=args.timeout, deep=args.deep)
        sandbox_note = "HTTP 传输，不做进程级沙盒试跑"
    elif typ == "mcp":
        sb = Sandbox(root, timeout=args.timeout, label="mcp")
        argv = manifest.get("mcp_command")
        try:
            if argv:
                mcp_result = probe_stdio(argv, cwd=sb.work, env=sb.env, timeout=args.timeout, deep=args.deep)
            else:
                mcp_result = {
                    "transport": "stdio", "ok": False, "protocol_version": None, "server_info": {},
                    "tools": [], "resources": [], "prompts": [], "tool_calls": [],
                    "errors": ["没找到 MCP 启动命令（mcp.json / server.py / server.js），可用 --mcp-cmd 指定"],
                }
        except Exception as e:  # noqa: BLE001
            mcp_result = {
                "transport": "stdio", "ok": False, "protocol_version": None, "server_info": {},
                "tools": [], "resources": [], "prompts": [], "tool_calls": [],
                "errors": [f"探测异常: {e!r}"],
            }
        finally:
            fin = sb.finish(extra_texts=[json.dumps(mcp_result or {}, ensure_ascii=False, default=str)[:200000]])
        probe = mcp_result or {}
        argv_s = [str(a) for a in (argv or [])]
        sandbox_result = {
            **fin,
            "argv": argv_s,
            "command": " ".join(f'"{a}"' if " " in a else a for a in argv_s),
            "exit_code": 0 if probe.get("ok") else 1,
            "timed_out": False,
            "duration_s": probe.get("duration_s", 0.0),
            "stdout": probe.get("stdout_tail", ""),
            "stderr": probe.get("stderr_tail", ""),
        }
    elif typ == "skill":
        smoke = args.smoke or manifest.get("smoke")
        if smoke:
            sb = Sandbox(root, timeout=args.timeout, label="skill")
            try:
                run_res = sb.run(split_command(smoke))
            except Exception as e:  # noqa: BLE001
                run_res = {
                    "argv": [], "command": str(smoke), "exit_code": None, "timed_out": False,
                    "duration_s": 0.0, "stdout": "", "stderr": f"启动失败: {e!r}",
                }
            fin = sb.finish(extra_texts=[run_res.get("stdout", ""), run_res.get("stderr", "")])
            sandbox_result = {**run_res, **fin}
        else:
            sandbox_note = "skill 没写 smoke/run 试跑命令，跳过试跑（可用 --smoke 指定）"
    else:
        sandbox_note = "该类型不做沙盒试跑"

    probe_tools = None
    if mcp_result and mcp_result.get("tools"):
        probe_tools = [t for t in mcp_result["tools"] if isinstance(t, dict)] or None
    declared = [{"name": n, "description": ""} for n in (manifest.get("declared_tools") or [])]
    tool_list = probe_tools or declared or None

    perms = extract_permissions(files, tool_list)

    sb_for_score = None
    if sandbox_result is not None:
        sb_for_score = {"ran": True, **sandbox_result}
    risk = compute_risk(findings, perms, sb_for_score, rules_data, tool_list)

    if sandbox_result is not None:
        sandbox = {"ran": True, "note": "", "result": sandbox_result}
    else:
        sandbox = {"ran": False, "note": sandbox_note or "未运行", "result": {}}

    result = {
        "tool": "tijian",
        "version": __version__,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target": {
            "path": str(root) if root else args.mcp_url,
            "type": typ,
            "type_reason": reason,
            "name": manifest.get("name") or (root.name if root else "mcp"),
            "files_scanned": len(files),
            "files_skipped": len(skipped),
            "bytes": total_bytes,
            "skipped": skipped[:20],
        },
        "manifest": manifest,
        "risk": risk,
        "permissions": perms,
        "static": {"findings": findings},
        "sandbox": sandbox,
        "mcp": mcp_result,
        "recommendation": recommendation(risk),
    }

    print(render_text(result))

    if args.md_out:
        p = Path(args.md_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render_md(result), encoding="utf-8")
        print(f"[md 报告] {p.resolve()}")
    if args.json_out:
        blob = json.dumps(result, ensure_ascii=False, indent=2, default=str)
        if args.json_out == "-":
            print(blob)
        else:
            p = Path(args.json_out)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(blob, encoding="utf-8")
            print(f"[json 报告] {p.resolve()}")
    return 0


def cmd_rules(args) -> int:
    data = load_rules(args.rules)
    print(f"规则文件: {data.get('_path')}")
    print(f"版本: {data.get('version')}")
    print(f"权重: {json.dumps(data.get('weights', {}), ensure_ascii=False)}")
    print("")
    for r in data.get("rules", []):
        mode = "special:" + str(r["special"]) if r.get("special") else "正则"
        print(f"{r['id']} [{r.get('severity', '?')}] {r.get('title', '')} — {r.get('group', '')} · {mode}")
        if r.get("description"):
            print(f"    {r['description']}")
    return 0


def cmd_version(_args) -> int:
    print(f"tijian {__version__}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tijian",
        description="体检器：给 skill 目录或 MCP server 出一份权限清单、静态风险、沙盒试跑报告和风险分。",
    )
    p.add_argument("--version", action="version", version=f"tijian {__version__}")
    sub = p.add_subparsers(dest="command")

    c = sub.add_parser("check", help="体检一个 skill 目录或 MCP server 目录")
    c.add_argument("target", nargs="?", help="待体检目录（省略时配合 --mcp-url 使用）")
    c.add_argument("--type", choices=("auto", "skill", "mcp"), default="auto", help="目标类型，默认自动判断")
    c.add_argument("--smoke", help="skill 试跑命令（覆盖 frontmatter 里的 smoke/run）")
    c.add_argument("--mcp-cmd", help="MCP 启动命令（覆盖自动发现）")
    c.add_argument("--mcp-url", help="直接探测一个 HTTP MCP server（不做进程沙盒）")
    c.add_argument("--timeout", type=float, default=20.0, help="单步超时秒数（默认 20）")
    c.add_argument("--deep", action="store_true", help="探测时对 MCP 工具做一次 tools/call 试调")
    c.add_argument("--no-run", action="store_true", help="只看静态，不做沙盒/探测")
    c.add_argument("--json", dest="json_out", metavar="FILE", help="把 JSON 报告写到这个文件（- 表示打到标准输出）")
    c.add_argument("--md", dest="md_out", metavar="FILE", help="把 Markdown 报告写到这个文件")
    c.add_argument("--rules", help="自定义规则文件路径")
    c.set_defaults(func=cmd_check)

    r = sub.add_parser("rules", help="列出当前规则")
    r.add_argument("--rules", help="自定义规则文件路径")
    r.set_defaults(func=cmd_rules)

    sub.add_parser("version", help="打印版本").set_defaults(func=cmd_version)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args)
