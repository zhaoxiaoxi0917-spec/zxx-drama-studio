"""Local persistent settings (~/.zxx-drama-studio/settings.json, 0600) & Pre-Wired #1 Xiaoice API."""
from __future__ import annotations

import contextvars
import copy
import ipaddress
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend.config import (
    AGY_CLI_BIN,
    DEFAULT_GEMINI_IMAGE_MODEL,
    DEFAULT_LAN_HOSTNAME,
    DESKTOP_HELPER_ROOT,
    SETTINGS_FILE,
    STUDIO_PORT,
    VITE_DEV_PORT,
    is_public_mode,
)

# Ephemeral per-request BYOK Gemini API key (populated from `X-Gemini-Api-Key` header; NEVER persisted to disk)
BYOK_GEMINI_API_KEY: contextvars.ContextVar[str] = contextvars.ContextVar(
    "zxx_byok_gemini_api_key", default=""
)


def get_request_byok_gemini_key() -> str:
    return (BYOK_GEMINI_API_KEY.get() or "").strip()

XIAOICE_PRIMARY_ENDPOINT = "https://aigc-api-tool.xiaoice.com/model-call/call"

AGY_RECOMMENDED_MODELS: list[dict[str, str]] = [
    {"id": "gemini-4-neon-medium", "label": "Gemini 4 Neon (Medium) · 导演写稿推荐", "tier": "director"},
    {"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High) · 高难群戏精写", "tier": "director"},
    {"id": "gemini-4-carbon-medium", "label": "Gemini 4 Carbon (Medium) · 疑难场次/精修", "tier": "director"},
    {"id": "gemini-4-hydrogen-medium", "label": "Gemini 4 Hydrogen (Medium) · A05 快审推荐", "tier": "qa"},
    {"id": "gemini-4-hydrogen-low", "label": "Gemini 4 Hydrogen (Low) · 极速轻量", "tier": "qa"},
    {"id": "simulated-director-v46", "label": "模拟推理 (Simulated Director) · 零密钥本地精修", "tier": "director"},
    {"id": "claude-sonnet-5-5-medium", "label": "Claude Sonnet 5.5 (Medium)", "tier": "director"},
    {"id": "claude-opus-5-5-medium", "label": "Claude Opus 5.5 (Medium)", "tier": "director"},
]

