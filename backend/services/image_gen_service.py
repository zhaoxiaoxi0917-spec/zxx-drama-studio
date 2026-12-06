"""Gate 1 image asset prompt builder (05-图像资产提示词) & Gemini 3 local direct image generation."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image

from backend.config import DEFAULT_GEMINI_IMAGE_MODEL, WORKSPACE_ROOT
from backend.services.settings_service import (
    get_request_byok_gemini_key,
    load_settings,
    resolve_effective_api_key,
)
from backend.services.workspace_scanner import is_path_in_allowed_roots, load_project_assets


def _ensure_allowed_asset_path(target: Path, project_dir: Path) -> Path:
    resolved = target.resolve()
    if not is_path_in_allowed_roots(resolved, extra_roots=(project_dir,)):
        raise ValueError("仅允许引用工作区或当前剧目目录内的图片文件")
    return resolved


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_slug(name: str) -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name.strip()).strip("_")
    return slug[:60] or "asset"


def gemini_auth_status() -> dict[str, Any]:
    byok = get_request_byok_gemini_key()
    cfg = load_settings()
    if byok:
        return {
            "configured": True,
            "model": cfg.get("image", {}).get("model") or DEFAULT_GEMINI_IMAGE_MODEL,
            "source": "BYOK (当前会话)",
        }
    settings_key = (cfg.get("image", {}).get("api_key") or "").strip() or (
        (cfg.get("llm", {}).get("api_key") or "").strip() if cfg.get("llm", {}).get("provider") == "gemini" else ""
    )
    env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    key = settings_key or env_key
    source = (
        "settings.json"
        if settings_key
        else ("GEMINI_API_KEY" if os.environ.get("GEMINI_API_KEY") else ("GOOGLE_API_KEY" if os.environ.get("GOOGLE_API_KEY") else "未配置"))
    )
    return {
        "configured": bool(key),
        "model": cfg.get("image", {}).get("model") or DEFAULT_GEMINI_IMAGE_MODEL,
        "source": source,
    }


def build_asset_prompt_05(
    category: str,
    name: str,
    flag: str = "",
    eps: list[int] | None = None,
    base_image_path: str = "",
    extra_notes: str = "",
) -> dict[str, Any]:
    """Generate a ready-to-use 05-图像资产提示词 prompt with protected regions & base image info."""
    ep_tag = f"EP{eps[0]:02d}" if eps else "EP01"
    is_edit = bool(base_image_path) or ("改" in flag or "脸变了" in flag or "去" in flag or "太" in flag)
    action_type = "修改" if is_edit else "新建"

    if category == "prop":
        ratio = "1:1"
        prompt = (
            f"【{ep_tag} {name}｜道具{action_type}】\n"
            f"孤立实拍影视道具静帧，主体为「{name}」，居中完整呈现，无人物、无手部、无多余背景杂物，"
            f"纯中性浅灰影棚无缝底，柔和漫射主光配自然金属/材质高光，真实物理反光与微细表面肌理，"
            f"写实电影级 8K 细节，无文字水印、无额外包装字样。"
        )
    elif category == "scene":
        ratio = "9:16"
        prompt = (
            f"【{ep_tag} {name}｜场景{action_type}】\n"
            f"空场建立图，9:16 竖屏电影级写实摄影，严禁出现任何人物或群演。"
            f"空间主体为「{name}」，强调真实建筑纵深、可见墙面与地面透视、明确固定物理主光方向与自然阴影层次，"
            f"避免过重滤镜与虚假塑料反光，保留真实材质颗粒与空气透视。"
        )
    else:
        ratio = "9:16"
        prompt = (
            f"【{ep_tag} {name}｜人设{action_type}】\n"
            f"真人影视角色标准定妆参考图，9:16 竖屏中近景至全身清晰呈现，「{name}」。"
            f"严格锁定角色面部五官特征、年龄感与发型轮廓，自然哑光真实肤质（脸不涂亮、不过度磨皮），"
            f"服装版型、面料褶皱与配饰准确还原，中性棚拍柔光，无杂乱背景、无文字水印。"
        )

    if flag:
        prompt += f"\n定向修正要求：{flag}。"
    if is_edit:
        prompt += "\n保护区约束：除上述明确修改项外，严格保持底图的构图、机位、主体比例、光色基调与其余陈设不变。"
    if extra_notes.strip():
        prompt += f"\n补充说明：{extra_notes.strip()}"

    return {
        "title": f"{ep_tag}_{name}_{category}_{action_type}",
        "category": category,
        "action_type": action_type,
        "recommended_ratio": ratio,
        "base_image_path": base_image_path,
        "prompt": prompt,
        "xiaoice_fallback_payload": {
            "channel": "xiaoice_t2i",
            "model": DEFAULT_GEMINI_IMAGE_MODEL,
            "alternative_model": "gpt-image-2.6-sunburst",
            "image_count": 1,
            "aspect_ratio": ratio,
            "prompt": prompt,
            "base_image_path": base_image_path or None,
        },
    }


def generate_image_gemini3(
    project_dir: Path,
    asset_key: str,
    name: str,
    prompt: str,
    aspect_ratio: str = "9:16",
    model: str = DEFAULT_GEMINI_IMAGE_MODEL,
    base_image_path: str = "",
) -> dict[str, Any]:
    """Generate or edit an asset image locally using Gemini 3 via google-genai SDK."""
    api_key = resolve_effective_api_key("image")
    if not api_key:
        raise RuntimeError(
            "未检测到 Gemini API 密钥。请在「API 与自动化设置」填入密钥，或在终端 export GEMINI_API_KEY=... 后重启工作台，"
            "或切换为「小冰文生图辅助」通道。"
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents: list[Any] = [prompt]
    if base_image_path:
        bpath = _ensure_allowed_asset_path(Path(base_image_path), project_dir)
        if bpath.exists() and bpath.is_file():
            contents.append(Image.open(bpath))

    config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
    )

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=config,
    )

    image_bytes = None
    mime_type = "image/png"
    for candidate in getattr(response, "candidates", []) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", []) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                image_bytes = inline.data
                mime_type = getattr(inline, "mime_type", "image/png") or "image/png"
                break
        if image_bytes:
            break

    if not image_bytes:
        raise RuntimeError(f"Gemini 模型 ({model}) 未返回图像数据，请检查提示词或配额。")

    out_dir = project_dir / "_workflow" / "generated_assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext = ".jpg" if "jpeg" in mime_type else ".png"
    out_path = out_dir / f"{_safe_slug(name)}_{ts}{ext}"

    # Verify valid image and save
    img = Image.open(io.BytesIO(image_bytes))
    img.save(out_path)
    width, height = img.size

    record = {
        "asset_key": asset_key,
        "name": name,
        "channel": "gemini3_local",
        "model": model,
        "aspect_ratio": aspect_ratio,
        "prompt": prompt,
        "base_image_path": base_image_path or None,
        "candidate_path": str(out_path),
        "width": width,
        "height": height,
        "status": "candidate",
        "created_at": _now_iso(),
    }
    _append_manifest_candidate(project_dir, record)
    return record


def _load_manifest(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "_workflow" / "asset_manifest.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"items": {}, "history": []}


def _save_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    wf_dir = project_dir / "_workflow"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / "asset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _append_manifest_candidate(project_dir: Path, record: dict[str, Any]) -> None:
    manifest = _load_manifest(project_dir)
    key = record["asset_key"]
    entry = manifest["items"].setdefault(key, {"version": 0, "adopted_path": None, "candidates": []})
    entry["candidates"].insert(0, record)
    manifest["history"].insert(0, {"event": "generated", **record})
    _save_manifest(project_dir, manifest)


def adopt_asset_candidate(
    project_dir: Path,
    asset_key: str,
    candidate_path: str,
    note: str = "",
) -> dict[str, Any]:
    """Adopt a generated/edited image candidate and bump version in asset_manifest.json."""
    cpath = _ensure_allowed_asset_path(Path(candidate_path), project_dir)
    if not cpath.exists() or not cpath.is_file():
        raise FileNotFoundError(f"候选图文件不存在: {candidate_path}")

    manifest = _load_manifest(project_dir)
    entry = manifest["items"].setdefault(asset_key, {"version": 0, "adopted_path": None, "candidates": []})
    entry["version"] = int(entry.get("version", 0)) + 1
    entry["previous_path"] = entry.get("adopted_path")
    entry["adopted_path"] = str(cpath)
    entry["adopted_at"] = _now_iso()
    entry["status"] = "adopted"
    if note:
        entry["note"] = note

    manifest["history"].insert(
        0,
        {
            "event": "adopted",
            "asset_key": asset_key,
            "version": entry["version"],
            "adopted_path": str(cpath),
            "at": entry["adopted_at"],
        },
    )
    # Mirror adopted image into Desktop Helper folder (02_场景资产 / 03_道具资产 / 04_人设索引) if present
    cat_prefix = asset_key.split("::", 1)[0] if "::" in asset_key else ""
    cat_folder = {
        "scene": project_dir / "02_场景资产",
        "prop": project_dir / "03_道具资产",
        "cast": project_dir / "04_人设索引",
    }.get(cat_prefix)
    if cat_folder and cat_folder.is_dir():
        asset_name = asset_key.split("::", 1)[-1]
        mirrored = cat_folder / f"{_safe_slug(asset_name)}_v{entry['version']}{cpath.suffix}"
        try:
            shutil.copy2(cpath, mirrored)
            entry["helper_folder_path"] = str(mirrored)
        except OSError:
            pass

    _save_manifest(project_dir, manifest)
    return entry


def _load_download_index(project_dir: Path) -> dict[str, Any]:
    idx_path = project_dir / "_workflow" / "asset_download_index.json"
    if idx_path.exists():
        try:
            data = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("items", {})
                data.setdefault("by_sha256", {})
                data.setdefault("by_url", {})
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {"items": {}, "by_sha256": {}, "by_url": {}}


def _save_download_index(project_dir: Path, idx: dict[str, Any]) -> None:
    wf_dir = project_dir / "_workflow"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / "asset_download_index.json").write_text(
        json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _select_best_asset_url(item: dict[str, Any]) -> tuple[str, str]:
    """Always prioritize handcrafted column URL over fallback/machine-generated URL."""
    hand_urls = item.get("handcrafted_urls") or []
    if hand_urls and isinstance(hand_urls, list) and str(hand_urls[0]).strip():
        return str(hand_urls[0]).strip(), "手搓"
    img_url = str(item.get("image_url") or "").strip()
    if img_url:
        tier = "手搓" if item.get("handcrafted") else "原图"
        return img_url, tier
    fb_urls = item.get("fallback_urls") or []
    if fb_urls and isinstance(fb_urls, list) and str(fb_urls[0]).strip():
        return str(fb_urls[0]).strip(), "机跑"
    return "", ""


def _is_safe_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _category_dest_dir(project_dir: Path, category: str) -> Path:
    mapping = {
        "scene": project_dir / "02_场景资产",
        "scenes": project_dir / "02_场景资产",
        "prop": project_dir / "03_道具资产",
        "props": project_dir / "03_道具资产",
        "cast": project_dir / "04_人设索引",
    }
    dest = mapping.get(category.lower(), project_dir / "02_场景资产")
    dest.mkdir(parents=True, exist_ok=True)
    return dest


async def _fetch_image_bytes(url: str) -> bytes:
    """Fetch image bytes via direct HTTP; fall back to authenticated Chrome CDP tab fetch on 401/403/HTML login."""
    http_error: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url)
            ctype = (resp.headers.get("content-type") or "").lower()
            if resp.status_code < 400 and "text/html" not in ctype:
                return resp.content
            http_error = RuntimeError(f"HTTP {resp.status_code}" if resp.status_code >= 400 else "返回了登录页 HTML 而非图片")
    except Exception as exc:
        http_error = exc

    # Fallback: use authenticated Chrome tab cookies (e.g. Feishu internal-api-drive-stream)
    from backend.services.cdp_service import fetch_authenticated_image_via_cdp

    cdp_bytes = await fetch_authenticated_image_via_cdp(url)
    if cdp_bytes:
        return cdp_bytes
    raise http_error or RuntimeError("图片下载失败")


def _normalize_asset_category(raw_cat: str) -> str:
    c = (raw_cat or "scene").strip().lower()
    if c in ("scenes", "scene"):
        return "scene"
    if c in ("props", "prop"):
        return "prop"
    if c in ("cast", "role", "character"):
        return "cast"
    return c


def _parse_ep_number(eps: Any, fallback: int | None = None) -> int:
    if isinstance(eps, list) and eps:
        first = eps[0]
        if isinstance(first, int):
            return first
        m = re.search(r"\d+", str(first))
        if m:
            return int(m.group(0))
    return int(fallback) if fallback else 1


async def download_project_assets(
    project_dir: Path,
    items: list[dict[str, Any]] | None = None,
    categories: list[str] | None = None,
    episode: int | None = None,
) -> dict[str, Any]:
    """One-click download needed scene/prop/cast images into 02_场景资产 / 03_道具资产 with handcrafted priority & SHA-256 dedup."""
    targets: list[dict[str, Any]] = []
    if items is not None:
        targets = list(items)
    else:
        cats = set(c.lower() for c in (categories or ["scenes", "props"]))
        assets = load_project_assets(project_dir)
        if "scenes" in cats or "scene" in cats:
            for s in assets.get("scenes", {}).get("items") or assets.get("scenes", {}).get("ep01_scenes") or []:
                if episode is not None and s.get("eps") and episode not in s["eps"]:
                    continue
                targets.append({"category": "scene", **s})
        if "props" in cats or "prop" in cats:
            for p in assets.get("props", {}).get("items") or assets.get("props", {}).get("ep01_props") or []:
                if episode is not None and p.get("eps") and episode not in p["eps"]:
                    continue
                targets.append({"category": "prop", **p})
        if "cast" in cats:
            for c in assets.get("cast", {}).get("items") or assets.get("cast", {}).get("ep01_cast") or []:
                if episode is not None and c.get("eps") and episode not in c["eps"]:
                    continue
                targets.append({"category": "cast", **c})

    index = _load_download_index(project_dir)
    downloaded: list[dict[str, Any]] = []
    reused: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for item in targets:
        cat = _normalize_asset_category(str(item.get("category") or "scene"))
        name = str(item.get("name") or "").strip() or "未命名资产"
        ep_num = _parse_ep_number(item.get("eps"), episode)
        ep_tag = f"EP{ep_num:02d}"
        asset_key = f"{cat}::{name}"
        url, source_tier = _select_best_asset_url(item)

        if not url:
            skipped.append({"asset_key": asset_key, "name": name, "category": cat, "reason": "无可用下载链接（需先在 Chrome 提表或手动补图）"})
            continue
        if not _is_safe_http_url(url):
            failed.append({"asset_key": asset_key, "name": name, "category": cat, "url": url, "reason": "仅允许 http/https 图片链接"})
            continue

        # 1) Fast URL-level reuse check
        existing_by_url = index["by_url"].get(url)
        if existing_by_url and Path(existing_by_url).exists():
            rec = {
                "asset_key": asset_key,
                "name": name,
                "category": cat,
                "source_tier": source_tier,
                "url": url,
                "local_path": existing_by_url,
                "reused": True,
                "reason": "复用本地已下载原图（URL 命中）",
            }
            index["items"][asset_key] = rec
            reused.append(rec)
            continue

        # 2) Fetch bytes & verify image integrity + SHA-256 dedup
        try:
            raw = await _fetch_image_bytes(url)
            img = Image.open(io.BytesIO(raw))
            fmt = (img.format or "PNG").lower()
            ext = ".jpg" if fmt in ("jpeg", "jpg") else (".webp" if fmt == "webp" else ".png")
            width, height = img.size
            sha = hashlib.sha256(raw).hexdigest()

            existing_by_sha = index["by_sha256"].get(sha)
            if existing_by_sha and Path(existing_by_sha).exists():
                index["by_url"][url] = existing_by_sha
                rec = {
                    "asset_key": asset_key,
                    "name": name,
                    "category": cat,
                    "source_tier": source_tier,
                    "url": url,
                    "sha256": sha,
                    "width": width,
                    "height": height,
                    "local_path": existing_by_sha,
                    "reused": True,
                    "reason": "复用本地完全一致原图（SHA-256 去重）",
                }
                index["items"][asset_key] = rec
                reused.append(rec)
                continue

            dest_dir = _category_dest_dir(project_dir, cat)
            fname = f"{ep_tag}_{_safe_slug(name)}_{source_tier}_{sha[:8]}{ext}"
            out_path = dest_dir / fname
            out_path.write_bytes(raw)

            rec = {
                "asset_key": asset_key,
                "name": name,
                "category": cat,
                "source_tier": source_tier,
                "url": url,
                "sha256": sha,
                "width": width,
                "height": height,
                "local_path": str(out_path),
                "reused": False,
                "downloaded_at": _now_iso(),
            }
            index["by_sha256"][sha] = str(out_path)
            index["by_url"][url] = str(out_path)
            index["items"][asset_key] = rec
            downloaded.append(rec)
        except Exception as exc:
            failed.append({"asset_key": asset_key, "name": name, "category": cat, "url": url, "reason": str(exc)})

    _save_download_index(project_dir, index)
    return {
        "ok": True,
        "downloaded_count": len(downloaded),
        "reused_count": len(reused),
        "skipped_count": len(skipped),
        "failed_count": len(failed),
        "downloaded": downloaded,
        "reused": reused,
        "skipped": skipped,
        "failed": failed,
    }


async def capture_xiaoice_image_to_project(
    project_dir: Path,
    asset_key: str,
    name: str,
    image_url: str = "",
    prompt: str = "",
) -> dict[str, Any]:
    """Pull back a generated image from the open Xiaoice Chrome tab directly into the Studio canvas & disk."""
    from backend.services.cdp_service import extract_xiaoice_generated_images

    available: list[dict[str, Any]] = []
    target_url = (image_url or "").strip()
    if not target_url:
        scan = await extract_xiaoice_generated_images()
        available = scan.get("images") or []
        if not available:
            raise RuntimeError("当前小冰页面尚未检出生成结果大图（>=140px），请在小冰页面完成生图后再点「回抓结果图」。")
        target_url = str(available[0].get("url") or "").strip()

    if not _is_safe_http_url(target_url):
        raise ValueError(f"无效的小冰结果图地址: {target_url}")

    raw = await _fetch_image_bytes(target_url)
    img = Image.open(io.BytesIO(raw))
    width, height = img.size
    fmt = (img.format or "PNG").lower()
    ext = ".jpg" if fmt in ("jpeg", "jpg") else (".webp" if fmt == "webp" else ".png")

    out_dir = project_dir / "_workflow" / "generated_assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = out_dir / f"{_safe_slug(name)}_xiaoice_{ts}{ext}"
    out_path.write_bytes(raw)

    record = {
        "asset_key": asset_key,
        "name": name,
        "channel": "xiaoice_t2i_capture",
        "model": "xiaoice_web",
        "aspect_ratio": f"{width}:{height}",
        "prompt": prompt,
        "source_url": target_url,
        "base_image_path": None,
        "candidate_path": str(out_path),
        "width": width,
        "height": height,
        "status": "candidate",
        "created_at": _now_iso(),
    }
    _append_manifest_candidate(project_dir, record)
    return {"ok": True, "record": record, "available_images": available[:12]}
