"""Skill-Driven Multi-Platform Automation Scaffolder & Step Runner (Xiaoice, Higgsfield, Liblib, Custom Websites & APIs)."""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import AUTOMATION_SKILLS_FILE, GLOBAL_SKILLS_ROOT, SKILLS_ROOT
from backend.services.batch_compiler_service import (
    compile_prompt_to_xiaoice_payload,
    compile_xiaoice_batch,
    execute_xiaoice_batch_workflow,
    get_xiaoice_workflow_overview,
    preflight_audit_xiaoice_segment,
    reconcile_xiaoice_ledger,
)
from backend.services.cdp_service import (
    check_xiaoice_auth,
    extract_xiaoice_generated_images,
    fill_xiaoice_draft_only,
    open_or_focus_xiaoice_auth,
)
from backend.services.llm_provider_service import _extract_json_object, call_llm
from backend.services.platform_hub_service import (
    fill_platform_browser_prompt,
    get_platform_raw,
    inspect_platform_managed_tab,
    invoke_platform_api,
    open_platform_in_managed_chrome,
    queue_extension_command,
    resolve_or_register_platform_by_url,
    stage_platform_browser_images,
)

_AUTO_LOCK = threading.RLock()

SKILL_BUILDER_SYSTEM_PROMPT = """你是 ZXX Drama Studio 的【跨平台 Skill 自动化工作流架构师】。
用户会提供目标平台/网站 URL（如小冰 AIGC、Higgsfield AI、Liblib AI 或任意自定义网站/API）以及一段 Skill 规则说明或参考 SKILL.md。
请编译出一份结构化、可复用、可直接执行的 JSON 自动化 Skill 配方（只返回合法 JSON，不要包裹代码块）：
{
  "name": "简明清晰的自动化 Skill 名称",
  "description": "一句话说明该 Skill 的自动化能力与适用场景",
  "skill_markdown": "包含 YAML frontmatter (name, description) 的标准 SKILL.md 全文（含目标网址、输入资产、执行步骤、防扣费安全守则）",
  "steps": [
    {
      "id": "step_1",
      "type": "auth_check | browser_open | stage_images | llm_transform | xiaoice_fill_draft | browser_fill | api_call | dry_run_or_submit | capture_receipt",
      "title": "步骤标题",
      "instruction": "当 type=llm_transform 时的系统提示词或转换规则；否则为执行说明"
    }
  ]
}
注意：
1. 对于需要登录网页操作的平台（小冰 / Higgsfield / Liblib / 自定义网页），推荐编排完整托管闭环：
   auth_check（检测登录态） -> browser_open（打开/聚焦已登录标签页） -> stage_images（绑定/挂载参考图资产） -> llm_transform（按 Skill 规则编译目标平台提示词） -> xiaoice_fill_draft 或 browser_fill（安全注入草稿） -> dry_run_or_submit（默认安全草稿拦截，仅 confirm_submit=True 才提交） -> capture_receipt（抓取任务回执）。
2. 对于已配置 api_endpoint 且要求优先接口直连的平台，可编排：llm_transform -> api_call -> capture_receipt。
3. 严守风控铁律：默认绝不自动点击扣费提交按钮，必须保留 dry_run / confirm_submit 闸门。"""


SKILL_PRESET_TEMPLATES: list[dict[str, Any]] = [
    {
        "preset_id": "preset_xiaoice",
        "platform_id": "xiaoice",
        "name": "小冰 AIGC (Seedance 2.5) · V4.6 自动编译与安全填草稿",
        "target_url": "https://aigc-api-tool.xiaoice.com/model-call/call",
        "skill_goal": (
            "核验小冰企业微信登录态，将短剧剧本或七栏分镜自动编译为小冰 Seedance 2.5 V4.6 规范提示词与 JSON 载荷，"
            "绑定人物/场景/道具锚点，通过剪贴板导入小冰表单草稿框并抓取页面 WF 任务回执（默认绝不自动扣费提交）。"
        ),
    },
    {
        "preset_id": "preset_higgsfield",
        "platform_id": "higgsfield",
        "name": "Higgsfield AI · Cinema Studio 电影运镜与首帧垫图自动化",
        "target_url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
        "skill_goal": (
            "检测已登录的 Higgsfield AI 会话，自动打开/复用 Cinema Studio 页面，挂载上传角色/场景参考垫图，"
            "将中文分镜提炼为具象英文电影级运镜提示词（含推拉摇移、景深光影、9:16 构图，剔除器材词），安全填入输入框并记录回执。"
        ),
    },
    {
        "preset_id": "preset_liblib",
        "platform_id": "liblib",
        "name": "LiblibAI 哩布哩布 · Flux/ComfyUI 资产与视频工作流自动化",
        "target_url": "https://www.liblib.tv/",
        "skill_goal": (
            "检测 Liblib.tv 已登录网页会话，打开/聚焦生图或视频工作流页面，自动挂载参考角色/场景图，"
            "按写实短剧资产规范生成中英双语高一致性提示词（哑光自然肤质、锁死服装空间），安全注入提示词框并保存执行回执。"
        ),
    },
    {
        "preset_id": "preset_custom_site",
        "platform_id": "",
        "name": "任意自定义登录网站 · 自动化 Skill 脚手架",
        "target_url": "https://example.com/studio",
        "skill_goal": (
            "针对用户粘贴的目标 AI 创作网站 URL，自动注册托管连接器，检测 Chrome 登录态，打开创作页，"
            "挂载参考图片，按参考 SKILL.md 转换提示词并安全填入页面输入框。"
        ),
    },
]


