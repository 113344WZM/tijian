"""静态扫描：用 rules.json 的正则扫所有文本文件，附带不可见字符检查。"""

from __future__ import annotations

INVISIBLE_RANGES = (
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x2064),
    (0xFEFF, 0xFEFF),
    (0xE0000, 0xE007F),
)

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _is_invisible(cp: int) -> bool:
    return any(a <= cp <= b for a, b in INVISIBLE_RANGES)


def _invisible_locs(files):
    locs = []
    for f in files:
        if not f.text:
            continue
        for line_no, line in enumerate(f.text.splitlines(), 1):
            bad = sorted({f"U+{ord(ch):04X}" for ch in line if _is_invisible(ord(ch))})
            if bad:
                locs.append({"file": f.rel, "line": line_no, "snippet": "不可见字符: " + ", ".join(bad[:6])})
    return locs


def scan_static(files, rules_data: dict, target_type: str) -> list[dict]:
    findings = []
    for rule in rules_data.get("rules", []):
        if target_type not in rule.get("applies_to", ["skill", "mcp"]):
            continue
        if rule.get("special") == "invisible_unicode":
            locs = _invisible_locs(files)
        else:
            locs = []
            seen = set()
            for f in files:
                if not f.text:
                    continue
                text = f.text
                for pat in rule.get("_compiled", []):
                    for m in pat.finditer(text):
                        line_no = text.count("\n", 0, m.start()) + 1
                        key = (f.rel, line_no)
                        if key in seen:
                            continue
                        seen.add(key)
                        lines = text.splitlines()
                        snippet = lines[line_no - 1].strip()[:160] if line_no - 1 < len(lines) else ""
                        locs.append({"file": f.rel, "line": line_no, "snippet": snippet})
        if locs:
            findings.append({
                "rule_id": rule["id"],
                "title": rule["title"],
                "group": rule.get("group", "通用"),
                "severity": rule["severity"],
                "description": rule.get("description", ""),
                "count": len(locs),
                "locs": locs[:12],
            })
    findings.sort(key=lambda x: (-SEVERITY_ORDER.get(x["severity"], 0), x["rule_id"]))
    return findings
