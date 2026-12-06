"""0-Token Chrome CDP connector for Feishu/Xiaoice DOM extraction, draft fill & polling."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import websockets

from backend.config import CHROME_CDP_URL, CHROME_DEVTOOLS_ACTIVE_PORT_FILE

XIAOICE_TARGET_URL = "https://aigc-api-tool.xiaoice.com/model-call/call"
XIAOICE_HOST = "aigc-api-tool.xiaoice.com"
WECOM_AUTH_HOSTS = (
    "open.work.weixin.qq.com",
    "login.work.weixin.qq.com",
)
STUDIO_CHROME_PROFILE_DIR = Path(
    os.environ.get(
        "ZXX_STUDIO_CHROME_PROFILE",
        str(Path.home() / ".zxx-drama-studio" / "chrome-profile"),
    )
)
MACOS_CHROME_BIN = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
CHROME_LAUNCH_HINT = (
    '/Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome '
    '--remote-debugging-port=9222 --user-data-dir="$HOME/.zxx-drama-studio/chrome-profile"'
)

# Read-only DOM extraction JS for Feishu scene/cast tables (semantic <table> + Feishu docx grid fallback)
FEISHU_TABLE_EXTRACT_JS = r"""
(() => {
  const rows = [];
  const tables = document.querySelectorAll('table');
  tables.forEach((table, tIdx) => {
    const trs = [...table.querySelectorAll('tr')];
    if (trs.length < 2) return;
    const headers = [...trs[0].querySelectorAll('th,td')].map(c => c.innerText.trim());
    for (let i = 1; i < trs.length; i++) {
      const cells = [...trs[i].querySelectorAll('th,td')];
      const obj = { _table: tIdx, _row: i };
      cells.forEach((cell, cIdx) => {
        const key = headers[cIdx] || ('col_' + cIdx);
        const imgs = [...cell.querySelectorAll('img')].map(img => img.src).filter(Boolean);
        const bg = getComputedStyle(cell).backgroundColor || '';
        obj[key] = cell.innerText.trim();
        if (imgs.length) obj[key + '_images'] = imgs;
        if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'rgb(255, 255, 255)') obj[key + '_bg'] = bg;
      });
      rows.push(obj);
    }
  });
  // Fallback for Feishu docx virtualized div/grid tables
  if (rows.length === 0) {
    const grids = document.querySelectorAll('[role="grid"], [data-block-type="table"], [class*="table-block"]');
    grids.forEach((grid, gIdx) => {
      const rowEls = [...grid.querySelectorAll('[role="row"], [class*="table-row"]')];
      if (rowEls.length < 2) return;
      const headers = [...rowEls[0].querySelectorAll('[role="columnheader"], [role="gridcell"], [class*="table-cell"]')].map(c => c.innerText.trim());
      for (let i = 1; i < rowEls.length; i++) {
        const cells = [...rowEls[i].querySelectorAll('[role="gridcell"], [class*="table-cell"]')];
        const obj = { _table: gIdx, _row: i, _virtual: true };
        cells.forEach((cell, cIdx) => {
          const key = headers[cIdx] || ('col_' + cIdx);
          const imgs = [...cell.querySelectorAll('img')].map(img => img.src).filter(Boolean);
          const bg = getComputedStyle(cell).backgroundColor || '';
          obj[key] = cell.innerText.trim();
          if (imgs.length) obj[key + '_images'] = imgs;
          if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'rgb(255, 255, 255)') obj[key + '_bg'] = bg;
        });
        rows.push(obj);
      }
    });
  }
  return {
    url: location.href,
    title: document.title,
    table_count: tables.length,
    row_count: rows.length,
    rows
  };
})()
"""

XIAOICE_PROPS_EXTRACT_JS = r"""
(() => {
  const cards = [...document.querySelectorAll('tr, [class*="card"], [class*="item"]')];
  const props = [];
  const seen = new Set();
  for (const el of cards) {
    const img = el.querySelector('img');
    const text = (el.innerText || '').trim();
    if (!text || text.length > 300) continue;
    const firstLine = text.split('\n')[0].trim();
    if (!firstLine || seen.has(firstLine)) continue;
    if (img && img.src) {
      seen.add(firstLine);
      props.push({
        name: firstLine,
        raw_text: text,
        image_url: img.src,
        status: '参考图已有'
      });
    }
  }
  return { url: location.href, title: document.title, count: props.length, props };
})()
"""

XIAOICE_VIDEO_INSPECT_JS = r"""
(() => {
  const text = document.body ? document.body.innerText : '';
  const hasImportBtn = [...document.querySelectorAll('button')].some(b => (b.innerText || '').includes('从剪贴板填入'));
  const hasJsonBtn = [...document.querySelectorAll('button')].some(b => (b.innerText || '').includes('查看 JSON 示例'));
  const hasSubmitBtn = [...document.querySelectorAll('button')].some(b => (b.innerText || '').replace(/\s+/g, '') === '提交');
  const hasWecomIframe = [...document.querySelectorAll('iframe')].some(f => (f.src || '').includes('work.weixin.qq.com'));
  const hasLoginHint = hasWecomIframe || /企业微信|扫码登录|微信扫码|确认登录|授权登录/.test(text);
  // Parse recent task cards (read-only)
  const wfMatches = [...text.matchAll(/WF[a-zA-Z0-9]{20,}/g)].map(m => m[0]);
  return {
    url: location.href,
    title: document.title,
    ready: hasImportBtn && hasJsonBtn && !hasWecomIframe,
    has_import_btn: hasImportBtn,
    has_json_btn: hasJsonBtn,
    has_submit_btn: hasSubmitBtn,
    has_wecom_iframe: hasWecomIframe,
    has_login_hint: hasLoginHint,
    visible_task_ids: [...new Set(wfMatches)].slice(0, 30)
  };
})()
"""


def _url_hostname(url: str) -> str:
    try:
        return (urlparse(url or "").hostname or "").lower()
    except Exception:
        return ""


def _is_xiaoice_host(url: str) -> bool:
    return _url_hostname(url) == XIAOICE_HOST


def _is_wecom_auth_url(url: str) -> bool:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if host in WECOM_AUTH_HOSTS:
        return True
    if host == "work.weixin.qq.com" or host.endswith(".work.weixin.qq.com"):
        path_q = f"{parsed.path}?{parsed.query}".lower()
        if any(k in path_q for k in ("oauth", "wwopen", "login", "qrconnect", "authorize")):
            return True
    return False


def _is_xiaoice_login_url(url: str) -> bool:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if host != XIAOICE_HOST and not host.endswith(".xiaoice.com"):
        return False
    path_q = f"{parsed.path}?{parsed.query}".lower()
    return any(
        k in path_q
        for k in ("/login", "/sso", "/oauth", "/auth", "wecom", "wxwork", "redirect=")
    )


def read_devtools_active_port(port_file: Path | None = None) -> dict[str, Any] | None:
    """Read Chrome's native DevToolsActivePort file (written by chrome://inspect/#remote-debugging)."""
    if port_file is not None:
        target = port_file
    else:
        env_path = os.environ.get("ZXX_CHROME_DEVTOOLS_PORT_FILE", "").strip()
        target = Path(env_path) if env_path else CHROME_DEVTOOLS_ACTIVE_PORT_FILE
    if not target.exists() or not target.is_file():
        return None
    try:
        lines = [l.strip() for l in target.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
        if len(lines) < 2:
            return None
        port = int(lines[0])
        ws_path = lines[1]
        if port <= 0 or port > 65535 or not ws_path.startswith("/"):
            return None
        return {
            "port": port,
            "ws_path": ws_path,
            "http_url": f"http://127.0.0.1:{port}",
            "browser_ws_url": f"ws://127.0.0.1:{port}{ws_path}",
            "source_file": str(target),
        }
    except Exception:
        return None


async def _query_cdp_http(base_url: str, discovery_source: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
        ver = await client.get(f"{base_url}/json/version")
        tabs_resp = await client.get(f"{base_url}/json/list")
        if ver.status_code != 200 or tabs_resp.status_code != 200:
            raise RuntimeError(f"CDP HTTP status {ver.status_code}/{tabs_resp.status_code}")
        ver_data = ver.json()
        tabs = tabs_resp.json()
        page_tabs = [
            {
                "id": t.get("id"),
                "title": t.get("title", ""),
                "url": t.get("url", ""),
                "ws_url": t.get("webSocketDebuggerUrl"),
            }
            for t in tabs
            if t.get("type") == "page"
        ]
        return {
            "connected": True,
            "cdp_url": base_url,
            "discovery_source": discovery_source,
            "browser": ver_data.get("Browser", "Google Chrome"),
            "browser_ws_url": ver_data.get("webSocketDebuggerUrl"),
            "tab_count": len(page_tabs),
            "tabs": page_tabs,
        }


async def _query_cdp_browser_ws(port: int, browser_ws_url: str) -> dict[str, Any]:
    """Query Chrome tabs directly via browser WebSocket (Target.getTargets) when HTTP /json/list is disabled."""
    async with websockets.connect(browser_ws_url, max_size=8 * 1024 * 1024, open_timeout=3.0) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Target.getTargets", "params": {}}))
        deadline = asyncio.get_running_loop().time() + 3.0
        target_infos: list[dict[str, Any]] = []
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError("CDP Target.getTargets timed out")
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            msg = json.loads(raw)
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(f"CDP Target.getTargets error: {msg['error']}")
                target_infos = (msg.get("result") or {}).get("targetInfos") or []
                break
        page_tabs = [
            {
                "id": t.get("targetId"),
                "title": t.get("title", ""),
                "url": t.get("url", ""),
                "ws_url": f"ws://127.0.0.1:{port}/devtools/page/{t.get('targetId')}" if t.get("targetId") else None,
                "browser_ws_url": browser_ws_url,
            }
            for t in target_infos
            if t.get("type") == "page"
        ]
        return {
            "connected": True,
            "cdp_url": f"http://127.0.0.1:{port}",
            "discovery_source": "devtools_active_port_ws",
            "browser": "Google Chrome (DevToolsActivePort)",
            "browser_ws_url": browser_ws_url,
            "tab_count": len(page_tabs),
            "tabs": page_tabs,
        }


async def check_cdp_status(cdp_url: str = CHROME_CDP_URL, allow_ws_prompt: bool = False) -> dict[str, Any]:
    """Check if local Chrome remote debugging is reachable.

    IMPORTANT (Chrome 146+/158 macOS security gate):
    Connecting via WebSocket to ~/Library/Application Support/Google/Chrome/DevToolsActivePort
    triggers a native Chrome modal ("要允许远程调试吗？") on EVERY new WebSocket handshake.
    Therefore, automatic/background checks MUST NOT open a WebSocket to the real user profile's
    DevToolsActivePort unless explicitly opted in (ZXX_ALLOW_CHROME_WS_PROMPT=1 or test mock env).
    """
    # Check if DevToolsActivePort exists on disk first (0 network activity, 0 popup)
    active = read_devtools_active_port()
    is_mock_port_file = bool(os.environ.get("ZXX_CHROME_DEVTOOLS_PORT_FILE", "").strip())
    explicit_ws_allowed = allow_ws_prompt or is_mock_port_file or os.environ.get("ZXX_ALLOW_CHROME_WS_PROMPT") == "1"

    # If Chrome's native UI toggle owns this port and user hasn't opted in, send ZERO packets to Chrome
    if active and not explicit_ws_allowed and active["http_url"] == cdp_url:
        return {
            "connected": False,
            "paused_ws_prompt": True,
            "cdp_url": cdp_url,
            "discovery_source": None,
            "devtools_active_port_found": True,
            "error": (
                "已暂停自动请求 Chrome 会话（防止 Chrome 反复弹出『要允许远程调试吗？』弹窗）。"
            ),
            "launch_hint": CHROME_LAUNCH_HINT,
            "tab_count": 0,
            "tabs": [],
        }

    primary_error = ""
    try:
        return await _query_cdp_http(cdp_url, discovery_source="http_9222")
    except Exception as exc:
        primary_error = str(exc)

    if active:
        if active["http_url"] != cdp_url:
            try:
                return await _query_cdp_http(active["http_url"], discovery_source="devtools_active_port_http")
            except Exception:
                pass
        if explicit_ws_allowed:
            try:
                return await _query_cdp_browser_ws(active["port"], active["browser_ws_url"])
            except Exception as ws_exc:
                primary_error = f"{primary_error}; DevToolsActivePort({active['port']}): {ws_exc}"
        else:
            primary_error = (
                "已暂停自动请求 Chrome DevToolsActivePort 会话（防止 Chrome 反复弹出『要允许远程调试吗？』弹窗）；"
                "如需无弹窗调试，请使用独立 --remote-debugging-port=9222 实例或在 Chrome『设置』中关闭原生远程调试开关。"
            )

    return {
        "connected": False,
        "paused_ws_prompt": bool(active and not explicit_ws_allowed),
        "cdp_url": cdp_url,
        "discovery_source": None,
        "devtools_active_port_found": bool(active),
        "error": primary_error,
        "launch_hint": CHROME_LAUNCH_HINT,
        "tab_count": 0,
        "tabs": [],
    }


async def _evaluate_via_browser_ws(
    browser_ws_url: str,
    target_id: str,
    expression: str,
    await_promise: bool = True,
    user_gesture: bool = False,
    bring_to_front: bool = False,
    timeout: float = 15.0,
) -> Any:
    """Execute JS in a tab using CDP flattened session over browser WebSocket (Chrome 136+ DevToolsActivePort)."""
    async with websockets.connect(browser_ws_url, max_size=20 * 1024 * 1024, open_timeout=4.0) as ws:
        await ws.send(json.dumps({
            "id": 1,
            "method": "Target.attachToTarget",
            "params": {"targetId": target_id, "flatten": True},
        }))
        deadline = asyncio.get_running_loop().time() + timeout
        session_id = None
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError("CDP Target.attachToTarget timed out")
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=remaining))
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(f"CDP Target.attachToTarget error: {msg['error']}")
                session_id = (msg.get("result") or {}).get("sessionId")
                break
        if not session_id:
            raise RuntimeError("CDP Target.attachToTarget 未返回 sessionId")

        try:
            if bring_to_front:
                await ws.send(json.dumps({
                    "id": 2,
                    "sessionId": session_id,
                    "method": "Page.bringToFront",
                    "params": {},
                }))
                try:
                    await asyncio.wait_for(ws.recv(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass

            await ws.send(json.dumps({
                "id": 3,
                "sessionId": session_id,
                "method": "Runtime.evaluate",
                "params": {
                    "expression": expression,
                    "returnByValue": True,
                    "awaitPromise": await_promise,
                    "userGesture": user_gesture,
                },
            }))
            while True:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise asyncio.TimeoutError("CDP Runtime.evaluate timed out")
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=remaining))
                if msg.get("id") == 3:
                    if "error" in msg:
                        raise RuntimeError(f"CDP error: {msg['error']}")
                    result = msg.get("result", {})
                    if "exceptionDetails" in result:
                        raise RuntimeError(f"JS exception: {result['exceptionDetails']}")
                    return result.get("result", {}).get("value")
        finally:
            try:
                await ws.send(json.dumps({
                    "id": 4,
                    "method": "Target.detachFromTarget",
                    "params": {"sessionId": session_id},
                }))
            except Exception:
                pass


