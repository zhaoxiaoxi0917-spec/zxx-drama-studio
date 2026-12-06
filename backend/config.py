"""ZXX Drama Studio configuration and shared local paths."""
from __future__ import annotations

import os
from pathlib import Path

CANONICAL_STUDIO_ROOT = Path(
    "/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio"
)
_FILE_STUDIO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_studio_root() -> Path:
    """Resolve canonical zxx-drama-studio root, ignoring empty sibling workspace folders."""
    env_override = os.environ.get("ZXX_STUDIO_ROOT", "").strip()
    if env_override:
        cand = Path(env_override).expanduser().resolve()
        if (cand / "backend").is_dir():
            return cand
    if (_FILE_STUDIO_ROOT / "backend").is_dir():
        return _FILE_STUDIO_ROOT
    if (CANONICAL_STUDIO_ROOT / "backend").is_dir():
        return CANONICAL_STUDIO_ROOT
    return _FILE_STUDIO_ROOT


STUDIO_ROOT = _resolve_studio_root()


def is_public_mode() -> bool:
    """Return True when running in public cloud/hosted mode (`ZXX_PUBLIC_MODE=1`)."""
    return os.environ.get("ZXX_PUBLIC_MODE", "").strip().lower() in ("1", "true", "yes", "on")


def get_public_allowed_hosts() -> tuple[str, ...]:
    """Optional comma-separated explicit hostnames allowed in Public Mode."""
    raw = os.environ.get("ZXX_ALLOWED_HOSTS", "").strip()
    if not raw:
        return ()
    return tuple(h.strip().lower() for h in raw.split(",") if h.strip())


def get_public_allowed_origins() -> tuple[str, ...]:
    """Optional comma-separated explicit CORS origins allowed in Public Mode."""
    raw = os.environ.get("ZXX_PUBLIC_ORIGINS", "").strip()
    if not raw:
        return ()
    return tuple(o.strip().rstrip("/") for o in raw.split(",") if o.strip())


PUBLIC_MODE = is_public_mode()
_DEFAULT_WORKSPACE_STR = (
    str(STUDIO_ROOT / "data" / "workspace")
    if PUBLIC_MODE
    else "/Users/zhaoxiaoxi/Desktop/AI短剧制作"
)
WORKSPACE_ROOT = Path(os.environ.get("ZXX_WORKSPACE_ROOT", _DEFAULT_WORKSPACE_STR))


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
QUICK_STUDIO_UPLOADS_DIR = Path(
    os.environ.get(
        "ZXX_QUICK_UPLOADS_DIR",
        str(STATE_HOME_DIR / "quick_uploads"),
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
STUDIO_HOST = os.environ.get("ZXX_STUDIO_HOST", "0.0.0.0")
STUDIO_PORT = int(os.environ.get("PORT") or os.environ.get("ZXX_STUDIO_PORT") or "8765")
VITE_DEV_PORT = int(os.environ.get("ZXX_VITE_PORT", "5173"))
DEFAULT_LAN_HOSTNAME = os.environ.get("ZXX_LAN_HOSTNAME", "zxxdrama")
FRONTEND_DIST = STUDIO_ROOT / "frontend" / "dist"

DEFAULT_GEMINI_IMAGE_MODEL = os.environ.get(
    "ZXX_GEMINI_IMAGE_MODEL", "gemini-3-pro-image-preview"
)
