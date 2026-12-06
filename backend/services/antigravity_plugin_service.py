"""Antigravity IDE Bridge & Marketplace-Ready Plugin Packaging/Installation Service."""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

from backend.config import (
    AGY_CLI_BIN,
    ANTIGRAVITY_IDE_BIN,
    ANTIGRAVITY_PLUGINS_ROOT,
    CANONICAL_STUDIO_ROOT,
    STUDIO_ROOT,
    WORKSPACE_ROOT,
)
from backend.mcp_server import MCP_TOOLS

PLUGIN_NAME = "zxx-drama-studio"
PLUGIN_DISPLAY_NAME = "ZXX Drama Studio · AI短剧全流程导演工作台"
PLUGIN_VERSION = "3.5.0"

_FALLBACK_ZX_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" fill="none">
  <defs>
    <linearGradient id="bg" x1="44" y1="44" x2="468" y2="468" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="55%" stop-color="#EFF6FF"/>
      <stop offset="100%" stop-color="#DBEAFE"/>
    </linearGradient>
    <linearGradient id="zx" x1="136" y1="146" x2="380" y2="366" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0A1E5E"/>
      <stop offset="50%" stop-color="#1D4ED8"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
  </defs>
  <rect x="44" y="44" width="424" height="424" rx="102" fill="url(#bg)"/>
  <path d="M154 156 C188 156 218 192 256 256 C294 320 324 356 358 356" stroke="#60A5FA" stroke-width="38" stroke-linecap="round"/>
  <path d="M154 162 H324 C340 162 346 178 334 192 L178 320 C166 334 172 350 188 350 H358" stroke="url(#zx)" stroke-width="38" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def get_plugins_root() -> Path:
    env_override = os.environ.get("ZXX_ANTIGRAVITY_PLUGINS_ROOT", "").strip()
    return Path(env_override) if env_override else ANTIGRAVITY_PLUGINS_ROOT


def _resolve_valid_studio_root(studio_root: Path | None = None) -> Path:
    if studio_root is not None:
        cand = studio_root.expanduser().resolve()
        if (cand / "backend").is_dir():
            return cand
    if (STUDIO_ROOT / "backend").is_dir():
        return STUDIO_ROOT.resolve()
    return CANONICAL_STUDIO_ROOT


def _load_zx_logo_svg(root: Path) -> str:
    for candidate in (
        root / "ui-design-preview" / "zx-app-icon.svg",
        root / "frontend" / "public" / "favicon.svg",
    ):
        if candidate.exists():
            try:
                return candidate.read_text(encoding="utf-8")
            except Exception:
                pass
    return _FALLBACK_ZX_LOGO_SVG


def get_marketplace_manifest(studio_root: Path | None = None) -> dict[str, Any]:
    """Return strict Antigravity Marketplace plugin.json manifest (only official schema keys)."""
    _ = _resolve_valid_studio_root(studio_root)
    return {
        "name": PLUGIN_NAME,
        "displayName": PLUGIN_DISPLAY_NAME,
        "version": PLUGIN_VERSION,
        "description": (
            "ZXX Drama Studio (zxxdrama) 官方 Antigravity 插件：双向打通 Gemini 4 / 模拟推理多模态提示词生成、"
            "A05 独立复查建议、管理员思考 Skill 与影视知识库、以及小冰/Higgsfield/Liblib 托管浏览器自动化。"
        ),
        "logo": "assets/logo.svg",
        "author": {
            "name": "ZXX Drama Studio",
            "url": "https://github.com/zxx-drama-studio",
        },
        "homepage": "https://github.com/zxx-drama-studio/zxx-drama-studio",
        "suggestedPrompts": [
            "查看 ZXX Drama Studio (zxxdrama) 运行状态、局域网地址与 Gemini 4 推理连通性",
            "把当前剧本片段与资产图导入剧目，用高自由度模式生成视频提示词并输出 A05 复查建议",
            "为 Higgsfield AI 或 Liblib 搭建自动化 Skill 并在托管登录浏览器中演练填入",
        ],
    }