async def evaluate_in_tab(
    ws_url: str,
    expression: str,
    await_promise: bool = True,
    user_gesture: bool = False,
    bring_to_front: bool = False,
    timeout: float = 15.0,
    browser_ws_url: str | None = None,
    target_id: str | None = None,
) -> Any:
    """Execute a read-only or controlled JS expression in a Chrome tab via CDP WebSocket.

    Falls back to CDP flattened session over browser_ws_url when Chrome 136+ DevToolsActivePort
    rejects direct /devtools/page/<id> WebSocket connections (HTTP 403).
    """
    if ws_url:
        try:
            async with websockets.connect(ws_url, max_size=20 * 1024 * 1024) as ws:
                if bring_to_front:
                    await ws.send(json.dumps({"id": 0, "method": "Page.bringToFront", "params": {}}))
                    try:
                        await asyncio.wait_for(ws.recv(), timeout=3.0)
                    except asyncio.TimeoutError:
                        pass

                payload = {
                    "id": 1,
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": await_promise,
                        "userGesture": user_gesture,
                    },
                }
                await ws.send(json.dumps(payload))
                deadline = asyncio.get_running_loop().time() + timeout
                while True:
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        raise asyncio.TimeoutError("CDP Runtime.evaluate timed out")
                    raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                    msg = json.loads(raw)
                    if msg.get("id") == 1:
                        if "error" in msg:
                            raise RuntimeError(f"CDP error: {msg['error']}")
                        result = msg.get("result", {})
                        if "exceptionDetails" in result:
                            raise RuntimeError(f"JS exception: {result['exceptionDetails']}")
                        return result.get("result", {}).get("value")
        except Exception:
            if not (browser_ws_url and target_id):
                raise

    if browser_ws_url and target_id:
        return await _evaluate_via_browser_ws(
            browser_ws_url=browser_ws_url,
            target_id=target_id,
            expression=expression,
            await_promise=await_promise,
            user_gesture=user_gesture,
            bring_to_front=bring_to_front,
            timeout=timeout,
        )
    raise RuntimeError("缺少可用的 Chrome CDP 标签页连接地址")


