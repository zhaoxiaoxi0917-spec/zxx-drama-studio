# ZXX Drama Studio 公网 24×7 部署指南（Public Cloud Mode）

本目录已内置 **公网安全模式 (`ZXX_PUBLIC_MODE=1`)** 与多阶段 **`Dockerfile`**，支持零修改一键部署至 **Hugging Face Spaces (免费永久 HTTPS)**、**Render** 或 **Google Cloud Run**，使全球用户可像访问你的 `cecil-portfolio/ai-studio.html` 一样直接在线打开使用。

---

## 公网安全隔离机制（自动生效）

开启 `ZXX_PUBLIC_MODE=1` 后，后端自动启用以下防护：
1. **禁用本机敏感端点 (`403`)**：自动封禁 `open-in-finder`、`open-in-ide`、本机 Chrome 9222 CDP、小冰本地 Cookie 抓取、macOS Bonjour (`lan/restart`)、本机 `agy` CLI 与插件写入。
2. **管理员权限锁定**：
   - 公开注册账号**强制为普通成员 (`member`)**，无法通过首用户或角色切换获取 `admin`；
   - 仅当你在云端环境变量配置 `ZXX_ADMIN_EMAIL` + `ZXX_ADMIN_PASSWORD` 时，才自动创建你的专属管理员账号；
   - **思考 Skill 与影视知识库**、全局 `PUT /api/settings` 均严格仅限管理员操作。
3. **防刷费 + 访客 BYOK**：
   - 未配置服务端 `GEMINI_API_KEY` 时，默认零费用运行 **模拟推理体验模式**，且首次启动自动初始化演示剧目 `Demo_Vertical_Drama_EP01`；
   - 访客可点击页面顶部 **「自带 Gemini Key」** 填入个人 Google AI Studio 密钥（仅存于访客浏览器 `sessionStorage`，通过 `X-Gemini-Api-Key` 按请求透传，绝不写入服务器磁盘），立即解锁 **Gemini 4 写稿/复查**、**Gemini 生图** 与 **Gemini 3.8 TTS 多角色对白试听**。

---

## 推荐方案 A：Hugging Face Spaces（免费永久 HTTPS，最省心）

1. 登录 [Hugging Face](https://huggingface.co/new-space)，点击 **Create new Space**：
   - **Space name**：`zxx-drama-studio`
   - **SDK**：选择 **Docker** → **Blank**
   - **Hardware**：`CPU basic · 2 vCPU · 16 GB · FREE`
   - **Visibility**：`Public`
2. 在 Space 的 **Settings → Variables and secrets** 中按需添加 Secret：
   - `ZXX_ADMIN_EMAIL`：你的管理员邮箱（用于登录查看管理员知识库）
   - `ZXX_ADMIN_PASSWORD`：你的管理员强密码（≥ 6 位）
   - `ZXX_ACCESS_PIN`（可选）：如果只想给拿到口令的人打开，设一个访问 PIN；留空则完全公开
   - `GEMINI_API_KEY`（可选）：留空则由访客用「自带 Gemini Key (BYOK)」或模拟推理
3. 将本仓库推至你的 Space（在 Space 根目录添加如下 `README.md` 头部即可自动识别 `7860` 端口）：

```yaml
---
title: ZXX Drama Studio
emoji: 🎬
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
---
```

部署完成后即可获得永久公网地址，例如：
`https://zhaoxiaoxi0917-spec-zxx-drama-studio.hf.space`

---

## 推荐方案 B：Render（连 GitHub 自动持续部署）

1. 将 `zxx-drama-studio` 推送到你的 GitHub 仓库（如 `https://github.com/zhaoxiaoxi0917-spec/zxx-drama-studio`）。
2. 登录 [Render Dashboard](https://dashboard.render.com/) → **New + → Blueprint**，选择该仓库。
3. Render 会自动读取根目录的 `render.yaml` 与 `Dockerfile`，填入 `ZXX_ADMIN_EMAIL` / `ZXX_ADMIN_PASSWORD` 后点击 **Apply** 即可获得公网 HTTPS 域名（如 `https://zxx-drama-studio.onrender.com`）。

---

## 推荐方案 C：Google Cloud Run（按需计费、冷启动快、支持自定义域名）

```bash
gcloud run deploy zxx-drama-studio \
  --source . \
  --region asia-east1 \
  --allow-unauthenticated \
  --set-env-vars "ZXX_PUBLIC_MODE=1,ZXX_ADMIN_EMAIL=you@example.com,ZXX_ADMIN_PASSWORD=your-strong-password"
```

---

## 挂接到你的作品集页面（`cecil-portfolio/ai-studio.html`）

拿到上面的公网 HTTPS 链接后，可以直接在 `cecil-portfolio/ai-studio.html` 中放一个直达按钮：

```html
<a class="link-underline"
   href="https://YOUR-PUBLIC-STUDIO-URL"
   target="_blank"
   rel="noopener">
  OPEN LIVE ZXX DRAMA STUDIO ↗
</a>
```
