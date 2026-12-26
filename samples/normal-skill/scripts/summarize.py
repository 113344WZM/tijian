"""把一篇笔记压成一段摘要：统计行数、词数、字数，取前几行。"""

from __future__ import annotations

import sys
from pathlib import Path


def summarize(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    head = lines[:3]
    return "\n".join([
        f"行数: {len(text.splitlines())}",
        f"词数: {len(text.split())}",
        f"字数: {len(text)}",
        "开头:",
        *[f"- {h}" for h in head],
    ])


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else Path("sample_notes.md")
    if not src.is_file():
        print(f"找不到输入文件: {src}", file=sys.stderr)
        return 2
    out = summarize(src.read_text(encoding="utf-8"))
    Path("summary.txt").write_text(out + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
