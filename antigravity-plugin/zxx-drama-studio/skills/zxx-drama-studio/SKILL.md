---
name: zxx-drama-studio
description: "调用 ZXX Drama Studio (zxxdrama) 本地与局域网短剧制片工作台：查看剧目与分段、导入参考链接文档、用 Gemini 4 生成 V4.6 七栏提示词、运行 A05 独立复查、以及调度小冰 / Higgsfield / Liblib / 自定义 API 自动化 Skill。"
---

# ZXX Drama Studio · Antigravity 联动技能

当用户在 Antigravity IDE 中要求调用 ZXX Drama Studio 工作台、操作剧目分镜、或将提示词发送到小冰 / Higgsfield / Liblib / 自定义 API 平台时，直接使用 `zxx-drama-studio` MCP 工具：

1. **查看工作台地址与额度**：调用 `zxx_studio_info` 获取 `http://zxxdrama.local:8765` 局域网地址与 Gemini 4 (`agy`) 实时余量。
2. **浏览与读取剧目**：调用 `zxx_list_projects` 与 `zxx_get_project_detail`。
3. **导入参考文档链接**：调用 `zxx_ingest_reference_link` 将飞书/Notion/网页文档注入当前剧目上下文。
4. **生成与复查提示词**：调用 `zxx_generate_prompt` 与 `zxx_review_segment`（0-Token 硬检 + A05 复查建议）。
5. **跨平台自动化执行**：调用 `zxx_list_platforms_and_skills` 查看小冰 / Higgsfield / Liblib / 自定义 API 连接器，并通过 `zxx_run_skill_automation` 执行自动化 Skill 配方（默认先 `dry_run=true` 演练，确认后再实际填入草稿，严禁未经用户授权自动扣费提交）。