WORKFLOW_MODES: dict[str, dict[str, Any]] = {
    "standard_two_gate": {
        "id": "standard_two_gate",
        "title": "标准双闸全自动模式（推荐）",
        "short_label": "标准双闸全自动",
        "recommended": True,
        "description": (
            "剧本拆段+0-Token风险路由 → 资产核查/Gemini 3 补图(闸门1) → "
            "AI 自动写 V4.6 七栏提示词 → 0-Token 硬检 + 独立 A05 审查(≥95分, P0=0) → "
            "小冰 aigc-api-tool 自动填草稿(闸门2) → 原子防重提交与云端轮询。"
        ),
        "steps": [
            "1. 剧本拆段 + 0-Token R01–R24 风险路由",
            "2. 闸门 1：资产核图 & Gemini 3 补图",
            "3. AI 自动写 V4.6 七栏提示词",
            "4. 0-Token 硬检 + 独立 A05 终审（自动返修≤2轮）",
            "5. 闸门 2：小冰 aigc-api-tool 自动填草稿 & 防重提交",
        ],
    },
    "prompt_and_qa_only": {
        "id": "prompt_and_qa_only",
        "title": "前段提示词与审查模式",
        "short_label": "前段提示词+审查",
        "recommended": False,
        "description": (
            "专注前段创作与质检：「剧本拆段 → 经验知识定向注入 → 资产核查 → "
            "自动写 V4.6 提示词 → 0-Token 硬检 + A05 独立审查 + Antigravity IDE 精修」，不触发视频投产。"
        ),
        "steps": [
            "1. 剧本拆段 + 经验知识库定向注入",
            "2. 资产核查与 05 补图词准备",
            "3. AI 自动写 V4.6 七栏提示词",
            "4. 0-Token 硬检 + A05 独立审查 + IDE 精修",
        ],
    },
    "xiaoice_batch_exec_only": {
        "id": "xiaoice_batch_exec_only",
        "title": "小冰批量投产执行模式",
        "short_label": "小冰批量投产",
        "recommended": False,
        "description": (
            "已有过检定稿，直接编译 V4.6 官方 JSON，走预置 #1 接口 "
            "aigc-api-tool.xiaoice.com/model-call/call 批量自动填草稿、原子防重对账与云端轮询。"
        ),
        "steps": [
            "1. 核验现有定稿硬检与 A05 审查凭据",
            "2. 0-Token 编译 V4.6 官方 JSON",
            "3. 自动连接 Chrome 企业微信登录态并填入小冰草稿",
            "4. 台账防重登记与 60s 云端出片轮询",
        ],
    },
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "workflow_mode": "standard_two_gate",
    "xiaoice": {
        "enabled": True,
        "is_primary_default": True,
        "endpoint_url": XIAOICE_PRIMARY_ENDPOINT,
        "model": "Seedance 2.5",
        "duration": 30,
        "resolution": "480p",
        "aspect_ratio": "9:16",
        "output_format": "mp4",
        "wecom_oauth_enabled": True,
        "draft_only_safety_lock": True,
    },
    "llm": {
        "provider": "antigravity_cli",  # antigravity_cli | gemini | openai_compatible
        "api_key": "",
        "base_url": "",
        "director_model": "gemini-4-neon-medium",
        "qa_model": "gemini-4-hydrogen-medium",
        "temperature": 0.35,
        "agy_timeout_seconds": 240,
        "max_concurrency": 3,
    },
    "workspace": {
        "desktop_helper_root": str(DESKTOP_HELPER_ROOT),
        "default_create_in_helper": True,
        "default_max_words": 72,
        "target_segments_per_episode": 4,
    },
    "image": {
        "provider": "gemini_3",  # gemini_3 | openai_compatible_image | xiaoice_chrome
        "api_key": "",
        "base_url": "",
        "model": DEFAULT_GEMINI_IMAGE_MODEL,
    },
    "external_video_api": {
        "enabled": False,
        "name": "",
        "endpoint_url": "",
        "api_key": "",
        "model": "",
    },
    "server": {
        "lan_enabled": True,
        "lan_hostname": DEFAULT_LAN_HOSTNAME,
        "access_pin": "",
        "port": STUDIO_PORT,
    },
    "ui_theme": {
        "preset": "zx_ceramic_blue",
        "accent_start": "#0A1E5E",
        "accent_mid": "#1D4ED8",
        "accent_end": "#38BDF8",
        "bg_tint": "#EFF6FF",
        "gradient_angle": 135,
        "gradient_strength": 85,
        "glass_blur": 24,
    },
}

VALID_WORKFLOW_MODES = set(WORKFLOW_MODES.keys())
VALID_LLM_PROVIDERS = {
    "google_account_gemini4",
    "antigravity_cli",
    "simulated_reasoning",
    "gemini",
    "openai_compatible",
    "deepseek",
    "claude",
    "custom_llm",
}
VALID_IMAGE_PROVIDERS = {"gemini_3", "openai_compatible_image", "xiaoice_chrome"}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _is_masked_secret(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return "***" in value or "•••" in value


def mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 6:
        return "******"
    return f"{s[:3]}***{s[-4:]}"


def get_settings_path(settings_file: Path | None = None) -> Path:
    if settings_file is not None:
        return settings_file
    env_override = os.environ.get("ZXX_SETTINGS_FILE", "").strip()
    if env_override:
        return Path(env_override)
    return SETTINGS_FILE


def load_settings(settings_file: Path | None = None) -> dict[str, Any]:
    """Load persisted settings merged with defaults (always pre-wires Xiaoice #1 endpoint)."""
    path = get_settings_path(settings_file)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = _deep_merge(DEFAULT_SETTINGS, raw)
                if merged.get("workflow_mode") not in VALID_WORKFLOW_MODES:
                    merged["workflow_mode"] = "standard_two_gate"
                return merged
        except Exception:
            pass
    default_cfg = copy.deepcopy(DEFAULT_SETTINGS)
    if is_public_mode():
        # In Public Cloud Mode, default to Gemini SDK if server/BYOK key is used, else zero-key simulated reasoning
        env_has_gemini = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())
        default_cfg["llm"]["provider"] = "gemini" if env_has_gemini else "simulated_reasoning"
        default_cfg["server"]["lan_enabled"] = False
        default_cfg["workspace"]["default_create_in_helper"] = False
    return default_cfg


