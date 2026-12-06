"""Reference document & link ingestion (Smart Google Docs / Feishu / GitHub / Web + Managed Chrome 9222 tab extraction)."""
from __future__ import annotations

import asyncio
import hashlib
import html
import ipaddress
import json
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from backend.services.cdp_service import check_cdp_status, evaluate_in_tab
from backend.services.workspace_scanner import _atomic_write_json

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>[\s\S]*?</\1>", re.IGNORECASE)
_TITLE_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.IGNORECASE)
_META_CONTENT_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:title|og:description|description)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)

# Specialized rich DOM reader for Feishu/Lark docx, Google Docs, Notion, GitHub, and general articles
_CDP_READ_PAGE_JS = r"""
(() => {
  const title = document.title || '';
  const selectors = [
    '.docx-page-block',
    '.etherpad-container',
    '[data-page-id]',
    '.notion-page-content',
    '.kix-appview-editor',
    'article',
    'main',
    '.markdown-body'
  ];
  let chunks = [];
  const aceLines = document.querySelectorAll('.ace-line, [data-block-type="text"], [data-block-id]');
  if (aceLines && aceLines.length > 3) {
    aceLines.forEach((el) => {
      const t = (el.innerText || '').trim();
      if (t) chunks.push(t);
    });
  }
  if (chunks.length === 0) {
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && (el.innerText || '').trim().length > 40) {
        chunks.push(el.innerText.trim());
        break;
      }
    }
  }
  const rawBody = chunks.length > 0
    ? Array.from(new Set(chunks)).join('\n')
    : (document.body ? (document.body.innerText || '') : '');
  return {
    url: location.href,
    title,
    text: rawBody.slice(0, 36000)
  };
})()
"""

