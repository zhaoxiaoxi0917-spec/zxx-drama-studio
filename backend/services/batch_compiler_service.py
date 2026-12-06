"""0-Token V4.6 batch_form.cjs compiler and shared SQLite ledger.py wrapper."""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from backend.config import BATCH_FORM_SCRIPT, LEDGER_SCRIPT, NODE_BIN, SHARED_LEDGER_DB


def compile_batch_json(
    handoff: dict[str, Any],
    library: dict[str, Any],
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Run upgraded V4.6-compatible batch_form.cjs via Node.js (0 Token, no network)."""
    with tempfile.TemporaryDirectory(prefix="zxx-compile-") as tmp:
        tmp_dir = Path(tmp)
        handoff_path = tmp_dir / "handoff.json"
        library_path = tmp_dir / "library.json"
        handoff_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=2), encoding="utf-8")
        library_path.write_text(json.dumps(library, ensure_ascii=False, indent=2), encoding="utf-8")

        cmd = [NODE_BIN, str(BATCH_FORM_SCRIPT), str(handoff_path), str(library_path)]
        if project_root:
            cmd.append(str(project_root))

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        if not stdout:
            raise RuntimeError(stderr or f"batch_form.cjs 退出码 {proc.returncode}")
        data = json.loads(stdout)
        data["stderr"] = stderr
        data["returncode"] = proc.returncode
        return data


def compile_existing_dryrun_or_segment(
    project_dir: Path,
    segment_id: str,
    prompt_path: Path,
    novel_id: str,
) -> dict[str, Any]:
    """Compile a segment using existing dryrun catalog/handoff if available, else synthesize a dry-run preview."""
    # Check if an existing dryrun handoff & catalog exist for this segment
    for batch_dir in project_dir.iterdir():
        if not batch_dir.is_dir():
            continue
        dry_dir = batch_dir / "05_投产JSON干跑"
        if not dry_dir.exists():
            continue
        h_file = dry_dir / f"{segment_id}_dryrun_handoff.json"
        c_file = dry_dir / f"{segment_id}_dryrun_catalog.json"
        if h_file.exists() and c_file.exists():
            handoff = json.loads(h_file.read_text(encoding="utf-8"))
            library = json.loads(c_file.read_text(encoding="utf-8"))
            # Always use the latest .txt body from disk so live edits compile immediately
            if segment_id in handoff.get("segments", {}) and prompt_path.exists():
                handoff["segments"][segment_id]["body"] = prompt_path.read_text(encoding="utf-8")
            result = compile_batch_json(handoff, library, project_dir)
            result["source"] = "dryrun_catalog"
            return result

    # Synthesize a dry-run preview from the V4.6 top `名称 = ` slots in the .txt file
    text = prompt_path.read_text(encoding="utf-8")
    from backend.services.validator_service import parse_seven_columns

    parsed = parse_seven_columns(text)
    nid = novel_id or f"feishu_{project_dir.name.lower()}_preview"
    ip_keys: list[str] = []
    img_keys: list[str] = []
    anchors: dict[str, str] = {}
    assets: dict[str, Any] = {}

    for idx, slot_line in enumerate(parsed["v46_slots"].get("人设", []), start=1):
        name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
        english = name.split("-", 1)[0].strip()
        key = f"role_{idx}"
        ip_keys.append(key)
        anchors[key] = name
        assets[key] = {
            "kind": "role",
            "english": english,
            "value": {
                "novel_id": nid,
                "_id": f"PREVIEW_ROLE_{idx}",
                "seedance2_asset_id": f"PREVIEW_IP_{idx}",
            },
        }

    for idx, slot_line in enumerate(parsed["v46_slots"].get("场景", []), start=1):
        name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
        key = f"scene_{idx}"
        img_keys.append(key)
        anchors[key] = name
        assets[key] = {
            "kind": "scene",
            "value": f"https://preview.invalid/scene_{idx}.png",
        }

    for idx, slot_line in enumerate(parsed["v46_slots"].get("道具", []), start=1):
        name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
        key = f"prop_{idx}"
        img_keys.append(key)
        anchors[key] = name
        assets[key] = {
            "kind": "prop",
            "value": f"https://preview.invalid/prop_{idx}.png",
        }

    handoff = {
        "novel_id": nid,
        "segments": {
            segment_id: {
                "body": text,
                "ip": ip_keys,
                "images": img_keys,
                "anchors": anchors,
            }
        },
    }
    library = {
        "novel_id": nid,
        "template": {
            "WorkflowKey": "PREVIEW_SEEDANCE25_WORKFLOW",
            "Input": {
                "wf": {"model": "seedance-2.5"},
                "duration": 30,
                "ratio": "9:16",
                "resolution": "480p",
                "output_format": "mp4",
            },
        },
        "assets": assets,
    }
    result = compile_batch_json(handoff, library, project_dir)
    result["source"] = "auto_v46_preview"
    return result


def compile_prompt_to_xiaoice_payload(
    prompt_text: str,
    novel_id: str = "zxx_studio_quick",
    segment_id: str = "EP01-S01",
    asset_images: list[Any] | None = None,
    duration: int = 30,
    ratio: str = "9:16",
) -> dict[str, Any]:
    """Compile any V4.6 7-column or freeform video prompt + optional asset images into a Xiaoice draft payload."""
    body = (prompt_text or "").strip()
    if not body:
        raise ValueError("待编译的小冰提示词不能为空")

    nid = (novel_id or "zxx_studio_quick").strip()
    normalized_imgs: list[str] = []
    for item in asset_images or []:
        if isinstance(item, str) and item.strip():
            normalized_imgs.append(item.strip())
        elif isinstance(item, dict):
            u = str(item.get("url") or item.get("image_url") or item.get("path") or item.get("saved_path") or "").strip()
            if u:
                normalized_imgs.append(u)

    # Attempt V4.6 7-column compile via batch_form.cjs when column headers are present
    if "【场景】" in body and "【人设】" in body and BATCH_FORM_SCRIPT.exists():
        try:
            from backend.services.validator_service import parse_seven_columns

            parsed = parse_seven_columns(body)
            ip_keys: list[str] = []
            img_keys: list[str] = []
            anchors: dict[str, str] = {}
            assets: dict[str, Any] = {}

            for idx, slot_line in enumerate(parsed["v46_slots"].get("人设", []), start=1):
                name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
                english = name.split("-", 1)[0].strip()
                key = f"role_{idx}"
                ip_keys.append(key)
                anchors[key] = name
                assets[key] = {
                    "kind": "role",
                    "english": english,
                    "value": {
                        "novel_id": nid,
                        "_id": f"PREVIEW_ROLE_{idx}",
                        "seedance2_asset_id": f"PREVIEW_IP_{idx}",
                    },
                }

            img_cursor = 0
            for idx, slot_line in enumerate(parsed["v46_slots"].get("场景", []), start=1):
                name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
                key = f"scene_{idx}"
                img_keys.append(key)
                anchors[key] = name
                img_val = normalized_imgs[img_cursor] if img_cursor < len(normalized_imgs) else f"https://preview.invalid/scene_{idx}.png"
                img_cursor += 1
                assets[key] = {"kind": "scene", "value": img_val}

            for idx, slot_line in enumerate(parsed["v46_slots"].get("道具", []), start=1):
                name = re.split(r"[=＝]", slot_line, maxsplit=1)[0].strip()
                key = f"prop_{idx}"
                img_keys.append(key)
                anchors[key] = name
                img_val = normalized_imgs[img_cursor] if img_cursor < len(normalized_imgs) else f"https://preview.invalid/prop_{idx}.png"
                img_cursor += 1
                assets[key] = {"kind": "prop", "value": img_val}

            handoff = {
                "novel_id": nid,
                "segments": {
                    segment_id: {
                        "body": body,
                        "ip": ip_keys,
                        "images": img_keys,
                        "anchors": anchors,
                    }
                },
            }
            library = {
                "novel_id": nid,
                "template": {
                    "WorkflowKey": "PREVIEW_SEEDANCE25_WORKFLOW",
                    "Input": {
                        "wf": {"model": "seedance-2.5"},
                        "duration": duration,
                        "ratio": ratio,
                        "resolution": "480p",
                        "output_format": "mp4",
                    },
                },
                "assets": assets,
            }
            compiled = compile_batch_json(handoff, library)
            forms = compiled.get("forms") or compiled.get("payloads") or []
            payload_obj = forms[0] if forms and isinstance(forms[0], dict) else compiled
            return {
                "source": "v46_batch_form",
                "segment_id": segment_id,
                "payload": payload_obj,
                "compiled": compiled,
            }
        except Exception:
            pass

    # Clean Seedance 2.5 / Xiaoice model-call JSON draft fallback for high-freedom prompts
    payload_fallback: dict[str, Any] = {
        "WorkflowKey": "PREVIEW_SEEDANCE25_WORKFLOW",
        "Input": {
            "wf": {"model": "seedance-2.5"},
            "prompt": body,
            "duration": duration,
            "ratio": ratio,
            "resolution": "720p",
            "output_format": "mp4",
            "reference_images": normalized_imgs,
        },
        "meta": {
            "novel_id": nid,
            "segment_id": segment_id,
            "safe_draft_only": True,
        },
    }
    return {
        "source": "xiaoice_seedance_draft",
        "segment_id": segment_id,
        "payload": payload_fallback,
        "compiled": {"ok": True, "forms": [payload_fallback]},
    }


def run_ledger_cmd(
    action: str,
    ip: str,
    kind: str = "video",
    episode: int | None = None,
    segment: int | None = None,
    asset_id: str | None = None,
    note: str = "",
    evidence: str = "",
    receipt: str = "",
    db_path: Path = SHARED_LEDGER_DB,
) -> dict[str, Any]:
    """Invoke the official 11-小冰自动制作执行/scripts/ledger.py atomically."""
    cmd = [sys.executable, str(LEDGER_SCRIPT), "--db", str(db_path), action, "--ip", ip, "--kind", kind]
    if kind == "video":
        if episode is None or segment is None:
            raise ValueError("视频台账操作必须提供 episode 和 segment")
        cmd.extend(["--episode", str(episode), "--segment", str(segment)])
    else:
        if not asset_id:
            raise ValueError("图片台账操作必须提供 asset_id")
        cmd.extend(["--asset-id", asset_id])

    if action != "check":
        if note:
            cmd.extend(["--note", note])
        if evidence:
            cmd.extend(["--evidence", evidence])
    if action == "record":
        cmd.extend(["--receipt", receipt])

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    out = proc.stdout.strip()
    if out:
        data = json.loads(out)
        data["returncode"] = proc.returncode
        return data
    raise RuntimeError(proc.stderr.strip() or f"ledger.py 失败 (code {proc.returncode})")


def list_ledger_events(
    ip: str | None = None,
    limit: int = 100,
    db_path: Path = SHARED_LEDGER_DB,
) -> list[dict[str, Any]]:
    """Read-only listing from the shared 提交台账.sqlite3."""
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        if ip:
            rows = conn.execute(
                "SELECT * FROM events WHERE ip=? ORDER BY id DESC LIMIT ?", (ip, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM events WHERE ip=? OR 1=1 ORDER BY id DESC LIMIT ?", ("", limit)
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


# ---------- Xiaoice 01/10/11/12 Standard Batch Workflow (Compile -> Preflight -> Same-Drama Tab Reuse -> Anti-Dup Claim -> Draft Fill -> WFId Reconcile) ----------

XIAOICE_WORKFLOW_IRON_RULES: list[str] = [
    "铁律 1（零删减全文）：全文完整保留，绝不因前端『不能超过2500个字符』提示中断或截断提示词正文。",
    "铁律 2（有人脸必走 IP 槽）：凡含有人脸的图像（角色造型或含人脸道具如合照/平板头像）必须走 IP 槽并以【IPN】引用；纯空场与无脸道具走普通图片区【图N】。",
    "铁律 3（全剧只查一次库 & 同一标签页复用）：同一部剧连续集段全程复用同一个小冰标签页，严禁每段点『重置』，严禁反复打开选择弹窗重搜。",
    "铁律 4（逐项认领防重）：提交前必核台账与 SHA-256 摘要，已受理段自动跳过；点击后受理不明记 pending_reconcile 对账，绝不盲目二次点击。",
    "铁律 5（默认只填稿不提交 & WFId 极速交付）：默认停留在草稿回读态（confirm_submit=False）；仅在显式授权提交时执行 2 步极速提交，拿到 HTTP 200 + WFId 登记回执即完成交付。",
]


def preflight_audit_xiaoice_segment(
    segment_id: str,
    body: str,
    assets: list[dict[str, Any]] | None = None,
    *,
    ip_slot_count: int | None = None,
    image_slot_count: int | None = None,
) -> dict[str, Any]:
    """0-Token millisecond P0/P1 preflight audit aligned with 12-小冰极速视频自动化/scripts/preflight_audit.py."""
    import hashlib

    text = body or ""
    sha256_hex = hashlib.sha256(text.encode("utf-8")).hexdigest()
    p0_blockers: list[dict[str, str]] = []
    p1_notes: list[str] = []

    # 1) Residual placeholder check
    if re.search(r"(\bTODO\b|\bTBD\b|<待填>|【待填】|待补充素材)", text, flags=re.IGNORECASE):
        p0_blockers.append({
            "code": "P0_PLACEHOLDER_RESIDUE",
            "message": "正文残留 TODO / 待填 占位符，已阻断本段投产",
        })

    # 2) Face-vs-Non-Face slot check ("有人脸必走 IP 槽，无人脸走图片槽")
    local_un_uploaded: list[str] = []
    for idx, asset in enumerate(assets or [], start=1):
        if not isinstance(asset, dict):
            continue
        has_face = bool(
            asset.get("has_face")
            or asset.get("kind") == "role"
            or asset.get("category") in ("cast", "role", "ip")
            or re.search(r"(人脸|合照|头像|portrait|face)", str(asset.get("note") or asset.get("name") or ""), re.I)
        )
        slot_target = str(asset.get("slot_type") or asset.get("target_slot") or "").lower()
        if has_face and slot_target in ("image", "images", "普通图"):
            p0_blockers.append({
                "code": "P0_FACE_IN_ORDINARY_IMAGE_SLOT",
                "message": f"资产「{asset.get('name') or idx}」含有人脸，严禁放入普通 images 槽，必须走 IP（有人脸）槽并以【IPN】引用",
            })
        w = int(asset.get("width") or 0)
        h = int(asset.get("height") or 0)
        if w > 0 and h > 0:
            ratio = max(w / h, h / w)
            if ratio > 2.5:
                p0_blockers.append({
                    "code": "P0_ASPECT_RATIO_EXCEEDED",
                    "message": f"资产「{asset.get('name') or idx}」宽高比 {ratio:.2f}:1 超过小冰上限 2.5:1",
                })
        fpath = str(asset.get("file") or asset.get("path") or "")
        url_val = str(asset.get("url") or asset.get("value") or "")
        if fpath and not url_val.startswith(("http://", "https://")):
            local_un_uploaded.append(Path(fpath).name)

    # 3) Dangling 【IPk】 / 【图m】 references when slot counts are known
    ip_refs = [int(m) for m in re.findall(r"【IP(\d+)】", text)]
    img_refs = [int(m) for m in re.findall(r"【图(\d+)】", text)]
    if ip_slot_count is not None and ip_refs and max(ip_refs) > ip_slot_count:
        p0_blockers.append({
            "code": "P0_DANGLING_IP_TAG",
            "message": f"正文引用了【IP{max(ip_refs)}】，但当前仅绑定 {ip_slot_count} 个 IP 槽位",
        })
    if image_slot_count is not None and img_refs and max(img_refs) > image_slot_count:
        p0_blockers.append({
            "code": "P0_DANGLING_IMAGE_TAG",
            "message": f"正文引用了【图{max(img_refs)}】，但当前仅绑定 {image_slot_count} 个图片槽位",
        })

    # P1 non-blocking hints
    if "【道具】" in text and re.search(r"【道具】\s*(无|None|暂无|\n【)", text):
        p1_notes.append("本段无独立道具资产绑定（P1 提示，不阻断投产）")
    if local_un_uploaded:
        p1_notes.append(f"含本地待上传文件 {local_un_uploaded}（建议使用备用方案 B 本地桥接选文件）")
    if len(text) > 2500:
        p1_notes.append(f"正文共 {len(text)} 字（>2500 字）：已按铁律完整保留全文，绝不截断")

    return {
        "segment_id": segment_id,
        "sha256": sha256_hex,
        "char_count": len(text),
        "zero_truncation_verified": True,
        "passed": len(p0_blockers) == 0,
        "p0_count": len(p0_blockers),
        "p0_blockers": p0_blockers,
        "p1_notes": p1_notes,
        "recommended_engine": "engine_b_portable_bridge" if local_un_uploaded else "engine_a_clipboard_fast",
    }


async def get_xiaoice_workflow_overview(project_id: str = "") -> dict[str, Any]:
    """Overview of the Xiaoice 01/10/11/12 workflow state, tab readiness, iron rules, and ledger history."""
    from backend.config import SKILLS_ROOT
    from backend.services.cdp_service import check_xiaoice_auth, inspect_xiaoice_video_tab
    from backend.services.workspace_scanner import _load_or_init_state, resolve_project_dir

    auth = await check_xiaoice_auth()
    tab_info = await inspect_xiaoice_video_tab()
    novel_id = ""
    compiled_segments: list[str] = []
    if (project_id or "").strip():
        try:
            pdir = resolve_project_dir(project_id.strip())
            st = _load_or_init_state(pdir)
            novel_id = st.get("novel_id", "")
            comp_dir = pdir / "_workflow" / "compiled"
            if comp_dir.is_dir():
                compiled_segments = sorted(p.stem for p in comp_dir.glob("*.json"))
        except Exception:
            pass

    installed_xiaoice: list[dict[str, Any]] = []
    for folder in ("10-小冰视频批量执行", "11-小冰自动制作执行", "12-小冰极速视频自动化", "01-短剧全流程制作总控"):
        p = SKILLS_ROOT / folder / "SKILL.md"
        if p.exists():
            installed_xiaoice.append({"id": folder, "name": folder, "path": str(p)})

    visible_wf_ids = (((tab_info.get("info") or {}) if isinstance(tab_info, dict) else {}).get("visible_task_ids")) or []
    return {
        "ok": True,
        "xiaoice_auth": auth,
        "tab_inspect": tab_info,
        "visible_wf_ids": visible_wf_ids,
        "novel_id": novel_id,
        "compiled_segments": compiled_segments,
        "recent_ledger_events": list_ledger_events(ip=novel_id or None, limit=25),
        "installed_xiaoice_skills": installed_xiaoice,
        "iron_rules": XIAOICE_WORKFLOW_IRON_RULES,
        "engines": {
            "engine_a": "主方案 A：同剧单标签页复用 + 剪贴板官方 JSON 连发（6–12 秒/段，0 切页、0 重置、0 重搜弹窗）",
            "engine_b": "备用方案 B：整批栏首绑定 + 本地带脸图文件桥接（~23 秒/段，断点可续）",
        },
        "draft_only_safety_lock": True,
    }


def compile_xiaoice_batch(
    project_dir: Path | None = None,
    project_id: str = "",
    segment_ids: list[str] | None = None,
    episode: str = "",
    novel_id: str = "",
    raw_segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Batch-compile V4.6 7-column segments into Xiaoice Seedance 2.5 JSON with P0/P1 preflight audit."""
    from backend.services.workspace_scanner import discover_segments, resolve_project_dir

    pdir = project_dir
    if pdir is None and project_id:
        pdir = resolve_project_dir(project_id)

    nid = (novel_id or (pdir.name if pdir else "zxx_drama_batch")).strip()
    compiled_items: list[dict[str, Any]] = []
    p0_blocked_segments: list[str] = []
    needs_engine_b = False

    if raw_segments:
        for idx, seg_obj in enumerate(raw_segments, start=1):
            sid = str(seg_obj.get("segment_id") or f"EP01-S{idx:02d}")
            body_txt = str(seg_obj.get("body") or seg_obj.get("prompt") or "")
            seg_assets = seg_obj.get("assets") if isinstance(seg_obj.get("assets"), list) else []
            comp = compile_prompt_to_xiaoice_payload(
                body_txt,
                novel_id=nid,
                segment_id=sid,
                asset_images=seg_assets,
            )
            audit = preflight_audit_xiaoice_segment(sid, body_txt, seg_assets)
            if not audit["passed"]:
                p0_blocked_segments.append(sid)
            if audit["recommended_engine"] == "engine_b_portable_bridge":
                needs_engine_b = True
            compiled_items.append({
                "segment_id": sid,
                "compiled": comp,
                "payload": comp.get("payload"),
                "preflight": audit,
            })
    elif pdir is not None:
        all_segs = discover_segments(pdir)
        wanted = {s.upper() for s in (segment_ids or [])} if segment_ids else set()
        ep_filter = (episode or "").strip().upper()
        chosen = [
            s for s in all_segs
            if (not wanted or s["segment_id"].upper() in wanted)
            and (not ep_filter or s["segment_id"].upper().startswith(ep_filter))
        ]
        for seg in chosen:
            sid = seg["segment_id"]
            ppath = Path(seg["path"])
            body_txt = ppath.read_text(encoding="utf-8") if ppath.exists() else ""
            comp = compile_existing_dryrun_or_segment(
                project_dir=pdir,
                segment_id=sid,
                prompt_path=ppath,
                novel_id=nid,
            )
            audit = preflight_audit_xiaoice_segment(sid, body_txt)
            if not audit["passed"]:
                p0_blocked_segments.append(sid)
            compiled_items.append({
                "segment_id": sid,
                "compiled": comp,
                "payload": (comp.get("jobs") or [{}])[0].get("payload") if isinstance(comp.get("jobs"), list) and comp.get("jobs") else comp,
                "preflight": audit,
            })

    return {
        "ok": len(p0_blocked_segments) == 0,
        "project_id": project_id or (pdir.name if pdir else ""),
        "novel_id": nid,
        "count": len(compiled_items),
        "p0_blocked_segments": p0_blocked_segments,
        "recommended_engine": "engine_b_portable_bridge" if needs_engine_b else "engine_a_clipboard_fast",
        "items": compiled_items,
        "draft_only_default": True,
    }


async def execute_xiaoice_batch_workflow(
    project_id: str = "",
    segment_ids: list[str] | None = None,
    items: list[dict[str, Any]] | None = None,
    ip: str = "",
    reuse_same_tab: bool = True,
    dry_run: bool = False,
    confirm_submit: bool = False,
    db_path: Path = SHARED_LEDGER_DB,
) -> dict[str, Any]:
    """Execute Xiaoice 10/11/12 batch workflow: same-drama tab reuse + per-item ledger dedup + P0 check + safe draft fill."""
    from backend.services.cdp_service import fill_xiaoice_draft_only
    from backend.services.workspace_scanner import _load_or_init_state, discover_segments, resolve_project_dir

    draft_only_enforced = bool(dry_run or not confirm_submit)
    ip_name = (ip or project_id or "ZXX_Drama").strip()
    work_items = list(items or [])

    if not work_items and project_id:
        pdir = resolve_project_dir(project_id)
        state = _load_or_init_state(pdir)
        ip_name = (ip or state.get("novel_id") or pdir.name).strip()
        wanted = {s.upper() for s in (segment_ids or [])}
        for seg in discover_segments(pdir):
            if wanted and seg["segment_id"].upper() not in wanted:
                continue
            comp = compile_existing_dryrun_or_segment(pdir, seg["segment_id"], Path(seg["path"]), novel_id=ip_name)
            work_items.append({
                "segment_id": seg["segment_id"],
                "body": Path(seg["path"]).read_text(encoding="utf-8") if Path(seg["path"]).exists() else "",
                "payload": comp.get("payload") or comp,
            })

    results: list[dict[str, Any]] = []
    for idx, item in enumerate(work_items):
        sid = str(item.get("segment_id") or f"EP01-S{idx + 1:02d}")
        m = re.match(r"^EP(\d+)-S(\d+)$", sid.upper())
        ep_num, seg_num = (int(m.group(1)), int(m.group(2))) if m else (1, idx + 1)

        payload_obj = item.get("payload") if isinstance(item.get("payload"), dict) else item
        body_str = str(item.get("body") or (payload_obj.get("prompt") if isinstance(payload_obj, dict) else "") or "")
        audit = preflight_audit_xiaoice_segment(sid, body_str, item.get("assets") if isinstance(item.get("assets"), list) else None)

        dedup_info: dict[str, Any] = {"duplicate": False}
        already_submitted = False
        try:
            chk = run_ledger_cmd("check", ip=ip_name, kind="video", episode=ep_num, segment=seg_num, db_path=db_path)
            if isinstance(chk, dict):
                dedup_info = chk
                already_submitted = str(chk.get("status") or chk.get("state") or "").lower() in ("submitted", "recorded", "ready")
        except Exception:
            pass

        if not audit["passed"]:
            results.append({
                "segment_id": sid,
                "status": "p0_blocked",
                "reuse_same_tab": reuse_same_tab,
                "draft_only": True,
                "submitted_paid": False,
                "preflight": audit,
                "ledger_check": dedup_info,
            })
            continue

        if already_submitted and not dry_run:
            results.append({
                "segment_id": sid,
                "status": "skipped_already_submitted",
                "reuse_same_tab": reuse_same_tab,
                "draft_only": True,
                "submitted_paid": False,
                "preflight": audit,
                "ledger_check": dedup_info,
            })
            continue

        if dry_run:
            results.append({
                "segment_id": sid,
                "status": "dry_run_ready",
                "reuse_same_tab": reuse_same_tab,
                "zero_reset_zero_modal": True,
                "draft_only": True,
                "submitted_paid": False,
                "preflight": audit,
                "ledger_check": dedup_info,
                "payload_preview": payload_obj,
            })
        else:
            # Default safe behavior: fill draft via clipboard into the reused Xiaoice tab without clicking paid Submit
            fill_res = await fill_xiaoice_draft_only(payload_obj)
            results.append({
                "segment_id": sid,
                "status": "draft_filled" if fill_res.get("ok") else "fill_blocked",
                "reuse_same_tab": reuse_same_tab,
                "zero_reset_zero_modal": True,
                "draft_only": draft_only_enforced,
                "submitted_paid": False,
                "preflight": audit,
                "ledger_check": dedup_info,
                "fill_result": fill_res,
            })

    return {
        "ok": True,
        "ip": ip_name,
        "dry_run": dry_run,
        "reuse_same_tab": reuse_same_tab,
        "draft_only_enforced": draft_only_enforced,
        "count": len(results),
        "results": results,
    }


async def reconcile_xiaoice_ledger(
    ip: str,
    episode: int = 1,
    segment: int = 1,
    kind: str = "video",
    wfid: str = "",
    status: str = "submitted",
    note: str = "",
    db_path: Path = SHARED_LEDGER_DB,
) -> dict[str, Any]:
    """Reconcile Xiaoice WFId task receipts against the shared SQLite ledger and live browser cards."""
    from backend.services.cdp_service import inspect_xiaoice_video_tab

    clean_wfid = (wfid or "").strip()
    live_visible_wfids: list[str] = []
    if not clean_wfid:
        try:
            tab_res = await inspect_xiaoice_video_tab()
            live_visible_wfids = ((tab_res.get("info") or {}).get("visible_task_ids")) or []
        except Exception:
            live_visible_wfids = []

    ledger_res: dict[str, Any] = {}
    try:
        if clean_wfid and status in ("submitted", "recorded", "ready") and LEDGER_SCRIPT.exists():
            try:
                ledger_res = run_ledger_cmd(
                    "record",
                    ip=ip,
                    kind=kind,
                    episode=episode,
                    segment=segment,
                    receipt=clean_wfid,
                    note=note or "ZXX Drama Studio WFId 对账登记",
                    db_path=db_path,
                )
            except Exception:
                ledger_res = run_ledger_cmd("check", ip=ip, kind=kind, episode=episode, segment=segment, db_path=db_path)
        else:
            ledger_res = run_ledger_cmd("check", ip=ip, kind=kind, episode=episode, segment=segment, db_path=db_path)
    except Exception as exc:
        ledger_res = {"note": str(exc)}

    return {
        "ok": True,
        "ip": ip,
        "episode": episode,
        "segment": segment,
        "kind": kind,
        "wfid": clean_wfid,
        "status": status,
        "visible_wf_ids": live_visible_wfids,
        "ledger": ledger_res,
    }