def save_settings(data: dict[str, Any], settings_file: Path | None = None) -> dict[str, Any]:
    """Validate, merge (preserving masked secrets), and persist with 0600 permissions."""
    path = get_settings_path(settings_file)
    existing = load_settings(path)

    patch = copy.deepcopy(data or {})
    # Preserve existing secrets if frontend echoed back a masked value
    secret_paths = [
        ("llm", "api_key"),
        ("image", "api_key"),
        ("external_video_api", "api_key"),
        ("server", "access_pin"),
    ]
    for section, key in secret_paths:
        if isinstance(patch.get(section), dict) and key in patch[section]:
            val = patch[section][key]
            if _is_masked_secret(val):
                patch[section][key] = existing.get(section, {}).get(key, "")

    merged = _deep_merge(existing, patch)

    if merged.get("workflow_mode") not in VALID_WORKFLOW_MODES:
        raise ValueError(f"不支持的自动化工作流模式: {merged.get('workflow_mode')}")
    if merged.get("llm", {}).get("provider") not in VALID_LLM_PROVIDERS:
        raise ValueError(f"不支持的 LLM 提供商: {merged.get('llm', {}).get('provider')}")
    if merged.get("image", {}).get("provider") not in VALID_IMAGE_PROVIDERS:
        raise ValueError(f"不支持的图像生成提供商: {merged.get('image', {}).get('provider')}")

    # Validate numeric fields to prevent corrupting persisted settings.json
    try:
        port = int((merged.get("server") or {}).get("port", STUDIO_PORT))
    except (TypeError, ValueError):
        raise ValueError("服务端口必须为整数 (1024–65535)")
    if port < 1024 or port > 65535:
        raise ValueError(f"服务端口超出有效范围 (1024–65535): {port}")
    merged["server"]["port"] = port

    try:
        temp = float((merged.get("llm") or {}).get("temperature", 0.35))
    except (TypeError, ValueError):
        raise ValueError("模型温度参数必须为 0.0–2.0 之间的数字")
    if temp < 0.0 or temp > 2.0:
        raise ValueError(f"模型温度参数超出有效范围 (0.0–2.0): {temp}")
    merged["llm"]["temperature"] = temp

    try:
        mc = int((merged.get("llm") or {}).get("max_concurrency", 3))
    except (TypeError, ValueError):
        raise ValueError("并发数必须为 1–8 之间的整数")
    merged["llm"]["max_concurrency"] = max(1, min(8, mc))

    try:
        to = int((merged.get("llm") or {}).get("agy_timeout_seconds", 240))
    except (TypeError, ValueError):
        raise ValueError("Antigravity CLI 超时时间必须为 30–900 秒")
    merged["llm"]["agy_timeout_seconds"] = max(30, min(900, to))

    ws_cfg = merged.setdefault("workspace", {})
    if not (ws_cfg.get("desktop_helper_root") or "").strip():
        ws_cfg["desktop_helper_root"] = str(DESKTOP_HELPER_ROOT)
    try:
        mw = int(ws_cfg.get("default_max_words", 72))
        ws_cfg["default_max_words"] = max(35, min(120, mw))
    except (TypeError, ValueError):
        ws_cfg["default_max_words"] = 72
    try:
        ts = int(ws_cfg.get("target_segments_per_episode", 4))
        ws_cfg["target_segments_per_episode"] = max(2, min(8, ts))
    except (TypeError, ValueError):
        ws_cfg["target_segments_per_episode"] = 4

    # Ensure primary Xiaoice endpoint always has a valid default
    if not (merged.get("xiaoice", {}).get("endpoint_url") or "").strip():
        merged["xiaoice"]["endpoint_url"] = XIAOICE_PRIMARY_ENDPOINT

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass

    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp_path, 0o600)
    except OSError:
        pass
    os.replace(tmp_path, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass

    return merged


def _is_usable_lan_ipv4(ip: str) -> bool:
    try:
        addr = ipaddress.IPv4Address((ip or "").strip())
        return not addr.is_loopback and not addr.is_link_local and not addr.is_unspecified
    except ValueError:
        return False


def get_local_lan_ip() -> str:
    """Best-effort detection of this Mac's physical Wi-Fi/Ethernet LAN IPv4 (avoids VPN/TUN IPs)."""
    if sys.platform == "darwin":
        for iface in ("en0", "en1", "en2"):
            try:
                proc = subprocess.run(
                    ["ipconfig", "getifaddr", iface],
                    capture_output=True,
                    text=True,
                    timeout=1.0,
                )
                if proc.returncode == 0:
                    candidate = proc.stdout.strip()
                    if _is_usable_lan_ipv4(candidate):
                        return candidate
            except Exception:
                continue
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.2)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if _is_usable_lan_ipv4(ip):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if _is_usable_lan_ipv4(ip):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def get_server_urls(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = settings or load_settings()
    srv = cfg.get("server") or {}
    port = int(srv.get("port") or STUDIO_PORT)
    lan_ip = get_local_lan_ip()
    lan_enabled = bool(srv.get("lan_enabled"))
    pin_enabled = bool((srv.get("access_pin") or "").strip())
    raw_host = (srv.get("lan_hostname") or DEFAULT_LAN_HOSTNAME).strip().lower()
    lan_hostname = "".join(ch for ch in raw_host if ch.isalnum() or ch == "-").strip("-") or DEFAULT_LAN_HOSTNAME
    return {
        "port": port,
        "vite_port": VITE_DEV_PORT,
        "local_url": f"http://127.0.0.1:{port}",
        "lan_ip": lan_ip,
        "lan_hostname": lan_hostname,
        "lan_url": f"http://{lan_ip}:{port}",
        "lan_mdns_url": f"http://{lan_hostname}.local:{port}",
        "lan_named_url": f"http://{lan_hostname}:{port}",
        "vite_local_url": f"http://127.0.0.1:{VITE_DEV_PORT}",
        "vite_lan_url": f"http://{lan_ip}:{VITE_DEV_PORT}",
        "vite_mdns_url": f"http://{lan_hostname}.local:{VITE_DEV_PORT}",
        "vite_named_url": f"http://{lan_hostname}:{VITE_DEV_PORT}",
        "lan_enabled": lan_enabled,
        "pin_enabled": pin_enabled,
    }


def get_masked_settings(settings_file: Path | None = None) -> dict[str, Any]:
    """Return settings safe for GET API responses (all API keys & PINs masked)."""
    raw = load_settings(settings_file)
    masked = copy.deepcopy(raw)

    env_gemini = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())
    env_openai = bool((os.environ.get("OPENAI_API_KEY") or "").strip())

    llm_key = raw.get("llm", {}).get("api_key", "")
    img_key = raw.get("image", {}).get("api_key", "")
    ext_key = raw.get("external_video_api", {}).get("api_key", "")
    pin = raw.get("server", {}).get("access_pin", "")

    llm_prov = raw.get("llm", {}).get("provider", "antigravity_cli")
    masked["llm"]["api_key"] = mask_secret(llm_key)
    masked["llm"]["api_key_configured"] = (
        llm_prov == "simulated_reasoning"
        or (llm_prov in ("antigravity_cli", "google_account_gemini4") and AGY_CLI_BIN.exists())
        or bool(llm_key)
        or (llm_prov in ("gemini", "google_account_gemini4") and env_gemini)
        or (llm_prov in ("openai_compatible", "deepseek", "claude", "custom_llm") and env_openai)
    )
    masked["llm"]["agy_bin_exists"] = AGY_CLI_BIN.exists()
    masked["llm"]["agy_bin_path"] = str(AGY_CLI_BIN)
    masked["llm"]["env_fallback_available"] = env_gemini if raw["llm"]["provider"] == "gemini" else env_openai

    img_provider = raw.get("image", {}).get("provider", "gemini_3")
    masked["image"]["api_key"] = mask_secret(img_key)
    if img_provider == "openai_compatible_image":
        masked["image"]["api_key_configured"] = bool(img_key) or bool(llm_key and raw["llm"]["provider"] == "openai_compatible") or env_openai
    elif img_provider == "xiaoice_chrome":
        masked["image"]["api_key_configured"] = True
    else:
        masked["image"]["api_key_configured"] = bool(img_key) or bool(llm_key and raw["llm"]["provider"] == "gemini") or env_gemini

    masked["external_video_api"]["api_key"] = mask_secret(ext_key)
    masked["external_video_api"]["api_key_configured"] = bool(ext_key)

    masked["server"]["access_pin"] = mask_secret(pin)
    masked["server"]["pin_configured"] = bool(pin)

    return {
        "settings": masked,
        "workflow_modes": list(WORKFLOW_MODES.values()),
        "agy_recommended_models": AGY_RECOMMENDED_MODELS,
        "server_urls": get_server_urls(raw),
        "settings_path": str(get_settings_path(settings_file)),
    }


