"""规则加载：把 rules.json 编译成可用的正则集合。"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def default_rules_path() -> Path:
    return PROJECT_ROOT / "rules" / "rules.json"


def load_rules(path: str | Path | None = None) -> dict:
    p = Path(path) if path else default_rules_path()
    data = json.loads(p.read_text(encoding="utf-8"))
    for rule in data.get("rules", []):
        rule.setdefault("applies_to", ["skill", "mcp"])
        patterns = rule.get("patterns") or []
        try:
            rule["_compiled"] = [re.compile(pat, re.IGNORECASE | re.MULTILINE) for pat in patterns]
        except re.error as exc:  # 坏规则直接说清楚是哪条
            raise ValueError(f"规则 {rule.get('id')} 的正则有误: {exc}") from exc
    data["_path"] = str(p)
    return data
