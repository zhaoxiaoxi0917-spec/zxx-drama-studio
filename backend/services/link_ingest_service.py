"""Reference document & link ingestion (HTTP fetch + Managed Chrome 9222 logged-in tab extraction)."""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.services.cdp_service import check_cdp_status, evaluate_in_tab
from backend.services.workspace_scanner import _atomic_write_json

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>[\s\S]*?</\1>", re.IGNORECASE)
_TITLE_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.IGNORECASE)

_CDP_READ_PAGE_JS = r"""
(() => {
  const title = document.title || '';
  const body = document.body ? (document.body.innerText || '') : '';
  return { url: location.href, title, text: body.slice(0, 24000) };
})()
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_public_http_url(url: str) -> str:
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("请输入合法的 http:// 或 https:// 文档链接")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise ValueError("出于安全限制，不允许抓取本机回环地址")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("出于安全限制，不允许抓取内网 IP 地址")
    except ValueError as exc:
        if "安全限制" in str(exc):
            raise
    return clean


def _html_to_text(raw_html: str) -> tuple[str, str]:
    m = _TITLE_RE.search(raw_html or "")
    title = html.unescape(m.group(1)).strip() if m else ""
    stripped = _SCRIPT_STYLE_RE.sub(" ", raw_html or "")
    stripped = re.sub(r"</?(p|div|br|li|h[1-6]|tr|section|article)[^>]*>", "\n", stripped, flags=re.IGNORECASE)
    stripped = _TAG_RE.sub(" ", stripped)
    text = html.unescape(stripped)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    compact = "\n".join(ln for ln in lines if ln)
    return title, compact


def _links_dir(project_dir: Path) -> Path:
    d = project_dir / "_workflow" / "links"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_project_links(project_dir: Path) -> list[dict[str, Any]]:
    idx_file = project_dir / "_workflow" / "links" / "links_index.json"
    if not idx_file.exists():
        return []
    try:
        data = json.loads(idx_file.read_text(encoding="utf-8"))
        return data.get("links") or []
    except Exception:
        return []


def delete_project_link(project_dir: Path, link_id: str) -> list[dict[str, Any]]:
    ldir = _links_dir(project_dir)
    idx_file = ldir / "links_index.json"
    links = list_project_links(project_dir)
    kept: list[dict[str, Any]] = []
    for item in links:
        if item.get("id") == link_id:
            md = item.get("saved_path")
            if md and Path(md).exists():
                try:
                    Path(md).unlink()
                except OSError:
                    pass
            continue
        kept.append(item)
    _atomic_write_json(idx_file, {"links": kept, "updated_at": _now_iso()})
    return kept


async def ingest_project_link(
    project_dir: Path,
    url: str,
    title: str = "",
    note: str = "",
    manual_content: str = "",
    prefer_chrome_cdp: bool = True,
) -> dict[str, Any]:
    """Attach & extract content from an external doc link (Feishu/Notion/Web/GitHub) via Chrome CDP or HTTP."""
    clean_url = _validate_public_http_url(url)
    extracted_title = (title or "").strip()
    extracted_text = (manual_content or "").strip()
    source_mode = "manual" if extracted_text else "unfetched"
    fetch_warning = ""

    # 1) Try matching open tab in Managed Chrome 9222 (captures logged-in Feishu/Google Docs/Notion content!)
    if not extracted_text and prefer_chrome_cdp:
        try:
            cdp = await check_cdp_status()
            if cdp.get("connected"):
                parsed_target = urlparse(clean_url)
                host_path = f"{parsed_target.hostname}{parsed_target.path}"
                tab = next(
                    (
                        t for t in cdp.get("tabs") or []
                        if clean_url in (t.get("url") or "") or (host_path and host_path in (t.get("url") or ""))
                    ),
                    None,
                )
                if tab and tab.get("ws_url"):
                    page_data = await evaluate_in_tab(
                        tab["ws_url"],
                        _CDP_READ_PAGE_JS,
                        browser_ws_url=tab.get("browser_ws_url") or cdp.get("browser_ws_url"),
                        target_id=tab.get("id"),
                    )
                    if isinstance(page_data, dict) and (page_data.get("text") or "").strip():
                        extracted_text = page_data["text"].strip()
                        if not extracted_title:
                            extracted_title = (page_data.get("title") or "").strip()
                        source_mode = "chrome_cdp_logged_in"
        except Exception as exc:
            fetch_warning = f"Chrome 托管读取未命中: {exc}"

    # 2) Fallback: direct HTTP fetch for public pages / raw markdown / JSON docs
    if not extracted_text:
        try:
            # Verify resolved IP is not private before making HTTP request
            host = urlparse(clean_url).hostname or ""
            try:
                resolved_ip = socket.gethostbyname(host)
                ip_obj = ipaddress.ip_address(resolved_ip)
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local:
                    raise ValueError("目标域名解析到内网地址，已阻止直接抓取")
            except socket.gaierror:
                pass

            async with httpx.AsyncClient(
                timeout=12.0,
                follow_redirects=True,
                headers={"User-Agent": "ZXX-Drama-Studio/3.0"},
            ) as client:
                resp = await client.get(clean_url)
                if resp.status_code < 400:
                    ctype = (resp.headers.get("content-type") or "").lower()
                    body = resp.text[:120000]
                    if "html" in ctype or "<html" in body[:500].lower():
                        html_title, plain = _html_to_text(body)
                        if not extracted_title and html_title:
                            extracted_title = html_title
                        extracted_text = plain[:24000]
                    else:
                        extracted_text = body[:24000]
                    source_mode = "http_fetch"
                else:
                    fetch_warning = f"HTTP {resp.status_code}（若需登录，请先在 9222 专属 Chrome 打开该链接后重新导入）"
        except Exception as exc:
            fetch_warning = f"链接抓取提示: {exc}（已登记链接，可在 9222 浏览器打开后点击重新读取或手动粘贴摘要）"

    if not extracted_title:
        p = urlparse(clean_url)
        extracted_title = f"{p.hostname}{p.path[:40]}"

    link_id = "lnk_" + hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:10]
    ldir = _links_dir(project_dir)
    md_path = ldir / f"{link_id}.md"
    md_body = (
        f"# {extracted_title}\n\n"
        f"- URL: {clean_url}\n"
        f"- 来源方式: {source_mode}\n"
        f"- 备注: {note.strip() or '无'}\n"
        f"- 更新时间: {_now_iso()}\n\n"
        f"## 正文摘录\n\n{extracted_text or '（需要登录后提取或手动补充摘要）'}\n"
    )
    md_path.write_text(md_body, encoding="utf-8")

    record = {
        "id": link_id,
        "url": clean_url,
        "title": extracted_title,
        "note": (note or "").strip(),
        "source_mode": source_mode,
        "char_count": len(extracted_text),
        "excerpt": extracted_text[:600],
        "content": extracted_text[:8000],
        "warning": fetch_warning,
        "saved_path": str(md_path),
        "updated_at": _now_iso(),
    }

    links = [x for x in list_project_links(project_dir) if x.get("id") != link_id]
    links.insert(0, record)
    _atomic_write_json(ldir / "links_index.json", {"links": links, "updated_at": _now_iso()})
    return record


async def ingest_reference_link(
    project_dir: Path,
    url: str,
    label: str = "",
    notes: str = "",
    manual_content: str = "",
    prefer_cdp: bool = True,
) -> dict[str, Any]:
    """Alias wrapper for ingest_project_link supporting (label, notes, prefer_cdp) kwargs."""
    return await ingest_project_link(
        project_dir=project_dir,
        url=url,
        title=label,
        note=notes,
        manual_content=manual_content,
        prefer_chrome_cdp=prefer_cdp,
    )
