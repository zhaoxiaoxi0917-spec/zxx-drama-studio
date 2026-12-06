# ZXX Drama Studio · 登录态网页托管与 Google Chrome 伴侣扩展 (v3.1)

## 核心解答：需要登录的网站接口/创作台，是否必须在 Google Chrome 安装插件？

**默认不需要安装任何插件！** `zxxdrama` 同时提供以下两种无缝托管机制，您可以按习惯任选其一（或同时使用）：

### 方式 A：托管登录浏览器（默认推荐 · 零插件开箱即用）
1. 在 `zxxdrama` 工作台点击 **「打开托管登录浏览器」**（或任一平台卡片上的 **「托管打开登录页」**）。
2. 系统会自动启动带独立持久化配置目录 (`~/.zxx-drama-studio/chrome-profile`) 的正常 Google Chrome 窗口（CDP 端口 `9222`）。
3. 您只需像平时打开浏览器一样，在该窗口里登录一次 **Google 账号、小冰（企业微信扫码）、Higgsfield AI、Liblib.tv 或飞书**。
4. 登录态永久保存在本机，此后 `zxxdrama` 即可自动托管打开标签页、检测登录态、挂载角色/场景参考图、填入生成的提示词并运行自动化 Skill！

### 方式 B：Google Chrome 伴侣扩展（适合直接在您日常主 Chrome 窗口中使用）
如果您平时已经在日常 Google Chrome 主窗口里登录了上述所有网站，不想额外打开 9222 托管窗口，只需花 20 秒加载本目录下的 Chrome 扩展：

1. 在日常 Google Chrome 地址栏输入：`chrome://extensions/` 并回车。
2. 打开右上角的 **开发者模式（Developer mode）**。
3. 点击左上角 **加载已解压的扩展程序（Load unpacked）**，选择本文件夹：
   `/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio/chrome-extension`
   （或在工作台点击「下载 Chrome 扩展 ZIP」解压后选择）。
4. 点击浏览器右上角扩展栏中的 **`ZX`** 图标，选择本机 `http://127.0.0.1:8765` 或局域网 `http://zxxdrama:8765`，点击 **「同步当前已登录网页到 zxxdrama 托管」** 即可双向联动！

## 原生适配站点与通用 `<all_urls>` 能力
- **小冰 AIGC 制片台**: `https://aigc-api-tool.xiaoice.com/model-call/call`（支持 V4.6 JSON 剪贴板一键填单 + WF 任务号回执）
- **Higgsfield AI**: `https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm`（支持英文运镜提示词注入 + 参考图 DataTransfer 挂载）
- **LiblibAI 哩布哩布**: `https://www.liblib.tv/` / `https://www.liblib.art/`（支持正向提示词注入 + 垫图挂载）
- **Google Gemini 网页版**: `https://gemini.google.com/`
- **任意用户粘贴的第三方登录网站**: 点击扩展或触发自动化指令时按需动态桥接 DOM，且**严格遵守安全守则：默认绝不自动点击付费扣费提交按钮**。
