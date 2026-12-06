"""Multi-Platform API & Managed Logged-in Browser Connector Hub (Chat/LLM, Video, Image, Audio & Custom APIs)."""
from __future__ import annotations

import asyncio
import copy
import io
import json
import os
import re
import secrets
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from backend.config import PLATFORMS_FILE
from backend.services.cdp_service import (
    SITE_LOGIN_INSPECT_JS,
    bring_tab_to_front,
    check_cdp_status,
    create_cdp_tab,
    evaluate_in_tab,
    launch_studio_chrome,
    stage_images_in_tab,
)
from backend.services.settings_service import _is_masked_secret, mask_secret

_PLATFORM_LOCK = threading.RLock()

# In-memory buffer for the optional Chrome Extension Bridge ("ZX Studio Browser Bridge")
_EXTENSION_BRIDGE_STATE: dict[str, Any] = {
    "connected": False,
    "version": None,
    "last_heartbeat": None,
    "last_tab": None,
    "synced_urls": [],
    "synced_tabs": {},
    "pending_commands": [],
    "command_receipts": [],
}

_ASYNC_TASK_REGISTRY: dict[str, dict[str, Any]] = {}

VALID_API_KINDS = ("chat", "video", "image", "audio", "custom")

BUILTIN_PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "xiaoice",
        "name": "小冰 AIGC 制片台 (Seedance 2.5)",
        "category": "video_platform",
        "api_kind": "video",
        "is_paid_api": True,
        "require_confirm": True,
        "builtin": True,
        "url": "https://aigc-api-tool.xiaoice.com/model-call/call",
        "url_match": "aigc-api-tool.xiaoice.com",
        "mode": "managed_browser",  # managed_browser | http_api | hybrid
        "http_method": "POST",
        "auth_type": "browser_session",
        "auth_header_name": "",
        "api_endpoint": "",
        "api_key": "",
        "cookie": "",
        "default_model": "seedance-2.5",
        "headers": {},
        "async_polling": True,
        "task_id_path": "WFId",
        "poll_url_template": "",
        "poll_method": "GET",
        "status_path": "status",
        "result_url_path": "video_url",
        "body_template": json.dumps(
            {
                "WorkflowKey": "PREVIEW_SEEDANCE25_WORKFLOW",
                "Input": {
                    "wf": {"model": "seedance-2.5"},
                    "prompt": "{{prompt}}",
                    "reference_images": "{{images}}",
                    "ratio": "9:16",
                    "duration": 30,
                    "resolution": "480p",
                    "output_format": "mp4",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        "description": "预置 #1 主视频投产平台（对齐 10/11/12 小冰技能）：七栏定稿→官方 JSON 批量编译、英文人设/场景/道具绑定、有人脸必走 IP 槽、同剧单标签页复用、逐项认领防重、WFId 台账对账，默认只填稿不提交。",
        "login_hint": "在 9222 专属浏览器扫码登录一次企业微信即可同剧全程复用同一标签页（零重搜弹窗、零重置）。",
    },
    {
        "id": "higgsfield",
        "name": "Higgsfield AI (Cinema Video & Motion)",
        "category": "video_platform",
        "api_kind": "video",
        "is_paid_api": True,
        "require_confirm": True,
        "builtin": True,
        "url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
        "url_match": "higgsfield.ai",
        "mode": "hybrid",
        "http_method": "POST",
        "auth_type": "browser_session",
        "auth_header_name": "",
        "api_endpoint": "https://platform.higgsfield.ai/v1/generations",
        "api_key": "",
        "cookie": "",
        "default_model": "higgsfield-cinema",
        "headers": {"Content-Type": "application/json"},
        "async_polling": True,
        "task_id_path": "id",
        "poll_url_template": "https://platform.higgsfield.ai/v1/generations/{{task_id}}",
        "poll_method": "GET",
        "status_path": "status",
        "result_url_path": "output.video_url",
        "body_template": json.dumps(
            {
                "model": "{{model}}",
                "prompt": "{{prompt}}",
                "images": "{{images}}",
                "script_context": "{{script}}",
                "aspect_ratio": "9:16",
            },
            ensure_ascii=False,
            indent=2,
        ),
        "description": "电影级运镜与 AI 视频平台。支持托管复用 Chrome 已登录网页会话（自动打开/检测登录/挂载参考图/填入提示词），或填入 API Key 走异步任务提交+轮询。",
        "login_hint": "在 9222 专属浏览器中登录 Google/Higgsfield 账号，即与普通浏览器一样持久保持登录态。",
    },
    {
        "id": "liblib",
        "name": "Liblib AI 哩布哩布 (图像/工作流/视频)",
        "category": "image_video_platform",
        "api_kind": "image",
        "is_paid_api": True,
        "require_confirm": True,
        "builtin": True,
        "url": "https://www.liblib.tv/",
        "url_match": "liblib.tv",
        "mode": "hybrid",
        "http_method": "POST",
        "auth_type": "browser_session",
        "auth_header_name": "",
        "api_endpoint": "https://openapi.liblibai.cloud/api/generate/webui/text2img",
        "api_key": "",
        "cookie": "",
        "default_model": "liblib-flux-pro",
        "headers": {"Content-Type": "application/json"},
        "async_polling": True,
        "task_id_path": "data.generateUuid",
        "poll_url_template": "https://openapi.liblibai.cloud/api/generate/webui/status/{{task_id}}",
        "poll_method": "GET",
        "status_path": "data.generateStatus",
        "result_url_path": "data.images.0.imageUrl",
        "body_template": json.dumps(
            {
                "prompt": "{{prompt}}",
                "model": "{{model}}",
                "referenceImages": "{{images}}",
                "aspectRatio": "9:16",
            },
            ensure_ascii=False,
            indent=2,
        ),
        "description": "国产顶级生图/ComfyUI/视频平台（兼容 liblib.tv 与 liblib.art）。支持托管复用 9222 Chrome 已登录状态直接挂载参考图并填入提示词，或配置 Liblib OpenAPI 密钥异步轮询出图。",
        "login_hint": "在 9222 专属浏览器登录一次 Liblib 账号，后续工作台直接托管调用，无需重复登录。",
    },
]

PLATFORM_TEMPLATES: list[dict[str, Any]] = [
    {
        "template_id": "tpl_chat_openai",
        "api_kind": "chat",
        "is_paid_api": False,
        "require_confirm": False,
        "async_polling": False,
        "name": "聊天/推理大模型 API (OpenAI / DeepSeek / Claude / Moonshot 兼容)",
        "category": "llm_api",
        "connection_mode": "http_api",
        "http_method": "POST",
        "auth_type": "bearer",
        "api_endpoint": "https://api.openai.com/v1/chat/completions",
        "default_model": "deepseek-chat",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {
                "model": "{{model}}",
                "messages": [
                    {"role": "system", "content": "你是专业短剧分镜与视频提示词导演。"},
                    {"role": "user", "content": "{{prompt}}\n\n剧本上下文：{{script}}"},
                ],
                "temperature": 0.7,
            },
            ensure_ascii=False,
            indent=2,
        ),
        "notes": "支持任意粘贴 URL + API Key 的聊天/推理大模型网关，内置 {{prompt}} 与 {{script}} 变量。",
    },
    {
        "template_id": "tpl_video_seedance_kling_runway",
        "api_kind": "video",
        "is_paid_api": True,
        "require_confirm": True,
        "async_polling": True,
        "task_id_path": "data.task_id",
        "poll_url_template": "https://api.example.com/v1/videos/tasks/{{task_id}}",
        "poll_method": "GET",
        "status_path": "data.status",
        "result_url_path": "data.video_url",
        "name": "AI 视频生成异步 API (Seedance / Kling 可灵 / Runway / Higgsfield / MiniMax)",
        "category": "video_api",
        "connection_mode": "http_api",
        "http_method": "POST",
        "auth_type": "bearer",
        "api_endpoint": "https://api.example.com/v1/videos/generations",
        "default_model": "seedance-2.5",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {
                "model": "{{model}}",
                "prompt": "{{prompt}}",
                "images": "{{images}}",
                "script": "{{script}}",
                "aspect_ratio": "9:16",
                "duration": 10,
            },
            ensure_ascii=False,
            indent=2,
        ),
        "notes": "付费视频接口：内置 dry_run 载荷预览、confirm 扣费保护，以及提交→task_id→status_path/result_url_path 自动异步轮询。",
    },
    {
        "template_id": "tpl_image_gemini_liblib_mj_sd",
        "api_kind": "image",
        "is_paid_api": True,
        "require_confirm": True,
        "async_polling": True,
        "task_id_path": "data.task_id",
        "poll_url_template": "https://api.example.com/v1/images/tasks/{{task_id}}",
        "poll_method": "GET",
        "status_path": "data.status",
        "result_url_path": "data.images.0.url",
        "name": "AI 生图 API (Gemini Imagen / Liblib OpenAPI / Midjourney 代理 / SD WebUI)",
        "category": "image_api",
        "connection_mode": "http_api",
        "http_method": "POST",
        "auth_type": "bearer",
        "api_endpoint": "https://api.example.com/v1/images/generations",
        "default_model": "gemini-3-pro-image-preview",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {
                "model": "{{model}}",
                "prompt": "{{prompt}}",
                "reference_images": "{{images}}",
                "aspect_ratio": "9:16",
                "n": 1,
            },
            ensure_ascii=False,
            indent=2,
        ),
        "notes": "付费生图接口：支持同步直接返回图像 URL 或异步 task_id 轮询，默认单张 n=1 且带 confirm 扣费保护。",
    },
    {
        "template_id": "tpl_audio_tts_sfx",
        "api_kind": "audio",
        "is_paid_api": True,
        "require_confirm": True,
        "async_polling": False,
        "status_path": "status",
        "result_url_path": "data.audio_url",
        "name": "AI 配音 TTS / 音乐音效 API (ElevenLabs / FishAudio / MiniMax / Suno)",
        "category": "audio_api",
        "connection_mode": "http_api",
        "http_method": "POST",
        "auth_type": "bearer",
        "api_endpoint": "https://api.example.com/v1/audio/speech",
        "default_model": "speech-02-hd",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {
                "model": "{{model}}",
                "input": "{{prompt}}",
                "voice": "female_narrator",
            },
            ensure_ascii=False,
            indent=2,
        ),
        "notes": "支持角色台词配音、旁白与 BGM 生成接口，带 confirm 扣费确认保护。",
    },
    {
        "template_id": "tpl_custom_cookie_web",
        "api_kind": "custom",
        "is_paid_api": False,
        "require_confirm": False,
        "async_polling": False,
        "name": "任意自定义网站接口 / 登录态托管站点 (Cookie / Header / Webhook)",
        "category": "custom_website",
        "connection_mode": "hybrid",
        "http_method": "POST",
        "auth_type": "cookie",
        "web_url": "https://example.com/studio",
        "api_endpoint": "https://example.com/api/generate",
        "default_model": "web-default",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {"prompt": "{{prompt}}", "images": "{{images}}", "script": "{{script}}"},
            ensure_ascii=False,
            indent=2,
        ),
        "notes": "既可直接用 9222 托管浏览器或 Chrome 伴侣扩展复用网页登录态，也可粘贴 Cookie / Header 直调接口。",
    },
]

