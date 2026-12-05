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
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()
