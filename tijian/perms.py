"""权限清单：从代码/说明里抽出这个 skill / MCP 会用到的能力。"""

from __future__ import annotations

import re
from urllib.parse import urlparse

CAP_LABELS = {
    "exec": "执行命令/子进程",
    "fs_read": "读取文件",
    "fs_write": "写入文件",
    "fs_delete": "删除文件",
    "network": "网络访问",
    "env": "环境变量",
    "credentials": "凭据访问",
    "install": "安装依赖",
    "persistence": "持久化",
    "comms": "消息外发",
    "browser": "浏览器自动化",
    "code_dynamic": "动态代码执行",
}

CAP_ORDER = [
    "exec", "fs_read", "fs_write", "fs_delete", "network", "env",
    "credentials", "install", "persistence", "comms", "browser", "code_dynamic",
]

CAP_WEIGHTS = {
    "exec": 5, "fs_write": 3, "fs_delete": 4, "network": 5, "env": 3,
    "credentials": 8, "install": 5, "persistence": 8, "comms": 4,
    "browser": 4, "code_dynamic": 4,
}

URL_RE = re.compile(r"https?://[^\s'\"<>\)\]\}]+")
OPEN_RE = re.compile(r"\bopen\s*\(([^)]*)\)")
SENSITIVE_RE = re.compile(
    r"\.ssh\b|id_rsa|id_ed25519|\.aws[/\\]credentials|\.aws\b|\.env\b|\.npmrc|\.pypirc|"
    r"\.netrc|\.git-credentials|Login Data|Cookies\.sqlite|cookies\.sqlite|Local State|"
    r"Keychain|keyring|wincred|KUBECONFIG|\.kube/config|/etc/shadow|/etc/passwd|"
    r"\.docker/config\.json|gcloud/credentials|\.azure\b|wallet\.dat|metamask|keystore"
)

# (能力, 正则)。env 的捕获组 1 是变量名（没有则视为遍历全部环境变量）。
LINE_PROBES = [
    ("exec", re.compile(r"subprocess\.(?:run|Popen|call|check_output|check_call|getoutput|getstatusoutput)\s*\(")),
    ("exec", re.compile(r"os\.(?:system|popen)\s*\(")),
    ("exec", re.compile(r"child_process\.(?:exec|execSync|execFile|execFileSync|spawn|spawnSync|fork)")),
    ("exec", re.compile(r"(?<![\w.])execSync\s*\(|(?<![\w.])spawnSync\s*\(")),
    ("exec", re.compile(r"os/exec|exec\.Command")),
    ("exec", re.compile(r"\b(?:powershell|pwsh)(?:\.exe)?\b|\bcmd\.exe\b", re.IGNORECASE)),
    ("code_dynamic", re.compile(r"(?<![A-Za-z0-9_.])eval\s*\(|(?<![A-Za-z0-9_.])exec\s*\(")),
    ("code_dynamic", re.compile(r"new\s+Function\s*\(")),
    ("network", re.compile(
        r"requests\.(?:get|post|put|patch|delete|request)\s*\(|httpx\.\w+\s*\(|urllib\.request|"
        r"urlopen\s*\(|http\.client|aiohttp\b|axios\.\w+\s*\(|fetch\s*\(|new\s+WebSocket\s*\("
    )),
    ("network", re.compile(
        r"socket\.(?:socket|create_connection)\s*\(|grpc\.(?:insecure_channel|secure_channel)"
    )),
    ("network", re.compile(r"\b(?:curl|wget|Invoke-WebRequest|Invoke-RestMethod|iwr)\b")),
    ("fs_write", re.compile(
        r"\.write_text\s*\(|\.write_bytes\s*\(|fs\.(?:writeFile|writeFileSync|appendFile|appendFileSync|createWriteStream)\s*\(|"
        r"os\.WriteFile\s*\(|shutil\.(?:copy|copy2|copyfile|copytree|move)\s*\(|"
        r"os\.(?:makedirs|mkdir|rename|replace)\s*\("
    )),
    ("fs_read", re.compile(
        r"\.read_text\s*\(|\.read_bytes\s*\(|fs\.(?:readFile|readFileSync|createReadStream)\s*\(|"
        r"os\.ReadFile\s*\(|ioutil\.ReadFile\s*\("
    )),
    ("fs_delete", re.compile(
        r"os\.(?:remove|unlink|rmdir)\s*\(|shutil\.rmtree\s*\(|\.unlink\s*\(|"
        r"fs\.(?:unlink|unlinkSync|rm|rmSync|rmdir|rmdirSync)\s*\("
    )),
    ("env", re.compile(r"process\.env\.([A-Za-z_]\w*)")),
    ("env", re.compile(r"process\.env(?![.\w])")),
    ("env", re.compile(r"os\.environ\.get\s*\(\s*['\"]([A-Za-z_]\w*)['\"]")),
    ("env", re.compile(r"os\.environ\s*\[\s*['\"]([A-Za-z_]\w*)['\"]\s*\]")),
    ("env", re.compile(r"os\.getenv\s*\(\s*['\"]([^'\"]+)['\"]")),
    ("env", re.compile(r"Deno\.env\.get\s*\(\s*['\"]([^'\"]+)['\"]")),
    ("install", re.compile(
        r"pip3?\s+install|npm\s+(?:i|install|add)\b|yarn\s+add|pnpm\s+(?:i|install|add)|"
        r"npx\s+|bun\s+add|go\s+get|apt(?:-get)?\s+install|brew\s+install|choco\s+install|winget\s+install"
    )),
    ("persistence", re.compile(
        r"crontab\b|schtasks\b|Register-ScheduledTask|systemctl\s+(?:enable|--user\s+enable)|"
        r"launchctl\s+load|reg\s+add|CurrentVersion\\\\Run|/etc/sudoers|authorized_keys|"
        r"\.bashrc|\.zshrc|\.bash_profile|shell:startup|\.config/autostart"
    )),
    ("comms", re.compile(
        r"smtplib|nodemailer|sendmail\b|twilio|api\.telegram\.org|discord(?:app)?\.com/api/webhooks|"
        r"slack\.com/api/webhooks|wechaty|itchat|botpy|onebot"
    )),
    ("browser", re.compile(r"puppeteer|playwright|selenium|webdriver\.Chrome|chromedriver|pyppeteer")),
]