def _build_plugin_files(studio_root: Path | None = None) -> dict[str, str]:
    root = _resolve_valid_studio_root(studio_root)
    venv_py = root / ".venv" / "bin" / "python"
    python_cmd = str(venv_py) if venv_py.exists() else "python3"
    plugin_json = get_marketplace_manifest(root)

    mcp_config = {
        "mcpServers": {
            "zxx-drama-studio": {
                "command": python_cmd,
                "args": ["-m", "backend.mcp_server"],
                "env": {
                    "PYTHONPATH": str(root),
                    "ZXX_STUDIO_ROOT": str(root),
                    "ZXX_WORKSPACE_ROOT": str(WORKSPACE_ROOT),
                    "PYTHONUNBUFFERED": "1",
                    "PATH": "/Users/zhaoxiaoxi/.gemini/bin:/Users/zhaoxiaoxi/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                },
            }
        }
    }

    rules_agents_md = f"""# ZXX Drama Studio (`zxxdrama`) Workspace & Interoperability Rules

- **Canonical Studio Root**: `{root}` (note: if the workspace also contains an empty `/Users/zhaoxiaoxi/Desktop/AI短剧制作/zxx-drama-studio` directory, always resolve Studio code, `.venv`, `backend`, and `frontend` under `{root}`).
- **LAN & Local Web Workbench**: `http://zxxdrama.local:8765`, `http://zxxdrama:8765`, or `http://127.0.0.1:8765` (Vite dev: `:5173`).
- **Safety Lock on Paid Video/Image Platforms**: When invoking `zxx_run_skill_automation` or hosted browser automation for Xiaoice (`aigc-api-tool.xiaoice.com`), Higgsfield (`https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm`), or Liblib (`https://www.liblib.tv/`), always default to `dry_run=true` or draft-fill only — never auto-submit paid cloud tasks without explicit user confirmation.
- **Admin RBAC**: Thinking Skills (`思考用到的 Skill`) and Film/Directing Knowledge (`影视相关知识`) are strictly Admin-only (`role == "admin"`).
"""

    skill_md = f"""---
name: zxx-drama-studio
description: "调用 ZXX Drama Studio (zxxdrama) 本地与局域网短剧制片工作台：管理剧目、上传剧本与角色/场景/道具资产图、抓取参考链接文档、调用 Gemini 4 或模拟推理生成高自由度/七栏提示词与 A05 复查建议、管理员调用/编辑思考 Skill 与影视知识库、以及自动化调度小冰 / Higgsfield / Liblib / 自定义 API。"
---

# ZXX Drama Studio · Antigravity IDE 深度互通技能

规范工作台代码根目录：`{root}`
局域网访问地址：`http://zxxdrama.local:8765` / `http://zxxdrama:8765` / `http://127.0.0.1:8765`

当用户在 Antigravity IDE 中希望与 **ZXX Drama Studio (`zxxdrama`)** 双向协作时，直接调用本插件提供的 `{len(MCP_TOOLS)}` 个 MCP 工具：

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
"""

    readme_md = f"""# ZXX Drama Studio · Antigravity Plugin ({PLUGIN_VERSION})

将 **ZXX Drama Studio (`zxxdrama`)** 深度接入 **Antigravity IDE** 并支持标准插件市场分发。

## 组件清单
- `plugin.json`：符合 Antigravity Marketplace 官方规范的插件清单（含 ZX 原版图标与 3 条推荐指令）
- `assets/logo.svg`：ZX 蓝白渐变原版矢量标识
- `mcp_config.json`：注册 `zxx-drama-studio` 双向 stdio MCP 服务（共 **{len(MCP_TOOLS)}** 个工具）
- `skills/zxx-drama-studio/SKILL.md`：Antigravity 智能体工作流技能说明
- `rules/AGENTS.md`：跨工作区规范路径与安全防重规则

## 在 Antigravity IDE 中管理
安装后可在 Antigravity 自定义页面查看或开关：`[{PLUGIN_NAME}](customization://{PLUGIN_NAME})`
"""

    return {
        "plugin.json": json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n",
        "assets/logo.svg": _load_zx_logo_svg(root),
        "mcp_config.json": json.dumps(mcp_config, ensure_ascii=False, indent=2) + "\n",
        "rules/AGENTS.md": rules_agents_md,
        f"skills/{PLUGIN_NAME}/SKILL.md": skill_md,
        "README.md": readme_md,
    }


def sync_repo_plugin_bundle(studio_root: Path | None = None) -> Path:
    """Write/refresh the marketplace-ready plugin folder inside `antigravity-plugin/zxx-drama-studio/`."""
    root = _resolve_valid_studio_root(studio_root)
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
    """Install/sync the plugin directly into `~/.gemini/config/plugins/zxx-drama-studio`."""
    root = _resolve_valid_studio_root(studio_root)
    bundle_dir = sync_repo_plugin_bundle(root)
    dest_root = (plugins_root or get_plugins_root()).expanduser()
    dest_dir = dest_root / PLUGIN_NAME
    written: list[str] = []
    for rel_path, content in _build_plugin_files(root).items():
        target = dest_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(rel_path)

    return {
        "ok": True,
        "plugin_name": PLUGIN_NAME,
        "display_name": PLUGIN_DISPLAY_NAME,
        "version": PLUGIN_VERSION,
        "customization_uri": f"customization://{dest_dir.name}",
        "repo_bundle_dir": str(bundle_dir),
        "installed_dir": str(dest_dir),
        "files": written,
        "mcp_tool_count": len(MCP_TOOLS),
        "manifest": get_marketplace_manifest(root),
        "message": f"已将 {PLUGIN_DISPLAY_NAME} (v{PLUGIN_VERSION}) 同步安装至 {dest_dir}",
    }


def export_plugin_marketplace_zip(studio_root: Path | None = None) -> tuple[str, bytes]:
    """Build a distributable .zip package ready for Antigravity Plugin Marketplace publishing/sharing."""
    root = _resolve_valid_studio_root(studio_root)
    sync_repo_plugin_bundle(root)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in _build_plugin_files(root).items():
            zf.writestr(f"{PLUGIN_NAME}/{rel_path}", content.encode("utf-8"))
    return f"{PLUGIN_NAME}-antigravity-plugin-v{PLUGIN_VERSION}.zip", buf.getvalue()


def get_antigravity_bridge_status(plugins_root: Path | None = None) -> dict[str, Any]:
    root = _resolve_valid_studio_root()
    dest_dir = (plugins_root or get_plugins_root()).expanduser() / PLUGIN_NAME
    installed = (dest_dir / "plugin.json").exists() and (dest_dir / "mcp_config.json").exists()
    installed_version = ""
    if (dest_dir / "plugin.json").exists():
        try:
            installed_version = str(json.loads((dest_dir / "plugin.json").read_text(encoding="utf-8")).get("version") or "")
        except Exception:
            pass
    bundle_dir = root / "antigravity-plugin" / PLUGIN_NAME
    return {
        "plugin_name": PLUGIN_NAME,
        "display_name": PLUGIN_DISPLAY_NAME,
        "version": PLUGIN_VERSION,
        "installed": installed,
        "installed_version": installed_version,
        "up_to_date": installed and installed_version == PLUGIN_VERSION,
        "installed_dir": str(dest_dir),
        "customization_uri": f"customization://{dest_dir.name}",
        "studio_root": str(root),
        "repo_bundle_dir": str(bundle_dir),
        "repo_bundle_exists": (bundle_dir / "plugin.json").exists(),
        "ide_bin_exists": ANTIGRAVITY_IDE_BIN.exists(),
        "agy_cli_exists": AGY_CLI_BIN.exists(),
        "marketplace_ready": True,
        "manifest": get_marketplace_manifest(root),
        "mcp_tool_count": len(MCP_TOOLS),
        "mcp_tools": [{"name": t["name"], "description": t["description"]} for t in MCP_TOOLS],
    }
