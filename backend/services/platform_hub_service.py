"""Multi-Platform API & Managed Logged-in Browser Connector Hub (Xiaoice, Higgsfield, Liblib & Custom APIs)."""
from __future__ import annotations

import copy
import json
import os
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.config import PLATFORMS_FILE
from backend.services.cdp_service import (
    bring_tab_to_front,
    check_cdp_status,
    create_cdp_tab,
    evaluate_in_tab,
    launch_studio_chrome,
)
from backend.services.settings_service import _is_masked_secret, mask_secret

_PLATFORM_LOCK = threading.RLock()

# In-memory buffer for the optional Chrome Extension Bridge ("ZX Studio Browser Bridge")
_EXTENSION_BRIDGE_STATE: dict[str, Any] = {
    "connected": False,
    "last_heartbeat": None,
    "last_tab": None,
    "pending_commands": [],
}

BUILTIN_PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "xiaoice",
        "name": "小冰 AIGC 制片台 (Seedance 2.5)",
        "category": "video_platform",
        "builtin": True,
        "url": "https://aigc-api-tool.xiaoice.com/model-call/call",
        "url_match": "aigc-api-tool.xiaoice.com",
        "mode": "managed_browser",  # managed_browser | http_api | hybrid
        "auth_type": "browser_session",
        "api_endpoint": "",
        "api_key": "",
        "default_model": "Seedance 2.5",
        "headers": {},
        "body_template": "",
        "description": "预置 #1 主视频投产平台。复用 9222 专属 Chrome 企业微信登录态，支持 V4.6 官方 JSON 填草稿、文生图回抓与防重台账。",
        "login_hint": "在 9222 专属浏览器扫码登录一次企业微信即可长期托管调用。",
    },
    {
        "id": "higgsfield",
        "name": "Higgsfield AI (Cinema Video & Motion)",
        "category": "video_platform",
        "builtin": True,
        "url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm",
        "url_match": "higgsfield.ai",
        "mode": "hybrid",
        "auth_type": "browser_session",
        "api_endpoint": "https://platform.higgsfield.ai/v1/generations",
        "api_key": "",
        "default_model": "higgsfield-cinema",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {"model": "{{model}}", "prompt": "{{prompt}}", "aspect_ratio": "9:16"},
            ensure_ascii=False,
            indent=2,
        ),
        "description": "电影级运镜与 AI 视觉平台。支持托管复用 Chrome 已登录网页会话（一键打开/检测登录/填入提示词），或填入 API Key 走 REST 直连。",
        "login_hint": "在 9222 专属浏览器中登录 Google/Higgsfield 账号，即与普通浏览器一样持久保持登录态。",
    },
    {
        "id": "liblib",
        "name": "Liblib AI 哩布哩布 (图像/工作流/视频)",
        "category": "image_video_platform",
        "builtin": True,
        "url": "https://www.liblib.tv/",
        "url_match": "liblib.tv",
        "mode": "hybrid",
        "auth_type": "browser_session",
        "api_endpoint": "https://openapi.liblibai.cloud/api/generate/webui/text2img",
        "api_key": "",
        "default_model": "liblib-flux-pro",
        "headers": {"Content-Type": "application/json"},
        "body_template": json.dumps(
            {"prompt": "{{prompt}}", "model": "{{model}}", "aspectRatio": "9:16"},
            ensure_ascii=False,
            indent=2,
        ),
        "description": "国产顶级生图/ComfyUI/视频平台。支持托管复用 9222 Chrome 已登录状态直接填入提示词，或配置 Liblib OpenAPI 密钥批量调用。",
        "login_hint": "在 9222 专属浏览器登录一次 Liblib 账号，后续工作台直接托管调用，无需重复登录。",
    },
]