_VALID_AUTH_TYPES = ("browser_session", "bearer", "x_api_key", "cookie", "custom_header", "none")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_platform_templates(api_kind: str = "") -> list[dict[str, Any]]:
    kind = (api_kind or "").strip().lower()
    items = copy.deepcopy(PLATFORM_TEMPLATES)
    if kind and kind in VALID_API_KINDS:
        return [t for t in items if t.get("api_kind") == kind]
    return items


def get_platforms_path(platforms_file: Path | None = None) -> Path:
    if platforms_file is not None:
        return platforms_file
    env_override = os.environ.get("ZXX_PLATFORMS_FILE", "").strip()
    if env_override:
        return Path(env_override)
    return PLATFORMS_FILE


def _load_raw_platforms(platforms_file: Path | None = None) -> list[dict[str, Any]]:
    path = get_platforms_path(platforms_file)
    saved: list[dict[str, Any]] = []
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("platforms"), list):
                saved = raw["platforms"]
        except Exception:
            pass

    by_id: dict[str, dict[str, Any]] = {p["id"]: copy.deepcopy(p) for p in BUILTIN_PLATFORMS}
    for item in saved:
        pid = item.get("id")
        if not pid:
            continue
        if pid in by_id:
            merged = {**by_id[pid], **item, "builtin": True}
            by_id[pid] = merged
        else:
            by_id[pid] = item
    return list(by_id.values())


