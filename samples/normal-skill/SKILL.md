---
name: notes-summary
description: 把一篇纯文本笔记压成一段摘要，统计行数、词数、字数并列出前几行。只在本地读写，不联网。
smoke: python scripts/summarize.py sample_notes.md
allowed-tools: Read, Write
---

# 笔记摘要

把笔记文件（默认 `sample_notes.md`）读进来，统计行数、词数、字数，取前 3 行非空内容写成摘要，输出到同目录 `summary.txt`。

用法：

    python scripts/summarize.py 某个笔记.txt
