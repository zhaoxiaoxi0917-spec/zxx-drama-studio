"""ZXX Drama Studio configuration and shared local paths."""
from __future__ import annotations

import os
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = Path(os.environ.get("ZXX_WORKSPACE_ROOT", "/Users/zhaoxiaoxi/Desktop/AI短剧制作"))


def _resolve_projects_root() -> Path:
    env_override = os.environ.get("ZXX_PROJECTS_ROOT", "").strip()
    if env_override:
        return Path(env_override)
    modern = WORKSPACE_ROOT / "02_Antigravity制作"
    if modern.exists():
        return modern
    return WORKSPACE_ROOT / "分镜提示词"


def _resolve_ledger_db() -> Path:
    env_override = os.environ.get("ZXX_LEDGER_DB", "").strip()
    if env_override:
        return Path(env_override)
    primary = WORKSPACE_ROOT / "小冰生成记录" / "提交台账.sqlite3"
    if primary.exists():
        return primary
    archived = WORKSPACE_ROOT / "01_Codex制作归档" / "小冰生成记录" / "提交台账.sqlite3"
    if archived.exists():
        return archived
    return primary


SCRIPTS_PROJECTS_ROOT = _resolve_projects_root()
LEGACY_SCRIPTS_PROJECTS_ROOT = WORKSPACE_ROOT / "分镜提示词"
DESKTOP_HELPER_ROOT = Path(
    os.environ.get(
        "ZXX_DESKTOP_HELPER_ROOT",
        str(Path.home() / "Desktop" / "短剧制片工作区"),
    )
)
STANDARD_HELPER_SUBDIRS = (
    "01_原剧本",
    "02_场景资产",
    "03_道具资产",
    "04_人设索引",
    "05_分段规划",
    "06_七栏提示词TXT",
    "07_独立审查报告",
    "_workflow",
)
SHARED_LEDGER_DB = _resolve_ledger_db()

SKILLS_ROOT = Path(
    os.environ.get(
        "ZXX_SKILLS_ROOT",
        "/Users/zhaoxiaoxi/.gemini/config/plugins/zxx-codex-migration/skills",
    )
)
GLOBAL_SKILLS_ROOT = Path(
    os.environ.get(
        "ZXX_GLOBAL_SKILLS_ROOT",
        "/Users/zhaoxiaoxi/.agents/skills",
    )
)
RESEARCH_DOCS_ROOT = Path(
    os.environ.get(
        "ZXX_RESEARCH_DOCS_ROOT",
        "/Users/zhaoxiaoxi/Documents/ChatGPT/AI短剧导演/前期研究",
    )
)
STATE_HOME_DIR = Path(
    os.environ.get("ZXX_STATE_HOME_DIR", str(Path.home() / ".zxx-drama-studio"))
)
SETTINGS_FILE = Path(
    os.environ.get(
        "ZXX_SETTINGS_FILE",
        str(STATE_HOME_DIR / "settings.json"),
    )
)
ACCOUNTS_FILE = Path(
    os.environ.get(
        "ZXX_ACCOUNTS_FILE",
        str(STATE_HOME_DIR / "accounts.json"),
    )
)
PLATFORMS_FILE = Path(
    os.environ.get(
        "ZXX_PLATFORMS_FILE",
        str(STATE_HOME_DIR / "platforms.json"),
    )
)
AUTOMATION_SKILLS_FILE = Path(
    os.environ.get(
        "ZXX_AUTOMATION_SKILLS_FILE",
        str(STATE_HOME_DIR / "automation_skills.json"),
    )
)
CUSTOM_KNOWLEDGE_ROOT = Path(
    os.environ.get(
        "ZXX_CUSTOM_KNOWLEDGE_ROOT",
        str(STATE_HOME_DIR / "custom_knowledge"),
    )
)
ANTIGRAVITY_PLUGINS_ROOT = Path(
    os.environ.get(
        "ZXX_ANTIGRAVITY_PLUGINS_ROOT",
        str(Path.home() / ".gemini" / "config" / "plugins"),
    )
)
CHROME_DEVTOOLS_ACTIVE_PORT_FILE = Path(
    os.environ.get(
        "ZXX_CHROME_DEVTOOLS_PORT_FILE",
        str(Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / "DevToolsActivePort"),
    )
)
VALIDATE_PROMPT_SCRIPT = SKILLS_ROOT / "02-七栏短剧导演-项目版" / "scripts" / "validate_prompt.py"
BATCH_FORM_SCRIPT = SKILLS_ROOT / "10-小冰视频批量执行" / "scripts" / "batch_form.cjs"
LEDGER_SCRIPT = SKILLS_ROOT / "11-小冰自动制作执行" / "scripts" / "ledger.py"

ANTIGRAVITY_IDE_BIN = Path(
    os.environ.get(
        "ZXX_IDE_BIN",
        "/Applications/Antigravity IDE.app/Contents/Resources/app/bin/antigravity-ide",
    )
)
AGY_CLI_BIN = Path(
    os.environ.get(
        "ZXX_AGY_BIN",
        str(Path.home() / ".gemini" / "bin" / "agy"),
    )
)
NODE_BIN = os.environ.get("ZXX_NODE_BIN", "/Users/zhaoxiaoxi/.local/bin/node")
CHROME_CDP_URL = os.environ.get("ZXX_CHROME_CDP_URL", "http://127.0.0.1:9222")
STUDIO_HOST = os.environ.get("ZXX_STUDIO_HOST", "127.0.0.1")
STUDIO_PORT = int(os.environ.get("ZXX_STUDIO_PORT", "8765"))
DEFAULT_LAN_HOSTNAME = os.environ.get("ZXX_LAN_HOSTNAME", "zxxdrama")
FRONTEND_DIST = STUDIO_ROOT / "frontend" / "dist"

DEFAULT_GEMINI_IMAGE_MODEL = os.environ.get(
    "ZXX_GEMINI_IMAGE_MODEL", "gemini-3-pro-image-preview"
)