async def find_tab_by_url_substring(substring: str, cdp_url: str = CHROME_CDP_URL) -> dict[str, Any] | None:
    status = await check_cdp_status(cdp_url)
    if not status["connected"]:
        return None
    for tab in status["tabs"]:
        if substring in tab.get("url", ""):
            return tab
    return None


async def extract_dom_table(kind: str, target_url_hint: str = "", cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """0-Token 10-second DOM extraction from an open Feishu or Xiaoice tab."""
    status = await check_cdp_status(cdp_url)
    if not status["connected"]:
        raise RuntimeError("未检测到本机 Chrome 远程调试端口 (9222)。请先按提示开启 Chrome 调试端口。")

    hint = target_url_hint.strip()
    if not hint:
        hint = "t2v.xiaoice.com" if kind == "props" else "feishu.cn"

    tab = None
    for t in status["tabs"]:
        if hint in t.get("url", ""):
            tab = t
            break
    if not tab or not tab.get("ws_url"):
        raise RuntimeError(f"在已打开的 Chrome 标签页中未找到匹配链接 ({hint})，请先在 Chrome 中打开该页面。")

    js = XIAOICE_PROPS_EXTRACT_JS if kind == "props" else FEISHU_TABLE_EXTRACT_JS
    data = await evaluate_in_tab(
        tab["ws_url"],
        js,
        browser_ws_url=tab.get("browser_ws_url") or status.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    return {
        "kind": kind,
        "tab_title": tab["title"],
        "tab_url": tab["url"],
        "extracted": data,
    }


async def inspect_xiaoice_video_tab(cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """Inspect the currently open Xiaoice model-call video form tab (read-only)."""
    tab = await find_tab_by_url_substring("aigc-api-tool.xiaoice.com", cdp_url)
    if not tab or not tab.get("ws_url"):
        return {
            "found": False,
            "message": "未在 Chrome 中找到小冰视频表单页 (aigc-api-tool.xiaoice.com/model-call/call)",
        }
    info = await evaluate_in_tab(
        tab["ws_url"],
        XIAOICE_VIDEO_INSPECT_JS,
        browser_ws_url=tab.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    return {"found": True, "tab": tab, "info": info}


def _copy_to_macos_clipboard(text: str) -> bool:
    try:
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True, timeout=5)
        return True
    except Exception:
        return False


def _parse_eps(raw: str) -> list[int]:
    nums = [int(x) for x in re.findall(r"\d+", str(raw or ""))]
    return sorted(set(nums)) or [1]


def normalize_cdp_assets(kind: str, tab_url: str, extracted: dict[str, Any]) -> dict[str, Any]:
    """Normalize raw CDP DOM extraction into scenes.json / cast.json / props.json format."""
    if kind == "props":
        props_list = extracted.get("props") or []
        return {
            "source": tab_url,
            "items": [
                {
                    "id": idx,
                    "name": p.get("name", ""),
                    "eps": [1],
                    "image_url": p.get("image_url", ""),
                    "status": p.get("status", "参考图已有"),
                }
                for idx, p in enumerate(props_list, start=1)
                if p.get("name")
            ],
            "gaps": [],
        }

    rows = extracted.get("rows") or []
    items: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    for row in rows:
        name = ""
        eps_raw = ""
        handcrafted_imgs: list[str] = []
        fallback_imgs: list[str] = []
        note_text = ""
        is_yellow = False

        for k, v in row.items():
            if k.startswith("_"):
                continue
            if k.endswith("_bg"):
                # Detect yellow-ish highlight (high R & G, lower B)
                m = re.search(r"rgb\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)", str(v))
                if m and int(m.group(1)) > 200 and int(m.group(2)) > 180 and int(m.group(3)) < 160:
                    is_yellow = True
                continue
            if k.endswith("_images"):
                base_k = k[:-7]
                if "手搓" in base_k or "精修" in base_k:
                    handcrafted_imgs.extend(v or [])
                elif "机跑" in base_k or "初版" in base_k or "生成" in base_k:
                    fallback_imgs.extend(v or [])
                elif not handcrafted_imgs:
                    handcrafted_imgs.extend(v or [])
                continue
            val = str(v or "").strip()
            if not val:
                continue
            if any(h in k for h in ("名称", "角色", "场景", "造型", "英文")):
                if not name:
                    name = val
            elif any(h in k for h in ("集", "EP", "ep")):
                eps_raw = val
            elif any(h in k for h in ("备注", "说明", "问题", "状态")):
                note_text = val

        if not name:
            continue
        eps = _parse_eps(eps_raw)
        has_hand = bool(handcrafted_imgs)
        has_fb = bool(fallback_imgs)
        if kind == "cast":
            flag = "OK"
            if not has_hand and not has_fb:
                flag = "P0缺图：手搓与机跑均无图"
            elif is_yellow or note_text:
                flag = f"标黄：{note_text or '表内标黄需核查'}"
            elif not has_hand and has_fb:
                flag = "使用机跑列"
            items.append({
                "name": name,
                "eps": eps,
                "handcrafted": has_hand,
                "handcrafted_urls": handcrafted_imgs,
                "fallback": "机跑有图" if has_fb else None,
                "fallback_urls": fallback_imgs,
                "image_url": handcrafted_imgs[0] if handcrafted_imgs else (fallback_imgs[0] if fallback_imgs else ""),
                "flag": flag,
            })
        else:
            status = "手搓有图" if has_hand else ("机跑有图" if has_fb else "缺图")
            items.append({
                "name": name,
                "eps": eps,
                "status": status,
                "handcrafted": has_hand,
                "handcrafted_urls": handcrafted_imgs,
                "fallback_urls": fallback_imgs,
                "image_url": handcrafted_imgs[0] if handcrafted_imgs else (fallback_imgs[0] if fallback_imgs else ""),
            })
            if is_yellow or note_text or status == "缺图":
                notes.append({
                    "ep": eps[0],
                    "name": name,
                    "note": note_text or ("缺图" if status == "缺图" else "表内标黄需核查"),
                })

    if kind == "cast":
        return {"source": tab_url, "items": items}
    return {"source": tab_url, "items": items, "notes": notes}


def _raise_macos_chrome_window() -> None:
    """Best-effort: bring Google Chrome application window to the foreground on macOS."""
    if sys.platform != "darwin":
        return
    try:
        subprocess.Popen(
            ["open", "-a", "Google Chrome"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


async def bring_tab_to_front(
    ws_url: str | None,
    tab_id: str | None = None,
    cdp_url: str = CHROME_CDP_URL,
    browser_ws_url: str | None = None,
) -> bool:
    """Focus an existing Chrome tab via CDP Page.bringToFront / Target.activateTarget (read-only UI focus)."""
    focused = False
    if tab_id:
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                resp = await client.get(f"{cdp_url}/json/activate/{tab_id}")
                if resp.status_code == 200:
                    focused = True
        except Exception:
            pass
    if ws_url and not focused:
        try:
            async with websockets.connect(ws_url, max_size=4 * 1024 * 1024) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Page.bringToFront", "params": {}}))
                try:
                    await asyncio.wait_for(ws.recv(), timeout=3.0)
                except asyncio.TimeoutError:
                    pass
                focused = True
        except Exception:
            pass
    if not focused and browser_ws_url and tab_id:
        try:
            async with websockets.connect(browser_ws_url, max_size=4 * 1024 * 1024, open_timeout=3.0) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Target.activateTarget", "params": {"targetId": tab_id}}))
                try:
                    await asyncio.wait_for(ws.recv(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass
                focused = True
        except Exception:
            pass
    if focused:
        _raise_macos_chrome_window()
    return focused


async def create_cdp_tab(
    url: str,
    browser_ws_url: str,
    cdp_url: str = CHROME_CDP_URL,
    background: bool = False,
) -> str | None:
    """Open a new Chrome tab via CDP Target.createTarget and optionally bring it to front."""
    target_id: str | None = None
    create_params: dict[str, Any] = {"url": url}
    if background:
        create_params["background"] = True
    async with websockets.connect(browser_ws_url, max_size=4 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Target.createTarget", "params": create_params}))
        deadline = asyncio.get_running_loop().time() + 5.0
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError("CDP Target.createTarget timed out")
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            msg = json.loads(raw)
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(f"CDP Target.createTarget error: {msg['error']}")
                target_id = (msg.get("result") or {}).get("targetId")
                break
        if target_id and not background:
            await ws.send(
                json.dumps({"id": 2, "method": "Target.activateTarget", "params": {"targetId": target_id}})
            )
            try:
                await asyncio.wait_for(ws.recv(), timeout=2.0)
            except asyncio.TimeoutError:
                pass

    if target_id and not background:
        # Best-effort Page.bringToFront on the newly created tab
        brought = False
        try:
            status = await check_cdp_status(cdp_url)
            for t in status.get("tabs") or []:
                if t.get("id") == target_id and t.get("ws_url"):
                    brought = await bring_tab_to_front(t["ws_url"], tab_id=target_id, cdp_url=cdp_url)
                    break
        except Exception:
            pass
        if not brought:
            _raise_macos_chrome_window()
    return target_id


def _open_url_in_macos_chrome(url: str) -> None:
    """Fallback: open URL in user's visible Google Chrome on macOS."""
    subprocess.Popen(
        ["open", "-a", "Google Chrome", url],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def check_xiaoice_auth(
    cdp_url: str = CHROME_CDP_URL,
    cdp_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check whether Xiaoice model-call page is authorized and ready in Chrome (0 Token).

    Distinguishes cleanly between:
      - status == "ready": tab is on aigc-api-tool.xiaoice.com/model-call/call with form controls present
      - status == "auth_required": WeCom OAuth / login redirect / WeCom iframe / form not ready / no Xiaoice tab open
      - status == "chrome_unavailable": CDP debug port not reachable
    """
    status = cdp_status if cdp_status is not None else await check_cdp_status(cdp_url)
    if not status.get("connected"):
        return {
            "status": "chrome_unavailable",
            "ready": False,
            "target_url": XIAOICE_TARGET_URL,
            "auth_url": XIAOICE_TARGET_URL,
            "tab": None,
            "info": None,
            "launch_hint": status.get("launch_hint") or CHROME_LAUNCH_HINT,
            "error": status.get("error", ""),
            "message": (
                "未检测到本机 Chrome 远程调试端口 (9222)。请运行下方 1 行命令启动带调试端口的 Chrome，"
                "或点击「在 Chrome 打开/聚焦企业微信授权页」直接打开授权页面。"
            ),
        }

    tabs = status.get("tabs") or []
    xiaoice_tabs = [t for t in tabs if _is_xiaoice_host(t.get("url") or "")]
    # Prefer tabs already on /model-call/call
    xiaoice_tabs.sort(key=lambda t: 0 if "/model-call/call" in (t.get("url") or "") else 1)

    first_xiaoice_info: dict[str, Any] | None = None
    wecom_iframe_tab: dict[str, Any] | None = None
    wecom_iframe_info: dict[str, Any] | None = None
    for tab in xiaoice_tabs:
        tab_url = tab.get("url") or ""
        if _is_xiaoice_login_url(tab_url):
            continue
        if not tab.get("ws_url"):
            continue
        try:
            info = await evaluate_in_tab(
                tab["ws_url"],
                XIAOICE_VIDEO_INSPECT_JS,
                timeout=5.0,
                browser_ws_url=tab.get("browser_ws_url") or status.get("browser_ws_url"),
                target_id=tab.get("id"),
            )
        except Exception:
            info = None
        if first_xiaoice_info is None and isinstance(info, dict):
            first_xiaoice_info = info
        if isinstance(info, dict):
            effective_url = info.get("url") or tab_url
            if info.get("has_wecom_iframe"):
                if wecom_iframe_tab is None:
                    wecom_iframe_tab = tab
                    wecom_iframe_info = info
                continue
            if (
                info.get("ready")
                and _is_xiaoice_host(effective_url)
                and "/model-call/call" in effective_url
                and not _is_wecom_auth_url(effective_url)
            ):
                return {
                    "status": "ready",
                    "ready": True,
                    "target_url": XIAOICE_TARGET_URL,
                    "auth_url": None,
                    "tab": tab,
                    "info": info,
                    "message": "小冰视频表单页已就绪（复用当前 Chrome 企业微信登录态，无需重新授权）。",
                }

    # Check if Chrome is currently on a WeCom OAuth / QR login page
    wecom_tabs = [t for t in tabs if _is_wecom_auth_url(t.get("url") or "")]
    wecom_tabs.sort(key=lambda t: 0 if "xiaoice" in (t.get("url") or "").lower() else 1)
    if wecom_tabs:
        wtab = wecom_tabs[0]
        return {
            "status": "auth_required",
            "ready": False,
            "reason": "wecom_oauth_redirect",
            "target_url": XIAOICE_TARGET_URL,
            "auth_url": wtab.get("url") or XIAOICE_TARGET_URL,
            "tab": wtab,
            "info": None,
            "message": "检测到企业微信授权页，请用企业微信扫码，或在本地已登录的企业微信客户端点击确认授权。",
        }

    if wecom_iframe_tab:
        return {
            "status": "auth_required",
            "ready": False,
            "reason": "wecom_iframe_login",
            "target_url": XIAOICE_TARGET_URL,
            "auth_url": wecom_iframe_tab.get("url") or XIAOICE_TARGET_URL,
            "tab": wecom_iframe_tab,
            "info": wecom_iframe_info,
            "message": "检测到小冰页面内嵌企业微信授权窗，请用企业微信扫码，或在本地已登录的企业微信客户端点击确认授权。",
        }

    if xiaoice_tabs:
        xtab = xiaoice_tabs[0]
        xurl = xtab.get("url") or XIAOICE_TARGET_URL
        is_wrong_path = (
            "/model-call/call" not in xurl
            and not _is_xiaoice_login_url(xurl)
            and not (first_xiaoice_info and first_xiaoice_info.get("has_login_hint"))
        )
        return {
            "status": "auth_required",
            "ready": False,
            "reason": "xiaoice_wrong_path" if is_wrong_path else "xiaoice_login_or_not_ready",
            "target_url": XIAOICE_TARGET_URL,
            "auth_url": XIAOICE_TARGET_URL if is_wrong_path else xurl,
            "tab": xtab,
            "info": first_xiaoice_info,
            "message": (
                "当前小冰标签页不在视频表单页 (/model-call/call)，请点击「在 Chrome 打开/聚焦企业微信授权页」打开目标页并完成授权。"
                if is_wrong_path
                else "小冰页面尚未进入已授权表单状态，请用企业微信扫码，或在本地已登录的企业微信客户端点击确认授权。"
            ),
        }

    return {
        "status": "auth_required",
        "ready": False,
        "reason": "no_xiaoice_tab",
        "target_url": XIAOICE_TARGET_URL,
        "auth_url": XIAOICE_TARGET_URL,
        "tab": None,
        "info": None,
        "message": (
            "尚未在 Chrome 中打开小冰视频表单页。请点击「在 Chrome 打开/聚焦企业微信授权页」，"
            "用企业微信扫码或在本地已登录的企业微信客户端点击确认授权。"
        ),
    }


async def open_or_focus_xiaoice_auth(cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """Open or focus Xiaoice/WeCom auth page in the user's visible Chrome (NEVER auto-clicks consent)."""
    cdp_status = await check_cdp_status(cdp_url)
    auth = await check_xiaoice_auth(cdp_url, cdp_status=cdp_status)

    if cdp_status.get("connected"):
        effective_cdp_url = cdp_status.get("cdp_url") or cdp_url
        browser_ws_url = cdp_status.get("browser_ws_url")
        existing_tab = auth.get("tab")
        should_focus_existing = (
            existing_tab
            and (existing_tab.get("ws_url") or existing_tab.get("id"))
            and auth.get("reason") != "xiaoice_wrong_path"
        )
        if should_focus_existing:
            focus_kwargs: dict[str, Any] = {
                "tab_id": existing_tab.get("id"),
                "cdp_url": effective_cdp_url,
            }
            if existing_tab.get("browser_ws_url"):
                focus_kwargs["browser_ws_url"] = existing_tab["browser_ws_url"]
            await bring_tab_to_front(existing_tab.get("ws_url"), **focus_kwargs)
            return {
                "ok": True,
                "action": "focused_existing_tab",
                "via": "cdp",
                "target_url": XIAOICE_TARGET_URL,
                "opened_url": existing_tab.get("url") or XIAOICE_TARGET_URL,
                "tab": existing_tab,
                "auth": auth,
                "message": (
                    "已聚焦 Chrome 中的小冰视频表单页。"
                    if auth["status"] == "ready"
                    else "已聚焦 Chrome 中的企业微信授权页，请用企业微信扫码或在本地已登录的企业微信客户端点击确认授权。"
                ),
            }

        if browser_ws_url:
            try:
                target_id = await create_cdp_tab(XIAOICE_TARGET_URL, browser_ws_url, cdp_url=effective_cdp_url)
                return {
                    "ok": True,
                    "action": "created_tab",
                    "via": "cdp",
                    "target_url": XIAOICE_TARGET_URL,
                    "opened_url": XIAOICE_TARGET_URL,
                    "target_id": target_id,
                    "auth": auth,
                    "message": "已在 Chrome 打开小冰链接，请用企业微信扫码或在本地已登录的企业微信客户端点击确认授权。",
                }
            except Exception:
                # Fall back to macOS open -a "Google Chrome"
                pass

    _open_url_in_macos_chrome(XIAOICE_TARGET_URL)
    return {
        "ok": True,
        "action": "opened_via_macos_chrome",
        "via": "macos_open",
        "target_url": XIAOICE_TARGET_URL,
        "opened_url": XIAOICE_TARGET_URL,
        "auth": auth,
        "message": (
            "已通过本机 Google Chrome 打开小冰链接。请用企业微信扫码或在本地已登录的企业微信客户端点击确认授权"
            "（如需工作台自动回填草稿，请使用带 9222 调试端口的 Chrome）。"
        ),
    }


async def fill_xiaoice_draft_only(payload_json: dict[str, Any], cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """Safely fill Xiaoice draft via clipboard import button (NEVER clicks submit)."""
    auth = await check_xiaoice_auth(cdp_url)
    if auth["status"] != "ready":
        return {
            "ok": False,
            "status": auth["status"],
            "reason": auth["message"],
            "auth": auth,
        }
    tab = auth["tab"]
    if not tab or not tab.get("ws_url"):
        return {
            "ok": False,
            "status": "auth_required",
            "reason": "未在 Chrome 中找到可用的小冰表单页连接，请重新打开或聚焦授权页。",
            "auth": auth,
        }

    serialized = json.dumps(payload_json, ensure_ascii=False)
    copied_native = _copy_to_macos_clipboard(serialized)
    js = f"""
    (async () => {{
      const payloadText = {json.dumps(serialized)};
      if (!{json.dumps(copied_native)}) {{
        await navigator.clipboard.writeText(payloadText);
      }}
      const btn = [...document.querySelectorAll('button')].find(b => (b.innerText || '').includes('从剪贴板填入'));
      if (!btn) return {{ ok: false, reason: '未找到「从剪贴板填入」按钮' }};
      btn.click();
      await new Promise(r => setTimeout(r, 900));
      const ta = document.querySelector('textarea');
      return {{
        ok: true,
        filled_chars: payloadText.length,
        readback_textarea_len: ta ? (ta.value || '').length : null,
        clipboard_via: {json.dumps('pbcopy' if copied_native else 'navigator.clipboard')},
        note: '已自动填入草稿（未点击提交）'
      }};
    }})()
    """
    return await evaluate_in_tab(
        tab["ws_url"],
        js,
        await_promise=True,
        user_gesture=True,
        bring_to_front=True,
        browser_ws_url=tab.get("browser_ws_url"),
        target_id=tab.get("id"),
    )


async def fetch_authenticated_image_via_cdp(
    url: str,
    cdp_url: str = CHROME_CDP_URL,
) -> bytes | None:
    """Fetch cookie-protected image bytes (e.g. Feishu drive stream / Xiaoice) via an authenticated Chrome tab."""
    status = await check_cdp_status(cdp_url)
    if not status.get("connected"):
        return None
    tabs = status.get("tabs") or []
    if not tabs:
        return None

    target_host = _url_hostname(url)
    # Prefer tab matching exact host, then shared root domain (feishu.cn / larksuite.com / xiaoice.com), then any http tab
    root_domain = ".".join(target_host.split(".")[-2:]) if "." in target_host else target_host

    def _score_tab(t: dict[str, Any]) -> int:
        th = _url_hostname(t.get("url") or "")
        if not th:
            return 3
        if th == target_host:
            return 0
        if root_domain and (th == root_domain or th.endswith(f".{root_domain}")):
            return 1
        return 2

    candidates = [t for t in tabs if t.get("ws_url") and (t.get("url") or "").startswith("http")]
    if not candidates:
        return None
    candidates.sort(key=_score_tab)
    tab = candidates[0]

    js = f"""
    (async () => {{
      const resp = await fetch({json.dumps(url)}, {{ credentials: 'include' }});
      if (!resp.ok) return {{ ok: false, status: resp.status }};
      const blob = await resp.blob();
      const buf = await blob.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = '';
      const chunk = 0x8000;
      for (let i = 0; i < bytes.length; i += chunk) {{
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
      }}
      return {{ ok: true, content_type: blob.type || resp.headers.get('content-type') || '', b64: btoa(bin) }};
    }})()
    """
    try:
        res = await evaluate_in_tab(
            tab["ws_url"],
            js,
            await_promise=True,
            timeout=15.0,
            browser_ws_url=tab.get("browser_ws_url") or status.get("browser_ws_url"),
            target_id=tab.get("id"),
        )
    except Exception:
        return None
    if isinstance(res, dict) and res.get("ok") and res.get("b64"):
        try:
            return base64.b64decode(res["b64"])
        except Exception:
            return None
    return None


async def fill_xiaoice_t2i_draft(
    prompt: str,
    aspect_ratio: str = "9:16",
    model: str = "gemini-3-pro-image-preview",
    base_image_path: str = "",
    cdp_url: str = CHROME_CDP_URL,
) -> dict[str, Any]:
    """Drive Xiaoice text-to-image draft form in Chrome (image_count=1, NEVER auto-clicks paid submit)."""
    copied_native = _copy_to_macos_clipboard(prompt)
    auth = await check_xiaoice_auth(cdp_url)
    if auth["status"] != "ready":
        return {
            "ok": False,
            "status": auth["status"],
            "reason": auth["message"],
            "copied_to_clipboard": copied_native,
            "auth": auth,
            "draft_payload": {
                "channel": "xiaoice_t2i",
                "model": model,
                "image_count": 1,
                "aspect_ratio": aspect_ratio,
                "prompt": prompt,
                "base_image_path": base_image_path or None,
            },
        }
    tab = auth["tab"]
    if not tab or not tab.get("ws_url"):
        return {
            "ok": False,
            "status": "auth_required",
            "reason": "未在 Chrome 中找到可用的小冰页面连接，请重新打开或聚焦授权页。",
            "copied_to_clipboard": copied_native,
            "auth": auth,
        }

    js = f"""
    (async () => {{
      const promptText = {json.dumps(prompt)};
      const ta = document.querySelector('textarea');
      let filledDom = false;
      if (ta) {{
        const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
        if (setter) setter.call(ta, promptText);
        else ta.value = promptText;
        ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
        ta.dispatchEvent(new Event('change', {{ bubbles: true }}));
        filledDom = true;
      }}
      // Enforce image count = 1 using native HTMLInputElement setter for React controlled inputs
      let countLocked = false;
      const inputSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
      for (const inp of document.querySelectorAll('input[type="number"]')) {{
        const label = (inp.getAttribute('aria-label') || inp.name || inp.placeholder || '').toLowerCase();
        if (/count|num|张|数量/.test(label) || inp.max === '4' || inp.max === '8') {{
          if (inputSetter) inputSetter.call(inp, '1');
          else inp.value = '1';
          inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
          inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
          countLocked = true;
          break;
        }}
      }}
      return {{
        ok: true,
        filled_dom: filledDom,
        count_locked_to_1: countLocked,
        copied_to_clipboard: {json.dumps(copied_native)},
        prompt_chars: promptText.length,
        model: {json.dumps(model)},
        aspect_ratio: {json.dumps(aspect_ratio)},
        base_image_path: {json.dumps(base_image_path or None)},
        note: '已填入小冰文生图草稿（单张 count=1，未点击付费提交）'
      }};
    }})()
    """
    return await evaluate_in_tab(
        tab["ws_url"],
        js,
        await_promise=True,
        user_gesture=True,
        bring_to_front=True,
        browser_ws_url=tab.get("browser_ws_url"),
        target_id=tab.get("id"),
    )


XIAOICE_RESULT_IMAGES_JS = r"""
(() => {
  const seen = new Set();
  const out = [];
  const imgs = [...document.querySelectorAll('img')];
  for (const img of imgs) {
    const src = (img.currentSrc || img.src || '').trim();
    if (!src || src.startsWith('data:image/svg') || seen.has(src)) continue;
    if (/avatar|logo|icon|qrcode|wecom|wxwork/i.test(src)) continue;
    const nw = img.naturalWidth || img.width || 0;
    const nh = img.naturalHeight || img.height || 0;
    if (nw > 0 && nw < 140 && nh > 0 && nh < 140) continue;
    seen.add(src);
    out.push({
      url: src,
      width: nw,
      height: nh,
      alt: (img.alt || '').trim()
    });
  }
  return { url: location.href, title: document.title, count: out.length, images: out };
})()
"""


async def launch_studio_chrome(
    urls: list[str] | None = None,
    port: int = 9222,
) -> dict[str, Any]:
    """Launch or focus a dedicated persistent Chrome instance on port 9222 (bypasses DevToolsActivePort popups)."""
    cdp_url = f"http://127.0.0.1:{port}"
    target_urls = [u.strip() for u in (urls or []) if u and u.strip().startswith(("http://", "https://"))]
    if not target_urls:
        target_urls = [XIAOICE_TARGET_URL]

    # 1) Check if dedicated 9222 Chrome is already running
    try:
        existing = await _query_cdp_http(cdp_url, discovery_source="http_9222")
        open_urls = {t.get("url") or "" for t in (existing.get("tabs") or [])}
        bws = existing.get("browser_ws_url")
        if bws:
            for u in target_urls:
                if not any(u in ou for ou in open_urls):
                    try:
                        await create_cdp_tab(u, bws, cdp_url=cdp_url)
                    except Exception:
                        pass
        _raise_macos_chrome_window()
        refreshed = await _query_cdp_http(cdp_url, discovery_source="http_9222")
        return {
            "ok": True,
            "already_running": True,
            "port": port,
            "profile_dir": str(STUDIO_CHROME_PROFILE_DIR),
            "cdp": refreshed,
            "message": f"工作台专属浏览器 (端口 {port}) 已在线（共 {refreshed.get('tab_count', 0)} 个标签页，永久复用企业微信与飞书登录态）。",
        }
    except Exception:
        pass

    if not MACOS_CHROME_BIN.exists():
        raise FileNotFoundError(f"未在 /Applications 中找到 Google Chrome: {MACOS_CHROME_BIN}")

    STUDIO_CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(MACOS_CHROME_BIN),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={STUDIO_CHROME_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        *target_urls,
    ]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    for _ in range(20):
        await asyncio.sleep(0.35)
        try:
            ready = await _query_cdp_http(cdp_url, discovery_source="http_9222")
            return {
                "ok": True,
                "already_running": False,
                "port": port,
                "profile_dir": str(STUDIO_CHROME_PROFILE_DIR),
                "cdp": ready,
                "message": (
                    f"已启动工作台专属 Chrome（端口 {port}，配置目录 {STUDIO_CHROME_PROFILE_DIR}）。"
                    "首次使用请在该窗口登录一次飞书与企业微信，后续永久自动复用且零安全弹窗！"
                ),
            }
        except Exception:
            continue

    return {
        "ok": False,
        "already_running": False,
        "port": port,
        "profile_dir": str(STUDIO_CHROME_PROFILE_DIR),
        "cdp": await check_cdp_status(cdp_url),
        "message": f"已发起 Chrome 启动请求，但端口 {port} 尚未响应，请稍候点击刷新重试。",
    }


async def extract_xiaoice_generated_images(cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """Scan open Xiaoice tab(s) via CDP to list newly generated candidate images for 1-click pullback."""
    status = await check_cdp_status(cdp_url)
    if not status.get("connected"):
        raise RuntimeError(
            "尚未连接工作台专属 Chrome (9222)。请先点击「一键启动工作台专属 Chrome (9222)」并在其中打开小冰页面。"
        )
    tabs = [
        t for t in (status.get("tabs") or [])
        if "xiaoice.com" in (t.get("url") or "").lower() and t.get("ws_url")
    ]
    if not tabs:
        raise RuntimeError("在工作台 Chrome 中未找到已打开的小冰页面（xiaoice.com）。")

    tabs.sort(key=lambda t: 0 if "aigc-api-tool.xiaoice.com" in (t.get("url") or "") else 1)
    tab = tabs[0]
    res = await evaluate_in_tab(
        tab["ws_url"],
        XIAOICE_RESULT_IMAGES_JS,
        timeout=10.0,
        browser_ws_url=tab.get("browser_ws_url") or status.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    return {
        "ok": True,
        "tab_title": tab.get("title", ""),
        "tab_url": tab.get("url", ""),
        "images": (res or {}).get("images") or [],
    }


SITE_LOGIN_INSPECT_JS = r"""
(() => {
  const title = document.title || '';
  const url = location.href || '';
  const host = (location.hostname || '').toLowerCase();
  const text = (document.body ? document.body.innerText : '').slice(0, 6000);

  function collectAll(root, selector, out) {
    if (!root || !root.querySelectorAll) return;
    for (const el of root.querySelectorAll(selector)) out.push(el);
    for (const n of root.querySelectorAll('*')) {
      if (n.shadowRoot) collectAll(n.shadowRoot, selector, out);
    }
  }

  const editables = [];
  collectAll(document, 'textarea, [contenteditable="true"], [role="textbox"], input[type="text"]', editables);
  const visibleInputs = editables.filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 80 && r.height > 20 && !el.disabled && !el.readOnly;
  });

  const fileInputs = [];
  collectAll(document, 'input[type="file"]', fileInputs);

  const buttons = [];
  collectAll(document, 'button, [role="button"]', buttons);
  const submitButtons = buttons.filter(b => {
    const label = (b.innerText || b.getAttribute('aria-label') || '').trim();
    return /^(generate|create|run|submit|立即生成|开始生成|生成|提交|发送)$/i.test(label) ||
           /generate|生成视频|生成图片|立即生成/i.test(label);
  });

  const hasAvatarOrProfile = Boolean(
    document.querySelector('img[alt*="avatar" i], img[class*="avatar" i], [class*="user-avatar" i], [data-testid*="avatar" i], a[href*="/profile"], [aria-label*="Google Account" i], [aria-label*="Google 账号" i]')
  );
  const hasWecomIframe = [...document.querySelectorAll('iframe')].some(f => (f.src || '').includes('work.weixin.qq.com'));
  const explicitLoginUrl = /\/(login|signin|sign-in|sso|oauth|auth)(\b|\/|\?)/i.test(url);
  const strongLoginGate = hasWecomIframe || explicitLoginUrl || (
    /sign in|log in|扫码登录|微信扫码|请先登录|登录\/注册/i.test(text) &&
    visibleInputs.length === 0 &&
    !hasAvatarOrProfile
  );

  let siteType = 'generic';
  if (host.includes('xiaoice.com')) siteType = 'xiaoice';
  else if (host.includes('higgsfield.ai')) siteType = 'higgsfield';
  else if (host.includes('liblib.tv') || host.includes('liblib.art')) siteType = 'liblib';
  else if (host.includes('gemini.google.com')) siteType = 'google_gemini';
  else if (host.includes('feishu.cn') || host.includes('larksuite.com')) siteType = 'feishu';

  const wfIds = [...text.matchAll(/WF[a-zA-Z0-9]{16,}/g)].map(m => m[0]);

  return {
    url,
    title,
    hostname: host,
    site_type: siteType,
    logged_in: !strongLoginGate && (hasAvatarOrProfile || visibleInputs.length > 0 || fileInputs.length > 0),
    likely_needs_login: strongLoginGate,
    has_prompt_box: visibleInputs.length > 0,
    prompt_input_count: visibleInputs.length,
    file_input_count: fileInputs.length,
    supports_image_upload: fileInputs.length > 0 || /upload|drop image|参考图|上传图片|垫图|首帧/i.test(text),
    has_submit_button: submitButtons.length > 0,
    submit_labels: submitButtons.slice(0, 4).map(b => (b.innerText || b.getAttribute('aria-label') || '').trim().slice(0, 30)),
    sample_placeholders: visibleInputs.slice(0, 4).map(el => el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.tagName),
    visible_task_ids: [...new Set(wfIds)].slice(0, 20),
  };
})()
"""


def _match_site_aliases(url_or_host: str) -> list[str]:
    raw = (url_or_host or "").strip().lower()
    host = _url_hostname(raw) if "://" in raw else raw.split("/")[0]
    host_clean = host.replace("www.", "")
    if "liblib" in host_clean:
        return ["liblib.tv", "liblib.art"]
    if "xiaoice" in host_clean:
        return ["aigc-api-tool.xiaoice.com", "xiaoice.com"]
    if "higgsfield" in host_clean:
        return ["higgsfield.ai"]
    if "gemini.google" in host_clean or host_clean == "google":
        return ["gemini.google.com", "aistudio.google.com"]
    if "feishu" in host_clean or "larksuite" in host_clean:
        return ["feishu.cn", "larksuite.com"]
    return [host_clean] if host_clean else [raw]


async def open_hosted_tab(
    url: str,
    background: bool = False,
    cdp_url: str = CHROME_CDP_URL,
) -> dict[str, Any]:
    """Open or reuse a logged-in tab in Studio's persistent 9222 Chrome (foreground or background)."""
    target_url = (url or "").strip()
    if not target_url.startswith(("http://", "https://")):
        raise ValueError(f"无效的网页地址: {url}")

    status = await check_cdp_status(cdp_url)
    aliases = _match_site_aliases(target_url)
    if status.get("connected"):
        existing_tab = next(
            (
                t for t in (status.get("tabs") or [])
                if any(a and a in (t.get("url") or "").lower() for a in aliases)
            ),
            None,
        )
        if existing_tab:
            if not background:
                await bring_tab_to_front(
                    existing_tab.get("ws_url"),
                    tab_id=existing_tab.get("id"),
                    cdp_url=status.get("cdp_url") or cdp_url,
                    browser_ws_url=existing_tab.get("browser_ws_url") or status.get("browser_ws_url"),
                )
            return {
                "ok": True,
                "action": "reused_existing_tab",
                "background": background,
                "tab_id": existing_tab.get("id"),
                "url": existing_tab.get("url"),
                "title": existing_tab.get("title"),
                "message": f"已复用 9222 托管 Chrome 中已打开的页面：{existing_tab.get('title') or existing_tab.get('url')}",
            }
        if status.get("browser_ws_url"):
            tid = await create_cdp_tab(
                target_url,
                status["browser_ws_url"],
                cdp_url=status.get("cdp_url") or cdp_url,
                background=background,
            )
            return {
                "ok": True,
                "action": "opened_new_tab",
                "background": background,
                "tab_id": tid,
                "url": target_url,
                "message": f"已在 9222 托管 Chrome {'后台' if background else '前台'}打开：{target_url}",
            }

    port = int(urlparse(cdp_url).port or 9222)
    launched = await launch_studio_chrome(urls=[target_url], port=port)
    return {
        "ok": bool(launched.get("ok", True)),
        "action": "launched_studio_chrome",
        "background": background,
        "url": target_url,
        "chrome_launch": launched,
        "message": launched.get("message") or f"已启动 9222 托管 Chrome 并打开：{target_url}",
    }


async def inspect_site_login_and_dom(
    url_or_host: str,
    cdp_url: str = CHROME_CDP_URL,
) -> dict[str, Any]:
    """Inspect whether a target website is open and logged in inside Hosted Chrome 9222."""
    status = await check_cdp_status(cdp_url)
    aliases = _match_site_aliases(url_or_host)
    if not status.get("connected"):
        return {
            "connected": False,
            "tab_found": False,
            "logged_in": False,
            "ready_for_fill": False,
            "aliases": aliases,
            "info": None,
            "message": "9222 专属托管 Chrome 尚未启动，点击「打开托管登录浏览器」即可登录一次并长期复用。",
        }

    tabs = status.get("tabs") or []
    matching = [
        t for t in tabs
        if any(a and a in (t.get("url") or "").lower() for a in aliases) and (t.get("ws_url") or t.get("id"))
    ]
    if not matching:
        return {
            "connected": True,
            "tab_found": False,
            "logged_in": False,
            "ready_for_fill": False,
            "aliases": aliases,
            "info": None,
            "message": f"9222 托管浏览器在线，但尚未打开目标站点 ({aliases[0]}) 标签页。",
        }

    if any("xiaoice" in a for a in aliases):
        matching.sort(key=lambda t: 0 if "/model-call/call" in (t.get("url") or "") else 1)

    tab = matching[0]
    info = await evaluate_in_tab(
        tab.get("ws_url") or "",
        SITE_LOGIN_INSPECT_JS,
        timeout=8.0,
        browser_ws_url=tab.get("browser_ws_url") or status.get("browser_ws_url"),
        target_id=tab.get("id"),
    )
    info_dict = info if isinstance(info, dict) else {}
    logged_in = bool(info_dict.get("logged_in")) and not bool(info_dict.get("likely_needs_login"))
    has_prompt = bool(info_dict.get("has_prompt_box"))
    return {
        "connected": True,
        "tab_found": True,
        "tab_id": tab.get("id"),
        "tab_title": tab.get("title"),
        "tab_url": tab.get("url"),
        "ws_url": tab.get("ws_url"),
        "browser_ws_url": tab.get("browser_ws_url") or status.get("browser_ws_url"),
        "logged_in": logged_in,
        "ready_for_fill": logged_in and has_prompt,
        "info": info_dict,
        "message": (
            f"已连接已登录标签页「{tab.get('title') or aliases[0]}」（输入框 {info_dict.get('prompt_input_count', 0)} 个，支持垫图: {'是' if info_dict.get('supports_image_upload') else '否'}）"
            if logged_in
            else f"已找到「{tab.get('title') or aliases[0]}」标签页，当前可能需要先在浏览器内完成登录授权"
        ),
    }


async def stage_images_in_tab(
    ws_url: str | None,
    image_paths: list[str],
    *,
    browser_ws_url: str | None = None,
    target_id: str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Stage local reference image files onto <input type='file'> or dropzone in a logged-in Chrome tab via CDP."""
    resolved_files: list[str] = []
    for raw_p in image_paths or []:
        if not raw_p:
            continue
        p = Path(str(raw_p)).expanduser()
        if p.exists() and p.is_file():
            resolved_files.append(str(p.resolve()))

    if not resolved_files:
        return {
            "ok": False,
            "staged_count": 0,
            "method": "none",
            "reason": "未提供有效的本地参考图文件路径",
        }

    # Try native CDP DOM.setFileInputFiles first when direct ws_url is available
    if ws_url:
        try:
            async with websockets.connect(ws_url, max_size=20 * 1024 * 1024, open_timeout=4.0) as ws:
                req_seq = 0

                async def _cdp_call(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                    nonlocal req_seq
                    req_seq += 1
                    cid = req_seq
                    await ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
                    deadline = asyncio.get_running_loop().time() + timeout
                    while True:
                        rem = deadline - asyncio.get_running_loop().time()
                        if rem <= 0:
                            raise asyncio.TimeoutError(f"CDP {method} timed out")
                        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=rem))
                        if msg.get("id") == cid:
                            if "error" in msg:
                                raise RuntimeError(f"CDP {method} error: {msg['error']}")
                            return msg.get("result") or {}

                await _cdp_call("DOM.enable")
                doc = await _cdp_call("DOM.getDocument", {"depth": 1})
                root_id = (doc.get("root") or {}).get("nodeId")
                if root_id:
                    qres = await _cdp_call(
                        "DOM.querySelectorAll",
                        {"nodeId": root_id, "selector": 'input[type="file"]'},
                    )
                    node_ids = qres.get("nodeIds") or []
                    if node_ids:
                        target_node = node_ids[0]
                        await _cdp_call(
                            "DOM.setFileInputFiles",
                            {"files": resolved_files, "nodeId": target_node},
                        )
                        await evaluate_in_tab(
                            ws_url,
                            r"""(() => {
                              const inp = document.querySelector('input[type="file"]');
                              if (inp) {
                                inp.dispatchEvent(new Event('input', { bubbles: true }));
                                inp.dispatchEvent(new Event('change', { bubbles: true }));
                              }
                              return true;
                            })()""",
                            user_gesture=True,
                        )
                        return {
                            "ok": True,
                            "staged_count": len(resolved_files),
                            "files": resolved_files,
                            "method": "cdp_dom_file_input",
                            "message": f"已通过托管浏览器原生文件通道挂载 {len(resolved_files)} 张参考图（未自动提交）",
                        }
        except Exception:
            pass

    # Fallback: DataTransfer File injection into shadow-root file input or dropzone
    encoded_items: list[dict[str, str]] = []
    for fp in resolved_files[:6]:
        p = Path(fp)
        suffix = p.suffix.lower()
        mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else ("image/webp" if suffix == ".webp" else "image/png")
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        encoded_items.append({"name": p.name, "mime": mime, "b64": b64})

    stage_js = f"""
    (() => {{
      const items = {json.dumps(encoded_items)};
      const dt = new DataTransfer();
      for (const it of items) {{
        const bin = atob(it.b64);
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        dt.items.add(new File([arr], it.name, {{ type: it.mime }}));
      }}
      function findFileInput(root) {{
        if (!root || !root.querySelectorAll) return null;
        const direct = root.querySelector('input[type="file"]');
        if (direct) return direct;
        for (const el of root.querySelectorAll('*')) {{
          if (el.shadowRoot) {{
            const found = findFileInput(el.shadowRoot);
            if (found) return found;
          }}
        }}
        return null;
      }}
      const inp = findFileInput(document);
      if (inp) {{
        inp.files = dt.files;
        inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
        inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
        return {{ ok: true, method: 'datatransfer_file_input', count: items.length }};
      }}
      const dropzone = document.querySelector('[class*="upload" i], [class*="drop" i], textarea, [contenteditable="true"]');
      if (dropzone) {{
        dropzone.dispatchEvent(new DragEvent('drop', {{ bubbles: true, cancelable: true, dataTransfer: dt }}));
        return {{ ok: true, method: 'datatransfer_dropzone', count: items.length }};
      }}
      return {{ ok: false, reason: '当前页面未检测到文件上传控件（请确认已进入图生视频/参考图面板）' }};
    }})()
    """
    res = await evaluate_in_tab(
        ws_url or "",
        stage_js,
        user_gesture=True,
        bring_to_front=True,
        browser_ws_url=browser_ws_url,
        target_id=target_id,
    )
    ok = bool(isinstance(res, dict) and res.get("ok"))
    return {
        "ok": ok,
        "staged_count": len(resolved_files) if ok else 0,
        "files": resolved_files,
        "method": (res or {}).get("method", "datatransfer") if isinstance(res, dict) else "unknown",
        "detail": res,
        "message": (
            f"已挂载 {len(resolved_files)} 张参考资产图至当前创作页（未自动提交扣费）"
            if ok
            else f"参考图挂载提示：{(res or {}).get('reason', '未找到上传区')}"
        ),
    }


async def get_hosted_browser_overview(cdp_url: str = CHROME_CDP_URL) -> dict[str, Any]:
    """Return comprehensive Hosted Logged-in Browser status & plugin guidance for ZXX Drama Studio UI."""
    cdp = await check_cdp_status(cdp_url)
    tabs = cdp.get("tabs") or []

    tracked_sites = [
        {"id": "xiaoice", "name": "小冰 AIGC 制片台", "url": XIAOICE_TARGET_URL, "aliases": ["aigc-api-tool.xiaoice.com", "xiaoice.com"]},
        {"id": "higgsfield", "name": "Higgsfield AI", "url": "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm", "aliases": ["higgsfield.ai"]},
        {"id": "liblib", "name": "Liblib AI 哩布哩布", "url": "https://www.liblib.tv/", "aliases": ["liblib.tv", "liblib.art"]},
        {"id": "google_gemini", "name": "Google / Gemini 网页会话", "url": "https://gemini.google.com/app", "aliases": ["gemini.google.com", "accounts.google.com"]},
        {"id": "feishu", "name": "飞书文档 / 资产表", "url": "https://www.feishu.cn/", "aliases": ["feishu.cn", "larksuite.com"]},
    ]

    site_statuses: list[dict[str, Any]] = []
    for s in tracked_sites:
        matched_tab = next(
            (t for t in tabs if any(a in (t.get("url") or "").lower() for a in s["aliases"])),
            None,
        )
        site_statuses.append({
            "id": s["id"],
            "name": s["name"],
            "default_url": s["url"],
            "tab_open": matched_tab is not None,
            "tab_title": matched_tab.get("title") if matched_tab else None,
            "tab_url": matched_tab.get("url") if matched_tab else None,
        })

    return {
        "connected": bool(cdp.get("connected")),
        "cdp_url": cdp.get("cdp_url") or cdp_url,
        "browser": cdp.get("browser"),
        "discovery_source": cdp.get("discovery_source"),
        "profile_dir": str(STUDIO_CHROME_PROFILE_DIR),
        "chrome_installed": MACOS_CHROME_BIN.exists(),
        "tab_count": cdp.get("tab_count", 0),
        "tabs": tabs,
        "sites": site_statuses,
        "needs_chrome_extension": False,
        "plugin_faq": {
            "question": "如果这些网站需要登录，直接托管调用登录后的会话，是否需要在 Google Chrome 安装相关插件？",
            "short_answer": "默认不需要安装插件（零插件即可托管调用）；同时也为您提供了一键可选的日常 Chrome 伴侣扩展！",
            "mode_a_managed_cdp": {
                "title": "方式 A（默认推荐 · 零插件）：9222 专属托管 Chrome 会话",
                "requires_plugin": False,
                "summary": "点击「打开托管登录浏览器」会启动独立的持久化 Google Chrome 窗口（配置保存在 ~/.zxx-drama-studio/chrome-profile）。像平时用浏览器一样登录一次 Google、小冰、Higgsfield、Liblib 或飞书，zxxdrama 即可直接托管打开标签页、挂载参考图、填入提示词并执行自动化 Skill。",
            },
            "mode_b_companion_extension": {
                "title": "方式 B（可选增强）：Google Chrome 伴侣扩展 (chrome-extension/)",
                "requires_plugin": True,
                "summary": "如果您不想使用 9222 托管窗口，而是想直接在您平时一直开着的日常 Chrome 主窗口里桥接已登录标签页，可在 chrome://extensions 加载项目内置的 chrome-extension 文件夹，支持 127.0.0.1:8765 与局域网 zxxdrama:8765 双向指令同步。",
            },
        },
    }