_INSPECT_GENERIC_PAGE_JS = r"""
(() => {
  const title = document.title || '';
  const url = location.href || '';
  const text = (document.body ? document.body.innerText : '').slice(0, 3000);
  const inputs = [...document.querySelectorAll('textarea, [contenteditable="true"], input[type="text"]')];
  const visibleInputs = inputs.filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 80 && r.height > 20;
  });
  const loginSignals = /sign in|log in|login|登录|注册|扫码/i.test(text) && visibleInputs.length === 0;
  return {
    url,
    title,
    prompt_input_count: visibleInputs.length,
    likely_needs_login: loginSignals,
    sample_placeholders: visibleInputs.slice(0, 4).map(el => el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.tagName),
  };
})()
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
    tmp.write_text(json.dumps({"platforms": platforms, "updated_at": _now_iso()}, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _mask_platform(p: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(p)
    key = out.get("api_key") or ""
    out["api_key_configured"] = bool(key.strip())
    out["api_key"] = mask_secret(key)
    return out


def list_platforms(platforms_file: Path | None = None) -> list[dict[str, Any]]:
    with _PLATFORM_LOCK:
        return [_mask_platform(p) for p in _load_raw_platforms(platforms_file)]


def get_platform_raw(platform_id: str, platforms_file: Path | None = None) -> dict[str, Any]:
    with _PLATFORM_LOCK:
        for p in _load_raw_platforms(platforms_file):
            if p["id"] == platform_id:
                return p
    raise FileNotFoundError(f"未找到平台连接器: {platform_id}")


def upsert_platform(data: dict[str, Any], platforms_file: Path | None = None) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    url = (data.get("url") or "").strip()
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
        if existing and _is_masked_secret(raw_key):
            effective_key = existing.get("api_key", "")
        else:
            effective_key = (raw_key or "").strip()

        url_match = (data.get("url_match") or "").strip()
        if not url_match and url:
            url_match = (urlparse(url).hostname or "").replace("www.", "")

        headers = data.get("headers") if isinstance(data.get("headers"), dict) else {}
        record = {
            "id": pid,
            "name": name,
            "category": (data.get("category") or "custom_api").strip(),
            "builtin": bool(existing.get("builtin")) if existing else False,
            "url": url,
            "url_match": url_match,
            "mode": data.get("mode") if data.get("mode") in ("managed_browser", "http_api", "hybrid") else "hybrid",
            "auth_type": data.get("auth_type") if data.get("auth_type") in ("browser_session", "bearer", "x_api_key", "none") else "bearer",
            "api_endpoint": api_endpoint,
            "api_key": effective_key,
            "default_model": (data.get("default_model") or "").strip(),
            "headers": headers,
            "body_template": str(data.get("body_template") or ""),
            "description": (data.get("description") or "").strip(),
            "login_hint": (data.get("login_hint") or "").strip(),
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


async def open_platform_in_managed_chrome(platform_id: str) -> dict[str, Any]:
    """Open or focus the platform in Studio's persistent 9222 Chrome profile (reuses real browser login)."""
    plat = get_platform_raw(platform_id)
    target_url = (plat.get("url") or plat.get("api_endpoint") or "").strip()
    if not target_url:
        raise ValueError("该平台未配置网页入口 URL")

    cdp = await check_cdp_status()
    if cdp.get("connected"):
        matcher = (plat.get("url_match") or urlparse(target_url).hostname or "").lower()
        existing_tab = next(
            (t for t in cdp.get("tabs") or [] if matcher and matcher in (t.get("url") or "").lower()),
            None,
        )
        if existing_tab:
            await bring_tab_to_front(
                existing_tab.get("ws_url"),
                tab_id=existing_tab.get("id"),
                browser_ws_url=existing_tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
            )
            return {
                "ok": True,
                "action": "focused_existing_tab",
                "platform_id": platform_id,
                "url": existing_tab.get("url"),
                "title": existing_tab.get("title"),
                "message": f"已聚焦 9222 专属 Chrome 中已打开的「{plat['name']}」标签页（保留原登录态）",
            }
        if cdp.get("browser_ws_url"):
            tid = await create_cdp_tab(target_url, cdp["browser_ws_url"])
            return {
                "ok": True,
                "action": "opened_new_tab",
                "platform_id": platform_id,
                "tab_id": tid,
                "url": target_url,
                "message": f"已在 9222 专属 Chrome 打开「{plat['name']}」，首次登录一次后即可持久托管调用",
            }

    # Auto-launch managed Chrome 9222 with the target URL
    res = await launch_studio_chrome(urls=[target_url], port=9222)
    return {
        "ok": True,
        "action": "launched_studio_chrome",
        "platform_id": platform_id,
        "url": target_url,
        "chrome_launch": res,
        "message": f"已启动 9222 专属托管 Chrome 并打开「{plat['name']}」（登录态自动持久保存）",
    }


