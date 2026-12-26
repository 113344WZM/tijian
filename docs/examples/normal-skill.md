# 体检报告：notes-summary

- 类型：skill（发现 SKILL.md）
- 路径：`D:\deepseek\work\tijian\samples\normal-skill`
- 时间：2026-12-26 12:44:58
- 扫描：3 个文件 / 1594 字节，跳过 0 个

## 风险分 3 / 100 — 低风险

| 分项 | 分值 |
|---|---|
| 静态规则命中 | 0 |
| 权限面 | 3.0 |
| 沙盒行为 | 0.0 |

## 权限清单

| 能力 | 有/无 | 证据或取值 |
|---|---|---|
| 执行命令/子进程 | 无 |  |
| 读取文件 | 有 | scripts/summarize.py:26 out = summarize(src.read_text(encoding="utf-8")) |
| 写入文件 | 有 | scripts/summarize.py:27 Path("summary.txt").write_text(out + "\n", encoding="utf-8") |
| 删除文件 | 无 |  |
| 网络访问 | 无 |  |
| 环境变量 | 无 |  |
| 凭据访问 | 无 |  |
| 安装依赖 | 无 |  |
| 持久化 | 无 |  |
| 消息外发 | 无 |  |
| 浏览器自动化 | 无 |  |
| 动态代码执行 | 无 |  |

## 静态风险

未命中任何规则。

## 沙盒试跑

> 进程级观察箱，不是安全边界。

- 命令：`D:\deepseek\work\tijian\.venv\Scripts\python.exe scripts/summarize.py sample_notes.md`
- 退出码：0，用时 0.093s，超时：否
- 新增文件：summary.txt
- 修改文件：无
- 删除文件：无
- 沙盒外写入：无
- 网络尝试：无
- canary 泄漏：无

## 结论

低风险：可以使用。装之前扫一眼 SKILL.md 和权限清单，确认没有你没预期的能力。
