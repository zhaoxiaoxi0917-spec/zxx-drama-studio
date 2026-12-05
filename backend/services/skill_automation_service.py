"""Skill-Driven Multi-Platform Automation Builder & Step Runner (Xiaoice, Higgsfield, Liblib, Custom APIs)."""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import AUTOMATION_SKILLS_FILE
from backend.services.llm_provider_service import _extract_json_object, call_llm
from backend.services.platform_hub_service import (
    fill_platform_browser_prompt,
    get_platform_raw,
    inspect_platform_managed_tab,
    invoke_platform_api,
    open_platform_in_managed_chrome,
)

_AUTO_LOCK = threading.RLock()

SKILL_BUILDER_SYSTEM_PROMPT = """你是 ZXX Drama Studio 的【跨平台 Skill 自动化工作流架构师】。
用户会指定目标平台（如小冰 AIGC、Higgsfield AI、Liblib AI 或自定义大模型/视频 API）以及一段 Skill 需求说明。
请编译出一份可直接执行的 JSON 自动化 Skill 配方（只返回合法 JSON，不要包裹代码块）：
{
  "name": "简明清晰的自动化 Skill 名称",
  "description": "一句话说明该 Skill 的自动化能力与适用场景",
  "skill_markdown": "完整的 SKILL.md 规范文本（包含适用平台、输入参数、执行步骤、风控守则）",
  "steps": [
    {
      "id": "step_1",
      "type": "llm_transform | browser_open | browser_inspect | browser_fill | api_call",
      "title": "步骤标题",
      "instruction": "当 type=llm_transform 时的系统提示词或转换规则；否则为说明"
    }
  ]
}
注意：
1. 对于需要登录网页操作的平台（小冰 / Higgsfield / Liblib 网页态），优先编排：llm_transform（按目标平台习惯改写/适配提示词） -> browser_open（托管浏览器打开已登录页） -> browser_inspect（检查输入框与登录态） -> browser_fill（安全填入草稿输入框，严禁自动扣费点击提交）。
2. 对于已配置 api_endpoint 的接口平台，可编排：llm_transform -> api_call。
3. steps 数量保持在 2–5 步之间，每步清晰可执行。"""