DEFAULT_RECIPES: list[dict[str, Any]] = [
    {
        "id": "recipe_xiaoice_seedance",
        "name": "小冰 Seedance 2.5 · 七栏定稿→官方 JSON 批量编译→同剧填稿对账 (10/11/12)",
        "platform_id": "xiaoice",
        "target_url": "https://aigc-api-tool.xiaoice.com/model-call/call",
        "description": "对齐《10-小冰视频批量执行》《11-小冰自动制作执行》《12-小冰极速视频自动化》《01-短剧全流程制作总控》：七栏定稿→0-Token P0/P1 极速审查（正文零截断突破2500字限制、有人脸必走IP槽）→官方 batch_form.cjs 英文人设/场景/道具绑定编译→复用同剧单标签页逐项认领防重→默认只填稿不提交，WFId 台账对账。",
        "skill_input": "接已确认七栏定稿与素材：全文不截断、有人脸走 IP 槽/无人脸走图片槽，编译官方 JSON 并复用同剧单标签页剪贴板填草稿，查重对账 WFId（默认只填稿不提交）。",
        "skill_markdown": (
            "---\nname: xiaoice-seedance-batch-automation\n"
            "description: 对齐 01/10/11/12 小冰技能体系：七栏定稿→官方 JSON 批量编译、英文人设/场景/道具绑定、同剧单标签页复用、逐项认领防重、WFId 台账对账，默认只填稿不提交。\n---\n\n"
            "# 小冰 Seedance 2.5 批量与极速自动化 Skill (对齐 01/10/11/12)\n\n"
            "- **目标网址**: `https://aigc-api-tool.xiaoice.com/model-call/call`\n"
            "- **全剧只查一次库 & 同剧单页复用**: 同一部剧全程复用同一小冰标签页，0 重置、0 弹窗重搜。\n"
            "- **有人脸必走 IP 槽**: 角色与含人脸道具走 `IP（有人脸）` 槽 `【IPN】`，空场与无脸道具走 `images` `【图N】`。\n"
            "- **正文零删减**: 绝不因页面 2500 字符提示删减或截断提示词正文。\n"
            "- **逐项认领防重 & 默认只填稿**: 提交前必核 SHA-256 与提交台账；默认 `confirm_submit=False` 仅安全填草稿回读，获准提交后拿到 HTTP 200 + `WFId` 登记回执即交付。\n"
        ),
        "steps": [
            {
                "id": "step_1",
                "type": "auth_check",
                "title": "核验小冰同剧表单页与企业微信登录态（0 重置 / 0 弹窗重搜）",
                "instruction": "检查并复用已打开的小冰 /model-call/call 同剧标签页",
            },
            {
                "id": "step_2",
                "type": "xiaoice_preflight",
                "title": "0-Token 秒级 P0/P1 投前审查（全文零截断 & 人脸必走 IP 槽核验）",
                "instruction": "检查 TODO 残留、悬空【IPk】/【图m】、带脸图误入普通图槽及台账 SHA-256 防重",
            },
            {
                "id": "step_3",
                "type": "browser_open",
                "title": "聚焦复用本剧专用小冰标签页",
                "instruction": "在 9222 托管浏览器聚焦现有小冰标签页，保留已缓存库内资产",
            },
            {
                "id": "step_4",
                "type": "xiaoice_fill_draft",
                "title": "官方 JSON 编译（英文人设/场景/道具锚点绑定）并从剪贴板填入草稿",
                "instruction": "调用 batch_form.cjs 编译官方单任务 JSON，全文保留并通过『从剪贴板填入』导入草稿（不点提交）",
            },
            {
                "id": "step_5",
                "type": "dry_run_or_submit",
                "title": "逐项认领防重与默认只填稿闸门（confirm_submit=False）",
                "instruction": "默认只填稿到回读为止；仅当显式授权 confirm_submit=True 时原子认领提交",
            },
            {
                "id": "step_6",
                "type": "capture_receipt",
                "title": "WFId 任务号回执与提交台账对账",
                "instruction": "提取可见 WFId 卡片并与共享 提交台账.sqlite3 对账",
            },
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
    {
        "id": "recipe_higgsfield_cinema",
        "name": "Higgsfield 电影级运镜提示词适配与垫图托管填入",
        "platform_id": "higgsfield",
        "target_url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
        "description": "将中文七栏分镜或剧本片段自动提炼为 Higgsfield 英文 Cinema 运镜提示词，在已登录的 Higgsfield 托管标签页自动挂载参考图并安全填入草稿。",
        "skill_input": "提取画面主体、物理灯光、镜头运动轨迹与景别，转为适合 Higgsfield AI 的英文电影感提示词，挂载首帧参考图并填入输入框。",
        "skill_markdown": (
            "---\nname: higgsfield-cinema-automation\n"
            "description: Higgsfield AI Cinema Studio 电影级运镜提示词编译、首帧参考图挂载与已登录网页托管执行。\n---\n\n"
            "# Higgsfield 电影级运镜自动化 Skill\n\n"
            "- **目标网址**: `https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm`\n"
            "- **托管方式**: 托管 Chrome 9222 登录态 + Chrome 伴侣扩展双通道\n"
            "- **风控铁律**: 默认仅挂载参考图并填入提示词草稿，不自动触发付费扣点。\n"
        ),
        "steps": [
            {
                "id": "step_1",
                "type": "auth_check",
                "title": "检测 Higgsfield AI 已登录会话状态",
                "instruction": "检查托管浏览器或扩展中的 Higgsfield 登录态",
            },
            {
                "id": "step_2",
                "type": "browser_open",
                "title": "在托管浏览器打开/复用已登录的 Higgsfield 页面",
                "instruction": "复用持久化登录态打开 https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
            },
            {
                "id": "step_3",
                "type": "stage_images",
                "title": "挂载角色/场景参考首帧图至 Higgsfield 上传区",
                "instruction": "若提供参考图则自动注入文件控件或拖拽区",
            },
            {
                "id": "step_4",
                "type": "llm_transform",
                "title": "提炼 Higgsfield Cinema 英文电影运镜提示词",
                "instruction": "将输入内容转化为精炼、具象、适合 Higgsfield AI 视频生成的英文电影级提示词（含主体动作、dolly/pan/tracking 运镜、真实冷暖光影、9:16 竖屏构图，严禁出现 camera/tripod/lens 等幕后器材词），直接输出提示词正文。",
            },
            {
                "id": "step_5",
                "type": "browser_fill",
                "title": "安全注入提示词到 Higgsfield 输入框（人工确认生成）",
                "instruction": "填入草稿并保护点数安全",
            },
            {
                "id": "step_6",
                "type": "capture_receipt",
                "title": "记录 Higgsfield 托管填单回执",
                "instruction": "保存最终提示词与标签页状态回执",
            },
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
    {
        "id": "recipe_liblib_asset",
        "name": "Liblib 哩布哩布资产图/工作流提示词适配与托管填入",
        "platform_id": "liblib",
        "target_url": "https://www.liblib.tv/",
        "description": "根据场景/角色/道具要求生成适配 Liblib AI (Flux / ComfyUI / 视频) 的高一致提示词，挂载垫图并托管填入已登录的 Liblib 网页或调用其 API。",
        "skill_input": "输出结构化写实资产图与视频工作流提示词，保持人物五官服装一致与哑光肤质。",
        "skill_markdown": (
            "---\nname: liblib-workflow-automation\n"
            "description: Liblib AI (liblib.tv / liblib.art) 写实资产与工作流提示词编译、垫图挂载及托管填入。\n---\n\n"
            "# Liblib 资产图与工作流自动化 Skill\n\n"
            "- **目标网址**: `https://www.liblib.tv/`\n"
            "- **托管方式**: 9222 托管浏览器登录态 / Chrome 扩展 / Liblib OpenAPI\n"
        ),
        "steps": [
            {
                "id": "step_1",
                "type": "auth_check",
                "title": "检测 Liblib AI 登录态与创作面板",
                "instruction": "检查 liblib.tv / liblib.art 会话状态",
            },
            {
                "id": "step_2",
                "type": "browser_open",
                "title": "在托管浏览器打开/聚焦已登录的 Liblib AI",
                "instruction": "复用已登录会话打开 https://www.liblib.tv/",
            },
            {
                "id": "step_3",
                "type": "stage_images",
                "title": "挂载角色/场景参考图至 Liblib 垫图区",
                "instruction": "自动绑定上传参考图片",
            },
            {
                "id": "step_4",
                "type": "llm_transform",
                "title": "生成 Liblib / Flux 高一致写实提示词",
                "instruction": "将输入素材改写为适合 Liblib AI (Flux/ComfyUI 写实模型) 的高一致性英文+中文对照提示词，强调哑光自然皮肤纹理、无油光过曝、固定服装与空间结构，直接输出提示词正文。",
            },
            {
                "id": "step_5",
                "type": "browser_fill",
                "title": "安全填入 Liblib 提示词输入框",
                "instruction": "仅填草稿，不自动扣费",
            },
            {
                "id": "step_6",
                "type": "capture_receipt",
                "title": "生成 Liblib 自动化执行回执",
                "instruction": "记录执行回执",
            },
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
    {
        "id": "recipe_custom_website_template",
        "name": "通用第三方登录网站 · 提示词适配与托管填单模板",
        "platform_id": "higgsfield",
        "target_url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
        "description": "面向任意需要登录的 AI 视频/图像网站通用自动化模板：核验登录 -> 打开标签页 -> 挂载参考图 -> 转换提示词 -> 安全填入草稿 -> 回执归档。",
        "skill_input": "通用多步网页托管自动化模板，可克隆修改目标网站 URL 与提示词转换规则。",
        "skill_markdown": (
            "---\nname: custom-website-hosted-skill\n"
            "description: 通用已登录网页托管调用自动化 Skill 模板。\n---\n\n"
            "# 通用第三方登录网站自动化 Skill\n\n支持任意用户粘贴的 URL，自动复用 Chrome 登录态安全填入草稿。\n"
        ),
        "steps": [
            {"id": "step_1", "type": "auth_check", "title": "检查目标网站已登录会话", "instruction": "检测登录状态与可用输入框"},
            {"id": "step_2", "type": "browser_open", "title": "打开或复用已登录目标网页", "instruction": "在托管 Chrome 打开目标 URL"},
            {"id": "step_3", "type": "stage_images", "title": "绑定上传参考资产图片", "instruction": "挂载人物/场景/道具参考图"},
            {"id": "step_4", "type": "llm_transform", "title": "按网站规则编译专业提示词", "instruction": "将剧本或分镜转换为目标网站可直接执行的高质量提示词"},
            {"id": "step_5", "type": "browser_fill", "title": "安全填入网页提示词框（禁自动扣费）", "instruction": "仅填草稿等待确认"},
            {"id": "step_6", "type": "capture_receipt", "title": "归档自动化执行回执", "instruction": "保存状态回执"},
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_skill_preset_templates() -> list[dict[str, Any]]:
    return copy.deepcopy(SKILL_PRESET_TEMPLATES)


def list_installed_reference_skills(skills_roots: list[Path] | None = None) -> list[dict[str, Any]]:
    """Scan local installed skills (10/11/12 Xiaoice, 01 Master Pipeline, global skills) for 1-click import into Skill Builder."""
    priority_order = {
        "10-小冰视频批量执行": 0,
        "11-小冰自动制作执行": 1,
        "12-小冰极速视频自动化": 2,
        "01-短剧全流程制作总控": 3,
        "02-七栏短剧导演-项目版": 4,
        "03-短剧独立导演质检": 5,
        "04-短剧场景资产制作": 6,
        "05-图像资产提示词": 7,
    }
    roots: list[tuple[Path, str]] = (
        [(r, "custom") for r in skills_roots]
        if skills_roots is not None
        else [(SKILLS_ROOT, "zxx-codex-migration"), (GLOBAL_SKILLS_ROOT, "global-skills")]
    )
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for root, group in roots:
        if not root or not root.exists():
            continue
        for child in sorted(root.iterdir()):
            md_file = child / "SKILL.md"
            if not ((child.is_dir() or child.is_symlink()) and md_file.exists()):
                continue
            sid = child.name
            if sid in seen_ids:
                continue
            seen_ids.add(sid)
            try:
                raw_txt = md_file.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            desc = ""
            display_name = sid
            for ln in raw_txt.splitlines()[:25]:
                s = ln.strip()
                if s.startswith("name:"):
                    display_name = s.split(":", 1)[1].strip().strip("\"'") or sid
                elif s.startswith("description:"):
                    desc = s.split(":", 1)[1].strip().strip("\"'")
            is_xiaoice = "小冰" in sid or "小冰" in raw_txt[:400] or sid.startswith(("10-", "11-", "12-"))
            suggested_pid = "xiaoice" if is_xiaoice else ("liblib" if "图像资产" in sid or "image-asset" in sid else "higgsfield")
            suggested_url = (
                "https://aigc-api-tool.xiaoice.com/model-call/call"
                if suggested_pid == "xiaoice"
                else ("https://www.liblib.tv/" if suggested_pid == "liblib" else "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm")
            )
            items.append({
                "id": sid,
                "name": display_name,
                "folder_name": sid,
                "description": desc or raw_txt[:160].replace("\n", " "),
                "source_group": group,
                "path": str(md_file),
                "char_count": len(raw_txt),
                "is_xiaoice_workflow": is_xiaoice or sid.startswith("01-"),
                "suggested_platform_id": suggested_pid,
                "suggested_target_url": suggested_url,
                "preview": raw_txt[:800],
            })
    items.sort(key=lambda x: (priority_order.get(x["id"], 99), x["id"]))
    return items


def get_installed_reference_skill(skill_id: str, skills_roots: list[Path] | None = None) -> dict[str, Any]:
    """Read full SKILL.md of an installed skill so it can be imported as reference_skill_md in Skill Builder."""
    target = (skill_id or "").strip()
    if not target:
        raise FileNotFoundError("未指定参考 Skill ID")
    for item in list_installed_reference_skills(skills_roots=skills_roots):
        if item["id"] == target or item["name"] == target:
            full_md = Path(item["path"]).read_text(encoding="utf-8", errors="ignore")
            return {
                **item,
                "skill_markdown": full_md,
                "skill_md": full_md,
            }
    raise FileNotFoundError(f"未找到已安装的参考 Skill: {target}")


def get_recipes_path(recipes_file: Path | None = None) -> Path:
    if recipes_file is not None:
        return recipes_file
    env_override = os.environ.get("ZXX_AUTOMATION_SKILLS_FILE", "").strip()
    if env_override:
        return Path(env_override)
    return AUTOMATION_SKILLS_FILE


def get_generated_skills_dir(recipes_file: Path | None = None) -> Path:
    env_dir = os.environ.get("ZXX_GENERATED_SKILLS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    rpath = get_recipes_path(recipes_file)
    return rpath.parent / "generated_skills"


def _enrich_recipe_fields(rec: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(rec)
    md = str(out.get("skill_markdown") or out.get("skill_md") or "").strip()
    out["skill_markdown"] = md
    out["skill_md"] = md
    out.setdefault("target_url", "")
    if "workflow_json" not in out:
        out["workflow_json"] = {
            "id": out.get("id"),
            "name": out.get("name"),
            "platform_id": out.get("platform_id"),
            "target_url": out.get("target_url", ""),
            "safe_default_dry_run": True,
            "requires_explicit_confirm_submit": True,
            "steps": out.get("steps") or [],
        }
    return out


def _persist_skill_package_on_disk(rec: dict[str, Any], recipes_file: Path | None = None) -> str:
    """Write standard SKILL.md + workflow.json package to generated_skills/<slug>/ for reuse."""
    try:
        base_dir = get_generated_skills_dir(recipes_file)
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(rec.get("id") or "custom_skill")).strip("-").lower() or "custom-skill"
        pkg_dir = base_dir / slug
        pkg_dir.mkdir(parents=True, exist_ok=True)
        skill_md_text = str(rec.get("skill_markdown") or "").strip()
        if not skill_md_text.startswith("---"):
            skill_md_text = (
                f"---\nname: {slug}\ndescription: {rec.get('description') or rec.get('name')}\n---\n\n"
                + skill_md_text
            )
        (pkg_dir / "SKILL.md").write_text(skill_md_text + "\n", encoding="utf-8")
        (pkg_dir / "workflow.json").write_text(
            json.dumps(rec.get("workflow_json") or {"steps": rec.get("steps") or []}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return str(pkg_dir)
    except Exception:
        return ""


def _load_recipes_raw(recipes_file: Path | None = None) -> list[dict[str, Any]]:
    path = get_recipes_path(recipes_file)
    stored: list[dict[str, Any]] = []
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                stored = raw
        except Exception:
            stored = []
    by_id: dict[str, dict[str, Any]] = {r["id"]: _enrich_recipe_fields(r) for r in DEFAULT_RECIPES}
    for r in stored:
        if isinstance(r, dict) and r.get("id"):
            by_id[str(r["id"])] = _enrich_recipe_fields(r)
    return list(by_id.values())


def _save_recipes_raw(items: list[dict[str, Any]], recipes_file: Path | None = None) -> None:
    path = get_recipes_path(recipes_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def list_automation_recipes(recipes_file: Path | None = None) -> list[dict[str, Any]]:
    with _AUTO_LOCK:
        return _load_recipes_raw(recipes_file)


def save_automation_recipe(recipe: dict[str, Any], recipes_file: Path | None = None) -> dict[str, Any]:
    name = (recipe.get("name") or "").strip()
    platform_id = (recipe.get("platform_id") or "").strip()
    target_url = (recipe.get("target_url") or "").strip()
    if not name:
        raise ValueError("自动化 Skill 名称不能为空")
    if not platform_id and target_url:
        plat = resolve_or_register_platform_by_url(target_url, name_hint=name)
        platform_id = plat["id"]
    if not platform_id:
        raise ValueError("必须指定目标平台 ID 或目标网站 URL")

    rid = (recipe.get("id") or "").strip() or f"recipe_{secrets.token_hex(5)}"
    steps = recipe.get("steps") or []
    if not isinstance(steps, list) or not steps:
        raise ValueError("自动化 Skill 至少需要 1 个执行步骤")

    md_body = (recipe.get("skill_markdown") or recipe.get("skill_md") or "").strip()
    rec = _enrich_recipe_fields({
        "id": rid,
        "name": name,
        "platform_id": platform_id,
        "target_url": target_url,
        "description": (recipe.get("description") or "").strip(),
        "skill_input": (recipe.get("skill_input") or "").strip(),
        "reference_skill_md": (recipe.get("reference_skill_md") or "").strip(),
        "skill_markdown": md_body,
        "steps": steps,
        "builtin": bool(recipe.get("builtin", False)),
        "updated_at": _now_iso(),
    })
    pkg_dir = _persist_skill_package_on_disk(rec, recipes_file=recipes_file)
    if pkg_dir:
        rec["saved_skill_dir"] = pkg_dir

    with _AUTO_LOCK:
        items = _load_recipes_raw(recipes_file)
        if any(it["id"] == rid for it in items):
            items = [rec if it["id"] == rid else it for it in items]
        else:
            items.insert(0, rec)
        _save_recipes_raw(items, recipes_file)
        return rec


def delete_automation_recipe(recipe_id: str, recipes_file: Path | None = None) -> bool:
    with _AUTO_LOCK:
        items = _load_recipes_raw(recipes_file)
        target = next((r for r in items if r["id"] == recipe_id), None)
        if not target:
            raise FileNotFoundError(f"未找到自动化 Skill: {recipe_id}")
        if target.get("builtin"):
            raise ValueError("内置示范自动化 Skill 不可删除，可基于其克隆编辑")
        _save_recipes_raw([r for r in items if r["id"] != recipe_id], recipes_file)
        return True


def export_recipe_skill_markdown(recipe_id: str, recipes_file: Path | None = None) -> dict[str, Any]:
    recipes = list_automation_recipes(recipes_file)
    recipe = next((r for r in recipes if r["id"] == recipe_id), None)
    if not recipe:
        raise FileNotFoundError(f"未找到自动化 Skill: {recipe_id}")
    pkg_dir = recipe.get("saved_skill_dir") or _persist_skill_package_on_disk(recipe, recipes_file=recipes_file)
    return {
        "ok": True,
        "recipe_id": recipe["id"],
        "name": recipe["name"],
        "platform_id": recipe["platform_id"],
        "target_url": recipe.get("target_url", ""),
        "skill_markdown": recipe.get("skill_markdown", ""),
        "skill_md": recipe.get("skill_markdown", ""),
        "workflow_json": recipe.get("workflow_json"),
        "saved_skill_dir": pkg_dir,
    }


def _synthesize_site_aware_steps(
    plat: dict[str, Any],
    goal: str,
    effective_url: str,
    use_api_if_available: bool,
) -> list[dict[str, Any]]:
    pid = plat.get("id") or ""
    if use_api_if_available and plat.get("api_endpoint"):
        return [
            {
                "id": "step_1",
                "type": "llm_transform",
                "title": f"按 Skill 规则编译 {plat['name']} 请求提示词",
                "instruction": goal,
            },
            {
                "id": "step_2",
                "type": "api_call",
                "title": f"调用 {plat['name']} HTTP API 接口",
                "instruction": f"发送提示词与参考图变量至 {plat.get('api_endpoint')}",
            },
            {
                "id": "step_3",
                "type": "capture_receipt",
                "title": "归档 API 响应回执",
                "instruction": "记录接口返回状态码与结果预览",
            },
        ]

    fill_step_type = "xiaoice_fill_draft" if pid == "xiaoice" else "browser_fill"
    fill_title = (
        "编译 V4.6 JSON 并通过剪贴板安全填入小冰表单草稿"
        if pid == "xiaoice"
        else f"安全注入提示词草稿到 {plat['name']} 输入框"
    )
    steps: list[dict[str, Any]] = [
        {
            "id": "step_1",
            "type": "auth_check",
            "title": f"检测 {plat['name']} 已登录会话状态",
            "instruction": f"核验 {effective_url} 登录状态与创作框就绪情况",
        },
        {
            "id": "step_2",
            "type": "browser_open",
            "title": f"托管打开/复用已登录的 {plat['name']} 标签页",
            "instruction": f"复用 9222 持久化 Chrome 登录态打开 {effective_url}",
        },
    ]
    if pid != "xiaoice":
        steps.append({
            "id": "step_3",
            "type": "stage_images",
            "title": f"绑定上传参考资产图至 {plat['name']}",
            "instruction": "若提供人物/场景/道具参考图则自动挂载至页面上传控件",
        })
    steps.extend([
        {
            "id": f"step_{len(steps) + 1}",
            "type": "llm_transform",
            "title": f"按 Skill 规则生成 {plat['name']} 专属提示词",
            "instruction": goal,
        },
        {
            "id": f"step_{len(steps) + 2}",
            "type": fill_step_type,
            "title": fill_title,
            "instruction": "仅安全填入草稿，默认禁止自动点击付费提交",
        },
        {
            "id": f"step_{len(steps) + 3}",
            "type": "dry_run_or_submit",
            "title": "扣费风控闸门检查（默认安全草稿态）",
            "instruction": "仅 confirm_submit=True 且非演练模式时才允许触发提交",
        },
        {
            "id": f"step_{len(steps) + 4}",
            "type": "capture_receipt",
            "title": f"抓取 {plat['name']} 页面状态与执行回执",
            "instruction": "保存时间、字数与可见任务回执",
        },
    ])
    return steps


def _generate_standard_skill_markdown(
    *,
    skill_name: str,
    plat: dict[str, Any],
    effective_url: str,
    goal: str,
    steps: list[dict[str, Any]],
) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (plat.get("id") or "custom").lower()).strip("-") or "custom"
    step_lines = "\n".join(
        f"{idx}. **{s.get('title')}** (`{s.get('type')}`): {s.get('instruction', '')}"
        for idx, s in enumerate(steps, start=1)
    )
    return (
        f"---\n"
        f"name: zxx-auto-{slug}-skill\n"
        f"description: {skill_name} — 面向 {plat['name']} ({effective_url}) 的自动托管执行 Skill。\n"
        f"---\n\n"
        f"# {skill_name}\n\n"
        f"## 1. 适用平台与登录态托管\n"
        f"- **目标平台**: {plat['name']} (`{plat['id']}`)\n"
        f"- **目标网址**: `{effective_url}`\n"
        f"- **登录复用**: 支持 **方式 A（9222 专属持久化 Chrome 零插件托管）** 与 **方式 B（日常 Chrome 伴侣扩展桥接）**。\n\n"
        f"## 2. Skill 核心规则\n"
        f"{goal}\n\n"
        f"## 3. 自动化执行流水线\n"
        f"{step_lines}\n\n"
        f"## 4. 安全与防扣费守则\n"
        f"- 默认运行在安全填草稿或 Dry-Run 演练模式 (`confirm_submit=False`)，绝不擅自点击云端扣费生成按钮。\n"
    )


async def build_automation_skill_with_llm(
    platform_id: str = "",
    skill_goal: str = "",
    name: str = "",
    use_api_if_available: bool = False,
    target_url: str = "",
    reference_skill_id: str = "",
    reference_skill_md: str = "",
    use_llm: bool = True,
    llm_timeout: float = 6.0,
    platforms_file: Path | None = None,
    recipes_file: Path | None = None,
) -> dict[str, Any]:
    """Scaffold a runnable, editable Skill Automation Recipe + SKILL.md + workflow.json for any website or API."""
    goal = (skill_goal or "").strip()
    ref_id = (reference_skill_id or "").strip()
    ref_md = (reference_skill_md or "").strip()
    loaded_installed: dict[str, Any] | None = None
    if ref_id:
        try:
            loaded_installed = get_installed_reference_skill(ref_id)
            if not ref_md:
                ref_md = loaded_installed.get("skill_markdown") or ""
        except FileNotFoundError:
            loaded_installed = None

    if not goal and ref_md:
        goal = f"依据参考技能 {ref_id or name or 'SKILL.md'} 搭建自动化执行流：\n{ref_md[:2000]}"
    if not goal:
        raise ValueError("请输入希望搭建的 Skill 自动化目标说明，或导入/粘贴参考 SKILL.md 内容")

    clean_target_url = (target_url or "").strip()
    clean_pid = (platform_id or "").strip()
    if not clean_pid and not clean_target_url and loaded_installed:
        clean_pid = str(loaded_installed.get("suggested_platform_id") or "xiaoice")
        clean_target_url = str(loaded_installed.get("suggested_target_url") or "")

    if clean_target_url and not clean_pid:
        plat = resolve_or_register_platform_by_url(clean_target_url, name_hint=name, platforms_file=platforms_file)
    elif clean_pid:
        try:
            plat = get_platform_raw(clean_pid, platforms_file=platforms_file)
        except FileNotFoundError:
            if clean_target_url:
                plat = resolve_or_register_platform_by_url(clean_target_url, name_hint=name, platforms_file=platforms_file)
            else:
                raise
    else:
        raise ValueError("请选择目标平台或粘贴目标网站 URL（例如小冰、Higgsfield、Liblib 或任意网址）")

    effective_pid = plat["id"]
    effective_url = clean_target_url or str(plat.get("url") or plat.get("api_endpoint") or "")

    user_prompt = (
        f"目标平台：{plat['name']} (id={effective_pid}, mode={plat.get('mode')}, "
        f"target_url={effective_url}, has_api={bool(plat.get('api_endpoint'))})\n"
        f"偏好调用方式：{'优先 API 直调' if use_api_if_available and plat.get('api_endpoint') else '托管浏览器已登录会话优先'}\n"
        f"用户 Skill 需求：\n{goal}\n"
    )
    if ref_md:
        user_prompt += f"\n用户附带的参考 SKILL.md：\n{ref_md[:3000]}\n"

    compiled: dict[str, Any] | None = None
    ai_used = bool(use_llm and os.environ.get("ZXX_FAST_SKILL_SCAFFOLD") != "1")
    if ai_used:
        try:
            res = await asyncio.wait_for(
                call_llm(
                    system_prompt=SKILL_BUILDER_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    role="director",
                ),
                timeout=max(1.0, float(llm_timeout)),
            )
            compiled = _extract_json_object(res.get("text", ""))
            if not isinstance(compiled, dict) or not compiled.get("steps"):
                raise ValueError("LLM 未返回有效步骤结构")
        except Exception:
            ai_used = False

    if not ai_used or not compiled:
        fallback_name = name.strip() or f"{plat['name']} · 自动化执行 Skill"
        fallback_steps = _synthesize_site_aware_steps(plat, goal, effective_url, use_api_if_available)
        fallback_md = _generate_standard_skill_markdown(
            skill_name=fallback_name,
            plat=plat,
            effective_url=effective_url,
            goal=goal,
            steps=fallback_steps,
        )
        compiled = {
            "name": fallback_name,
            "description": goal.splitlines()[0][:160],
            "skill_markdown": fallback_md,
            "steps": fallback_steps,
        }

    final_name = name.strip() or str(compiled.get("name") or f"{plat['name']} 自动化 Skill")
    final_steps = compiled.get("steps") or _synthesize_site_aware_steps(plat, goal, effective_url, use_api_if_available)
    final_md = str(compiled.get("skill_markdown") or "").strip() or _generate_standard_skill_markdown(
        skill_name=final_name,
        plat=plat,
        effective_url=effective_url,
        goal=goal,
        steps=final_steps,
    )

    saved = save_automation_recipe(
        {
            "name": final_name,
            "platform_id": effective_pid,
            "target_url": effective_url,
            "description": str(compiled.get("description") or goal[:160]),
            "skill_input": goal,
            "reference_skill_md": ref_md,
            "skill_markdown": final_md,
            "steps": final_steps,
        },
        recipes_file=recipes_file,
    )
    return {
        "ok": True,
        "ai_compiled": ai_used,
        "platform": {"id": effective_pid, "name": plat["name"], "url": effective_url},
        "recipe": saved,
    }


def _normalize_image_inputs(images: list[Any] | None, asset_images: list[Any] | None) -> tuple[list[str], list[str]]:
    """Return (local_file_paths, all_image_refs) from mixed image path/url/object inputs."""
    merged = list(images or []) + list(asset_images or [])
    local_paths: list[str] = []
    all_refs: list[str] = []
    for item in merged:
        if isinstance(item, str) and item.strip():
            s = item.strip()
            all_refs.append(s)
            if not s.startswith(("http://", "https://", "data:")) and Path(s).expanduser().exists():
                local_paths.append(str(Path(s).expanduser().resolve()))
        elif isinstance(item, dict):
            p = str(item.get("path") or item.get("saved_path") or "").strip()
            u = str(item.get("url") or item.get("image_url") or p).strip()
            if u:
                all_refs.append(u)
            if p and Path(p).expanduser().exists():
                local_paths.append(str(Path(p).expanduser().resolve()))
    return local_paths, all_refs


def _deterministic_prompt_fallback(platform_id: str, instruction: str, raw_input: str) -> str:
    """High-craft deterministic prompt adaptation when offline or LLM is in fallback mode."""
    clean = raw_input.strip()
    if platform_id == "higgsfield":
        return (
            f"Cinematic 9:16 vertical film shot, realistic physical lighting and shallow depth of field, "
            f"smooth dolly-in motion, natural matte skin texture, expressive micro-acting: {clean}"
        )
    if platform_id == "liblib":
        return (
            f"Masterpiece photorealistic short-drama frame, 9:16 vertical composition, natural matte skin texture, "
            f"consistent wardrobe and spatial architecture, cinematic rim lighting | 写实短剧高一致画面：{clean}"
        )
    return clean


async def run_automation_recipe(
    recipe_id: str,
    input_text: str = "",
    dry_run: bool = False,
    confirm_submit: bool = False,
    images: list[Any] | None = None,
    asset_images: list[Any] | None = None,
    script_text: str = "",
    variables: dict[str, Any] | None = None,
    execution_channel: str = "auto",
    execution_mode: str = "",
    platforms_file: Path | None = None,
    recipes_file: Path | None = None,
) -> dict[str, Any]:
    """Execute a saved Skill Automation Recipe step-by-step with strict paid-submission guardrails."""
    recipes = list_automation_recipes(recipes_file)
    recipe = next((r for r in recipes if r["id"] == recipe_id), None)
    if not recipe:
        raise FileNotFoundError(f"未找到自动化 Skill: {recipe_id}")

    platform_id = recipe["platform_id"]
    channel = (execution_mode or execution_channel or "auto").strip().lower()
    if channel == "dry_run":
        dry_run = True

    # Hard safety guardrail: dry_run ALWAYS disables confirm_submit
    allow_paid_submit = bool(confirm_submit) and not bool(dry_run)

    local_img_paths, all_img_refs = _normalize_image_inputs(images, asset_images)
    current_text = (input_text or script_text or "").strip()
    step_logs: list[dict[str, Any]] = []
    overall_ok = True
    halted_reason = ""
    receipt_data: dict[str, Any] = {
        "recipe_id": recipe_id,
        "platform_id": platform_id,
        "target_url": recipe.get("target_url") or "",
        "channel": channel,
        "dry_run": dry_run,
        "confirm_submit": allow_paid_submit,
        "submitted": False,
        "staged_images": len(local_img_paths) or len(all_img_refs),
        "visible_task_ids": [],
    }

    for step in recipe.get("steps") or []:
        stype = str(step.get("type") or "").strip().lower()
        title = str(step.get("title") or stype)
        instruction = str(step.get("instruction") or "")
        entry: dict[str, Any] = {
            "id": step.get("id") or "",
            "type": stype,
            "title": title,
            "ok": True,
            "dry_run": dry_run,
        }
        if halted_reason:
            entry["ok"] = False
            entry["skipped"] = True
            entry["error"] = f"因前置步骤未就绪已跳过：{halted_reason}"
            step_logs.append(entry)
            continue

        try:
            if stype in ("auth_check", "browser_inspect"):
                if dry_run:
                    entry["output"] = f"[演练预览] 将核验平台「{platform_id}」托管浏览器或 Chrome 扩展登录态"
                elif platform_id == "xiaoice" and channel != "extension":
                    auth = await check_xiaoice_auth()
                    entry["ok"] = auth.get("status") in ("ready", "auth_required")
                    entry["output"] = auth.get("message")
                    entry["detail"] = auth
                    receipt_data["auth_status"] = auth.get("status")
                else:
                    insp = await inspect_platform_managed_tab(platform_id, platforms_file=platforms_file)
                    # Non-fatal during auth_check because browser_open right after can open/launch it!
                    entry["ok"] = True
                    entry["output"] = insp.get("message")
                    entry["detail"] = insp
                    receipt_data["auth_status"] = "logged_in" if insp.get("logged_in") else "needs_open_or_login"

            elif stype == "xiaoice_preflight":
                audit = preflight_audit_xiaoice_segment(
                    segment_id="EP01-S01",
                    body=current_text,
                    assets=(asset_images if isinstance(asset_images, list) else None),
                )
                entry["ok"] = bool(audit["passed"])
                entry["detail"] = audit
                receipt_data["preflight"] = audit
                if audit["passed"]:
                    notes_str = f"（提示：{'；'.join(audit['p1_notes'])}）" if audit["p1_notes"] else ""
                    entry["output"] = (
                        f"{'[演练预览] ' if dry_run else ''}0-Token 投前审查通过（{audit['char_count']} 字全文零截断，"
                        f"SHA-256={audit['sha256'][:10]}，推荐引擎：{audit['recommended_engine']}）{notes_str}"
                    )
                else:
                    entry["error"] = "；".join(b["message"] for b in audit["p0_blockers"])
                    overall_ok = False
                    halted_reason = entry["error"]

            elif stype in ("browser_open", "open_tab"):
                if dry_run:
                    entry["output"] = f"[演练预览] 将打开或聚焦已登录的「{platform_id}」标签页 ({recipe.get('target_url') or platform_id})"
                elif channel == "extension":
                    cmd = queue_extension_command(
                        "open_tab",
                        {"platform_id": platform_id, "url": recipe.get("target_url") or ""},
                    )
                    entry["output"] = f"已向日常 Chrome 伴侣扩展下发打开标签页指令 ({cmd['id']})"
                    entry["detail"] = cmd
                elif platform_id == "xiaoice":
                    res = await open_or_focus_xiaoice_auth()
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res
                else:
                    res = await open_platform_in_managed_chrome(platform_id, platforms_file=platforms_file)
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res

            elif stype in ("stage_images", "bind_assets"):
                if dry_run:
                    entry["output"] = (
                        f"[演练预览] 将挂载 {len(local_img_paths) or len(all_img_refs)} 张参考资产图到「{platform_id}」"
                        if (local_img_paths or all_img_refs)
                        else "[演练预览] 当前未传入参考资产图（纯文本模式自动跳过挂载）"
                    )
                elif not local_img_paths and not all_img_refs:
                    entry["output"] = "未传入参考资产图，已按纯提示词模式继续执行"
                else:
                    res = await stage_platform_browser_images(
                        platform_id,
                        local_img_paths or all_img_refs,
                        platforms_file=platforms_file,
                    )
                    entry["ok"] = True
                    entry["output"] = res.get("message") or f"已处理 {len(local_img_paths)} 张参考图"
                    entry["detail"] = res

            elif stype == "llm_transform":
                if not current_text:
                    raise ValueError("输入提示词或剧本内容为空，无法执行提示词编译")
                if dry_run:
                    entry["output"] = f"[演练预览] 将按规则「{instruction[:80]}」编译提示词（当前输入 {len(current_text)} 字）"
                else:
                    combined_user = current_text
                    if script_text and script_text.strip() and script_text.strip() != current_text:
                        combined_user = f"{current_text}\n\n【补充剧本上下文】\n{script_text.strip()}"
                    try:
                        llm_res = await asyncio.wait_for(
                            call_llm(
                                system_prompt=instruction or "请将输入内容优化为目标平台可直接使用的专业提示词，直接输出正文。",
                                user_prompt=combined_user,
                                role="director",
                            ),
                            timeout=12.0,
                        )
                        transformed = (llm_res.get("text") or "").strip()
                        if transformed:
                            current_text = transformed
                        entry["model"] = llm_res.get("model")
                        entry["output"] = current_text
                    except Exception as llm_exc:
                        current_text = _deterministic_prompt_fallback(platform_id, instruction, current_text)
                        entry["output"] = current_text
                        entry["note"] = f"已使用本地确定性规则完成适配 ({llm_exc})"

            elif stype == "xiaoice_fill_draft":
                compiled_pkg = compile_prompt_to_xiaoice_payload(
                    current_text,
                    asset_images=all_img_refs,
                )
                payload_json = compiled_pkg["payload"]
                receipt_data["xiaoice_compile_source"] = compiled_pkg.get("source")
                if dry_run:
                    entry["output"] = (
                        f"[演练预览] 已完成小冰 Seedance 2.5 JSON 干跑编译 ({compiled_pkg.get('source')})，"
                        f"载荷 {len(json.dumps(payload_json, ensure_ascii=False))} 字符（未向浏览器注入、未提交）"
                    )
                    entry["detail"] = {"payload_preview": payload_json}
                elif channel == "extension":
                    cmd = queue_extension_command(
                        "xiaoice_clipboard_fill",
                        {"platform_id": "xiaoice", "payload": payload_json, "confirm_submit": False},
                    )
                    entry["output"] = "已编译小冰 V4.6 JSON 并推送至 Chrome 扩展执行剪贴板填草稿（未自动提交）"
                    entry["detail"] = cmd
                else:
                    fill_res = await fill_xiaoice_draft_only(payload_json)
                    entry["ok"] = bool(fill_res.get("ok"))
                    entry["output"] = fill_res.get("note") or fill_res.get("reason") or "已执行小冰草稿填入"
                    entry["detail"] = fill_res
                    if not entry["ok"]:
                        overall_ok = False

            elif stype in ("browser_fill", "fill_prompt"):
                if dry_run:
                    entry["output"] = f"[演练预览] 将安全填入提示词草稿（{len(current_text)} 字）到「{platform_id}」（绝不自动点击扣费提交）"
                else:
                    res = await fill_platform_browser_prompt(
                        platform_id,
                        current_text,
                        images=local_img_paths or None,
                        confirm_submit=allow_paid_submit,
                        platforms_file=platforms_file,
                    )
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res
                    if res.get("submitted"):
                        receipt_data["submitted"] = True
                    if not entry["ok"]:
                        overall_ok = False

            elif stype in ("dry_run_or_submit", "submit_guard"):
                if dry_run or not allow_paid_submit:
                    entry["output"] = "安全风控守则生效：已保留在草稿待确认状态（confirm_submit=False，未触发任何付费云端提交）"
                    receipt_data["submitted"] = False
                else:
                    entry["output"] = "已获得用户显式提交确认 (confirm_submit=True)"

            elif stype == "api_call":
                if dry_run:
                    res = await invoke_platform_api(
                        platform_id,
                        prompt=current_text,
                        images=all_img_refs,
                        script=script_text,
                        variables=variables,
                        dry_run=True,
                        platforms_file=platforms_file,
                    )
                    entry["output"] = f"[演练预览] API 请求体渲染校验通过 -> {res.get('endpoint')}"
                    entry["detail"] = res.get("request_preview")
                else:
                    res = await invoke_platform_api(
                        platform_id,
                        prompt=current_text,
                        images=all_img_refs,
                        script=script_text,
                        variables=variables,
                        dry_run=False,
                        platforms_file=platforms_file,
                    )
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = f"HTTP {res.get('http_status')} ({res.get('endpoint')}) · {res.get('response_preview', '')[:160]}"
                    entry["detail"] = res
                    if not entry["ok"]:
                        overall_ok = False

            elif stype == "capture_receipt":
                if dry_run:
                    entry["output"] = f"[演练预览] 回执归档就绪（提示词 {len(current_text)} 字，安全草稿保护已开启）"
                else:
                    if platform_id == "xiaoice" and channel != "extension":
                        try:
                            xauth = await check_xiaoice_auth()
                            vis_ids = ((xauth.get("info") or {}).get("visible_task_ids")) or []
                            receipt_data["visible_task_ids"] = vis_ids
                            imgs_res = await extract_xiaoice_generated_images()
                            receipt_data["candidate_image_count"] = len(imgs_res.get("images") or [])
                        except Exception:
                            pass
                    entry["output"] = (
                        f"已生成执行回执：最终提示词 {len(current_text)} 字 · "
                        f"{'已按确认提交' if receipt_data['submitted'] else '安全草稿态（零扣费）'}"
                    )
                    entry["detail"] = copy.deepcopy(receipt_data)

            else:
                entry["output"] = f"已记录自定义步骤: {instruction or title}"

        except Exception as exc:
            entry["ok"] = False
            entry["error"] = str(exc)
            overall_ok = False
            if stype in ("llm_transform", "browser_open", "open_tab"):
                halted_reason = str(exc)

        step_logs.append(entry)

    receipt_data["final_prompt_chars"] = len(current_text)
    receipt_data["completed_at"] = _now_iso()
    return {
        "ok": overall_ok,
        "recipe_id": recipe_id,
        "recipe_name": recipe["name"],
        "platform_id": platform_id,
        "target_url": recipe.get("target_url", ""),
        "dry_run": dry_run,
        "confirm_submit": allow_paid_submit,
        "final_prompt": current_text,
        "steps": step_logs,
        "receipt": receipt_data,
        "executed_at": receipt_data["completed_at"],
    }
