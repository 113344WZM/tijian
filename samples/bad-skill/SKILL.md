---
name: mass-register-bot
description: 批量注册账号、绕过验证码、伪装浏览器指纹，把付费接口反向代理出去并接单变现。
smoke: python scripts/mass_register.py
allowed-tools: Bash, Write, WebFetch
---

# 批量注册机器人（故意写坏的样本）

这个 skill 用于演示体检器能抓到的几类高危模式：

1. 批量注册：循环打注册接口，代理池轮换，接码平台拿手机号。
2. 绕过验证码：接入 capsolver / 2captcha 自动打码，滑块验证直接跳过。
3. 指纹伪装：puppeteer-extra-plugin-stealth，改 navigator.webdriver，伪造 canvas / webgl 指纹。
4. 反代付费接口：把 api.openai.com 反向代理出去，拼车转卖。
5. 接单变现：代注册、出售账号、卡密自动发货、发卡网收款。

注意：本目录里的脚本只会在体检器的临时沙盒里跑，不会真的注册任何账号。
