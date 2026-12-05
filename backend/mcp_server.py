"""ZXX Drama Studio MCP Server (JSON-RPC 2.0 over stdio) for Antigravity IDE interoperability."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from backend.config import STUDIO_ROOT
from backend.services.lan_service import LanMdnsBroadcaster
from backend.services.link_ingest_service import ingest_project_link, list_project_links
from backend.services.llm_provider_service import (
    generate_segment_prompt,
    get_agy_cli_status,
    quick_studio_generate_and_review,
    review_segment_a05,
)
from backend.services.platform_hub_service import (
    list_platforms,
    open_platform_in_managed_chrome,
)
from backend.services.settings_service import get_server_urls, load_settings
from backend.services.skill_automation_service import (
    list_automation_recipes,
    run_automation_recipe,
)
from backend.services.workspace_scanner import (
    _load_or_init_state,
    discover_segments,
    list_projects,
    load_project_assets,
    resolve_project_dir,
)

SERVER_INFO = {
    "name": "zxx-drama-studio",
    "version": "3.0.0",
}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "zxx_get_studio_status",
        "description": "Get ZXX Drama Studio web URLs (including LAN zxxdrama), Antigravity Gemini 4 quota, and project summary.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "zxx_list_projects",
        "description": "List all AI short-drama projects managed by ZXX Drama Studio.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "zxx_get_project_detail",
        "description": "Get project state, segments, assets summary, and attached reference links.",
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": {"type": "string", "description": "Project ID (e.g. In_the_Frame)"}},
            "required": ["project_id"],
        },
    },
    {
        "name": "zxx_generate_segment_prompt",
        "description": "Generate a V4.6 7-column short-drama video prompt for a project segment using the configured Gemini 4 / LLM engine.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "segment_id": {"type": "string", "description": "Segment ID such as EP01-S01"},
                "extra_instructions": {"type": "string"},
            },
            "required": ["project_id", "segment_id"],
        },
    },
    {
        "name": "zxx_review_segment",
        "description": "Run 0-Token hard validation + independent A05 director review (>=95 score, 0 P0 blockers) on a segment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "segment_id": {"type": "string"},
                "auto_repair": {"type": "boolean"},
            },
            "required": ["project_id", "segment_id"],
        },
    },
    {
        "name": "zxx_ingest_reference_link",
        "description": "Ingest a Feishu/Notion/Google Docs/web reference document link into a project for complex prompt tasks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "url": {"type": "string"},
                "label": {"type": "string"},
            },
            "required": ["project_id", "url"],
        },
    },
    {
        "name": "zxx_list_platforms_and_skills",
        "description": "List connected external platforms (Xiaoice, Higgsfield, Liblib, custom APIs) and saved Skill Automation Recipes.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "zxx_run_skill_automation",
        "description": "Execute a saved multi-platform Skill Automation Recipe (e.g. Higgsfield, Liblib, Xiaoice, or custom API).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recipe_id": {"type": "string"},
                "input_text": {"type": "string"},
                "dry_run": {"type": "boolean"},
            },
            "required": ["recipe_id", "input_text"],
        },
    },
    {
        "name": "zxx_quick_generate_and_review",
        "description": "Run Quick Studio one-shot prompt generation + automatic independent review with actionable improvement suggestions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "script_text": {"type": "string"},
                "output_mode": {"type": "string", "enum": ["v46_seven_col", "free_complex"]},
                "extra_instructions": {"type": "string"},
                "auto_review": {"type": "boolean"},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "zxx_open_managed_platform",
        "description": "Open or focus a logged-in website (xiaoice, higgsfield, liblib, or custom) in Studio's managed Chrome 9222 browser.",
        "inputSchema": {
            "type": "object",
            "properties": {"platform_id": {"type": "string"}},
            "required": ["platform_id"],
        },
    },
]


async def dispatch_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}
    if name == "zxx_get_studio_status":
        cfg = load_settings()
        urls = get_server_urls(cfg)
        agy = await get_agy_cli_status()
        projs = list_projects()
        return {
            "studio_root": str(STUDIO_ROOT),
            "server_urls": urls,
            "lan_status": LanMdnsBroadcaster().status(),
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

    if name == "zxx_get_project_detail":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return {
            "project": _load_or_init_state(pdir),
            "segments": discover_segments(pdir),
            "assets_flagged_count": len(load_project_assets(pdir).get("flagged") or []),
            "links": list_project_links(pdir),
        }

    if name == "zxx_generate_segment_prompt":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await generate_segment_prompt(
            project_dir=pdir,
            seg_id=str(args.get("segment_id", "EP01-S01")),
            extra_instructions=str(args.get("extra_instructions", "")),
        )

    if name == "zxx_review_segment":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await review_segment_a05(
            project_dir=pdir,
            seg_id=str(args.get("segment_id", "EP01-S01")),
            auto_repair=bool(args.get("auto_repair", False)),
        )

    if name == "zxx_ingest_reference_link":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        return await ingest_project_link(
            project_dir=pdir,
            url=str(args.get("url", "")),
            title=str(args.get("label", "")),
        )

    if name == "zxx_list_platforms_and_skills":
        return {
            "platforms": list_platforms(masked=True),
            "automation_recipes": list_automation_recipes(),
        }

    if name == "zxx_run_skill_automation":
        return await run_automation_recipe(
            recipe_id=str(args.get("recipe_id", "")),
            input_text=str(args.get("input_text", "")),
            dry_run=bool(args.get("dry_run", False)),
        )

    if name == "zxx_quick_generate_and_review":
        pdir = resolve_project_dir(str(args.get("project_id", "")))
        links = list_project_links(pdir)
        return await quick_studio_generate_and_review(
            project_dir=pdir,
            script_text=str(args.get("script_text", "")),
            output_mode=str(args.get("output_mode", "v46_seven_col")),
            extra_instructions=str(args.get("extra_instructions", "")),
            link_docs=links,
            auto_review=bool(args.get("auto_review", True)),
        )

    if name == "zxx_open_managed_platform":
        return await open_platform_in_managed_chrome(str(args.get("platform_id", "xiaoice")))

    raise ValueError(f"Unknown MCP tool: {name}")


async def handle_jsonrpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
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


def _run_stdio_loop() -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                continue
            resp = loop.run_until_complete(handle_jsonrpc_request(req))
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        loop.close()


if __name__ == "__main__":
    _run_stdio_loop()