async def inspect_platform_managed_tab(platform_id: str) -> dict[str, Any]:
    """Read-only check of whether the platform is open, logged in, and has prompt input boxes in Managed Chrome."""
    plat = get_platform_raw(platform_id)
    cdp = await check_cdp_status()
    if not cdp.get("connected"):
        return {
            "connected": False,
            "tab_found": False,
            "platform_id": platform_id,
            "message": "9222 专属托管 Chrome 尚未启动，点击「托管打开网页」即可自动启动并复用登录态。",
        }
    matcher = (plat.get("url_match") or urlparse(plat.get("url") or "").hostname or "").lower()
    tab = next(
        (t for t in cdp.get("tabs") or [] if matcher and matcher in (t.get("url") or "").lower()),
        None,
    )
    if not tab or not tab.get("ws_url"):
        return {
            "connected": True,
            "tab_found": False,
            "platform_id": platform_id,
            "message": f"9222 浏览器已在线，但尚未打开「{plat['name']}」标签页。",
        }
    info = await evaluate_in_tab(
        tab["ws_url"],
        _INSPECT_GENERIC_PAGE_JS,
        browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    return {
        "connected": True,
        "tab_found": True,
        "platform_id": platform_id,
        "tab_title": tab.get("title"),
        "tab_url": tab.get("url"),
        "info": info,
        "ready_for_fill": bool((info or {}).get("prompt_input_count", 0) > 0 and not (info or {}).get("likely_needs_login")),
        "message": (
            f"「{plat['name']}」已在线，检测到 {(info or {}).get('prompt_input_count', 0)} 个可用输入框"
            if not (info or {}).get("likely_needs_login")
            else f"「{plat['name']}」当前处于登录界面，请先在 9222 浏览器完成登录"
        ),
    }


async def fill_platform_browser_prompt(platform_id: str, prompt_text: str) -> dict[str, Any]:
    """Safely inject prompt text into the logged-in platform's primary textarea/contenteditable (never auto-submits)."""
    if not (prompt_text or "").strip():
        raise ValueError("待填入的提示词不能为空")
    plat = get_platform_raw(platform_id)
    cdp = await check_cdp_status()
    if not cdp.get("connected"):
        raise RuntimeError("9222 专属托管 Chrome 未启动，请先点击「托管打开网页」并登录")
    matcher = (plat.get("url_match") or urlparse(plat.get("url") or "").hostname or "").lower()
    tab = next(
        (t for t in cdp.get("tabs") or [] if matcher and matcher in (t.get("url") or "").lower()),
        None,
    )
    if not tab or not tab.get("ws_url"):
        raise RuntimeError(f"未在 9222 浏览器中找到「{plat['name']}」标签页，请先点击「托管打开网页」")

    prompt_json = json.dumps(prompt_text, ensure_ascii=False)
    fill_js = f"""
    (() => {{
      const txt = {prompt_json};
      const candidates = [...document.querySelectorAll('textarea, [contenteditable="true"]')].filter(el => {{
        const r = el.getBoundingClientRect();
        return r.width > 100 && r.height > 24;
      }});
      candidates.sort((a, b) => (b.getBoundingClientRect().width * b.getBoundingClientRect().height) - (a.getBoundingClientRect().width * a.getBoundingClientRect().height));
      const target = candidates[0];
      if (!target) {{
        return {{ filled: false, reason: '未检测到可见提示词输入框（请确认已进入创作页）' }};
      }}
      target.focus();
      if (target.tagName === 'TEXTAREA') {{
        const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
        if (setter) setter.call(target, txt);
        else target.value = txt;
        target.dispatchEvent(new Event('input', {{ bubbles: true }}));
        target.dispatchEvent(new Event('change', {{ bubbles: true }}));
      }} else {{
        target.innerText = txt;
        target.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: txt }}));
      }}
      return {{ filled: true, tag: target.tagName, placeholder: target.getAttribute('placeholder') || '' }};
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
    return {
        "ok": filled,
        "platform_id": platform_id,
        "tab_url": tab.get("url"),
        "detail": res,
        "message": (
            f"已将提示词安全填入「{plat['name']}」输入框（未自动点击扣费提交，请在浏览器确认后生成）"
            if filled
            else f"填入未命中：{(res or {}).get('reason', '请先打开该平台的生成页面')}"
        ),
    }


async def invoke_platform_api(
    platform_id: str,
    prompt: str,
    model_override: str = "",
    extra_vars: dict[str, Any] | None = None,
    platforms_file: Path | None = None,
) -> dict[str, Any]:
    """Execute a live HTTP API call against a configured platform/LLM API endpoint."""
    plat = get_platform_raw(platform_id, platforms_file)
    endpoint = (plat.get("api_endpoint") or "").strip()
    if not endpoint:
        raise ValueError(f"平台「{plat['name']}」未配置 HTTP API 接口地址（请改用托管浏览器调用或先填写 API Endpoint）")

    headers = {str(k): str(v) for k, v in (plat.get("headers") or {}).items()}
    headers.setdefault("Content-Type", "application/json")
    api_key = (plat.get("api_key") or "").strip()
    auth_type = plat.get("auth_type") or "bearer"
    if api_key:
        if auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        elif auth_type == "x_api_key":
            headers["x-api-key"] = api_key

    effective_model = (model_override or plat.get("default_model") or "").strip()
    vars_map = {
        "prompt": prompt,
        "model": effective_model,
        **{str(k): str(v) for k, v in (extra_vars or {}).items()},
    }
    raw_tpl = (plat.get("body_template") or "").strip()
    if raw_tpl:
        rendered = raw_tpl
        for k, v in vars_map.items():
            rendered = rendered.replace("{{" + k + "}}", json.dumps(v, ensure_ascii=False)[1:-1])
        try:
            payload: Any = json.loads(rendered)
        except json.JSONDecodeError:
            payload = {"model": effective_model, "prompt": prompt, **(extra_vars or {})}
    else:
        payload = {"model": effective_model, "prompt": prompt, **(extra_vars or {})}

    async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        try:
            resp_body: Any = resp.json()
        except Exception:
            resp_body = resp.text[:4000]

    return {
        "ok": resp.status_code < 400,
        "platform_id": platform_id,
        "platform_name": plat["name"],
        "endpoint": endpoint,
        "http_status": resp.status_code,
        "response": resp_body,
    }


def record_extension_heartbeat(
    tab_info: dict[str, Any] | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    _EXTENSION_BRIDGE_STATE["connected"] = True
    _EXTENSION_BRIDGE_STATE["last_heartbeat"] = _now_iso()
    if version:
        _EXTENSION_BRIDGE_STATE["version"] = str(version)
    if tab_info:
        _EXTENSION_BRIDGE_STATE["last_tab"] = tab_info
    cmds = list(_EXTENSION_BRIDGE_STATE["pending_commands"])
    _EXTENSION_BRIDGE_STATE["pending_commands"] = []
    return {
        "ok": True,
        "server_time": _now_iso(),
        "version": _EXTENSION_BRIDGE_STATE.get("version"),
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


def get_extension_bridge_status() -> dict[str, Any]:
    return {
        "connected": _EXTENSION_BRIDGE_STATE["connected"],
        "last_heartbeat": _EXTENSION_BRIDGE_STATE["last_heartbeat"],
        "last_tab": _EXTENSION_BRIDGE_STATE["last_tab"],
        "pending_count": len(_EXTENSION_BRIDGE_STATE["pending_commands"]),
        "extension_dir": str(Path(__file__).resolve().parent.parent.parent / "chrome-extension"),
        "recommendation": (
            "默认推荐方式 A（零插件）：直接使用本工作台的「9222 专属托管 Chrome」，无需安装任何 Google 插件即可复用小冰 / Higgsfield / Liblib / 飞书登录态。"
            "若希望直接在您日常 Chrome 窗口中一键同步页面与填提示词，可按方式 B 加载项目内置的 chrome-extension 扩展。"
        ),
    }