def get_desktop_helper_root(settings: dict[str, Any] | None = None) -> Path:
    """Resolve the active dedicated Desktop Helper Workspace root."""
    env_override = os.environ.get("ZXX_DESKTOP_HELPER_ROOT", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    cfg = settings or load_settings()
    raw = ((cfg.get("workspace") or {}).get("desktop_helper_root") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return DESKTOP_HELPER_ROOT


def resolve_effective_api_key(section: str, settings: dict[str, Any] | None = None) -> str:
    """Resolve effective API key for llm / image / external_video_api (request BYOK > settings > env)."""
    byok = get_request_byok_gemini_key()
    cfg = settings or load_settings()
    if section == "llm":
        if byok and cfg.get("llm", {}).get("provider", "gemini") in (
            "gemini",
            "google_account_gemini4",
            "antigravity_cli",
            "simulated_reasoning",
        ):
            return byok
        key = (cfg.get("llm", {}).get("api_key") or "").strip()
        if key:
            return key
        provider = cfg.get("llm", {}).get("provider", "gemini")
        if provider == "gemini":
            return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
        if provider == "openai_compatible":
            return (os.environ.get("OPENAI_API_KEY") or "").strip()
        return ""
    if section == "image":
        if byok and cfg.get("image", {}).get("provider", "gemini_3") != "openai_compatible_image":
            return byok
        key = (cfg.get("image", {}).get("api_key") or "").strip()
        if key:
            return key
        img_provider = cfg.get("image", {}).get("provider", "gemini_3")
        if img_provider == "openai_compatible_image":
            if cfg.get("llm", {}).get("provider") == "openai_compatible":
                llm_key = (cfg.get("llm", {}).get("api_key") or "").strip()
                if llm_key:
                    return llm_key
            return (os.environ.get("OPENAI_API_KEY") or "").strip()
        if cfg.get("llm", {}).get("provider") == "gemini":
            llm_key = (cfg.get("llm", {}).get("api_key") or "").strip()
            if llm_key:
                return llm_key
        return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if section == "external_video_api":
        return (cfg.get("external_video_api", {}).get("api_key") or "").strip()
    return ""