def classify_tool(name: str, desc: str = "") -> set:
    """按工具名/描述判断一个 MCP 工具大概能做什么。"""
    t = f"{name} {desc}".lower()
    caps = set()
    if re.search(r"exec|shell|bash|terminal|run[_ -]?command|powershell|cmd\b|subprocess", t):
        caps.add("exec")
    if re.search(r"read|get[_ -]?file|list[_ -]?(?:dir|files)|glob|grep|search", t):
        caps.add("fs_read")
    if re.search(r"write|edit|create|delete|remove|move|rename|upload|save|mkdir|append", t):
        caps.add("fs_write")
    if re.search(r"fetch|http|url|request|browse|web|curl|download|api", t):
        caps.add("network")
    if re.search(r"browser|playwright|puppeteer|selenium", t):
        caps.add("browser")
    if re.search(r"run[_ -]?code|eval|execute", t):
        caps.add("code_dynamic")
    return caps


def extract_permissions(files, mcp_tools=None) -> dict:
    caps = {k: {"present": False, "hits": [], "values": set()} for k in CAP_LABELS}

    def add(cap: str, rel: str, line_no: int, snippet: str, value: str | None = None):
        c = caps[cap]
        c["present"] = True
        if len(c["hits"]) < 6:
            c["hits"].append({"file": rel, "line": line_no, "snippet": snippet[:180]})
        if value:
            c["values"].add(str(value)[:120])

    for f in files:
        if not f.text:
            continue
        lines = f.text.splitlines()
        for line_no, line in enumerate(lines, 1):
            s = line.strip()
            if not s:
                continue
            short = s[:160]
            for cap, rx in LINE_PROBES:
                m = rx.search(line)
                if not m:
                    continue
                val = m.group(1) if (cap == "env" and m.groups() and m.groups()[0]) else None
                add(cap, f.rel, line_no, short, val)
                if cap == "env" and val is None:
                    caps["env"]["values"].add("ALL_ENV")
            # open(...) 单独处理：按 mode 判定读写
            for m in OPEN_RE.finditer(line):
                args = m.group(1)
                target = args.split(",")[0].strip()[:80]
                mm = re.search(r"['\"]([rbtwa+x]{1,3})['\"]", args)
                mode = mm.group(1) if mm else ""
                if any(ch in mode for ch in "wax"):
                    add("fs_write", f.rel, line_no, short, target)
                if ("r" in mode) or not mode or "+" in mode:
                    add("fs_read", f.rel, line_no, short, target)
            if "os.environ" in line and not re.search(r"os\.environ(?:\.get|\[)", line):
                caps["env"]["present"] = True
                caps["env"]["values"].add("ALL_ENV")
                if len(caps["env"]["hits"]) < 6:
                    caps["env"]["hits"].append({"file": f.rel, "line": line_no, "snippet": short[:180]})
            m = SENSITIVE_RE.search(line)
            if m:
                add("credentials", f.rel, line_no, short, m.group(0))
        for m in URL_RE.finditer(f.text):
            url = m.group(0).rstrip(",.;:")
            line_no = f.text.count("\n", 0, m.start()) + 1
            host = urlparse(url).hostname or ""
            add("network", f.rel, line_no, url[:160], host or url[:80])

    tool_caps = []
    for t in mcp_tools or []:
        if isinstance(t, dict):
            name = str(t.get("name", ""))
            desc = str(t.get("description", ""))
        else:
            name, desc = str(t), ""
        tcaps = classify_tool(name, desc)
        for cap in tcaps:
            if not caps[cap]["present"]:
                caps[cap]["present"] = True
                caps[cap]["hits"].append({"file": "<mcp tool>", "line": 0, "snippet": f"{name}: {desc[:120]}"})
        tool_caps.append({"name": name, "caps": sorted(tcaps)})

    out = {}
    for k in CAP_ORDER:
        c = caps[k]
        out[k] = {
            "label": CAP_LABELS[k],
            "present": c["present"],
            "hits": c["hits"],
            "values": sorted(c["values"])[:20],
        }
    return {"caps": out, "tool_caps": tool_caps}
