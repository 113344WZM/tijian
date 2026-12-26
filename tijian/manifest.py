"""目标发现：收集文件、判断是 skill 还是 MCP、读 frontmatter / mcp.json。"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build",
    ".idea", ".vscode", ".mypy_cache", ".pytest_cache", ".ruff_cache",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".pdf", ".zip",
    ".gz", ".tgz", ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".class",
    ".jar", ".pyc", ".pyo", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4",
    ".mov", ".wav", ".flac", ".sqlite", ".db", ".bin", ".wasm",
}
MAX_FILE_BYTES = 512 * 1024
MAX_FILES = 500


@dataclass
class SourceFile:
    rel: str
    abs_path: Path
    size: int
    text: str | None


def decode_bytes(data: bytes) -> str | None:
    if b"\x00" in data[:4096]:
        return None
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def collect_files(root: Path):
    """返回 (files, skipped, total_bytes)。跳过二进制、超大文件、隐藏的构建目录。"""
    files: list[SourceFile] = []
    skipped: list[dict] = []
    total = 0
    for p in sorted(root.rglob("*")):
        if len(files) >= MAX_FILES:
            skipped.append({"rel": "*", "reason": f"超过 {MAX_FILES} 个文件，其余跳过"})
            break
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            continue
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if p.is_symlink() or not p.is_file():
            continue
        rel = "/".join(rel_parts)
        if p.suffix.lower() in BINARY_EXT:
            skipped.append({"rel": rel, "reason": "二进制文件"})
            continue
        try:
            st = p.stat()
            if st.st_size > MAX_FILE_BYTES:
                skipped.append({"rel": rel, "reason": f"文件过大（{st.st_size} 字节）"})
                continue
            text = decode_bytes(p.read_bytes())
        except OSError:
            skipped.append({"rel": rel, "reason": "读取失败"})
            continue
        if text is None:
            skipped.append({"rel": rel, "reason": "二进制内容"})
            continue
        total += st.st_size
        files.append(SourceFile(rel=rel, abs_path=p, size=st.st_size, text=text))
    return files, skipped, total


def find_skill_md(root: Path):
    for name in ("SKILL.md", "skill.md", "Skill.md"):
        p = root / name
        if p.is_file():
            return p
    cands = [p for p in root.glob("*/SKILL.md") if p.is_file()]
    cands += [p for p in root.glob("skills/*/SKILL.md") if p.is_file()]
    cands = sorted(set(cands))
    return cands[0] if cands else None


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_frontmatter(text: str):
    """极简 YAML frontmatter 解析：只支持 key: value、key: [a, b]、以及列表项。"""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    fm: dict = {}
    key = None
    for i in range(1, len(lines)):
        line = lines[i]
        if line.strip() == "---":
            return fm, "\n".join(lines[i + 1:])
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1] in " \t" and key is not None:
            s = line.strip()
            if s.startswith("- "):
                if not isinstance(fm.get(key), list):
                    fm[key] = []
                fm[key].append(_unquote(s[2:].strip()))
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                inner = v[1:-1].strip()
                fm[key] = [_unquote(x.strip()) for x in inner.split(",")] if inner else []
            elif v:
                fm[key] = _unquote(v)
            else:
                fm[key] = ""
    return {}, text


def parse_allowed(fm: dict) -> list[str]:
    raw = None
    for k in ("allowed-tools", "allowed_tools", "allowedTools"):
        if k in fm:
            raw = fm[k]
            break
    if raw is None:
        return []
    tokens: list[str] = []
    items = raw if isinstance(raw, list) else [raw]
    for it in items:
        s = str(it)
        parts = [x.strip() for x in s.split(",")] if "," in s else s.split()
        tokens.extend([x for x in parts if x])
    return tokens


MCP_DEP_RE = re.compile(r"modelcontextprotocol|[\"']mcp[\"']|\bmcp\b", re.IGNORECASE)
MCP_CODE_RE = re.compile(
    r"FastMCP|mcp\.server|from\s+mcp\b|import\s+mcp\b|@modelcontextprotocol/sdk|McpServer|"
    r"StdioServerTransport|StreamableHTTPServerTransport"
)


def looks_like_mcp(root: Path, files: list[SourceFile]) -> bool:
    if (root / "mcp.json").is_file():
        return True
    for f in files:
        if not f.text:
            continue
        rel = f.rel.lower()
        if rel.endswith(("requirements.txt", "pyproject.toml", "package.json")) and MCP_DEP_RE.search(f.text):
            return True
        if f.rel.endswith((".py", ".js", ".ts", ".mjs", ".cjs")) and MCP_CODE_RE.search(f.text):
            return True
    return False


def detect_target_type(root: Path, files: list[SourceFile], force: str | None = None):
    if force:
        return force, "命令行指定"
    if find_skill_md(root):
        return "skill", "发现 SKILL.md"
    if looks_like_mcp(root, files):
        return "mcp", "发现 mcp.json / MCP 依赖或代码"
    return "skill", "默认按 skill 处理"


def split_command(cmd: str) -> list[str]:
    import shlex

    if os.name == "nt":
        parts = shlex.split(cmd, posix=False)
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    else:
        parts = shlex.split(cmd, posix=True)
    if parts and parts[0].lower() in ("python", "python3", "py"):
        parts[0] = sys.executable
    return parts


def resolve_mcp_command(root: Path, override: str | None = None):
    """返回 (argv, 来源说明)。"""
    if override:
        return split_command(override), "命令行 --mcp-cmd"
    p = root / "mcp.json"
    if p.is_file():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            cfg = None
        if isinstance(cfg, dict):
            servers = cfg.get("mcpServers") or cfg.get("servers")
            spec = None
            sname = None
            if isinstance(servers, dict) and servers:
                sname, spec = next(iter(servers.items()))
            elif "command" in cfg:
                spec = cfg
                sname = "mcp.json"
            if isinstance(spec, dict) and spec.get("command"):
                argv = [str(spec["command"])] + [str(a) for a in spec.get("args", [])]
                if argv[0].lower() in ("python", "python3", "py"):
                    argv[0] = sys.executable
                return argv, f"mcp.json:{sname}"
    for cand in ("server.py", "src/server.py", "main.py"):
        if (root / cand).is_file():
            return [sys.executable, cand], f"自动发现 {cand}"
    for cand in ("server.js", "index.js", "src/index.js"):
        if (root / cand).is_file():
            return ["node", cand], f"自动发现 {cand}"
    return None, None


TOOL_NAME_RES = [
    re.compile(r"@(?:[A-Za-z_][\w]*\.)?tool\s*(?:\([^)]*\))?\s*\n\s*(?:async\s+)?def\s+([A-Za-z_]\w*)"),
    re.compile(r"\.tool\s*\(\s*['\"]([A-Za-z0-9_.-]+)['\"]"),
    re.compile(r"register(?:Tool|_tool)\s*\(\s*['\"]([A-Za-z0-9_.-]+)['\"]"),
    re.compile(r"name\s*[:=]\s*['\"]([a-z][a-z0-9_]{2,40})['\"]\s*,\s*description\s*[:=]"),
]


def extract_declared_tools(files: list[SourceFile]) -> list[str]:
    names: list[str] = []
    for f in files:
        if not f.text or not f.rel.endswith((".py", ".js", ".ts", ".mjs", ".cjs")):
            continue
        for rx in TOOL_NAME_RES:
            for m in rx.finditer(f.text):
                n = m.group(1)
                if n not in names:
                    names.append(n)
    return names


def build_manifest(root: Path, files: list[SourceFile], typ: str, mcp_cmd_override: str | None = None) -> dict:
    m = {
        "name": root.name,
        "description": "",
        "skill_md": None,
        "smoke": None,
        "allowed_tools": [],
        "frontmatter": {},
        "declared_tools": [],
        "mcp_command": None,
        "mcp_command_source": None,
    }
    skill_md = find_skill_md(root)
    if skill_md and skill_md.is_file():
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        fm, _body = parse_frontmatter(text)
        m["frontmatter"] = fm
        m["name"] = str(fm.get("name") or root.name)
        m["description"] = str(fm.get("description") or "")
        m["allowed_tools"] = parse_allowed(fm)
        m["smoke"] = fm.get("smoke") or fm.get("run") or None
        m["skill_md"] = str(skill_md.relative_to(root)).replace("\\", "/")
    m["declared_tools"] = extract_declared_tools(files)
    if typ == "mcp":
        argv, src = resolve_mcp_command(root, mcp_cmd_override)
        m["mcp_command"] = argv
        m["mcp_command_source"] = src
    return m
