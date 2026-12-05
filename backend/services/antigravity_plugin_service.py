"""Antigravity IDE Bridge & Plugin Marketplace Packaging/Installation Service."""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

from backend.config import AGY_CLI_BIN, ANTIGRAVITY_IDE_BIN, ANTIGRAVITY_PLUGINS_ROOT, STUDIO_ROOT
from backend.mcp_server import MCP_TOOLS

PLUGIN_NAME = "zxx-drama-studio"
PLUGIN_DISPLAY_NAME = "ZXX Drama Studio · AI短剧全流程导演工作台"
PLUGIN_VERSION = "3.0.0"


def get_plugins_root() -> Path:
    env_override = os.environ.get("ZXX_ANTIGRAVITY_PLUGINS_ROOT", "").strip()
    return Path(env_override) if env_override else ANTIGRAVITY_PLUGINS_ROOT


def _build_plugin_files(studio_root: Path | None = None) -> dict[str, str]:
    root = (studio_root or STUDIO_ROOT).resolve()
    venv_py = root / ".venv" / "bin" / "python"
    python_cmd = str(venv_py) if venv_py.exists() else "python3"

    plugin_json = {
        "name": PLUGIN_NAME,
        "displayName": PLUGIN_DISPLAY_NAME,
        "version": PLUGIN_VERSION,
        "description": (
            "ZXX Drama Studio (zxxdrama) 官方 Antigravity 插件：通过 stdio MCP 与 Skill 双向打通 "
            "Gemini 4 提示词生成、A05 独立复查、小冰/Higgsfield/Liblib 托管执行与跨平台自动化 Skill。"
        ),
        "author": "ZXX Drama Studio",
        "keywords": ["ai-drama", "short-drama", "seedance", "higgsfield", "liblib", "mcp", "zxxdrama"],
        "homepage": "http://zxxdrama.local:8765",
    }

    mcp_config = {
        "mcpServers": {
            "zxx-drama-studio": {
                "command": python_cmd,
                "args": ["-m", "backend.mcp_server"],
                "env": {
                    "PYTHONPATH": str(root),
                },
            }
        }
    }

    skill_md = f"""---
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
"""

    readme_md = f"""# ZXX Drama Studio · Antigravity Plugin ({PLUGIN_VERSION})

本插件包用于将 **ZXX Drama Studio (`zxxdrama`)** 接入 **Antigravity IDE** 及其插件市场。

## 包含内容
- `plugin.json`：Antigravity 插件市场标准清单
- `mcp_config.json`：注册 `zxx-drama-studio` 本地 MCP 服务（暴露 {len(MCP_TOOLS)} 个工具）
- `skills/zxx-drama-studio/SKILL.md`：Antigravity 对话直接调用工作台的 Skill 说明

## 本地安装方式
1. 在 ZXX Drama Studio 网页端「系统与知识库 → Antigravity 插件市场」点击 **一键安装到本地插件目录**；
2. 或手动将本目录复制到 `~/.gemini/config/plugins/{PLUGIN_NAME}/` 并重启/刷新 Antigravity IDE。
"""

    return {
        "plugin.json": json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n",
        "mcp_config.json": json.dumps(mcp_config, ensure_ascii=False, indent=2) + "\n",
        f"skills/{PLUGIN_NAME}/SKILL.md": skill_md,
        "README.md": readme_md,
    }


def sync_repo_plugin_bundle(studio_root: Path | None = None) -> Path:
    """Write/refresh the marketplace-ready plugin folder inside `antigravity-plugin/zxx-drama-studio/`."""
    root = (studio_root or STUDIO_ROOT).resolve()
    bundle_dir = root / "antigravity-plugin" / PLUGIN_NAME
    for rel_path, content in _build_plugin_files(root).items():
        target = bundle_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return bundle_dir


def install_plugin_to_antigravity(
    plugins_root: Path | None = None,
    studio_root: Path | None = None,
) -> dict[str, Any]:
    """Install/update the plugin directly into `~/.gemini/config/plugins/zxx-drama-studio`."""
    bundle_dir = sync_repo_plugin_bundle(studio_root)
    dest_root = (plugins_root or get_plugins_root()).expanduser()
    dest_dir = dest_root / PLUGIN_NAME
    written: list[str] = []
    for rel_path, content in _build_plugin_files(studio_root).items():
        target = dest_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(rel_path)

    return {
        "ok": True,
        "plugin_name": PLUGIN_NAME,
        "version": PLUGIN_VERSION,
        "repo_bundle_dir": str(bundle_dir),
        "installed_dir": str(dest_dir),
        "files": written,
        "mcp_tool_count": len(MCP_TOOLS),
        "message": f"已将 {PLUGIN_DISPLAY_NAME} 安装至 Antigravity 插件目录：{dest_dir}（重启或刷新 Antigravity IDE 即可在扩展中调用）",
    }


def export_plugin_marketplace_zip(studio_root: Path | None = None) -> tuple[str, bytes]:
    """Build a distributable .zip package ready for Antigravity Plugin Marketplace upload/sharing."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in _build_plugin_files(studio_root).items():
            zf.writestr(f"{PLUGIN_NAME}/{rel_path}", content.encode("utf-8"))
    return f"{PLUGIN_NAME}-antigravity-plugin-v{PLUGIN_VERSION}.zip", buf.getvalue()


def get_antigravity_bridge_status(plugins_root: Path | None = None) -> dict[str, Any]:
    dest_dir = (plugins_root or get_plugins_root()).expanduser() / PLUGIN_NAME
    installed = (dest_dir / "plugin.json").exists() and (dest_dir / "mcp_config.json").exists()
    bundle_dir = STUDIO_ROOT / "antigravity-plugin" / PLUGIN_NAME
    return {
        "plugin_name": PLUGIN_NAME,
        "display_name": PLUGIN_DISPLAY_NAME,
        "version": PLUGIN_VERSION,
        "installed": installed,
        "installed_dir": str(dest_dir),
        "repo_bundle_dir": str(bundle_dir),
        "repo_bundle_exists": (bundle_dir / "plugin.json").exists(),
        "ide_bin_exists": ANTIGRAVITY_IDE_BIN.exists(),
        "agy_cli_exists": AGY_CLI_BIN.exists(),
        "mcp_tools": [{"name": t["name"], "description": t["description"]} for t in MCP_TOOLS],
    }