DEFAULT_RECIPES: list[dict[str, Any]] = [
    {
        "id": "recipe_higgsfield_cinema",
        "name": "Higgsfield 电影级运镜提示词适配与托管填入",
        "platform_id": "higgsfield",
        "description": "将中文七栏分镜或剧本片段自动提炼为 Higgsfield 英文 Cinema 运镜提示词，并在已登录的 Higgsfield 托管标签页安全填入草稿。",
        "skill_input": "提取画面主体、物理灯光、镜头运动轨迹与景别，转为适合 Higgsfield AI 的英文电影感提示词，禁止出现器材词。",
        "skill_markdown": "# Higgsfield 电影级运镜自动化 Skill\n\n- 目标平台：Higgsfield AI\n- 执行方式：托管 Chrome 9222 登录态 + 提示词安全注入\n",
        "steps": [
            {
                "id": "step_1",
                "type": "llm_transform",
                "title": "Gemini 4 提炼 Higgsfield 电影运镜英文提示词",
                "instruction": "将输入内容转化为精炼、具象、适合 Higgsfield AI 视频生成的英文电影级提示词（含主体动作、景别运镜、真实光影、9:16 竖屏构图，严禁出现 camera/tripod 等幕后器材词），直接输出提示词正文。",
            },
            {
                "id": "step_2",
                "type": "browser_open",
                "title": "在 9222 托管浏览器打开/聚焦已登录的 Higgsfield 页面",
                "instruction": "复用持久化登录态打开 Higgsfield",
            },
            {
                "id": "step_3",
                "type": "browser_fill",
                "title": "安全注入提示词到 Higgsfield 输入框（人工确认生成）",
                "instruction": "填入草稿并同步剪贴板",
            },
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
    {
        "id": "recipe_liblib_asset",
        "name": "Liblib 哩布哩布资产图提示词适配与托管填入",
        "platform_id": "liblib",
        "description": "根据场景/角色/道具要求生成适配 Liblib AI / Flux 的高一致图像提示词，并托管填入已登录的 Liblib 网页或调用其 API。",
        "skill_input": "输出结构化写实资产图提示词，保持人物五官服装一致与哑光肤质。",
        "skill_markdown": "# Liblib 资产图自动化 Skill\n\n- 目标平台：Liblib AI (liblib.tv)\n- 执行方式：托管浏览器登录态或 OpenAPI\n",
        "steps": [
            {
                "id": "step_1",
                "type": "llm_transform",
                "title": "Gemini 4 生成 Liblib / Flux 高一致写实生图提示词",
                "instruction": "将输入素材改写为适合 Liblib AI (Flux/SDXL 写实模型) 的高一致性英文+中文对照生图提示词，强调哑光自然皮肤、无过曝反光、固定空间结构。",
            },
            {
                "id": "step_2",
                "type": "browser_open",
                "title": "在 9222 托管浏览器打开/聚焦 Liblib AI",
                "instruction": "复用已登录会话",
            },
            {
                "id": "step_3",
                "type": "browser_fill",
                "title": "安全填入 Liblib 提示词输入框",
                "instruction": "仅填草稿，不自动扣费",
            },
        ],
        "builtin": True,
        "updated_at": "2026-12-05T00:00:00+00:00",
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_recipes_path(recipes_file: Path | None = None) -> Path:
    if recipes_file is not None:
        return recipes_file
    env_override = os.environ.get("ZXX_AUTOMATION_SKILLS_FILE", "").strip()
    if env_override:
        return Path(env_override)
    return AUTOMATION_SKILLS_FILE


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
    by_id: dict[str, dict[str, Any]] = {r["id"]: copy.deepcopy(r) for r in DEFAULT_RECIPES}
    for r in stored:
        if isinstance(r, dict) and r.get("id"):
            by_id[str(r["id"])] = copy.deepcopy(r)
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
    if not name:
        raise ValueError("自动化 Skill 名称不能为空")
    if not platform_id:
        raise ValueError("必须指定目标平台 ID")

    rid = (recipe.get("id") or "").strip() or f"recipe_{secrets.token_hex(5)}"
    steps = recipe.get("steps") or []
    if not isinstance(steps, list) or not steps:
        raise ValueError("自动化 Skill 至少需要 1 个执行步骤")

    rec = {
        "id": rid,
        "name": name,
        "platform_id": platform_id,
        "description": (recipe.get("description") or "").strip(),
        "skill_input": (recipe.get("skill_input") or "").strip(),
        "skill_markdown": (recipe.get("skill_markdown") or "").strip(),
        "steps": steps,
        "builtin": bool(recipe.get("builtin", False)),
        "updated_at": _now_iso(),
    }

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


async def build_automation_skill_with_llm(
    platform_id: str,
    skill_goal: str,
    name: str = "",
    use_api_if_available: bool = False,
    platforms_file: Path | None = None,
    recipes_file: Path | None = None,
) -> dict[str, Any]:
    """Compile a runnable Skill Automation Recipe for Xiaoice/Higgsfield/Liblib/Custom API using Gemini 4."""
    goal = (skill_goal or "").strip()
    if not goal:
        raise ValueError("请输入希望搭建的 Skill 自动化目标或规则说明")
    plat = get_platform_raw(platform_id, platforms_file=platforms_file)

    user_prompt = (
        f"目标平台：{plat['name']} (id={plat['id']}, mode={plat.get('mode')}, "
        f"web_url={plat.get('url')}, has_api={bool(plat.get('api_endpoint'))})\n"
        f"偏好调用方式：{'优先 API 直调' if use_api_if_available and plat.get('api_endpoint') else '托管浏览器登录态优先'}\n"
        f"用户 Skill 需求：\n{goal}\n"
    )

    compiled: dict[str, Any] | None = None
    ai_used = True
    try:
        res = await call_llm(
            system_prompt=SKILL_BUILDER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            role="director",
        )
        compiled = _extract_json_object(res.get("text", ""))
    except Exception:
        ai_used = False
        # Deterministic fallback so recipe creation still works even offline
        steps: list[dict[str, Any]] = [
            {
                "id": "step_1",
                "type": "llm_transform",
                "title": f"按 Skill 规则生成 {plat['name']} 提示词",
                "instruction": goal,
            }
        ]
        if use_api_if_available and plat.get("api_endpoint"):
            steps.append({
                "id": "step_2",
                "type": "api_call",
                "title": f"调用 {plat['name']} API 接口",
                "instruction": "将转换后的提示词发送到目标 API",
            })
        else:
            steps.extend([
                {
                    "id": "step_2",
                    "type": "browser_open",
                    "title": f"托管浏览器打开已登录的 {plat['name']}",
                    "instruction": f"复用 9222 Chrome 登录态打开 {plat.get('url')}",
                },
                {
                    "id": "step_3",
                    "type": "browser_fill",
                    "title": f"安全注入提示词草稿到 {plat['name']}",
                    "instruction": "仅填草稿，人工确认提交",
                },
            ])
        compiled = {
            "name": name.strip() or f"{plat['name']} · 自定义自动化 Skill",
            "description": goal[:140],
            "skill_markdown": f"# {name.strip() or plat['name'] + ' 自动化 Skill'}\n\n## 目标\n{goal}\n",
            "steps": steps,
        }

    saved = save_automation_recipe(
        {
            "name": name.strip() or str(compiled.get("name") or f"{plat['name']} 自动化 Skill"),
            "platform_id": platform_id,
            "description": str(compiled.get("description") or goal[:160]),
            "skill_input": goal,
            "skill_markdown": str(compiled.get("skill_markdown") or ""),
            "steps": compiled.get("steps") or [],
        },
        recipes_file=recipes_file,
    )
    return {"ok": True, "ai_compiled": ai_used, "recipe": saved}


async def run_automation_recipe(
    recipe_id: str,
    input_text: str,
    dry_run: bool = False,
    platforms_file: Path | None = None,
    recipes_file: Path | None = None,
) -> dict[str, Any]:
    """Execute a saved Skill Automation Recipe step-by-step and return structured step logs."""
    recipes = list_automation_recipes(recipes_file)
    recipe = next((r for r in recipes if r["id"] == recipe_id), None)
    if not recipe:
        raise FileNotFoundError(f"未找到自动化 Skill: {recipe_id}")

    platform_id = recipe["platform_id"]
    current_text = (input_text or "").strip()
    step_logs: list[dict[str, Any]] = []
    overall_ok = True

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
        try:
            if stype == "llm_transform":
                if not current_text:
                    raise ValueError("输入素材为空，无法执行 LLM 提示词适配")
                if dry_run:
                    entry["output"] = f"[演练预览] 将使用规则「{instruction[:80]}」转换输入 ({len(current_text)} 字)"
                else:
                    llm_res = await call_llm(
                        system_prompt=instruction or "请将输入内容优化为目标平台可直接使用的专业提示词，直接输出正文。",
                        user_prompt=current_text,
                        role="director",
                    )
                    current_text = (llm_res.get("text") or "").strip() or current_text
                    entry["output"] = current_text
                    entry["model"] = llm_res.get("model")
            elif stype == "browser_open":
                if dry_run:
                    entry["output"] = f"[演练预览] 将在 9222 托管浏览器打开平台 {platform_id}"
                else:
                    res = await open_platform_in_managed_chrome(platform_id)
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res
            elif stype == "browser_inspect":
                if dry_run:
                    entry["output"] = f"[演练预览] 将检测平台 {platform_id} 浏览器登录态与输入框"
                else:
                    res = await inspect_platform_managed_tab(platform_id)
                    entry["ok"] = bool(res.get("connected"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res
            elif stype == "browser_fill":
                if dry_run:
                    entry["output"] = f"[演练预览] 将安全填入提示词草稿（{len(current_text)} 字）到 {platform_id}"
                else:
                    res = await fill_platform_browser_prompt(platform_id, current_text)
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = res.get("message")
                    entry["detail"] = res
            elif stype == "api_call":
                if dry_run:
                    entry["output"] = f"[演练预览] 将调用平台 {platform_id} API 接口（提示词 {len(current_text)} 字）"
                else:
                    res = await invoke_platform_api(platform_id, prompt=current_text, platforms_file=platforms_file)
                    entry["ok"] = bool(res.get("ok"))
                    entry["output"] = f"HTTP {res.get('http_status')} ({res.get('endpoint')})"
                    entry["detail"] = res
            else:
                entry["output"] = f"已记录自定义步骤: {instruction or title}"
        except Exception as exc:
            entry["ok"] = False
            entry["error"] = str(exc)
            overall_ok = False
        step_logs.append(entry)

    return {
        "ok": overall_ok,
        "recipe_id": recipe_id,
        "recipe_name": recipe["name"],
        "platform_id": platform_id,
        "dry_run": dry_run,
        "final_prompt": current_text,
        "steps": step_logs,
        "executed_at": _now_iso(),
    }