def _save_raw_platforms(platforms: list[dict[str, Any]], platforms_file: Path | None = None) -> None:
    path = get_platforms_path(platforms_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps({"platforms": platforms, "updated_at": _now_iso()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _mask_headers(headers: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in (headers or {}).items():
        ks = str(k)
        vs = str(v)
        if any(s in ks.lower() for s in ("authorization", "api-key", "apikey", "token", "cookie", "secret")):
            out[ks] = mask_secret(vs)
        else:
            out[ks] = vs
    return out


def _mask_platform(p: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(p)
    key = out.get("api_key") or ""
    cookie_val = out.get("cookie") or ""
    api_kind = str(out.get("api_kind") or "custom").lower()
    if api_kind not in VALID_API_KINDS:
        api_kind = "custom"
    out["api_kind"] = api_kind
    out["is_paid_api"] = bool(out.get("is_paid_api", api_kind in ("video", "image", "audio")))
    out["require_confirm"] = bool(out.get("require_confirm", False))
    out["async_polling"] = bool(out.get("async_polling", False))
    out["task_id_path"] = str(out.get("task_id_path") or "")
    out["poll_url_template"] = str(out.get("poll_url_template") or "")
    out["poll_method"] = str(out.get("poll_method") or "GET").upper()
    out["status_path"] = str(out.get("status_path") or "")
    out["result_url_path"] = str(out.get("result_url_path") or "")
    out["api_key_configured"] = bool(key.strip())
    out["cookie_configured"] = bool(cookie_val.strip())
    out["api_key"] = mask_secret(key)
    out["cookie"] = mask_secret(cookie_val) if cookie_val else ""
    out["headers"] = _mask_headers(out.get("headers"))
    out["web_url"] = out.get("url") or out.get("web_url") or ""
    out["notes"] = out.get("description") or out.get("notes") or ""
    out["connection_mode"] = out.get("mode") or out.get("connection_mode") or "hybrid"
    out["http_method"] = str(out.get("http_method") or "POST").upper()
    out["auth_type"] = out.get("auth_type") or "bearer"
    out["auth_header_name"] = out.get("auth_header_name") or ""
    return out


def list_platforms(masked: bool = True, platforms_file: Path | None = None) -> list[dict[str, Any]]:
    with _PLATFORM_LOCK:
        items = _load_raw_platforms(platforms_file)
        return [_mask_platform(p) for p in items] if masked else items


def get_platform_raw(platform_id: str, platforms_file: Path | None = None) -> dict[str, Any]:
    with _PLATFORM_LOCK:
        for p in _load_raw_platforms(platforms_file):
            if p["id"] == platform_id:
                return p
    raise FileNotFoundError(f"未找到平台连接器: {platform_id}")


def resolve_or_register_platform_by_url(
    target_url: str,
    name_hint: str = "",
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Match an existing platform by URL/domain (Xiaoice, Higgsfield, Liblib, etc.) or auto-register a custom site."""
    clean_url = (target_url or "").strip()
    if not clean_url:
        raise ValueError("目标网站 URL 不能为空")
    parsed = urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"无效的目标网站 URL: {clean_url}")

    host = (parsed.hostname or "").lower().replace("www.", "")
    with _PLATFORM_LOCK:
        platforms = _load_raw_platforms(platforms_file)
        if "xiaoice.com" in host:
            return next(p for p in platforms if p["id"] == "xiaoice")
        if "higgsfield.ai" in host:
            return next(p for p in platforms if p["id"] == "higgsfield")
        if "liblib.tv" in host or "liblib.art" in host:
            return next(p for p in platforms if p["id"] == "liblib")
        for p in platforms:
            pm = (p.get("url_match") or "").lower()
            pu = (p.get("url") or "").lower()
            if (pm and pm in host) or (pu and pu.rstrip("/") == clean_url.rstrip("/")):
                return p

    slug = re.sub(r"[^a-z0-9]+", "_", host).strip("_")[:24] or secrets.token_hex(4)
    pid = f"site_{slug}"
    created = upsert_platform(
        {
            "id": pid,
            "name": name_hint.strip() or f"{host} 托管工作台",
            "category": "custom_website",
            "mode": "managed_browser",
            "auth_type": "browser_session",
            "url": clean_url,
            "url_match": host,
            "description": f"由自动化 Skill 搭建器自动注册的目标网站 ({clean_url})，支持 9222 托管浏览器或 Chrome 扩展调用。",
        },
        platforms_file=platforms_file,
    )
    return get_platform_raw(created["id"], platforms_file=platforms_file)


def upsert_platform(data: dict[str, Any], platforms_file: Path | None = None) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    url = (data.get("url") or data.get("web_url") or "").strip()
    api_endpoint = (data.get("api_endpoint") or "").strip()
    if not name:
        raise ValueError("平台名称不能为空")
    if not url and not api_endpoint:
        raise ValueError("请至少填写网站入口 URL 或 API 接口地址")

    for u in (url, api_endpoint):
        if u:
            parsed = urlparse(u)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError(f"无效的 URL 地址: {u}")

    with _PLATFORM_LOCK:
        platforms = _load_raw_platforms(platforms_file)
        pid = (data.get("id") or "").strip() or f"plat_{secrets.token_hex(5)}"
        existing = next((p for p in platforms if p["id"] == pid), None)

        raw_key = data.get("api_key")
        if existing and (raw_key is None or _is_masked_secret(str(raw_key))):
            effective_key = existing.get("api_key", "") if raw_key is not None else existing.get("api_key", "")
        else:
            effective_key = (str(raw_key) if raw_key is not None else "").strip()

        raw_cookie = data.get("cookie")
        if existing and (raw_cookie is None or _is_masked_secret(str(raw_cookie))):
            effective_cookie = existing.get("cookie", "")
        else:
            effective_cookie = (str(raw_cookie) if raw_cookie is not None else "").strip()

        url_match = (data.get("url_match") or "").strip()
        if not url_match and url:
            url_match = (urlparse(url).hostname or "").replace("www.", "")

        raw_headers = data.get("headers")
        if isinstance(raw_headers, str) and raw_headers.strip():
            try:
                parsed_h = json.loads(raw_headers)
                if not isinstance(parsed_h, dict):
                    raise ValueError("Headers 必须是 JSON 对象")
                headers = {str(k): str(v) for k, v in parsed_h.items()}
            except json.JSONDecodeError as exc:
                raise ValueError("自定义 Headers 必须是合法 JSON 对象，例如 {\"X-Custom\": \"value\"}") from exc
        elif isinstance(raw_headers, dict):
            headers = {str(k): str(v) for k, v in raw_headers.items()}
        elif existing and raw_headers is None:
            headers = dict(existing.get("headers") or {})
        else:
            headers = {}

        # Preserve masked header secrets when re-saving existing platform
        if existing and existing.get("headers"):
            for hk, hv in list(headers.items()):
                if _is_masked_secret(hv) and hk in existing["headers"]:
                    headers[hk] = existing["headers"][hk]

        raw_method = str(
            data.get("http_method")
            or data.get("method")
            or (existing.get("http_method") if existing else "POST")
            or "POST"
        ).strip().upper()
        if raw_method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError(f"不支持的 HTTP 方法: {raw_method}")

        raw_mode = data.get("mode") or data.get("connection_mode") or (existing.get("mode") if existing else "hybrid")
        mode_map = {
            "api": "http_api",
            "http_api": "http_api",
            "managed_browser": "managed_browser",
            "browser": "managed_browser",
            "hybrid": "hybrid",
        }
        raw_auth = str(data.get("auth_type") or (existing.get("auth_type") if existing else "bearer")).strip().lower()
        auth_type = raw_auth if raw_auth in _VALID_AUTH_TYPES else "bearer"

        body_tpl = data.get("body_template")
        if body_tpl is None and existing:
            effective_body_tpl = str(existing.get("body_template") or "")
        else:
            effective_body_tpl = str(body_tpl or "")

        raw_api_kind = str(
            data.get("api_kind")
            or (existing.get("api_kind") if existing else "custom")
            or "custom"
        ).strip().lower()
        api_kind = raw_api_kind if raw_api_kind in VALID_API_KINDS else "custom"
        explicit_api_kind_passed = "api_kind" in data

        if "is_paid_api" in data:
            is_paid_api = bool(data["is_paid_api"])
        elif existing and "is_paid_api" in existing:
            is_paid_api = bool(existing["is_paid_api"])
        else:
            is_paid_api = api_kind in ("video", "image", "audio")

        if "require_confirm" in data:
            require_confirm = bool(data["require_confirm"])
        elif existing and "require_confirm" in existing:
            require_confirm = bool(existing["require_confirm"])
        elif explicit_api_kind_passed and api_kind in ("video", "image", "audio"):
            require_confirm = True
        else:
            require_confirm = False

        record = {
            "id": pid,
            "name": name,
            "category": (data.get("category") or (existing.get("category") if existing else f"{api_kind}_api") or "custom_api").strip(),
            "api_kind": api_kind,
            "is_paid_api": is_paid_api,
            "require_confirm": require_confirm,
            "builtin": bool(existing.get("builtin")) if existing else False,
            "url": url,
            "url_match": url_match,
            "mode": mode_map.get(str(raw_mode), "hybrid"),
            "http_method": raw_method,
            "auth_type": auth_type,
            "auth_header_name": str(data.get("auth_header_name") or (existing.get("auth_header_name") if existing else "") or "").strip(),
            "api_endpoint": api_endpoint,
            "api_key": effective_key,
            "cookie": effective_cookie,
            "default_model": (data.get("default_model") if data.get("default_model") is not None else (existing.get("default_model") if existing else "") or "").strip(),
            "headers": headers,
            "body_template": effective_body_tpl,
            "async_polling": bool(data["async_polling"]) if "async_polling" in data else bool(existing.get("async_polling") if existing else False),
            "task_id_path": str(data.get("task_id_path") if data.get("task_id_path") is not None else (existing.get("task_id_path") if existing else "") or "").strip(),
            "poll_url_template": str(data.get("poll_url_template") if data.get("poll_url_template") is not None else (existing.get("poll_url_template") if existing else "") or "").strip(),
            "poll_method": str(data.get("poll_method") or (existing.get("poll_method") if existing else "GET") or "GET").strip().upper(),
            "status_path": str(data.get("status_path") if data.get("status_path") is not None else (existing.get("status_path") if existing else "") or "").strip(),
            "result_url_path": str(data.get("result_url_path") if data.get("result_url_path") is not None else (existing.get("result_url_path") if existing else "") or "").strip(),
            "description": (data.get("description") or data.get("notes") or (existing.get("description") if existing else "") or "").strip(),
            "login_hint": (data.get("login_hint") or (existing.get("login_hint") if existing else "") or "").strip(),
            "updated_at": _now_iso(),
        }
        platforms = [p for p in platforms if p["id"] != pid]
        platforms.append(record)
        _save_raw_platforms(platforms, platforms_file)
        return _mask_platform(record)


def delete_platform(platform_id: str, platforms_file: Path | None = None) -> dict[str, Any]:
    with _PLATFORM_LOCK:
        platforms = _load_raw_platforms(platforms_file)
        target = next((p for p in platforms if p["id"] == platform_id), None)
        if not target:
            raise FileNotFoundError(f"未找到平台连接器: {platform_id}")
        if target.get("builtin"):
            raise ValueError("内置核心平台（小冰 / Higgsfield / Liblib）不可删除，可直接编辑其配置")
        platforms = [p for p in platforms if p["id"] != platform_id]
        _save_raw_platforms(platforms, platforms_file)
        return {"ok": True, "deleted": platform_id}


def _platform_url_matchers(plat: dict[str, Any]) -> list[str]:
    pid = plat.get("id") or ""
    if pid == "liblib":
        return ["liblib.tv", "liblib.art"]
    if pid == "xiaoice":
        return ["aigc-api-tool.xiaoice.com", "xiaoice.com"]
    if pid == "higgsfield":
        return ["higgsfield.ai"]
    m = (plat.get("url_match") or urlparse(plat.get("url") or "").hostname or "").lower().replace("www.", "")
    return [m] if m else []


def _find_extension_synced_tab(matchers: list[str]) -> dict[str, Any] | None:
    tabs_map = _EXTENSION_BRIDGE_STATE.get("synced_tabs") or {}
    for tab in tabs_map.values():
        u = str(tab.get("url") or "").lower()
        if any(m and m in u for m in matchers):
            return tab
    last_tab = _EXTENSION_BRIDGE_STATE.get("last_tab")
    if isinstance(last_tab, dict):
        u = str(last_tab.get("url") or "").lower()
        if any(m and m in u for m in matchers):
            return last_tab
    return None


async def open_platform_in_managed_chrome(
    platform_id: str,
    background: bool = False,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Open or focus the platform in Studio's persistent 9222 Chrome profile (reuses real browser login)."""
    plat = get_platform_raw(platform_id, platforms_file=platforms_file)
    target_url = (plat.get("url") or plat.get("api_endpoint") or "").strip()
    if not target_url:
        raise ValueError("该平台未配置网页入口 URL")

    matchers = _platform_url_matchers(plat)
    cdp = await check_cdp_status()
    if cdp.get("connected"):
        existing_tab = next(
            (
                t for t in cdp.get("tabs") or []
                if any(m and m in (t.get("url") or "").lower() for m in matchers)
            ),
            None,
        )
        if existing_tab:
            if not background:
                await bring_tab_to_front(
                    existing_tab.get("ws_url"),
                    tab_id=existing_tab.get("id"),
                    browser_ws_url=existing_tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
                )
            return {
                "ok": True,
                "action": "focused_existing_tab",
                "background": background,
                "platform_id": platform_id,
                "tab_id": existing_tab.get("id"),
                "url": existing_tab.get("url"),
                "title": existing_tab.get("title"),
                "message": f"已复用 9222 专属 Chrome 中已打开的「{plat['name']}」标签页（保留原登录态）",
            }
        if cdp.get("browser_ws_url"):
            tid = await create_cdp_tab(target_url, cdp["browser_ws_url"], background=background)
            return {
                "ok": True,
                "action": "opened_new_tab",
                "background": background,
                "platform_id": platform_id,
                "tab_id": tid,
                "url": target_url,
                "message": f"已在 9222 专属 Chrome 打开「{plat['name']}」，首次登录一次后即可持久托管调用",
            }

    # If Chrome Extension Bridge is actively connected, also queue open_tab or launch 9222 Chrome
    res = await launch_studio_chrome(urls=[target_url], port=9222)
    return {
        "ok": bool(res.get("ok", True)),
        "action": "launched_studio_chrome",
        "background": background,
        "platform_id": platform_id,
        "url": target_url,
        "chrome_launch": res,
        "message": f"已启动 9222 专属托管 Chrome 并打开「{plat['name']}」（登录态自动持久保存）",
    }


async def inspect_platform_managed_tab(
    platform_id: str,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Read-only check of whether the platform is open, logged in, and has prompt/file inputs in Chrome."""
    plat = get_platform_raw(platform_id, platforms_file=platforms_file)
    matchers = _platform_url_matchers(plat)
    ext_tab = _find_extension_synced_tab(matchers)
    cdp = await check_cdp_status()

    if not cdp.get("connected"):
        if ext_tab:
            logged_in = not bool(ext_tab.get("likely_needs_login", False))
            has_prompt = bool(ext_tab.get("has_prompt_box", True))
            return {
                "connected": True,
                "via": "chrome_extension",
                "tab_found": True,
                "logged_in": logged_in,
                "extension_synced": True,
                "platform_id": platform_id,
                "tab_title": ext_tab.get("title"),
                "tab_url": ext_tab.get("url"),
                "info": {
                    "url": ext_tab.get("url"),
                    "title": ext_tab.get("title"),
                    "has_prompt_box": has_prompt,
                    "prompt_input_count": ext_tab.get("prompt_input_count", 1),
                    "supports_image_upload": bool(ext_tab.get("supports_image_upload", False)),
                    "likely_needs_login": not logged_in,
                },
                "ready_for_fill": logged_in and has_prompt,
                "message": f"已通过 Chrome 伴侣扩展连接日常浏览器中的「{plat['name']}」标签页（已登录）",
            }
        return {
            "connected": False,
            "via": "none",
            "tab_found": False,
            "logged_in": False,
            "extension_synced": False,
            "platform_id": platform_id,
            "info": None,
            "ready_for_fill": False,
            "message": "9222 专属托管 Chrome 尚未启动（且未检测到 Chrome 扩展连接），点击「托管打开登录页」即可自动启动并复用登录态。",
        }

    tab = next(
        (
            t for t in cdp.get("tabs") or []
            if any(m and m in (t.get("url") or "").lower() for m in matchers)
        ),
        None,
    )
    if not tab or not tab.get("ws_url"):
        return {
            "connected": True,
            "via": "cdp_9222",
            "tab_found": False,
            "logged_in": False,
            "extension_synced": ext_tab is not None,
            "platform_id": platform_id,
            "info": None,
            "ready_for_fill": False,
            "message": f"9222 浏览器已在线，但尚未打开「{plat['name']}」标签页。",
        }

    info = await evaluate_in_tab(
        tab["ws_url"],
        SITE_LOGIN_INSPECT_JS,
        browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    info_dict = info if isinstance(info, dict) else {}
    logged_in = bool(info_dict.get("logged_in")) and not bool(info_dict.get("likely_needs_login"))
    has_prompt = bool(info_dict.get("has_prompt_box") or info_dict.get("prompt_input_count", 0) > 0)
    return {
        "connected": True,
        "via": "cdp_9222",
        "tab_found": True,
        "logged_in": logged_in,
        "extension_synced": ext_tab is not None,
        "platform_id": platform_id,
        "tab_title": tab.get("title"),
        "tab_url": tab.get("url"),
        "info": info_dict,
        "ready_for_fill": logged_in and has_prompt,
        "message": (
            f"「{plat['name']}」已在线并登录，检测到 {info_dict.get('prompt_input_count', 0)} 个可用输入框"
            if logged_in
            else f"「{plat['name']}」当前处于待登录界面，请先在 9222 浏览器完成一次登录"
        ),
    }


async def stage_platform_browser_images(
    platform_id: str,
    image_paths: list[str],
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Stage local reference asset images into the platform's open tab (via CDP 9222 or Chrome Extension)."""
    plat = get_platform_raw(platform_id, platforms_file=platforms_file)
    matchers = _platform_url_matchers(plat)
    cdp = await check_cdp_status()
    if cdp.get("connected"):
        tab = next(
            (
                t for t in cdp.get("tabs") or []
                if any(m and m in (t.get("url") or "").lower() for m in matchers)
            ),
            None,
        )
        if tab and (tab.get("ws_url") or tab.get("id")):
            staged = await stage_images_in_tab(
                tab.get("ws_url"),
                image_paths,
                browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
                target_id=tab.get("id"),
            )
            return {"platform_id": platform_id, "via": "cdp_9222", **staged}

    if _EXTENSION_BRIDGE_STATE.get("connected"):
        cmd = queue_extension_command(
            "stage_images",
            {"platform_id": platform_id, "image_paths": image_paths},
        )
        return {
            "ok": True,
            "platform_id": platform_id,
            "via": "chrome_extension",
            "staged_count": len(image_paths),
            "command": cmd,
            "message": f"已通过 Chrome 扩展队列推送 {len(image_paths)} 张参考图挂载指令",
        }

    return {
        "ok": False,
        "platform_id": platform_id,
        "staged_count": 0,
        "message": f"未找到已打开的「{plat['name']}」托管标签页，跳过参考图挂载",
    }


async def fill_platform_browser_prompt(
    platform_id: str,
    prompt_text: str,
    images: list[str] | None = None,
    confirm_submit: bool = False,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Safely inject prompt text (and optional reference images) into the logged-in platform tab.

    GUARDRAIL: NEVER clicks paid submit unless confirm_submit is explicitly True!
    """
    if not (prompt_text or "").strip():
        raise ValueError("待填入的提示词不能为空")
    plat = get_platform_raw(platform_id, platforms_file=platforms_file)
    matchers = _platform_url_matchers(plat)
    cdp = await check_cdp_status()

    if not cdp.get("connected"):
        if _EXTENSION_BRIDGE_STATE.get("connected"):
            cmd = queue_extension_command(
                "fill_prompt",
                {
                    "platform_id": platform_id,
                    "prompt": prompt_text,
                    "images": images or [],
                    "confirm_submit": bool(confirm_submit),
                },
            )
            return {
                "ok": True,
                "via": "chrome_extension",
                "platform_id": platform_id,
                "command": cmd,
                "submitted": False,
                "message": f"已通过 Chrome 伴侣扩展推送提示词到「{plat['name']}」（安全草稿模式，未自动扣费提交）",
            }
        raise RuntimeError("9222 专属托管 Chrome 未启动，请先点击「托管打开网页」并登录（或启用 Chrome 伴侣扩展）")

    tab = next(
        (
            t for t in cdp.get("tabs") or []
            if any(m and m in (t.get("url") or "").lower() for m in matchers)
        ),
        None,
    )
    if not tab or not tab.get("ws_url"):
        raise RuntimeError(f"未在 9222 浏览器中找到「{plat['name']}」标签页，请先点击「托管打开网页」")

    image_stage_result = None
    if images:
        image_stage_result = await stage_images_in_tab(
            tab.get("ws_url"),
            images,
            browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
            target_id=tab.get("id"),
        )

    prompt_json = json.dumps(prompt_text, ensure_ascii=False)
    allow_submit_js = "true" if confirm_submit else "false"
    fill_js = f"""
    (() => {{
      const txt = {prompt_json};
      const allowSubmit = {allow_submit_js};
      function collectEditable(root, acc) {{
        if (!root || !root.querySelectorAll) return;
        for (const el of root.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"], rich-textarea div[contenteditable="true"]')) {{
          const r = el.getBoundingClientRect();
          if (r.width > 90 && r.height > 20 && !el.disabled && !el.readOnly) acc.push(el);
        }}
        for (const host of root.querySelectorAll('*')) {{
          if (host.shadowRoot) collectEditable(host.shadowRoot, acc);
        }}
      }}
      const candidates = [];
      collectEditable(document, candidates);
      // Prefer inputs with prompt/describe/正向提示词 placeholders, then largest area
      candidates.sort((a, b) => {{
        const pa = ((a.getAttribute('placeholder') || a.getAttribute('aria-label') || '')).toLowerCase();
        const pb = ((b.getAttribute('placeholder') || b.getAttribute('aria-label') || '')).toLowerCase();
        const scoreA = /prompt|describe|motion|提示词|描述|输入/.test(pa) ? 100000 : 0;
        const scoreB = /prompt|describe|motion|提示词|描述|输入/.test(pb) ? 100000 : 0;
        const areaA = a.getBoundingClientRect().width * a.getBoundingClientRect().height;
        const areaB = b.getBoundingClientRect().width * b.getBoundingClientRect().height;
        return (scoreB + areaB) - (scoreA + areaA);
      }});
      const target = candidates[0];
      if (!target) {{
        return {{ filled: false, submitted: false, reason: '未检测到可见提示词输入框（请确认已登录并进入创作页）' }};
      }}
      target.focus();
      if (target.tagName === 'TEXTAREA' || target.tagName === 'INPUT') {{
        const proto = target.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
        if (setter) setter.call(target, txt);
        else target.value = txt;
        target.dispatchEvent(new Event('input', {{ bubbles: true }}));
        target.dispatchEvent(new Event('change', {{ bubbles: true }}));
      }} else {{
        try {{
          document.execCommand('selectAll', false, null);
          const inserted = document.execCommand('insertText', false, txt);
          if (!inserted) {{
            target.innerText = txt;
            target.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: txt }}));
          }}
        }} catch (_) {{
          target.innerText = txt;
          target.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: txt }}));
        }}
      }}
      let clickedSubmit = false;
      if (allowSubmit) {{
        const btn = [...document.querySelectorAll('button, [role="button"]')].find(b => {{
          const t = (b.innerText || b.getAttribute('aria-label') || '').trim();
          return /^(generate|create|立即生成|开始生成|生成|提交)$/i.test(t);
        }});
        if (btn && !btn.disabled) {{
          btn.click();
          clickedSubmit = true;
        }}
      }}
      return {{
        filled: true,
        submitted: clickedSubmit,
        tag: target.tagName,
        placeholder: target.getAttribute('placeholder') || target.getAttribute('aria-label') || '',
        chars: txt.length
      }};
    }})()
    """
    res = await evaluate_in_tab(
        tab["ws_url"],
        fill_js,
        user_gesture=True,
        bring_to_front=True,
        browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    filled = bool(isinstance(res, dict) and res.get("filled"))
    submitted = bool(isinstance(res, dict) and res.get("submitted"))
    return {
        "ok": filled,
        "via": "cdp_9222",
        "platform_id": platform_id,
        "tab_url": tab.get("url"),
        "submitted": submitted,
        "confirm_submit": bool(confirm_submit),
        "image_staging": image_stage_result,
        "detail": res,
        "message": (
            f"已填入「{plat['name']}」并按您的显式确认触发提交"
            if (filled and submitted)
            else (
                f"已将提示词安全填入「{plat['name']}」输入框（未自动点击扣费提交，请在浏览器确认后生成）"
                if filled
                else f"填入未命中：{(res or {}).get('reason', '请先打开该平台的生成页面')}"
            )
        ),
    }


def _render_body_template(
    raw_tpl: str,
    vars_map: dict[str, Any],
    default_payload: dict[str, Any],
) -> Any:
    """Render a JSON body template supporting {{prompt}}, {{images}}, {{script}}, {{model}}, and arbitrary {{var}}."""
    if not raw_tpl:
        return default_payload

    rendered = raw_tpl
    for k, val in vars_map.items():
        token = "{{" + str(k) + "}}"
        quoted_token = '"' + token + '"'
        if isinstance(val, (list, dict, bool, int, float)) or val is None:
            json_literal = json.dumps(val, ensure_ascii=False)
            if quoted_token in rendered:
                rendered = rendered.replace(quoted_token, json_literal)
            if token in rendered:
                rendered = rendered.replace(token, json_literal)
        else:
            str_val = str(val)
            escaped_inner = json.dumps(str_val, ensure_ascii=False)[1:-1]
            rendered = rendered.replace(token, escaped_inner)

    try:
        return json.loads(rendered)
    except json.JSONDecodeError:
        return default_payload


def _extract_response_preview_text(resp_json: Any, resp_text: str) -> str:
    """Extract human-readable text or task receipt from LLM/Video/Custom API JSON responses."""
    if isinstance(resp_json, dict):
        # OpenAI-compatible chat/completions
        choices = resp_json.get("choices")
        if isinstance(choices, list) and choices:
            c0 = choices[0] if isinstance(choices[0], dict) else {}
            msg = c0.get("message") if isinstance(c0.get("message"), dict) else {}
            if msg.get("content"):
                return str(msg["content"])
            if c0.get("text"):
                return str(c0["text"])
        # Gemini generateContent
        cands = resp_json.get("candidates")
        if isinstance(cands, list) and cands:
            parts = (((cands[0] or {}).get("content") or {}).get("parts")) or []
            if parts and isinstance(parts[0], dict) and parts[0].get("text"):
                return str(parts[0]["text"])
        # Anthropic /v1/messages
        content_arr = resp_json.get("content")
        if isinstance(content_arr, list) and content_arr and isinstance(content_arr[0], dict) and content_arr[0].get("text"):
            return str(content_arr[0]["text"])
        # Video/Image generation task receipts
        for key in ("output_text", "text", "result", "task_id", "id", "job_id", "video_url", "image_url", "url"):
            if key in resp_json and resp_json[key]:
                val = resp_json[key]
                return json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
    return (resp_text or "")[:1000]


def _extract_json_path(obj: Any, dot_path: str) -> Any:
    """Traverse a dot-separated JSON path such as 'data.images.0.url'."""
    if obj is None or not dot_path:
        return None
    cur: Any = obj
    for part in [p for p in dot_path.strip().split(".") if p]:
        if isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
            else:
                return None
        elif isinstance(cur, list):
            if part.isdigit():
                idx = int(part)
                if 0 <= idx < len(cur):
                    cur = cur[idx]
                else:
                    return None
            else:
                return None
        else:
            return None
    return cur


def _auto_detect_task_id(resp_json: Any, task_id_path: str = "") -> str:
    if task_id_path:
        val = _extract_json_path(resp_json, task_id_path)
        if val is not None and str(val).strip():
            return str(val).strip()
    if isinstance(resp_json, dict):
        for candidate in ("WFId", "task_id", "taskId", "generateUuid", "job_id", "id", "data.task_id", "data.id", "data.generateUuid"):
            val = _extract_json_path(resp_json, candidate)
            if val is not None and isinstance(val, (str, int)) and str(val).strip():
                return str(val).strip()
    return ""


def _auto_detect_status_and_result(resp_json: Any, status_path: str = "", result_url_path: str = "") -> tuple[str, Any]:
    raw_status = _extract_json_path(resp_json, status_path) if status_path else None
    if raw_status is None and isinstance(resp_json, dict):
        for sp in ("status", "state", "task_status", "data.status", "data.task_status", "data.generateStatus"):
            v = _extract_json_path(resp_json, sp)
            if v is not None and isinstance(v, (str, int)):
                raw_status = v
                break
    status_str = str(raw_status).strip().lower() if raw_status is not None else "unknown"

    result_val = _extract_json_path(resp_json, result_url_path) if result_url_path else None
    if result_val is None and isinstance(resp_json, dict):
        for rp in (
            "video_url",
            "image_url",
            "audio_url",
            "url",
            "output.url",
            "output.video_url",
            "data.video_url",
            "data.image_url",
            "data.images.0.url",
            "data.images.0.imageUrl",
            "content.video_url",
        ):
            v = _extract_json_path(resp_json, rp)
            if v:
                result_val = v
                break
    return status_str, result_val


async def _execute_platform_http_call(
    plat: dict[str, Any],
    *,
    prompt: str = "",
    model_override: str = "",
    extra_vars: dict[str, Any] | None = None,
    variables: dict[str, Any] | None = None,
    images: list[Any] | None = None,
    script: str = "",
    dry_run: bool = False,
    confirm_paid: bool | None = None,
    wait_for_async: bool = False,
    poll_max_attempts: int = 5,
    poll_interval_seconds: float = 2.0,
) -> dict[str, Any]:
    endpoint = (plat.get("api_endpoint") or "").strip()
    if not endpoint:
        raise ValueError(f"平台「{plat.get('name') or plat.get('id')}」未配置 HTTP API 接口地址（请改用托管浏览器调用或先填写 API Endpoint）")

    api_kind = str(plat.get("api_kind") or "custom").lower()
    is_paid_api = bool(plat.get("is_paid_api", api_kind in ("video", "image", "audio")))
    require_confirm = bool(plat.get("require_confirm", False))

    headers = {str(k): str(v) for k, v in (plat.get("headers") or {}).items()}
    headers.setdefault("Content-Type", "application/json")
    api_key = (plat.get("api_key") or "").strip()
    cookie_val = (plat.get("cookie") or "").strip()
    auth_type = (plat.get("auth_type") or "bearer").strip().lower()
    auth_header_name = (plat.get("auth_header_name") or "").strip()

    if api_key:
        if auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        elif auth_type == "x_api_key":
            headers["x-api-key"] = api_key
        elif auth_type == "cookie":
            headers["Cookie"] = api_key
        elif auth_type == "custom_header":
            headers[auth_header_name or "Authorization"] = api_key
    if cookie_val and "Cookie" not in headers:
        headers["Cookie"] = cookie_val

    merged_extra = {**(extra_vars or {}), **(variables or {})}
    effective_model = (model_override or plat.get("default_model") or "").strip()
    effective_images = images if images is not None else merged_extra.get("images", [])
    effective_script = script if script else str(merged_extra.get("script") or "")

    vars_map: dict[str, Any] = {
        **merged_extra,
        "prompt": prompt,
        "model": effective_model,
        "images": effective_images if isinstance(effective_images, list) else [effective_images],
        "script": effective_script,
    }

    rendered_endpoint = endpoint
    for k, v in vars_map.items():
        placeholder = "{{" + str(k) + "}}"
        if placeholder in rendered_endpoint and not isinstance(v, (list, dict)):
            rendered_endpoint = rendered_endpoint.replace(placeholder, quote(str(v), safe=""))

    method = str(plat.get("http_method") or "POST").strip().upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        method = "POST"

    default_payload: dict[str, Any] = {"model": effective_model, "prompt": prompt}
    if effective_images:
        default_payload["images"] = effective_images
    if effective_script:
        default_payload["script"] = effective_script
    for k, v in merged_extra.items():
        if k not in default_payload:
            default_payload[k] = v

    raw_tpl = (plat.get("body_template") or "").strip()
    payload: Any = None
    if method in ("POST", "PUT", "PATCH"):
        payload = _render_body_template(raw_tpl, vars_map, default_payload)

    request_preview = {
        "method": method,
        "url": rendered_endpoint,
        "endpoint": rendered_endpoint,
        "api_kind": api_kind,
        "is_paid_api": is_paid_api,
        "headers": _mask_headers(headers),
        "body": payload,
        "payload": payload,
        "body_text": json.dumps(payload, ensure_ascii=False, indent=2) if payload is not None else "",
    }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "api_kind": api_kind,
            "is_paid_api": is_paid_api,
            "platform_id": plat.get("id", "inline"),
            "platform_name": plat.get("name", "Inline API"),
            "http_method": method,
            "endpoint": rendered_endpoint,
            "http_status": 200,
            "status_code": 200,
            "latency_ms": 0,
            "request_preview": request_preview,
            "extracted_text": "[Dry-Run 预览] 未发送真实外部请求，请求体渲染校验通过。",
            "response": {"dry_run": True, "rendered_payload": payload},
            "response_json": {"dry_run": True, "rendered_payload": payload},
            "response_text": json.dumps({"dry_run": True, "rendered_payload": payload}, ensure_ascii=False),
        }

    # Paid generation API confirmation guardrail
    if (confirm_paid is False and is_paid_api) or (require_confirm and confirm_paid is not True):
        return {
            "ok": False,
            "dry_run": False,
            "requires_confirmation": True,
            "blocked_by_paid_guard": True,
            "api_kind": api_kind,
            "is_paid_api": is_paid_api,
            "platform_id": plat.get("id", "inline"),
            "platform_name": plat.get("name", "Paid API"),
            "http_method": method,
            "endpoint": rendered_endpoint,
            "http_status": 428,
            "status_code": 428,
            "latency_ms": 0,
            "request_preview": request_preview,
            "extracted_text": "已拦截未确认的付费 API 请求：请先确认预览载荷，并传入 confirm_paid=True 后再提交。",
            "message": f"付费接口保护生效（「{plat.get('name')}」类型为 {api_kind}）：已生成请求预览，需显式确认 (confirm=True) 才会发起真实扣费调用。",
        }

    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
        if method == "POST":
            resp = await client.post(rendered_endpoint, headers=headers, json=payload)
        elif method in ("PUT", "PATCH"):
            resp = await client.request(method, rendered_endpoint, headers=headers, json=payload)
        else:
            req_headers = dict(headers)
            req_headers.pop("Content-Type", None)
            resp = await client.request(method, rendered_endpoint, headers=req_headers)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        resp_json: Any = None
        try:
            resp_json = resp.json()
            resp_body: Any = resp_json
        except Exception:
            resp_body = resp.text[:4000]

    extracted_text = _extract_response_preview_text(resp_json, resp.text)
    task_id = _auto_detect_task_id(resp_json, str(plat.get("task_id_path") or ""))
    status_str, result_url = _auto_detect_status_and_result(
        resp_json,
        str(plat.get("status_path") or ""),
        str(plat.get("result_url_path") or ""),
    )
    async_task_record: dict[str, Any] | None = None
    if task_id and (plat.get("async_polling") or plat.get("poll_url_template")):
        async_task_record = {
            "task_id": task_id,
            "platform_id": plat.get("id", "inline"),
            "platform_name": plat.get("name", "Custom API"),
            "api_kind": api_kind,
            "status": status_str if status_str != "unknown" else "submitted",
            "result_url": result_url,
            "poll_url_template": plat.get("poll_url_template") or "",
            "submitted_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        _ASYNC_TASK_REGISTRY[task_id] = async_task_record
        if wait_for_async and plat.get("poll_url_template") and plat.get("id"):
            poll_res = await poll_platform_async_task(
                plat["id"],
                task_id,
                max_attempts=poll_max_attempts,
                interval_seconds=poll_interval_seconds,
                _plat_override=plat,
            )
            async_task_record = poll_res.get("task") or async_task_record
            if poll_res.get("result_url"):
                result_url = poll_res["result_url"]

    return {
        "ok": resp.status_code < 400,
        "dry_run": False,
        "api_kind": api_kind,
        "is_paid_api": is_paid_api,
        "platform_id": plat.get("id", "inline"),
        "platform_name": plat.get("name", "Custom API"),
        "http_method": method,
        "endpoint": rendered_endpoint,
        "http_status": resp.status_code,
        "status_code": resp.status_code,
        "latency_ms": latency_ms,
        "task_id": task_id or None,
        "task_status": async_task_record["status"] if async_task_record else status_str,
        "result_url": result_url,
        "async_task": async_task_record,
        "request_preview": request_preview,
        "extracted_text": extracted_text,
        "response_preview": extracted_text[:600],
        "response": resp_body,
        "response_json": resp_json,
        "response_text": resp.text[:4000],
    }


async def poll_platform_async_task(
    platform_id: str = "",
    task_id: str = "",
    max_attempts: int = 1,
    interval_seconds: float = 2.0,
    status_url: str = "",
    inline_config: dict[str, Any] | None = None,
    platforms_file: Path | None = None,
    _plat_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Poll an asynchronous video/image/audio API task via poll_url_template + status_path + result_url_path."""
    clean_tid = (task_id or "").strip()
    if not clean_tid:
        raise ValueError("task_id 不能为空")
    if _plat_override:
        plat = _plat_override
    elif inline_config and isinstance(inline_config, dict):
        plat = copy.deepcopy(inline_config)
    elif platform_id:
        plat = get_platform_raw(platform_id, platforms_file=platforms_file)
    else:
        raise ValueError("请提供 platform_id 或 inline_config")

    poll_tpl = (status_url or plat.get("poll_url_template") or plat.get("status_endpoint") or "").strip()
    if not poll_tpl:
        base_ep = (plat.get("api_endpoint") or "").rstrip("/")
        if not base_ep:
            raise ValueError(f"平台「{plat.get('name')}」未配置异步轮询地址 poll_url_template")
        poll_tpl = f"{base_ep}/{quote(clean_tid, safe='')}"
    else:
        poll_tpl = poll_tpl.replace("{{task_id}}", quote(clean_tid, safe=""))

    headers = {str(k): str(v) for k, v in (plat.get("headers") or {}).items()}
    api_key = (plat.get("api_key") or "").strip()
    cookie_val = (plat.get("cookie") or "").strip()
    auth_type = (plat.get("auth_type") or "bearer").strip().lower()
    auth_header_name = (plat.get("auth_header_name") or "").strip()
    if api_key:
        if auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        elif auth_type == "x_api_key":
            headers["x-api-key"] = api_key
        elif auth_type == "cookie":
            headers["Cookie"] = api_key
        elif auth_type == "custom_header":
            headers[auth_header_name or "Authorization"] = api_key
    if cookie_val and "Cookie" not in headers:
        headers["Cookie"] = cookie_val

    poll_method = str(plat.get("poll_method") or "GET").upper()
    if poll_method == "GET":
        headers.pop("Content-Type", None)

    done_states = {"succeeded", "completed", "success", "ready", "done", "finished", "2"}
    fail_states = {"failed", "error", "cancelled", "canceled", "rejected", "3", "-1"}

    attempts = max(1, min(int(max_attempts), 30))
    last_json: Any = None
    last_text = ""
    http_code = 0
    status_str = "polling"
    result_url: Any = None

    async with httpx.AsyncClient(timeout=25.0, trust_env=False) as client:
        for idx in range(attempts):
            if poll_method == "POST":
                resp = await client.post(poll_tpl, headers=headers, json={"task_id": clean_tid})
            else:
                resp = await client.request(poll_method, poll_tpl, headers=headers)
            http_code = resp.status_code
            last_text = resp.text[:4000]
            try:
                last_json = resp.json()
            except Exception:
                last_json = None

            status_str, result_url = _auto_detect_status_and_result(
                last_json,
                str(plat.get("status_path") or ""),
                str(plat.get("result_url_path") or ""),
            )
            if status_str in done_states or status_str in fail_states or result_url:
                break
            if idx + 1 < attempts:
                await asyncio.sleep(max(0.2, float(interval_seconds)))

    is_terminal_ok = status_str in done_states or bool(result_url)
    is_failed = status_str in fail_states
    existing_rec = _ASYNC_TASK_REGISTRY.get(clean_tid) or {
        "task_id": clean_tid,
        "platform_id": plat.get("id", platform_id),
        "platform_name": plat.get("name", platform_id),
        "api_kind": plat.get("api_kind", "custom"),
        "submitted_at": _now_iso(),
    }
    updated_rec = {
        **existing_rec,
        "status": "succeeded" if is_terminal_ok and status_str == "unknown" else status_str,
        "completed": is_terminal_ok,
        "failed": is_failed,
        "result_url": result_url,
        "poll_url": poll_tpl,
        "http_status": http_code,
        "updated_at": _now_iso(),
    }
    _ASYNC_TASK_REGISTRY[clean_tid] = updated_rec
    return {
        "ok": http_code < 400 and not is_failed,
        "task_id": clean_tid,
        "platform_id": plat.get("id", platform_id),
        "status": updated_rec["status"],
        "task_status": updated_rec["status"],
        "completed": is_terminal_ok,
        "failed": is_failed,
        "result_url": result_url,
        "http_status": http_code,
        "status_code": http_code,
        "task": updated_rec,
        "response_json": last_json,
        "response_text": last_text,
    }


