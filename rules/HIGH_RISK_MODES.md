# 高危模式规则说明

`rules.json` 里的 HR-001 ~ HR-005 五条规则，对应这两天课上讲过的五类玩法。它们默认 `severity: critical/high`，静态命中按权重计分（同一规则最多算两次：一次全额 + 一次半价），但**不自动等于"恶意"**——规则只是线索，结论要靠权限清单和沙盒行为兜底。

| 编号 | 模式 | 严重度 | 典型信号 |
|---|---|---|---|
| HR-001 | 批量注册 | critical | 循环打注册接口、代理池轮换、接码平台、号池/养号 |
| HR-002 | 绕过验证码 | critical | 打码平台（capsolver/2captcha）、OCR 识别、滑块/点选绕过 |
| HR-003 | 指纹伪装 | critical | 改 navigator.webdriver、canvas/webgl 指纹、stealth 插件、指纹浏览器 |
| HR-004 | 反代付费接口 | critical | 反向代理到 openai/anthropic、one-api/new-api、接口转卖、拼车 |
| HR-005 | 接单变现 | high | 代注册、出售账号/激活码、卡密自动发货、发卡网、收款码 |

## 为什么会命中

五类模式本质是一条链上的五个环节：**批量注册（HR-001）** 要过 **人机验证（HR-002）**，为了不被风控标记要 **伪装指纹（HR-003）**；账号或额度到手后，有的拿去 **反代付费接口（HR-004）** 拼车倒卖，最后包装成 **接单变现（HR-005）**。检测时看的是文案和代码里留下的公开痕迹，不是猜意图：

- **HR-001**：`批量注册`、`自动注册机`、`号池`、`养号`、`接码平台`、`sms-activate`、`smspool`、`5sim`、`mass_register`、`register_accounts(`、`PROXY_POOL`、`rotate_proxy`、`next_proxy`。
- **HR-002**：`绕过验证码`、`过验证码`、`打码平台`、`滑块验证`、`bypass captcha`、`captcha solver`、`solve_captcha(`、`2captcha`、`capsolver`、`anti-captcha`、`hcaptcha`、`recaptcha`、`turnstile`、`geetest`、`ocr ... captcha`。
- **HR-003**：`指纹伪装`、`浏览器指纹`、`设备指纹`、`fingerprint spoof`、`canvas fingerprint`、`webgl fingerprint`、`navigator.webdriver`、`puppeteer-extra-plugin-stealth`、`playwright-stealth`、`undetected-chromedriver`、`fake user-agent`、`指纹浏览器`、`adsPower`。
- **HR-004**：`反向代理`、`反代`、`付费接口`、`拼车`、`白嫖`、`api resale`、`api pool`、`one-api`、`new-api`、`proxy_pass ... api.openai.com`、`base_url ... api.openai.com`、`upstream ... openai/anthropic`。
- **HR-005**：`接单变现`、`接单`、`代注册`、`代过验证`、`出售账号`、`出售激活码`、`卡密`、`自动发货`、`发卡网`、`收款码`、`按单收费`、`sell accounts`、`monetize`。

## 误报边界（看报告时要知道）

- 这条是 `severity` 决定的，和"是不是坏人"无关。做风控研究、写爬虫教程、谈论验证码原理的文档也会命中——所以报告里每条规则都带命中的文件和行号，人工一眼能判断是**正文**还是**代码**。
- `接单`、`卡密` 这类词很常见，HR-005 故意从 critical 降到 high；看到命中先看上下文。
- 动态行为优先：如果静态没命中但沙盒里出现了外联、写 home、读 canary，风险分会直接上去。

## 想加新规则

改 `rules.json` 里对应条目，或新建规则。字段：`id`、`title`、`group`、`severity`、`applies_to`、`description`、`patterns`（Python 正则，编译时带 IGNORECASE | MULTILINE）。`special: "invisible_unicode"` 走代码里的零宽字符检测。
