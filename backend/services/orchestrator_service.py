"""Phase 3 orchestrator hooks: clean-context multimodal wave packets, reference link binding, cloud polling & macOS notifications."""
from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.cdp_service import inspect_xiaoice_video_tab
from backend.services.knowledge_service import analyze_segment_risks
from backend.services.link_ingest_service import list_project_links
from backend.services.script_parser import extract_episode_script_slice
from backend.services.workspace_scanner import load_project_assets


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def send_macos_notification(title: str, message: str) -> bool:
    """Trigger a native macOS desktop notification when batch jobs finish."""
    safe_title = title.replace('"', '\\"')
    safe_msg = message.replace('"', '\\"')
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
            check=False,
            timeout=5,
        )
        return True
    except Exception:
        return False


def build_clean_context_packet(
    project_dir: Path,
    script_path: Path,
    episode_num: int,
    segment_id: str,
    previous_prompt_path: Path | None = None,
) -> dict[str, Any]:
    """Build a minimal, clean-context AI writing packet (1 episode slice + prev tail + asset anchors + ingested links)."""
    ep_slice = extract_episode_script_slice(script_path, episode_num) if script_path.exists() else ""
    if not ep_slice and script_path.exists():
        ep_slice = script_path.read_text(encoding="utf-8", errors="replace")[:12000]
    assets = load_project_assets(project_dir)

    prev_tail = ""
    if previous_prompt_path and previous_prompt_path.exists():
        lines = previous_prompt_path.read_text(encoding="utf-8").splitlines()
        prev_tail = "\n".join(lines[-35:])

    scene_list = assets.get("scenes", {}).get("items") or assets.get("scenes", {}).get("ep01_scenes") or []
    cast_list = assets.get("cast", {}).get("items") or assets.get("cast", {}).get("ep01_cast") or []
    prop_list = assets.get("props", {}).get("items") or assets.get("props", {}).get("ep01_props") or []

    ep_scenes = [
        s.get("name") for s in scene_list
        if episode_num in (s.get("eps") or [1])
    ]
    ep_cast = [
        {"name": c.get("name"), "flag": c.get("flag")}
        for c in cast_list
        if episode_num in (c.get("eps") or [1])
    ]
    ep_props = [
        p.get("name") for p in prop_list
        if episode_num in (p.get("eps") or [1])
    ]

    # Also surface locally uploaded image files under 02_场景资产 / 03_道具资产 / 04_人设索引
    local_files = assets.get("local_files") or {}
    local_asset_files = {
        "scenes": [f.get("name") for f in (local_files.get("scenes") or [])[:12]],
        "cast": [f.get("name") for f in (local_files.get("cast") or [])[:12]],
        "props": [f.get("name") for f in (local_files.get("props") or [])[:12]],
    }

    # Include compact summaries of attached reference link documents
    ref_links = [
        {
            "title": lk.get("title", ""),
            "url": lk.get("url", ""),
            "excerpt": (lk.get("content") or lk.get("excerpt") or "")[:1200],
        }
        for lk in list_project_links(project_dir)[:6]
    ]

    ep_flags = [
        f for f in (assets.get("flagged") or [])
        if not f.get("eps") or episode_num in (f.get("eps") or [])
    ]
    risk_analysis = analyze_segment_risks(ep_slice[:12000], asset_flags=ep_flags)

    ref_chars = sum(len(x.get("excerpt", "")) for x in ref_links)
    est_chars = len(ep_slice[:12000]) + len(prev_tail) + len(risk_analysis["injected_experience_prompt"]) + ref_chars + 800
    est_tokens = max(2000, int(est_chars * 0.75))

    packet = {
        "segment_id": segment_id,
        "episode_num": episode_num,
        "skill": "02-七栏短剧导演-项目版 (V4.6)",
        "qa_skill": "03-短剧独立导演质检 (A05 >=95分, P0=0, 最多2轮返修)",
        "estimated_input_tokens": est_tokens,
        "context_isolation": "fresh_single_segment_session",
        "episode_script_chars": len(ep_slice),
        "episode_script_slice": ep_slice[:12000],
        "previous_segment_tail": prev_tail,
        "asset_anchors": {
            "scenes": ep_scenes,
            "cast": ep_cast,
            "props": ep_props,
            "local_uploaded_files": local_asset_files,
        },
        "reference_links": ref_links,
        "risk_routing": {
            "risk_count": risk_analysis["risk_count"],
            "matched_risks": risk_analysis["matched_risks"],
            "selected_r_codes": risk_analysis["selected_r_codes"],
            "estimated_saved_tokens": risk_analysis["estimated_saved_tokens"],
        },
        "injected_experience_prompt": risk_analysis["injected_experience_prompt"],
        "generated_at": _now_iso(),
    }

    pkt_dir = project_dir / "_workflow" / "packets"
    pkt_dir.mkdir(parents=True, exist_ok=True)
    pkt_file = pkt_dir / f"{segment_id}_context_packet.json"
    pkt_file.write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")
    packet["packet_file"] = str(pkt_file)
    return packet


class CloudPollManager:
    """0-Token background poller for Xiaoice cloud video cards (read-only, 60s interval)."""

    def __init__(self) -> None:
        self.running = False
        self.interval_seconds = 60
        self.last_poll_at: str | None = None
        self.last_snapshot: dict[str, Any] = {}
        self._task: asyncio.Task | None = None

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "last_poll_at": self.last_poll_at,
            "last_snapshot": self.last_snapshot,
        }

    async def poll_once(self) -> dict[str, Any]:
        self.last_poll_at = _now_iso()
        try:
            self.last_snapshot = await inspect_xiaoice_video_tab()
        except Exception as exc:
            self.last_snapshot = {"found": False, "error": str(exc)}
        return self.status()

    async def start(self, interval_seconds: int = 60, on_update=None) -> dict[str, Any]:
        if self.running:
            return self.status()
        self.interval_seconds = max(15, interval_seconds)
        self.running = True

        async def _loop() -> None:
            while self.running:
                snap = await self.poll_once()
                if on_update:
                    await on_update({"type": "poll_update", "data": snap})
                await asyncio.sleep(self.interval_seconds)

        self._task = asyncio.create_task(_loop())
        return self.status()

    def stop(self) -> dict[str, Any]:
        self.running = False
        if self._task:
            self._task.cancel()
            self._task = None
        return self.status()