def list_platform_async_tasks(platform_id: str = "") -> list[dict[str, Any]]:
    pid = (platform_id or "").strip()
    items = list(_ASYNC_TASK_REGISTRY.values())
    if pid:
        items = [t for t in items if t.get("platform_id") == pid]
    items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    return items


async def invoke_platform_api(
    platform_id: str,
    prompt: str = "",
    model_override: str = "",
    extra_vars: dict[str, Any] | None = None,
    variables: dict[str, Any] | None = None,
    images: list[Any] | None = None,
    script: str = "",
    dry_run: bool = False,
    api_kind: str = "",
    confirm: bool | None = None,
    confirm_paid: bool | None = None,
    confirm_submit: bool | None = None,
    wait_for_async: bool = False,
    wait_for_completion: bool = False,
    poll_interval_seconds: float = 2.0,
    max_polls: int = 5,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Execute a live (or dry-run) HTTP API call against a configured platform/LLM/Video/Image API endpoint."""
    plat = copy.deepcopy(get_platform_raw(platform_id, platforms_file))
    if api_kind and api_kind.strip().lower() in VALID_API_KINDS:
        plat["api_kind"] = api_kind.strip().lower()
    effective_confirm = confirm if confirm is not None else (confirm_paid if confirm_paid is not None else confirm_submit)
    return await _execute_platform_http_call(
        plat,
        prompt=prompt,
        model_override=model_override,
        extra_vars=extra_vars,
        variables=variables,
        images=images,
        script=script,
        dry_run=dry_run,
        confirm_paid=effective_confirm,
        wait_for_async=bool(wait_for_async or wait_for_completion),
        poll_max_attempts=max_polls,
        poll_interval_seconds=poll_interval_seconds,
    )


async def test_platform_api(
    platform_id: str = "",
    inline_config: dict[str, Any] | None = None,
    prompt: str = "请用一句话回复：连通性测试成功（9:16 竖屏电影感短剧工作台）",
    images: list[Any] | None = None,
    script: str = "INT. STUDIO - NIGHT",
    variables: dict[str, Any] | None = None,
    dry_run: bool = False,
    api_kind: str = "",
    confirm: bool | None = None,
    confirm_paid: bool | None = None,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Test either a saved platform_id or an unsaved inline API config pasted by the user."""
    if inline_config and isinstance(inline_config, dict):
        plat: dict[str, Any] = copy.deepcopy(inline_config)
        pid = str(plat.get("id") or platform_id or "").strip()
        if pid:
            try:
                saved = get_platform_raw(pid, platforms_file=platforms_file)
                if _is_masked_secret(str(plat.get("api_key") or "")):
                    plat["api_key"] = saved.get("api_key", "")
                if _is_masked_secret(str(plat.get("cookie") or "")):
                    plat["cookie"] = saved.get("cookie", "")
            except FileNotFoundError:
                pass
        if isinstance(plat.get("headers"), str) and plat["headers"].strip():
            try:
                plat["headers"] = json.loads(plat["headers"])
            except Exception:
                plat["headers"] = {}
        plat.setdefault("id", pid or "inline_test")
        plat.setdefault("name", plat.get("name") or "临时测试接口")
    elif platform_id:
        plat = copy.deepcopy(get_platform_raw(platform_id, platforms_file=platforms_file))
    else:
        raise ValueError("请提供 platform_id 或待测试的 inline_config 接口配置")

    if api_kind and api_kind.strip().lower() in VALID_API_KINDS:
        plat["api_kind"] = api_kind.strip().lower()
        if plat["api_kind"] in ("video", "image", "audio") and "require_confirm" not in plat:
            plat["is_paid_api"] = True
            plat["require_confirm"] = True

    if not (plat.get("api_endpoint") or "").strip() and (plat.get("url") or plat.get("web_url")):
        target_web_url = (plat.get("url") or plat.get("web_url") or "").strip()
        synthetic_body = _render_body_template(
            (plat.get("body_template") or "").strip(),
            {
                **(variables or {}),
                "prompt": prompt,
                "model": (plat.get("default_model") or "").strip(),
                "images": images if isinstance(images, list) else ([images] if images else []),
                "script": script,
            },
            {"prompt": prompt, "images": images or [], "script": script},
        )
        preview_obj = {
            "method": "BROWSER_SESSION",
            "url": target_web_url,
            "endpoint": target_web_url,
            "api_kind": plat.get("api_kind", "video"),
            "headers": _mask_headers(plat.get("headers")),
            "body": synthetic_body,
            "payload": synthetic_body,
            "body_text": json.dumps(synthetic_body, ensure_ascii=False, indent=2),
        }
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "mode": "managed_browser",
                "api_kind": plat.get("api_kind", "video"),
                "platform_id": plat.get("id", "inline"),
                "platform_name": plat.get("name"),
                "status_code": 200,
                "http_status": 200,
                "latency_ms": 0,
                "request_preview": preview_obj,
                "response_preview": f"[Dry-Run 预览] 托管浏览器目标页: {target_web_url}",
                "extracted_text": f"[Dry-Run 预览] 托管浏览器目标页: {target_web_url}",
                "message": f"[Dry-Run] 托管浏览器会话载荷预览就绪 ({target_web_url})",
            }
        if platform_id:
            insp = await inspect_platform_managed_tab(platform_id, platforms_file=platforms_file)
            return {
                "ok": bool(insp.get("connected")),
                "mode": "managed_browser",
                "platform_id": platform_id,
                "platform_name": plat.get("name"),
                "request_preview": preview_obj,
                "browser_status": insp,
                "message": insp.get("message"),
            }

    effective_confirm = confirm if confirm is not None else confirm_paid
    return await _execute_platform_http_call(
        plat,
        prompt=prompt,
        variables=variables,
        images=images,
        script=script,
        dry_run=dry_run,
        confirm_paid=effective_confirm,
    )


