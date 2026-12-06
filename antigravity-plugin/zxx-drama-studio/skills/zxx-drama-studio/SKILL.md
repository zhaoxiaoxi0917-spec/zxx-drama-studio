---
name: zxx-drama-studio
description: "调用 ZXX Drama Studio (zxxdrama) 本地与局域网短剧制片工作台：管理剧目、上传剧本与角色/场景/道具资产图、抓取参考链接文档、调用 Gemini 4 或模拟推理生成高自由度/七栏提示词与 A05 复查建议、管理员调用/编辑思考 Skill 与影视知识库、以及自动化调度小冰 / Higgsfield / Liblib / 自定义 API。"
---

# ZXX Drama Studio · Antigravity IDE 深度互通技能

规范工作台代码根目录：`/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio`
局域网访问地址：`http://zxxdrama.local:8765` / `http://zxxdrama:8765` / `http://127.0.0.1:8765`

当用户在 Antigravity IDE 中希望与 **ZXX Drama Studio (`zxxdrama`)** 双向协作时，直接调用本插件提供的 `17` 个 MCP 工具：

1. **查看工作台、局域网 `zxxdrama` 与推理连通性**
   - `zxx_get_studio_status`：获取 Web/LAN 地址、本机 Google 账号发现状态与 Gemini 4 余量。
   - `zxx_diagnose_llm_provider`：实测 `google_account_gemini4`、`simulated_reasoning` 或自定义大模型接口延迟与鉴权路由。
2. **剧目、剧本、多张资产图与复杂参考链接导入**
   - `zxx_list_projects` / `zxx_create_project` / `zxx_get_project_detail`
   - `zxx_ingest_script_and_assets`：一键导入本地剧本（`.txt/.md/.docx/.pdf`）、人物/场景/道具资产图片与参考链接。
   - `zxx_ingest_reference_link`：抓取飞书、Google Docs、GitHub 或网页参考资料注入剧目。
3. **高自由度提示词生成 + 自动复查建议 (`复查建议`) + 一键润色**
   - `zxx_quick_generate_and_review`：支持 `high_freedom`（高自由度创意提示词）、`v46_seven_col`（V4.6 七栏）、`ten_column`（十栏导演台），同步输出结构化复查建议。
   - `zxx_apply_review_suggestions`：根据复查建议一键润色改写提示词。
   - `zxx_generate_segment_prompt` / `zxx_review_segment`：按剧目集段生成与独立 A05 质检。
4. **管理员专属：思考用到的 Skill 与影视相关知识库 (RBAC)**
   - `zxx_manage_thinking_knowledge`：仅限管理员调用（`invoke_skill`）、查阅（`index` / `read_doc`）、新增（`create_skill` / `create_doc`）或修改（`update_doc`）。非管理员令牌将返回 403 拒绝。
5. **外部 API 接入、自动化 Skill 搭建与已登录浏览器托管调用**
   - `zxx_register_external_api`：注册第三方大模型或视频网站 API。
   - `zxx_scaffold_automation_skill`：针对 **小冰**、**Higgsfield** (`https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm`)、**Liblib** (`https://www.liblib.tv/`) 或任意网站自动搭建可复用自动化 Skill。
   - `zxx_open_managed_platform` / `zxx_run_skill_automation`：复用 Chrome 9222 持久登录态或 Chrome 伴侣插件安全演练/填入提示词（默认 `dry_run=true`，严禁未经确认自动扣费提交）。
