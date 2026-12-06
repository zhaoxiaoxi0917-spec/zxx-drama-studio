"""ZXX Drama Studio MCP Server (JSON-RPC 2.0 over stdio) for Antigravity IDE two-way interoperability."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from backend.config import STUDIO_ROOT
from backend.services.auth_service import (
    check_knowledge_access,
    discover_local_google_accounts,
    has_any_accounts,
    resolve_user_from_token,
)
from backend.services.io_export_service import import_uploaded_asset_image, import_uploaded_script
from backend.services.knowledge_service import (
    build_knowledge_index,
    create_custom_knowledge_doc,
    create_custom_skill,
    invoke_thinking_skill,
    read_knowledge_doc,
    update_knowledge_doc,
)
from backend.services.lan_service import LanMdnsBroadcaster
from backend.services.link_ingest_service import ingest_project_link, list_project_links
from backend.services import cdp_service, llm_provider_service, platform_hub_service, skill_automation_service
from backend.services.settings_service import get_server_urls, load_settings
from backend.services.workspace_scanner import (
    _load_or_init_state,
    create_project,
    discover_segments,
    list_projects,
    load_project_assets,
    resolve_project_dir,
)

SERVER_INFO = {
    "name": "zxx-drama-studio",
    "version": "3.5.0",
}


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        out["required"] = required
    return out


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "zxx_get_studio_status",
        "description": "Get ZXX Drama Studio web URLs (including LAN zxxdrama / zxxdrama.local), local Google & Gemini 4 reasoning status, and project summary.",
        "inputSchema": _schema({}),
    },
    {
        "name": "zxx_list_projects",
        "description": "List all AI short-drama projects managed by ZXX Drama Studio.",
        "inputSchema": _schema({}),
    },
    {
        "name": "zxx_create_project",
        "description": "Create a new short-drama project workspace in ZXX Drama Studio.",
        "inputSchema": _schema(
            {
                "name": {"type": "string", "description": "Project title or slug"},
                "script_path": {"type": "string", "description": "Optional path to script file (.md/.txt/.docx/.pdf)"},
                "use_desktop_helper": {"type": "boolean", "description": "Create in Desktop helper workspace"},
            },
            required=["name"],
        ),
    },
    {
        "name": "zxx_get_project_detail",
        "description": "Get project state, segments, assets summary, and attached reference links.",
        "inputSchema": _schema(
            {"project_id": {"type": "string", "description": "Project ID (e.g. In_the_Frame)"}},
            required=["project_id"],
        ),
    },
    {
        "name": "zxx_ingest_script_and_assets",
        "description": "Ingest a script file/text, local character/scene/prop asset images, and reference document URLs into a project.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Target project ID"},
                "script_file_path": {"type": "string", "description": "Optional local path to script (.txt/.md/.docx/.pdf)"},
                "script_text": {"type": "string", "description": "Optional inline script markdown/text"},
                "asset_image_paths": {
                    "type": "array",
                    "description": "Optional local image paths to import into project assets",
                    "items": {"type": "string"},
                },
                "asset_category": {
                    "type": "string",
                    "description": "Asset category for imported images: scenes, cast, or props",
                },
                "reference_urls": {
                    "type": "array",
                    "description": "Optional reference document URLs (Feishu, Google Docs, GitHub, web)",
                    "items": {"type": "string"},
                },
            },
            required=["project_id"],
        ),
    },
    {
        "name": "zxx_ingest_reference_link",
        "description": "Ingest a Feishu/Lark/Google Docs/GitHub/web reference document link into a project for complex prompt tasks.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Project ID"},
                "url": {"type": "string", "description": "HTTP/HTTPS document URL"},
                "label": {"type": "string", "description": "Optional human-readable title"},
                "manual_content": {"type": "string", "description": "Optional fallback text excerpt"},
            },
            required=["project_id", "url"],
        ),
    },
    {
        "name": "zxx_diagnose_llm_provider",
        "description": "Diagnose and live-probe Gemini 4 (Google Account bridge), Simulated Director Reasoning, or custom LLM API connectivity.",
        "inputSchema": _schema(
            {
                "provider": {
                    "type": "string",
                    "description": "google_account_gemini4, simulated_reasoning, gemini, or openai_compatible",
                },
                "model": {"type": "string", "description": "Optional model ID override"},
                "run_live_probe": {"type": "boolean", "description": "Run live inference ping (default true)"},
            }
        ),
    },
    {
        "name": "zxx_quick_generate_and_review",
        "description": "Run multimodal prompt generation (Gemini 4 or Simulated Reasoning) + automatic A05 post-review suggestions.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Project ID"},
                "script_text": {"type": "string", "description": "Script scene text"},
                "output_mode": {
                    "type": "string",
                    "description": "Prompt mode: high_freedom, v46_seven_col, or ten_column",
                },
                "provider_override": {
                    "type": "string",
                    "description": "Optional provider: google_account_gemini4, simulated_reasoning, gemini, openai_compatible",
                },
                "model_override": {"type": "string", "description": "Optional model ID"},
                "extra_instructions": {"type": "string", "description": "Custom director / skill instructions"},
                "asset_image_paths": {
                    "type": "array",
                    "description": "Optional local asset image paths for multimodal binding",
                    "items": {"type": "string"},
                },
                "auto_review": {"type": "boolean", "description": "Generate post-review suggestions automatically"},
            },
            required=["project_id"],
        ),
    },
    {
        "name": "zxx_apply_review_suggestions",
        "description": "One-click polish/rewrite of a generated video prompt using A05 post-review suggestions.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Optional project ID"},
                "prompt_text": {"type": "string", "description": "Existing video prompt text"},
                "output_mode": {"type": "string", "description": "high_freedom, v46_seven_col, or ten_column"},
                "provider_override": {"type": "string", "description": "Optional provider override"},
                "extra_instructions": {"type": "string", "description": "Revision instructions or review summary"},
            },
            required=["prompt_text"],
        ),
    },
    {
        "name": "zxx_generate_segment_prompt",
        "description": "Generate a V4.6 7-column short-drama video prompt for a project segment using Gemini 4 / configured LLM.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Project ID"},
                "segment_id": {"type": "string", "description": "Segment ID such as EP01-S01"},
                "extra_instructions": {"type": "string", "description": "Optional extra director notes"},
            },
            required=["project_id", "segment_id"],
        ),
    },
    {
        "name": "zxx_review_segment",
        "description": "Run 0-Token hard validation + independent A05 director review (>=95 score, 0 P0 blockers) on a segment.",
        "inputSchema": _schema(
            {
                "project_id": {"type": "string", "description": "Project ID"},
                "segment_id": {"type": "string", "description": "Segment ID such as EP01-S01"},
                "auto_repair": {"type": "boolean", "description": "Auto-repair if review fails"},
            },
            required=["project_id", "segment_id"],
        ),
    },
    {
        "name": "zxx_manage_thinking_knowledge",
        "description": "Admin-gated Thinking Skills & Film Knowledge tool: list, read, invoke_skill, create_skill, create_doc, or update_doc (enforces Admin RBAC).",
        "inputSchema": _schema(
            {
                "action": {
                    "type": "string",
                    "description": "Action: index, read_doc, invoke_skill, create_skill, create_doc, or update_doc",
                },
                "auth_token": {"type": "string", "description": "Studio Bearer token (must belong to an Admin account)"},
                "skill_id": {"type": "string", "description": "Skill ID for invoke_skill or create_skill"},
                "name_or_title": {"type": "string", "description": "Skill name or knowledge doc title"},
                "description": {"type": "string", "description": "Skill description when creating a skill"},
                "path": {"type": "string", "description": "Document path for read_doc or update_doc"},
                "content": {"type": "string", "description": "Input text for invoke_skill or markdown body for create/update"},
            },
            required=["action"],
        ),
    },
    {
        "name": "zxx_register_external_api",
        "description": "Register or update a custom LLM / video / website API connector in ZXX Drama Studio Platform Hub.",
        "inputSchema": _schema(
            {
                "name": {"type": "string", "description": "Connector display name"},
                "api_endpoint": {"type": "string", "description": "HTTP API endpoint URL"},
                "web_url": {"type": "string", "description": "Optional website URL for browser session mode"},
                "api_key": {"type": "string", "description": "Optional API key or Bearer token"},
                "default_model": {"type": "string", "description": "Optional model identifier"},
                "body_template": {"type": "string", "description": "Optional JSON template with {{prompt}}, {{images}}, {{script}}"},
            },
            required=["name"],
        ),
    },
    {
        "name": "zxx_list_platforms_and_skills",
        "description": "List connected external platforms (Xiaoice, Higgsfield, Liblib, custom APIs), hosted Chrome status, and saved Skill Automation Recipes.",
        "inputSchema": _schema({}),
    },
    {
        "name": "zxx_scaffold_automation_skill",
        "description": "Automatically scaffold a reusable Automation Skill (Xiaoice, Higgsfield, Liblib, or custom website URL) from skill instructions.",
        "inputSchema": _schema(
            {
                "platform_id": {"type": "string", "description": "xiaoice, higgsfield, liblib, or custom platform ID"},
                "target_url": {"type": "string", "description": "Optional target website URL (e.g. https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm or https://www.liblib.tv/)"},
                "skill_goal": {"type": "string", "description": "What this automated skill should accomplish"},
                "name": {"type": "string", "description": "Optional recipe name"},
                "reference_skill_md": {"type": "string", "description": "Optional reference SKILL.md content"},
            },
            required=["skill_goal"],
        ),
    },
    {
        "name": "zxx_run_skill_automation",
        "description": "Execute a saved multi-platform Skill Automation Recipe (defaults to safe dry_run=true; never submits paid tasks without explicit confirmation).",
        "inputSchema": _schema(
            {
                "recipe_id": {"type": "string", "description": "Automation recipe ID"},
                "input_text": {"type": "string", "description": "Prompt or script input"},
                "dry_run": {"type": "boolean", "description": "Safe dry-run mode (default true in MCP)"},
            },
            required=["recipe_id", "input_text"],
        ),
    },
    {
        "name": "zxx_open_managed_platform",
        "description": "Open, focus, or inspect a logged-in website (xiaoice, higgsfield, liblib, or custom URL) in Studio's hosted Chrome 9222 browser.",
        "inputSchema": _schema(
            {
                "platform_id": {"type": "string", "description": "Platform ID (xiaoice, higgsfield, liblib) or 'inspect_all'"},
                "inspect_only": {"type": "boolean", "description": "Only inspect login/DOM status without opening a new tab"},
            },
            required=["platform_id"],
        ),
    },
]


async def _call_compat(func: Any, **kwargs: Any) -> Any:
    """Call a service function passing only kwargs accepted by its current signature."""
    sig = inspect.signature(func)
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    filtered = kwargs if accepts_var_kw else {k: v for k, v in kwargs.items() if k in sig.parameters}
    res = func(**filtered)
    if inspect.isawaitable(res):
        return await res
    return res


def _resolve_mcp_admin_user(auth_token: str) -> dict[str, Any]:
    tok = (auth_token or os.environ.get("ZXX_MCP_ADMIN_TOKEN", "")).strip()
    user = resolve_user_from_token(tok) if tok else None
    if user is not None:
        ok, _code, msg = check_knowledge_access(user, write=True)
        if not ok:
            raise PermissionError(msg)
        return user
    if tok and not user:
        raise PermissionError("无效或已过期的 Studio 登录令牌 (401)")
    # Local stdio MCP invoked directly inside owner's Antigravity IDE session when no accounts exist yet
    if not has_any_accounts():
        return {"id": "mcp_local_admin", "username": "ide_admin", "role": "admin", "is_admin": True}
    raise PermissionError("思考 Skill 与影视知识库受管理员 RBAC 保护，请传入管理员 auth_token")


async def dispatch_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}

    if name == "zxx_get_studio_status":
        cfg = load_settings()
        urls = get_server_urls(cfg)
        try:
            agy = await asyncio.wait_for(llm_provider_service.get_agy_cli_status(), timeout=2.5)
        except Exception:
            agy = {"available": True, "summary": "cached_or_skipped_timeout"}
        projs = list_projects()
        google_disc = discover_local_google_accounts()
        bridge_info = {}
        if hasattr(llm_provider_service, "inspect_local_google_gemini_bridge"):
            bridge_info = llm_provider_service.inspect_local_google_gemini_bridge()
        return {
            "studio_root": str(STUDIO_ROOT),
            "server_urls": urls,
            "lan_status": LanMdnsBroadcaster().status(),
            "local_google_accounts": google_disc,
            "gemini4_bridge": bridge_info,
            "agy": {
                "available": agy.get("available"),
                "gemini_weekly_remaining": agy.get("gemini_weekly_remaining"),
                "gemini_5h_remaining": agy.get("gemini_5h_remaining"),
                "summary": agy.get("summary"),
            },
            "project_count": len(projs),
            "project_ids": [p["id"] for p in projs],
        }

    if name == "zxx_list_projects":
        return {"projects": list_projects()}

    if name == "zxx_create_project":
        proj = create_project(
            name=str(args.get("name", "")).strip(),
            script_path=str(args.get("script_path", "")).strip(),
            use_desktop_helper=bool(args.get("use_desktop_helper", False)),
        )
        return {"ok": True, "project": proj}

    if name == "zxx_get_project_detail":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return {
            "project": _load_or_init_state(pdir),
            "segments": discover_segments(pdir),
            "assets_flagged_count": len(load_project_assets(pdir).get("flagged") or []),
            "links": list_project_links(pdir),
        }

    if name == "zxx_ingest_script_and_assets":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        script_res = None
        sf = str(args.get("script_file_path", "")).strip()
        stext = str(args.get("script_text", "")).strip()
        if sf:
            sp = Path(sf).expanduser().resolve()
            if not sp.exists():
                raise FileNotFoundError(f"剧本文件不存在: {sp}")
            raw_bytes = sp.read_bytes()
            if sp.suffix.lower() == ".pdf" and hasattr(llm_provider_service, "extract_multimodal_script_text"):
                ext = llm_provider_service.extract_multimodal_script_text(sp.name, raw_bytes)
                script_res = import_uploaded_script(pdir, f"{sp.stem}.md", ext["text"].encode("utf-8"), True)
            else:
                script_res = import_uploaded_script(pdir, sp.name, raw_bytes, True)
        elif stext:
            script_res = import_uploaded_script(pdir, "mcp_ingested_script.md", stext.encode("utf-8"), True)

        imported_assets: list[dict[str, Any]] = []
        cat = str(args.get("asset_category", "scenes") or "scenes")
        for raw_img in args.get("asset_image_paths") or []:
            ip = Path(str(raw_img)).expanduser().resolve()
            if ip.exists() and ip.is_file():
                imported_assets.append(
                    import_uploaded_asset_image(pdir, ip.name, ip.read_bytes(), cat, ip.stem)
                )

        ingested_links: list[dict[str, Any]] = []
        for u in args.get("reference_urls") or []:
            if str(u).strip():
                ingested_links.append(await ingest_project_link(project_dir=pdir, url=str(u).strip()))

        return {
            "ok": True,
            "project_id": pdir.name,
            "script": script_res,
            "imported_assets": imported_assets,
            "ingested_links": ingested_links,
        }

    if name == "zxx_ingest_reference_link":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await ingest_project_link(
            project_dir=pdir,
            url=str(args.get("url", "")),
            title=str(args.get("label", "")),
            manual_content=str(args.get("manual_content", "")),
        )

    if name == "zxx_diagnose_llm_provider":
        if hasattr(llm_provider_service, "diagnose_and_test_provider"):
            return await _call_compat(
                llm_provider_service.diagnose_and_test_provider,
                provider=args.get("provider"),
                model=args.get("model"),
                run_live_probe=bool(args.get("run_live_probe", True)),
            )
        return await llm_provider_service.test_provider_connection("llm")

    if name == "zxx_quick_generate_and_review":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        links = list_project_links(pdir)
        asset_objs: list[dict[str, Any]] = []
        for raw_p in args.get("asset_image_paths") or []:
            ip = Path(str(raw_p)).expanduser().resolve()
            if ip.exists():
                asset_objs.append({"path": str(ip), "filename": ip.name, "asset_name": ip.stem, "category": "scenes"})
        return await _call_compat(
            llm_provider_service.quick_studio_generate_and_review,
            project_dir=pdir,
            script_text=str(args.get("script_text", "")),
            output_mode=str(args.get("output_mode", "v46_seven_col")),
            extra_instructions=str(args.get("extra_instructions", "")),
            asset_images=asset_objs,
            link_docs=links,
            provider_override=args.get("provider_override"),
            model_override=args.get("model_override"),
            auto_review=bool(args.get("auto_review", True)),
        )

    if name == "zxx_apply_review_suggestions":
        pdir = resolve_project_dir(str(args["project_id"])) if args.get("project_id") else None
        if hasattr(llm_provider_service, "apply_review_suggestions"):
            return await _call_compat(
                llm_provider_service.apply_review_suggestions,
                project_dir=pdir,
                prompt_text=str(args.get("prompt_text", "")),
                suggestions=[{"severity": "P1", "target": "全局", "issue": "综合润色", "suggestion": str(args.get("extra_instructions", "按复查建议优化连续性与细节"))}],
                output_mode=str(args.get("output_mode", "v46_seven_col")),
                extra_instructions=str(args.get("extra_instructions", "")),
                provider_override=args.get("provider_override"),
            )
        raise RuntimeError("apply_review_suggestions 尚未就绪")

    if name == "zxx_generate_segment_prompt":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await llm_provider_service.generate_segment_prompt(
            project_dir=pdir,
            seg_id=str(args.get("segment_id", "EP01-S01")),
            extra_instructions=str(args.get("extra_instructions", "")),
        )

    if name == "zxx_review_segment":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await llm_provider_service.review_segment_a05(
            project_dir=pdir,
            seg_id=str(args.get("segment_id", "EP01-S01")),
            auto_repair=bool(args.get("auto_repair", False)),
        )

    if name == "zxx_manage_thinking_knowledge":
        action = str(args.get("action", "index")).strip()
        admin_user = _resolve_mcp_admin_user(str(args.get("auth_token", "")))
        if action == "index":
            return build_knowledge_index()
        if action == "read_doc":
            return read_knowledge_doc(str(args.get("path", "")), acting_user=admin_user)
        if action == "invoke_skill":
            return await invoke_thinking_skill(
                skill_id=str(args.get("skill_id") or args.get("name_or_title") or ""),
                input_text=str(args.get("content", "")),
                acting_user=admin_user,
            )
        if action == "create_skill":
            return create_custom_skill(
                skill_id=str(args.get("skill_id", "")),
                name=str(args.get("name_or_title", "")),
                description=str(args.get("description", "")),
                content=str(args.get("content", "")),
                acting_user=admin_user,
            )
        if action == "create_doc":
            return create_custom_knowledge_doc(
                title=str(args.get("name_or_title", "")),
                content=str(args.get("content", "")),
                acting_user=admin_user,
            )
        if action == "update_doc":
            return update_knowledge_doc(
                doc_path=str(args.get("path", "")),
                content=str(args.get("content", "")),
                acting_user=admin_user,
            )
        raise ValueError(f"Unsupported knowledge action: {action}")

    if name == "zxx_register_external_api":
        plat = platform_hub_service.upsert_platform({
            "name": str(args.get("name", "")),
            "connection_mode": "api" if args.get("api_endpoint") else "hybrid",
            "api_endpoint": str(args.get("api_endpoint", "")),
            "web_url": str(args.get("web_url", "")),
            "api_key": str(args.get("api_key", "")),
            "default_model": str(args.get("default_model", "")),
            "body_template": str(args.get("body_template", "")),
        })
        return {"ok": True, "platform": plat}

    if name == "zxx_list_platforms_and_skills":
        hosted = {}
        if hasattr(cdp_service, "get_hosted_browser_overview"):
            hosted = await cdp_service.get_hosted_browser_overview()
        return {
            "platforms": platform_hub_service.list_platforms(masked=True),
            "automation_recipes": skill_automation_service.list_automation_recipes(),
            "hosted_browser": hosted,
        }

    if name == "zxx_scaffold_automation_skill":
        return await _call_compat(
            skill_automation_service.build_automation_skill_with_llm,
            platform_id=str(args.get("platform_id", "")),
            target_url=str(args.get("target_url", "")),
            skill_goal=str(args.get("skill_goal", "")),
            name=str(args.get("name", "")),
            reference_skill_md=str(args.get("reference_skill_md", "")),
        )

    if name == "zxx_run_skill_automation":
        return await _call_compat(
            skill_automation_service.run_automation_recipe,
            recipe_id=str(args.get("recipe_id", "")),
            input_text=str(args.get("input_text", "")),
            dry_run=bool(args.get("dry_run", True)),
            confirm_submit=False,
        )

    if name == "zxx_open_managed_platform":
        pid = str(args.get("platform_id", "xiaoice"))
        if pid == "inspect_all" and hasattr(cdp_service, "get_hosted_browser_overview"):
            return await cdp_service.get_hosted_browser_overview()
        if args.get("inspect_only"):
            return await platform_hub_service.inspect_platform_managed_tab(pid)
        return await platform_hub_service.open_platform_in_managed_chrome(pid)

    raise ValueError(f"Unknown MCP tool: {name}")


async def handle_jsonrpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    has_id = "id" in req and req.get("id") is not None
    req_id = req.get("id")
    method = str(req.get("method", ""))
    params = req.get("params") or {}

    # JSON-RPC 2.0 notifications (no id) NEVER receive a response
    if not has_id or method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or "2024-11-05")
        supported = {"2024-11-05", "2025-03-26", "2025-06-18"}
        proto = client_ver if client_ver in supported else "2024-11-05"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        tool_args = params.get("arguments") or {}
        try:
            data = await dispatch_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_next_rpc_message(stdin_buf: Any) -> tuple[dict[str, Any] | None, bool]:
    """Read either newline-delimited JSON-RPC or Content-Length framed JSON-RPC from stdin."""
    while True:
        first_line = stdin_buf.readline()
        if not first_line:
            return None, False
        stripped = first_line.strip()
        if not stripped:
            continue

        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers up to blank line
            while True:
                hdr = stdin_buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stdin_buf.read(length)
            if not body:
                return None, True
            return json.loads(body.decode("utf-8", errors="replace")), True

        try:
            return json.loads(stripped.decode("utf-8", errors="replace")), False
        except json.JSONDecodeError:
            continue


def _run_stdio_loop() -> None:
    # Keep real stdout dedicated strictly to JSON-RPC frames; route accidental prints to stderr
    rpc_out = sys.stdout.buffer
    sys.stdout = sys.stderr

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        while True:
            req, framed = _read_next_rpc_message(sys.stdin.buffer)
            if req is None:
                break
            resp = loop.run_until_complete(handle_jsonrpc_request(req))
            if resp is not None:
                payload = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                if framed:
                    header = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii")
                    rpc_out.write(header + payload)
                else:
                    rpc_out.write(payload + b"\n")
                rpc_out.flush()
    finally:
        loop.close()


if __name__ == "__main__":
    _run_stdio_loop()
