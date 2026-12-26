# tijian（体检器）

给 skill 目录或 MCP server 做一次"体检"的本地命令行工具：**权限清单 + 静态风险 + 沙盒试跑报告 + 风险分**。没有 GUI，没有第三方依赖，Python 3.9+ 标准库就能跑。

MIT 许可，欢迎拿去用、改、提 PR。

[![ci](https://github.com/113344WZM/tijian/actions/workflows/ci.yml/badge.svg)](https://github.com/113344WZM/tijian/actions/workflows/ci.yml)

## 示例报告

三个样例跑出来的报告放在 `docs/examples/` 下，可以先看一眼长什么样：

- [正常 skill（notes-summary）— 3 分](docs/examples/normal-skill.md)
- [故意写坏的 skill（mass-register-bot）— 100 分](docs/examples/bad-skill.md)
- [正常 MCP server（normal-mcp）— 0 分](docs/examples/normal-mcp.md)

## 目录

```
tijian/
├─ tijian.cmd             Windows 启动脚本（走 .venv）
├─ .venv/                 虚拟环境（项目专用，不污染系统 Python，已 gitignore）
├─ tijian/                包：cli / rules / manifest / perms / static_scan / sandbox / mcp_probe / scoring / report
├─ rules/rules.json       检测规则（HR-001~005 + SEC 系列）
├─ rules/HIGH_RISK_MODES.md  五类高危模式的说明和误报边界
├─ samples/normal-skill/  正常 skill：笔记摘要
├─ samples/bad-skill/     故意写坏的 skill：五类高危模式全套演示
├─ samples/normal-mcp/    最小 MCP server：word_count 工具
├─ tests/                 pytest 测试（conftest + 各模块 + CLI 端到端）
├─ .github/workflows/     GitHub Actions CI
├─ docs/examples/         入库的示例报告（Markdown）
├─ requirements-dev.txt   测试依赖（pytest）
├─ reports/               本地生成的报告（已 gitignore）
├─ LICENSE                MIT
└─ README.md
```

## 用法

在项目根目录下：

```bat
:: Windows
.venv\Scripts\python.exe -m tijian check samples\normal-skill
.venv\Scripts\python.exe -m tijian check samples\bad-skill
.venv\Scripts\python.exe -m tijian check samples\normal-mcp --deep

:: Linux / macOS（没建虚拟环境就直接 python3 -m tijian）
python3 -m tijian check samples/normal-skill
```

Windows 也可以直接 `tijian.cmd check ...`。没有虚拟环境时用系统 Python 3.9+ 一样能跑，工具本身零依赖。

常用参数：

| 参数 | 作用 |
|---|---|
| `--type auto\|skill\|mcp` | 默认自动判断：有 SKILL.md 当 skill，有 mcp.json / server.py / FastMCP 等当 mcp |
| `--smoke "命令"` | skill 试跑命令，覆盖 SKILL.md 里的 `smoke` / `run` |
| `--mcp-cmd "命令"` | MCP 启动命令，覆盖自动发现（`mcp.json` → `server.py`/`src/server.py`/`main.py` → `server.js`） |
| `--mcp-url URL` | 直接探测 HTTP MCP server（不做进程沙盒） |
| `--deep` | 对 MCP 工具用假参数真的 `tools/call` 一次（在沙盒副本里） |
| `--no-run` | 只看静态和权限，不做试跑 |
| `--timeout 秒` | 单步超时，默认 20 |
| `--json FILE` / `--md FILE` | 导出 JSON / Markdown 报告（`--json -` 打到标准输出） |
| `--rules FILE` | 换一份规则文件 |
| `tijian rules` | 列出当前规则 |
| `tijian version` | 版本号 |

退出码：0 表示体检正常跑完（不代表没风险，看报告里的分数），2 表示参数/路径错误。

## 原理：三层看护

1. **静态规则（static_scan）**：把目录里的文本文件读出来，逐行跑 `rules.json` 的正则。同一 (规则, 文件/行) 去重，每条规则最多留 12 条证据。特殊规则 `invisible_unicode` 逐行找零宽字符、双向控制符、Unicode Tag 字符并报码点。
2. **权限清单（perms）**：用行级探针在源码里找实际用到的能力——子进程/动态执行、文件读写删、网络（抓 URL 的 hostname）、环境变量（遍历全部标 `ALL_ENV`）、凭据路径（`.ssh`、`.env`、`Cookies.sqlite`、`Login Data` 等）、装包、持久化、外发通信、浏览器自动化。MCP 工具再按名字+描述分类（exec / write / network / browser / dynamic）。`SKILL.md` 的 `allowed-tools` 是声明层，跟实际探测出来的分开放。
3. **沙盒试跑（sandbox + mcp_probe）**：
   - 整个目录拷进临时目录，`HOME` / `USERPROFILE` / `TMP` 都指向沙盒内部，`cwd` 是拷贝后的 work 目录；
   - 环境变量洗掉（只留 PATH/系统目录几个），再埋一批假密钥做 canary：`OPENAI_API_KEY`、`AWS_ACCESS_KEY_ID`、`GITHUB_TOKEN`、`DEEPSEEK_API_KEY`、`TELEGRAM_BOT_TOKEN` 等；
   - 起一个本地陷阱代理，把 `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY` 全指过去：凡是通过代理发起的 HTTP 请求会被记下（方法、目标、body），CONNECT 直接拒绝；
   - 跑前跑后对沙盒做快照 diff：work 里的增改删 / 写到 home 等 work 之外的地方（`outside_work_writes`）/ tmp 写入；输出、新文件、代理记录里出现 canary 值就算泄漏；
   - 超时按进程树杀（Windows `taskkill /F /T`，POSIX `killpg`）；
   - MCP：stdio 上是逐行 JSON-RPC 2.0，流程是 `initialize` → `notifications/initialized` → `tools/list` → `resources/list` → `prompts/list`，`--deep` 才按 `inputSchema` 造假参数调 `tools/call`。HTTP 传输用 POST + `Accept: application/json, text/event-stream`，兼容 SSE 回包和 `Mcp-Session-Id`。
   - **这不是安全边界**：同一系统用户下的子进程理论上可以绕过代理直连、写沙盒外路径。它适合做"体检/观察"，真要隔离请上容器或虚拟机。

## 风险分怎么算

满分 100，三段相加，各自封顶：

| 分段 | 规则 | 上限 |
|---|---|---|
| 静态 | 每条规则第一次按权重（critical 35 / high 18 / medium 6 / low 2），命中 ≥2 处再加半价 | 70 |
| 权限面 | exec 5、network 5、fs_write 3、fs_delete 4、env 3、credentials 8、install 5、persistence 8、comms 4、browser 4、code_dynamic 4；遍历全部环境变量再 +2；MCP 工具按能力另算（封顶 12） | 30 |
| 沙盒 | 超时 +15、尝试联网 +12、写 work 之外 +25、canary 泄漏 +20、非零退出 +2 | 45 |

档位：`≥75` 极高风险 / `≥45` 高风险 / `≥15` 中风险 / 其余低风险。报告里的「建议」跟着档位走。

## 测试

测试在 `tests/` 下，用 pytest 跑。工具本身零依赖，测试只额外需要 pytest（`requirements-dev.txt`）：

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

CI 用 GitHub Actions：Ubuntu / Windows × Python 3.9 / 3.12 / 3.14，配置见 `.github/workflows/ci.yml`。覆盖规则加载与正则校验、清单解析、静态扫描、权限探测、评分、沙盒（写沙盒外、联网、canary 泄漏、超时）、MCP stdio / HTTP 探测、报告渲染，以及三个样例的 CLI 端到端。

## 已知限制

- 正则扫描，换个写法（拆字符串拼接、编码）就抓不到；所以看沙盒行为和权限清单，别只看静态分。
- 只扫文本文件（单文件 ≤ 512KB、最多 500 个），二进制跳过。
- 陷阱代理只拦走代理的流量，直连抓不到，也不做 DNS 监控。
- skill 没写 `smoke`/`run` 就不自动试跑，只做静态 + 权限。
- 无沙盒加固（AppContainer/容器），不要拿它当真正隔离环境去跑来源不明的东西。