_GOOGLE_DOC_RE = re.compile(r"^https?://docs\.google\.com/document/d/([a-zA-Z0-9_-]+)", re.IGNORECASE)
_GOOGLE_SHEET_RE = re.compile(r"^https?://docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)", re.IGNORECASE)
_GOOGLE_SLIDE_RE = re.compile(r"^https?://docs\.google\.com/presentation/d/([a-zA-Z0-9_-]+)", re.IGNORECASE)
_GITHUB_BLOB_RE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/blob/(.+)$", re.IGNORECASE)
_GITHUB_GIST_RE = re.compile(r"^https?://gist\.github\.com/([^/]+)/([a-fA-F0-9]+)$", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def detect_link_doc_type(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    path = (urlparse(url).path or "").lower()
    if "docs.google.com" in host:
        if "/spreadsheets/" in path:
            return "google_sheets"
        if "/presentation/" in path:
            return "google_slides"
        return "google_docs"
    if any(k in host for k in ("feishu.cn", "larksuite.com", "larkoffice.com")):
        return "feishu_doc"
    if "github.com" in host or "githubusercontent.com" in host:
        return "github_doc"
    if "notion.so" in host or "notion.site" in host:
        return "notion_doc"
    return "web_doc"


def resolve_smart_document_export_urls(url: str) -> list[tuple[str, str]]:
    """Map Google Docs/Sheets/Slides & GitHub blob links to direct clean-text export endpoints first."""
    clean = (url or "").strip()
    candidates: list[tuple[str, str]] = []

    m_gdoc = _GOOGLE_DOC_RE.match(clean)
    if m_gdoc:
        doc_id = m_gdoc.group(1)
        candidates.append((f"https://docs.google.com/document/d/{doc_id}/export?format=txt", "google_docs_export_txt"))

    m_gsheet = _GOOGLE_SHEET_RE.match(clean)
    if m_gsheet:
        sheet_id = m_gsheet.group(1)
        qs = parse_qs(urlparse(clean).query)
        gid = (qs.get("gid") or [""])[0]
        gid_suffix = f"&gid={gid}" if gid else ""
        candidates.append(
            (f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv{gid_suffix}", "google_sheets_export_csv")
        )

    m_gslide = _GOOGLE_SLIDE_RE.match(clean)
    if m_gslide:
        slide_id = m_gslide.group(1)
        candidates.append((f"https://docs.google.com/presentation/d/{slide_id}/export/txt", "google_slides_export_txt"))

    m_gh = _GITHUB_BLOB_RE.match(clean)
    if m_gh:
        owner, repo, rest = m_gh.group(1), m_gh.group(2), m_gh.group(3)
        candidates.append((f"https://raw.githubusercontent.com/{owner}/{repo}/{rest}", "github_raw"))

    m_gist = _GITHUB_GIST_RE.match(clean)
    if m_gist:
        user, gist_id = m_gist.group(1), m_gist.group(2)
        candidates.append((f"https://gist.githubusercontent.com/{user}/{gist_id}/raw", "github_gist_raw"))

    candidates.append((clean, "http_fetch"))
    return candidates


def _validate_public_http_url(url: str) -> str:
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("请输入合法的 http:// 或 https:// 文档链接")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):
        raise ValueError("出于安全限制，不允许抓取本机回环或局域网地址")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("出于安全限制，不允许抓取内网 IP 地址")
    except ValueError as exc:
        if "安全限制" in str(exc):
            raise
    return clean


async def _assert_public_resolved_ips(url: str) -> None:
    """Resolve all IPv4/IPv6 addresses off the event loop and reject any private/loopback/link-local targets."""
    host = (urlparse(url).hostname or "").strip()
    if not host:
        raise ValueError("无效的目标主机名")
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except socket.gaierror:
        return
    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise ValueError("目标域名解析到内网或保留地址，已阻止直接抓取")


async def _safe_http_get(url: str, max_redirects: int = 5) -> httpx.Response:
    """Perform an SSRF-safe GET validating every redirect hop's scheme, host, and resolved IP."""
    current = _validate_public_http_url(url)
    async with httpx.AsyncClient(
        timeout=12.0,
        follow_redirects=False,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 ZXX-Drama-Studio/3.1"
            ),
            "Accept": "text/plain,text/markdown,text/csv,text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        },
    ) as client:
        for _ in range(max_redirects + 1):
            await _assert_public_resolved_ips(current)
            resp = await client.get(current)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc:
                    return resp
                next_url = _validate_public_http_url(urljoin(current, loc))
                # Detect redirect to Google/Feishu login gate early
                if any(
                    gate in next_url.lower()
                    for gate in ("accounts.google.com/v3/signin", "accounts.google.com/servicelogin", "passport.feishu.cn")
                ):
                    return resp
                current = next_url
                continue
            return resp
    raise ValueError("重定向次数过多，已中止抓取")


def _extract_feishu_or_ssr_json_text(raw_html: str) -> str:
    """Best-effort extraction of text fragments embedded in Feishu/Lark/Notion SSR JSON scripts."""
    snippets: list[str] = []
    for m in _META_CONTENT_RE.finditer(raw_html or ""):
        val = html.unescape(m.group(1)).strip()
        if val and len(val) > 6:
            snippets.append(val)

    # Extract readable text fields from inline SSR state (`"text":"..."` or `"initialAttributedTexts"`)
    for m in re.finditer(r'"(?:text|plain_text|title|content)"\s*:\s*"((?:[^"\\]|\\.)*)"', raw_html or ""):
        raw_val = m.group(1)
        try:
            decoded = json.loads(f'"{raw_val}"').strip()
        except Exception:
            decoded = raw_val.strip()
        if (
            len(decoded) >= 4
            and not decoded.startswith(("http://", "https://", "function(", "{", "["))
            and not re.fullmatch(r"[a-zA-Z0-9_\-./]+", decoded)
        ):
            snippets.append(decoded)
            if sum(len(x) for x in snippets) > 20000:
                break

    deduped = list(dict.fromkeys(s for s in snippets if s))
    return "\n".join(deduped)


def _html_to_text(raw_html: str) -> tuple[str, str]:
    m = _TITLE_RE.search(raw_html or "")
    title = html.unescape(m.group(1)).strip() if m else ""
    stripped = _SCRIPT_STYLE_RE.sub(" ", raw_html or "")
    stripped = re.sub(r"<h1[^>]*>([\s\S]*?)</h1>", r"\n# \1\n", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"<h2[^>]*>([\s\S]*?)</h2>", r"\n## \1\n", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"<h3[^>]*>([\s\S]*?)</h3>", r"\n### \1\n", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"<li[^>]*>([\s\S]*?)</li>", r"\n- \1\n", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"</?(p|div|br|tr|section|article|blockquote|pre)[^>]*>", "\n", stripped, flags=re.IGNORECASE)
    stripped = _TAG_RE.sub(" ", stripped)
    text = html.unescape(stripped)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    compact = "\n".join(ln for ln in lines if ln)
    if len(compact) < 60:
        ssr_text = _extract_feishu_or_ssr_json_text(raw_html)
        if len(ssr_text) > len(compact):
            compact = ssr_text
    return title, compact


def _looks_like_login_wall(text: str, title: str, doc_type: str) -> bool:
    combined = f"{title}\n{text[:600]}".lower()
    if len((text or "").strip()) < 25 and doc_type in ("feishu_doc", "google_docs", "notion_doc"):
        return True
    login_markers = (
        "sign in - google accounts",
        "登录 - 飞书",
        "飞书登录",
        "scan qr code to login",
        "please log in to continue",
        "you need access",
    )
    return any(mk in combined for mk in login_markers)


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


async def fetch_link_content_ephemeral(
    url: str,
    title: str = "",
    manual_content: str = "",
    prefer_chrome_cdp: bool = True,
) -> dict[str, Any]:
    """Extract reference document content without writing to disk (used by both project ingest & ad-hoc Quick Studio)."""
    clean_url = _validate_public_http_url(url)
    doc_type = detect_link_doc_type(clean_url)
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
                host_path = f"{parsed_target.hostname}{parsed_target.path}".rstrip("/")
                # Also match Google Doc / Feishu document IDs across query variants
                doc_token_m = re.search(r"/(?:d|docx|docs|wiki|sheets)/([a-zA-Z0-9_-]{8,})", parsed_target.path)
                doc_token = doc_token_m.group(1) if doc_token_m else ""
                tab = next(
                    (
                        t for t in cdp.get("tabs") or []
                        if clean_url in (t.get("url") or "")
                        or (host_path and host_path in (t.get("url") or ""))
                        or (doc_token and doc_token in (t.get("url") or ""))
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
                        cand_text = page_data["text"].strip()
                        cand_title = (page_data.get("title") or "").strip()
                        if not _looks_like_login_wall(cand_text, cand_title, doc_type):
                            extracted_text = cand_text
                            if not extracted_title and cand_title:
                                extracted_title = cand_title
                            source_mode = "chrome_cdp_logged_in"
        except Exception as exc:
            fetch_warning = f"Chrome 托管读取未命中: {exc}"

    # 2) Smart Export & Direct HTTP Fetch fallback (Google Docs export / GitHub raw / SSR HTML / plain text)
    if not extracted_text:
        export_candidates = resolve_smart_document_export_urls(clean_url)
        last_err = ""
        for target_url, mode_label in export_candidates:
            try:
                resp = await _safe_http_get(target_url)
                if resp.status_code in (301, 302, 303, 307, 308):
                    last_err = (
                        f"目标文档需要登录受限访问（{doc_type}）。建议在「托管登录浏览器 (9222)」打开该链接后点重新读取，或粘贴关键摘要。"
                    )
                    continue
                if resp.status_code < 400:
                    ctype = (resp.headers.get("content-type") or "").lower()
                    body = resp.text[:160000]
                    if "html" in ctype or "<html" in body[:600].lower():
                        html_title, plain = _html_to_text(body)
                        if _looks_like_login_wall(plain, html_title, doc_type):
                            last_err = (
                                f"检测到 {doc_type} 登录态门禁，公网匿名抓取仅返回登录壳。请在 9222 托管 Chrome 中登录打开该文档，或补充手动摘要。"
                            )
                            if not extracted_title and html_title and "sign in" not in html_title.lower():
                                extracted_title = html_title
                            continue
                        if not extracted_title and html_title:
                            extracted_title = html_title
                        extracted_text = plain[:30000]
                    elif "json" in ctype:
                        try:
                            parsed_json = json.loads(body)
                            extracted_text = json.dumps(parsed_json, ensure_ascii=False, indent=2)[:30000]
                        except Exception:
                            extracted_text = body[:30000]
                    else:
                        extracted_text = body.strip()[:30000]
                    if extracted_text:
                        source_mode = mode_label
                        fetch_warning = ""
                        break
                else:
                    last_err = f"HTTP {resp.status_code}（若为私有飞书/Google 文档，请设为链接可读或在 9222 托管浏览器中打开）"
            except Exception as exc:
                if "安全限制" in str(exc) or "内网" in str(exc):
                    raise
                last_err = f"链接抓取提示: {exc}（已登记链接，可在 9222 浏览器打开后重新读取或手动粘贴摘要）"
        if not extracted_text and last_err:
            fetch_warning = last_err

    if not extracted_title:
        p = urlparse(clean_url)
        extracted_title = f"{p.hostname}{p.path[:48]}"

    return {
        "url": clean_url,
        "doc_type": doc_type,
        "title": extracted_title,
        "source_mode": source_mode,
        "char_count": len(extracted_text),
        "excerpt": extracted_text[:600],
        "content": extracted_text[:12000],
        "full_text": extracted_text,
        "warning": fetch_warning,
    }


async def ingest_project_link(
    project_dir: Path,
    url: str,
    title: str = "",
    note: str = "",
    manual_content: str = "",
    prefer_chrome_cdp: bool = True,
) -> dict[str, Any]:
    """Attach & extract content from an external doc link (Google Docs/Feishu/Notion/GitHub/Web) via CDP or Smart HTTP."""
    fetched = await fetch_link_content_ephemeral(
        url=url,
        title=title,
        manual_content=manual_content,
        prefer_chrome_cdp=prefer_chrome_cdp,
    )
    clean_url = fetched["url"]
    extracted_title = fetched["title"]
    extracted_text = fetched["full_text"]
    source_mode = fetched["source_mode"]
    fetch_warning = fetched["warning"]

    link_id = "lnk_" + hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:10]
    ldir = _links_dir(project_dir)
    md_path = ldir / f"{link_id}.md"
    md_body = (
        f"# {extracted_title}\n\n"
        f"- URL: {clean_url}\n"
        f"- 文档类型: {fetched['doc_type']}\n"
        f"- 来源方式: {source_mode}\n"
        f"- 备注: {note.strip() or '无'}\n"
        f"- 更新时间: {_now_iso()}\n\n"
        f"## 正文摘录\n\n{extracted_text or '（需要登录后提取或手动补充摘要）'}\n"
    )
    md_path.write_text(md_body, encoding="utf-8")

    record = {
        "id": link_id,
        "url": clean_url,
        "doc_type": fetched["doc_type"],
        "title": extracted_title,
        "note": (note or "").strip(),
        "source_mode": source_mode,
        "char_count": len(extracted_text),
        "excerpt": extracted_text[:600],
        "content": extracted_text[:12000],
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