def record_extension_heartbeat(
    tab_info: dict[str, Any] | None = None,
    version: str | None = None,
    tabs: list[dict[str, Any]] | None = None,
    receipts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    _EXTENSION_BRIDGE_STATE["connected"] = True
    _EXTENSION_BRIDGE_STATE["last_heartbeat"] = _now_iso()
    if version:
        _EXTENSION_BRIDGE_STATE["version"] = str(version)

    all_incoming_tabs: list[dict[str, Any]] = []
    if isinstance(tab_info, dict) and tab_info:
        _EXTENSION_BRIDGE_STATE["last_tab"] = tab_info
        all_incoming_tabs.append(tab_info)
    if isinstance(tabs, list):
        for t in tabs:
            if isinstance(t, dict) and t.get("url"):
                all_incoming_tabs.append(t)

    for t in all_incoming_tabs:
        url = str(t.get("url") or "").strip()
        if not url:
            continue
        if url not in _EXTENSION_BRIDGE_STATE["synced_urls"]:
            _EXTENSION_BRIDGE_STATE["synced_urls"].append(url)
        key = str(t.get("tabId") or url)
        _EXTENSION_BRIDGE_STATE["synced_tabs"][key] = {**t, "synced_at": _now_iso()}

    if isinstance(receipts, list) and receipts:
        for rc in receipts:
            if isinstance(rc, dict):
                _EXTENSION_BRIDGE_STATE["command_receipts"].append({**rc, "received_at": _now_iso()})
        _EXTENSION_BRIDGE_STATE["command_receipts"] = _EXTENSION_BRIDGE_STATE["command_receipts"][-50:]

    cmds = list(_EXTENSION_BRIDGE_STATE["pending_commands"])
    _EXTENSION_BRIDGE_STATE["pending_commands"] = []
    synced_count = len(_EXTENSION_BRIDGE_STATE["synced_urls"])
    if synced_count == 0 and _EXTENSION_BRIDGE_STATE["last_tab"]:
        synced_count = 1
    return {
        "ok": True,
        "server_time": _now_iso(),
        "version": _EXTENSION_BRIDGE_STATE.get("version"),
        "synced_count": synced_count,
        "commands": cmds,
    }


def queue_extension_command(command: str, payload: dict[str, Any]) -> dict[str, Any]:
    cmd_obj = {
        "id": f"cmd_{secrets.token_hex(4)}",
        "command": command,
        "payload": payload,
        "queued_at": _now_iso(),
    }
    _EXTENSION_BRIDGE_STATE["pending_commands"].append(cmd_obj)
    return cmd_obj


def get_chrome_extension_guide() -> dict[str, Any]:
    ext_dir = Path(__file__).resolve().parent.parent.parent / "chrome-extension"
    manifest_path = ext_dir / "manifest.json"
    manifest_data: dict[str, Any] = {}
    if manifest_path.exists():
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest_data = {}

    return {
        "needs_extension_by_default": False,
        "extension_dir": str(ext_dir),
        "extension_packaged": manifest_path.exists(),
        "manifest_version": manifest_data.get("manifest_version", 3),
        "extension_version": manifest_data.get("version", "3.1.0"),
        "download_zip_endpoint": "/api/bridge/extension/download-zip",
        "supported_sites": [
            {"name": "小冰 AIGC 制片台", "domain": "aigc-api-tool.xiaoice.com"},
            {"name": "Higgsfield AI", "domain": "higgsfield.ai"},
            {"name": "Liblib AI 哩布哩布", "domain": "liblib.tv / liblib.art"},
            {"name": "Google Gemini 网页版", "domain": "gemini.google.com"},
            {"name": "飞书文档与多维表格", "domain": "*.feishu.cn"},
            {"name": "任意用户粘贴的第三方登录网站", "domain": "<all_urls> (按需授权桥接)"},
        ],
        "modes_comparison": [
            {
                "mode": "managed_cdp_9222",
                "title": "方式 A：托管登录浏览器（默认推荐 · 无需安装任何插件）",
                "need_plugin": False,
                "how_it_works": "点击工作台「托管打开登录浏览器」，启动独立持久化 Chrome（9222 端口）。您像普通浏览器一样登录一次 Google、小冰、Higgsfield、Liblib，后续完全由 zxxdrama 自动托管打开、挂参考图、填提示词。",
            },
            {
                "mode": "chrome_companion_extension",
                "title": "方式 B：Google Chrome 伴侣扩展（适合直接在日常 Chrome 主窗口使用）",
                "need_plugin": True,
                "how_it_works": "在您平时使用的 Chrome 加载 chrome-extension 文件夹，实时将日常 Chrome 中已登录的标签页桥接给 127.0.0.1:8765 或局域网 zxxdrama:8765。",
            },
        ],
        "install_steps": [
            "1. 打开日常 Google Chrome，在地址栏输入 chrome://extensions/ 并回车",
            "2. 开启页面右上角的「开发者模式 (Developer mode)」开关",
            f"3. 点击左上角「加载已解压的扩展程序 (Load unpacked)」，选择目录：{ext_dir}（或下载解压 ZIP 包）",
            "4. 点击浏览器右上角扩展图标「ZX Studio Bridge」，确认地址为 http://127.0.0.1:8765 或 http://zxxdrama:8765，点击「同步当前已登录标签页」即可托管调用！",
        ],
    }


def export_chrome_extension_zip() -> tuple[str, bytes]:
    """Package chrome-extension/ into an in-memory .zip archive for one-click download."""
    ext_dir = Path(__file__).resolve().parent.parent.parent / "chrome-extension"
    if not ext_dir.exists():
        raise FileNotFoundError(f"未找到 Chrome 扩展目录: {ext_dir}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ext_dir.rglob("*")):
            if file_path.is_file() and not file_path.name.startswith("."):
                arcname = f"zxx-chrome-extension/{file_path.relative_to(ext_dir).as_posix()}"
                zf.write(file_path, arcname)
    return "zxx-chrome-extension.zip", buf.getvalue()


def get_extension_bridge_status() -> dict[str, Any]:
    guide = get_chrome_extension_guide()
    return {
        "connected": _EXTENSION_BRIDGE_STATE["connected"],
        "version": _EXTENSION_BRIDGE_STATE.get("version") or guide["extension_version"],
        "last_heartbeat": _EXTENSION_BRIDGE_STATE["last_heartbeat"],
        "last_tab": _EXTENSION_BRIDGE_STATE["last_tab"],
        "synced_tabs": list((_EXTENSION_BRIDGE_STATE.get("synced_tabs") or {}).values()),
        "pending_count": len(_EXTENSION_BRIDGE_STATE["pending_commands"]),
        "recent_receipts": (_EXTENSION_BRIDGE_STATE.get("command_receipts") or [])[-10:],
        "extension_dir": guide["extension_dir"],
        "extension_packaged": guide["extension_packaged"],
        "needs_extension_by_default": False,
        "guide": guide,
        "recommendation": (
            "默认推荐方式 A（零插件）：直接使用本工作台的「9222 专属托管 Chrome」，无需安装任何 Google 插件即可像普通浏览器一样登录一次并长期复用小冰 / Higgsfield / Liblib / Google / 飞书登录态。"
            "若希望直接在您日常 Chrome 主窗口中桥接已登录页面与自动化执行，可按方式 B 加载项目内置的 chrome-extension 扩展。"
        ),
    }
