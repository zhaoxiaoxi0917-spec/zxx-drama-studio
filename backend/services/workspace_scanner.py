"""Zero-intrusion workspace discovery and project state persistence."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import SCRIPTS_PROJECTS_ROOT, STANDARD_HELPER_SUBDIRS, WORKSPACE_ROOT
from backend.services.settings_service import get_desktop_helper_root

SEGMENT_TXT_RE = re.compile(r"^(EP\d+-S\d+)(?:_.*)?\.txt$", re.IGNORECASE)
HELPER_ID_PREFIX = "helper__"
IGNORED_PROJECT_DIRS = {"ZXX_Drama_Studio", "zxx-drama-studio", "node_modules", "__pycache__"}
_STATE_LOCK = threading.RLock()


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def is_path_in_allowed_roots(target: Path, extra_roots: tuple[Path, ...] = ()) -> bool:
    """Check whether a resolved path lives inside WORKSPACE_ROOT, DESKTOP_HELPER_ROOT, or extra_roots."""
    resolved = target.resolve()
    roots = [WORKSPACE_ROOT.resolve(), get_desktop_helper_root().resolve(), *(r.resolve() for r in extra_roots)]
    return any(resolved == r or r in resolved.parents for r in roots)


def is_helper_workspace_project(project_dir: Path) -> bool:
    """Return True if project_dir uses the standardized Desktop Helper Workspace folder layout."""
    return (project_dir / "06_七栏提示词TXT").is_dir() or (project_dir / "02_场景资产").is_dir()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _find_batch_dir(project_dir: Path) -> Path | None:
    """Locate an existing batch subfolder like EP01-09_模拟批次 if present (1-2 levels deep)."""
    for child in sorted(project_dir.iterdir()):
        if child.is_dir() and not child.name.startswith(".") and child.name != "_workflow":
            if (child / "01_资产索引").exists() or (child / "03_七栏提示词").exists():
                return child
    for child in sorted(project_dir.iterdir()):
        if child.is_dir() and not child.name.startswith(".") and child.name != "_workflow":
            for grand in sorted(child.iterdir()):
                if grand.is_dir() and not grand.name.startswith("."):
                    if (grand / "01_资产索引").exists() or (grand / "03_七栏提示词").exists():
                        return grand
    return None


def _find_script_file(project_dir: Path) -> Path | None:
    for sub_name in ("01_原剧本", "前期分镜与模拟批次"):
        script_subdir = project_dir / sub_name
        if script_subdir.is_dir():
            sub_candidates = sorted(script_subdir.glob("*原剧本*.md")) or sorted(script_subdir.glob("*.md"))
            if sub_candidates:
                return sub_candidates[0]
    candidates = sorted(project_dir.glob("*原剧本*.md"))
    if candidates:
        return candidates[0]
    md_files = sorted(project_dir.glob("*.md"))
    return md_files[0] if md_files else None


def _load_or_init_state(project_dir: Path) -> dict[str, Any]:
    wf_dir = project_dir / "_workflow"
    state_file = wf_dir / "project_state.json"
    saved = _safe_read_json(state_file) or {}

    batch_dir = _find_batch_dir(project_dir)
    script_file = _find_script_file(project_dir)

    # Auto-detect URLs and novel_id from existing 01_资产索引 if not saved
    candidate_asset_dirs = [
        project_dir / "01_资产索引",
        *(([batch_dir / "01_资产索引"]) if batch_dir else []),
        wf_dir / "assets",
        wf_dir,
    ]
    scenes_data = next((d for d in (_safe_read_json(c / "scenes.json") for c in candidate_asset_dirs) if d), None)
    cast_data = next((d for d in (_safe_read_json(c / "cast.json") for c in candidate_asset_dirs) if d), None)
    props_data = next((d for d in (_safe_read_json(c / "props.json") for c in candidate_asset_dirs) if d), None)

    novel_id = (
        saved.get("novel_id")
        or (scenes_data or {}).get("ip")
        or (cast_data or {}).get("ip")
        or (props_data or {}).get("ip")
        or ""
    )

    helper_root = get_desktop_helper_root().resolve()
    in_helper = helper_root in project_dir.resolve().parents or is_helper_workspace_project(project_dir)

    saved_script = (saved.get("script_path") or "").strip()
    if saved_script and Path(saved_script).exists():
        resolved_script = saved_script
    else:
        resolved_script = str(script_file) if script_file else saved_script

    return {
        "id": project_dir.name,
        "name": saved.get("name") or project_dir.name.replace("_", " "),
        "root_dir": str(project_dir),
        "workspace_kind": "desktop_helper" if in_helper else "studio_legacy",
        "is_helper_workspace": in_helper,
        "batch_dir": str(batch_dir) if batch_dir else None,
        "script_path": resolved_script,
        "novel_id": novel_id,
        "scene_table_url": saved.get("scene_table_url") or (scenes_data or {}).get("source", ""),
        "cast_table_url": saved.get("cast_table_url") or (cast_data or {}).get("source", ""),
        "prop_table_url": saved.get("prop_table_url") or (props_data or {}).get("source", ""),
        "episode_range": saved.get("episode_range") or [1, 9],
        "gate1_approved": bool(saved.get("gate1_approved", False)),
        "gate2_approved_segments": saved.get("gate2_approved_segments", []),
        "segment_reviews": saved.get("segment_reviews", {}),
        "updated_at": saved.get("updated_at") or _now_iso(),
    }


def save_project_state(project_dir: Path, patch: dict[str, Any]) -> dict[str, Any]:
    with _STATE_LOCK:
        wf_dir = project_dir / "_workflow"
        wf_dir.mkdir(parents=True, exist_ok=True)
        current = _load_or_init_state(project_dir)
        current.update({k: v for k, v in patch.items() if v is not None})
        current["updated_at"] = _now_iso()
        state_file = wf_dir / "project_state.json"
        _atomic_write_json(state_file, current)
        return current


def list_projects(projects_root: Path | None = None, include_helper_root: bool = True) -> list[dict[str, Any]]:
    roots: list[tuple[bool, Path]] = []
    if projects_root is not None:
        roots.append((False, projects_root))
    else:
        roots.append((False, SCRIPTS_PROJECTS_ROOT))
        if include_helper_root:
            helper_root = get_desktop_helper_root()
            if helper_root.resolve() != SCRIPTS_PROJECTS_ROOT.resolve():
                roots.append((True, helper_root))

    seen_ids: set[str] = set()
    projects: list[dict[str, Any]] = []
    for is_helper_root, root in roots:
        if not root.exists():
            continue
        for child in sorted(root.iterdir()):
            if (
                not child.is_dir()
                or child.name.startswith(".")
                or child.name.startswith("_")
                or child.name in IGNORED_PROJECT_DIRS
            ):
                continue
            proj_id = child.name
            if proj_id in seen_ids:
                if is_helper_root:
                    proj_id = f"{HELPER_ID_PREFIX}{child.name}"
                else:
                    continue
            if proj_id in seen_ids:
                continue
            seen_ids.add(proj_id)
            state = _load_or_init_state(child)
            state["id"] = proj_id
            segments = discover_segments(child)
            state["segment_count"] = len(segments)
            projects.append(state)
    return projects


def resolve_project_dir(project_id: str, projects_root: Path | None = None) -> Path:
    if not project_id or "/" in project_id or "\\" in project_id or ".." in project_id:
        raise ValueError(f"无效剧目 ID: {project_id}")
    if projects_root is not None:
        raw_name = project_id[len(HELPER_ID_PREFIX):] if project_id.startswith(HELPER_ID_PREFIX) else project_id
        target = projects_root / raw_name
        if not target.exists() or not target.is_dir():
            raise FileNotFoundError(f"剧目目录不存在: {target}")
        return target

    if project_id.startswith(HELPER_ID_PREFIX):
        raw_name = project_id[len(HELPER_ID_PREFIX):]
        if not raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name:
            raise ValueError(f"无效剧目 ID: {project_id}")
        helper_target = get_desktop_helper_root() / raw_name
        if helper_target.exists() and helper_target.is_dir():
            return helper_target
        raise FileNotFoundError(f"剧目目录不存在: {helper_target}")

    # Check primary studio root first (preserves test isolation when SCRIPTS_PROJECTS_ROOT is monkeypatched)
    primary = SCRIPTS_PROJECTS_ROOT / project_id
    if primary.exists() and primary.is_dir():
        return primary

    helper_target = get_desktop_helper_root() / project_id
    if helper_target.exists() and helper_target.is_dir():
        return helper_target

    raise FileNotFoundError(f"剧目目录不存在: {primary}")


def create_project(
    name: str,
    script_path: str = "",
    novel_id: str = "",
    scene_table_url: str = "",
    cast_table_url: str = "",
    prop_table_url: str = "",
    episode_range: list[int] | None = None,
    projects_root: Path | None = None,
    use_desktop_helper: bool = False,
) -> dict[str, Any]:
    safe_id = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name.strip()).strip("_")
    if not safe_id:
        raise ValueError("剧目名称不能为空")
    if projects_root is not None:
        base_root = projects_root
    elif use_desktop_helper:
        base_root = get_desktop_helper_root()
    else:
        base_root = SCRIPTS_PROJECTS_ROOT

    project_dir = base_root / safe_id
    project_dir.mkdir(parents=True, exist_ok=True)
    if use_desktop_helper:
        for sub in STANDARD_HELPER_SUBDIRS:
            (project_dir / sub).mkdir(parents=True, exist_ok=True)
    else:
        (project_dir / "_workflow").mkdir(parents=True, exist_ok=True)

    state = save_project_state(
        project_dir,
        {
            "name": name.strip(),
            "script_path": script_path.strip(),
            "novel_id": novel_id.strip(),
            "scene_table_url": scene_table_url.strip(),
            "cast_table_url": cast_table_url.strip(),
            "prop_table_url": prop_table_url.strip(),
            "episode_range": episode_range or [1, 9],
        },
    )
    if (
        projects_root is None
        and use_desktop_helper
        and base_root.resolve() != SCRIPTS_PROJECTS_ROOT.resolve()
        and (SCRIPTS_PROJECTS_ROOT / safe_id).is_dir()
    ):
        state["id"] = f"{HELPER_ID_PREFIX}{safe_id}"
    return state


def discover_segments(project_dir: Path) -> list[dict[str, Any]]:
    """Find all 7-column .txt prompt segments in batch_dir/03_七栏提示词 and root."""
    found: dict[str, dict[str, Any]] = {}
    batch_dir = _find_batch_dir(project_dir)

    search_dirs: list[tuple[str, Path]] = []
    if (project_dir / "06_七栏提示词TXT").exists():
        search_dirs.append(("helper_txt", project_dir / "06_七栏提示词TXT"))
    if (project_dir / "04_分集七栏提示词").exists():
        search_dirs.append(("modern_txt", project_dir / "04_分集七栏提示词"))
    if batch_dir and (batch_dir / "03_七栏提示词").exists():
        search_dirs.append(("batch", batch_dir / "03_七栏提示词"))
    if (project_dir / "_workflow" / "prompts").exists():
        search_dirs.append(("workflow", project_dir / "_workflow" / "prompts"))
    search_dirs.append(("root", project_dir))

    qa_dirs: list[Path] = []
    if (project_dir / "07_独立审查报告").exists():
        qa_dirs.append(project_dir / "07_独立审查报告")
    if (project_dir / "05_独立质检").exists():
        qa_dirs.append(project_dir / "05_独立质检")
    if (project_dir / "_workflow" / "reviews").exists():
        qa_dirs.append(project_dir / "_workflow" / "reviews")
    if batch_dir and (batch_dir / "04_独立质检").exists():
        qa_dirs.append(batch_dir / "04_独立质检")

    dlg_dirs = []
    if (project_dir / "05_分段规划" / "dialogues").exists():
        dlg_dirs.append(project_dir / "05_分段规划" / "dialogues")
    if batch_dir and (batch_dir / "02_剧本与原声").exists():
        dlg_dirs.append(batch_dir / "02_剧本与原声")
    if (project_dir / "_workflow" / "dialogues").exists():
        dlg_dirs.append(project_dir / "_workflow" / "dialogues")

    for source_kind, directory in search_dirs:
        if not directory.exists():
            continue
        for txt in sorted(directory.glob("*.txt")):
            m = SEGMENT_TXT_RE.match(txt.name)
            if not m:
                continue
            seg_id = m.group(1).upper()
            # Keep first match from highest-priority directory (helper_txt > batch > workflow > root)
            if seg_id in found:
                continue

            dialogue_file = None
            ordered_dlg_dirs = (
                ([batch_dir / "02_剧本与原声", *dlg_dirs] if (source_kind == "batch" and batch_dir and (batch_dir / "02_剧本与原声").exists()) else dlg_dirs)
            )
            for ddir in ordered_dlg_dirs:
                for cand in (
                    ddir / f"{seg_id}_原声冻结清单.json",
                    ddir / f"{seg_id}_dialogue.json",
                ):
                    if cand.exists():
                        dialogue_file = str(cand)
                        break
                if dialogue_file:
                    break

            qa_report = None
            qa_score = None
            for qd in qa_dirs:
                for cand in (
                    *sorted(qd.glob(f"{seg_id}*独立审查*.md")),
                    *sorted(qd.glob(f"{seg_id}*质检*.md")),
                ):
                    qa_report = str(cand)
                    qa_score = _extract_qa_score(cand)
                    break
                if qa_report:
                    break

            stat = txt.stat()
            found[seg_id] = {
                "segment_id": seg_id,
                "filename": txt.name,
                "path": str(txt),
                "source_kind": source_kind,
                "size_bytes": stat.st_size,
                "mtime": stat.st_mtime,
                "dialogue_file": dialogue_file,
                "qa_report": qa_report,
                "qa_score": qa_score,
            }

    return sorted(found.values(), key=lambda x: x["segment_id"])


def _extract_qa_score(qa_md_path: Path) -> float | None:
    try:
        text = qa_md_path.read_text(encoding="utf-8")
    except OSError:
        return None
    for pattern in (
        r"总分[^\d]{0,12}(\d+(?:\.\d+)?)\s*/\s*100",
        r"综合评分[^\d]{0,12}(\d+(?:\.\d+)?)",
        r"(\d+(?:\.\d+)?)\s*分\s*[（(].*?(?:通过|PASS)",
    ):
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def load_project_assets(project_dir: Path) -> dict[str, Any]:
    """Load scenes, cast, props, and generated asset manifest."""
    batch_dir = _find_batch_dir(project_dir)
    wf_dir = project_dir / "_workflow"
    idx_dir = (batch_dir / "01_资产索引") if batch_dir and (batch_dir / "01_资产索引").exists() else wf_dir

    scenes = _safe_read_json(wf_dir / "scenes.json") or _safe_read_json(idx_dir / "scenes.json") or {}
    cast = _safe_read_json(wf_dir / "cast.json") or _safe_read_json(idx_dir / "cast.json") or {}
    props = _safe_read_json(wf_dir / "props.json") or _safe_read_json(idx_dir / "props.json") or {}
    manifest = _safe_read_json(wf_dir / "asset_manifest.json") or {"items": {}, "history": []}

    # Build unified flagged items list for Gate 1 review
    flagged: list[dict[str, Any]] = []
    cast_items = cast.get("items") or cast.get("ep01_cast") or []
    for item in cast_items:
        flag = item.get("flag", "")
        if flag and flag != "OK":
            severity = "P0" if ("缺图" in flag or (not item.get("handcrafted") and not item.get("fallback"))) else "WARN"
            flagged.append({
                "asset_key": f"cast::{item['name']}",
                "category": "cast",
                "name": item["name"],
                "eps": item.get("eps", []),
                "severity": severity,
                "flag": flag,
                "handcrafted": bool(item.get("handcrafted")),
                "fallback": item.get("fallback"),
                "manifest": manifest.get("items", {}).get(f"cast::{item['name']}"),
            })

    for note in scenes.get("notes", []):
        key = f"scene::{note['name']}"
        flagged.append({
            "asset_key": key,
            "category": "scene",
            "name": note["name"],
            "eps": [note["ep"]] if "ep" in note else [],
            "severity": "WARN",
            "flag": note.get("note", "需核查"),
            "handcrafted": True,
            "fallback": None,
            "manifest": manifest.get("items", {}).get(key),
        })

    for gap in props.get("gaps", []):
        name = gap.split("：", 1)[-1].split("（", 1)[0].strip() if "：" in gap else gap.split(":", 1)[-1].split("（", 1)[0].strip()
        key = f"prop::{name}"
        flagged.append({
            "asset_key": key,
            "category": "prop",
            "name": name,
            "eps": [1],
            "severity": "P0",
            "flag": gap,
            "handcrafted": False,
            "fallback": None,
            "manifest": manifest.get("items", {}).get(key),
        })

    download_index = _safe_read_json(wf_dir / "asset_download_index.json") or {"items": {}, "by_sha256": {}}

    # Scan local downloaded scene & prop galleries
    local_files: dict[str, list[dict[str, Any]]] = {"scenes": [], "props": [], "cast": []}
    folder_map = {
        "scenes": project_dir / "02_场景资产",
        "props": project_dir / "03_道具资产",
        "cast": project_dir / "04_人设索引",
    }
    for cat, fdir in folder_map.items():
        if fdir.is_dir():
            for img in sorted(fdir.iterdir()):
                if img.is_file() and img.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    st = img.stat()
                    local_files[cat].append({
                        "filename": img.name,
                        "path": str(img),
                        "size_bytes": st.st_size,
                        "mtime": st.st_mtime,
                    })

    return {
        "scenes": scenes,
        "cast": cast,
        "props": props,
        "manifest": manifest,
        "download_index": download_index,
        "local_files": local_files,
        "flagged": flagged,
    }


def load_token_ledger(project_dir: Path) -> dict[str, Any]:
    wf_dir = project_dir / "_workflow"
    path = wf_dir / "token_ledger.json"
    saved = _safe_read_json(path)
    if saved:
        return saved
    return {
        "zero_token_runs": {
            "script_parses": 0,
            "cdp_extractions": 0,
            "hard_validations": 0,
            "batch_compilations": 0,
            "draft_fills": 0,
        },
        "ai_runs": [],
        "estimated_saved_tokens": 0,
        "estimated_ai_tokens": 0,
        "updated_at": _now_iso(),
    }


def record_token_event(
    project_dir: Path,
    event_type: str,
    saved_tokens: int = 0,
    ai_tokens: int = 0,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with _STATE_LOCK:
        wf_dir = project_dir / "_workflow"
        wf_dir.mkdir(parents=True, exist_ok=True)
        ledger = load_token_ledger(project_dir)
        if event_type in ledger["zero_token_runs"]:
            ledger["zero_token_runs"][event_type] += 1
        else:
            ledger["ai_runs"].append({
                "type": event_type,
                "ai_tokens": ai_tokens,
                "at": _now_iso(),
                **(detail or {}),
            })
        ledger["estimated_saved_tokens"] = int(ledger.get("estimated_saved_tokens", 0)) + saved_tokens
        ledger["estimated_ai_tokens"] = int(ledger.get("estimated_ai_tokens", 0)) + ai_tokens
        ledger["updated_at"] = _now_iso()
        _atomic_write_json(wf_dir / "token_ledger.json", ledger)
        return ledger


def organize_project_structure(project_dir: Path) -> dict[str, Any]:
    """Ensure standardized 01_原剧本 ~ 07_独立审查报告 folders exist and archive scattered root files cleanly."""
    import shutil

    for sub in STANDARD_HELPER_SUBDIRS:
        (project_dir / sub).mkdir(parents=True, exist_ok=True)

    moved_prompts: list[str] = []
    copied_analyses: list[str] = []
    copied_reviews: list[str] = []

    batch_dir = _find_batch_dir(project_dir)
    batch_seg_ids: set[str] = set()
    if batch_dir and (batch_dir / "03_七栏提示词").is_dir():
        for btxt in (batch_dir / "03_七栏提示词").glob("*.txt"):
            bm = SEGMENT_TXT_RE.match(btxt.name)
            if bm:
                batch_seg_ids.add(bm.group(1).upper())

    # Move scattered root EPxx-Sxx*.txt into 06_七栏提示词TXT/ (preserving batch gold files if already in batch_dir)
    txt_dest_dir = project_dir / "06_七栏提示词TXT"
    hist_dir = project_dir / "_workflow" / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    for root_txt in sorted(project_dir.glob("*.txt")):
        m = SEGMENT_TXT_RE.match(root_txt.name)
        if not m:
            continue
        seg_id = m.group(1).upper()
        if seg_id in batch_seg_ids:
            # Keep batch gold file authoritative; archive root duplicate into _workflow/history/
            shutil.move(str(root_txt), str(hist_dir / f"root_archived_{root_txt.name}"))
            moved_prompts.append(f"{root_txt.name} -> _workflow/history/")
        else:
            dest = txt_dest_dir / root_txt.name
            if not dest.exists():
                shutil.move(str(root_txt), str(dest))
                moved_prompts.append(f"{root_txt.name} -> 06_七栏提示词TXT/")

    # Mirror root analysis markdowns into 01_原剧本/
    for md in sorted(project_dir.glob("*分析*.md")):
        dest = project_dir / "01_原剧本" / md.name
        if not dest.exists():
            shutil.copy2(md, dest)
            copied_analyses.append(md.name)

    # Mirror _workflow/reviews/*.md into 07_独立审查报告/
    rev_src = project_dir / "_workflow" / "reviews"
    if rev_src.is_dir():
        for rmd in sorted(rev_src.glob("*.md")):
            dest = project_dir / "07_独立审查报告" / rmd.name
            if not dest.exists():
                shutil.copy2(rmd, dest)
                copied_reviews.append(rmd.name)

    return {
        "ok": True,
        "root_dir": str(project_dir),
        "created_subdirs": list(STANDARD_HELPER_SUBDIRS),
        "moved_prompts": moved_prompts,
        "copied_analyses": copied_analyses,
        "copied_reviews": copied_reviews,
    }
