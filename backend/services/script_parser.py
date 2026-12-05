"""0-Token screenplay parser & cost-controlled 3–4 segment planning engine (<=70–75 words/segment)."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

DEFAULT_COST_CONTROL_MAX_WORDS = 72
STANDARD_MAX_SEGMENTS_PER_EP = 4

EPISODE_HEADING_RE = re.compile(
    r"^##\s*第\s*(\d+)\s*集\s*[：:｜|]?\s*(.*)$"
)
EPISODE_SUBTITLE_RE = re.compile(
    r"^EP\s*(\d+)\s*[｜|：:]\s*(.+)$", re.IGNORECASE
)
SCENE_HEADING_RE = re.compile(
    r"^###\s*(\d+(?:\.\d+)?)\s+(.+)$"
)
DIALOGUE_LINE_RE = re.compile(
    r"^\s*(?:[-•*]\s*)?([A-Za-z][A-Za-z0-9\s.'/-]{0,40}?)"
    r"(?:（([^）]+)）|\(([^)]+)\))?\s*[：:]\s*(.+)$"
)
EN_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
TRAILING_ZH_TRANSLATION_RE = re.compile(
    r"(?:[（(][^（）()]*[\u4e00-\u9fff][^（）()]*[）)]|（[^（）]*[\u2026\u2014\u3001\u3002\uff01\uff1f\uff0c\uff1b\uff1a][^（）]*）)\s*$"
)


def count_english_words(text: str) -> int:
    return len(EN_WORD_RE.findall(text))


def strip_zh_translation(raw: str) -> tuple[str, str]:
    """Separate trailing parenthetical Chinese translation from English dialogue."""
    text = raw.strip()
    m = TRAILING_ZH_TRANSLATION_RE.search(text)
    if m:
        zh = m.group(0).strip("（）() ")
        en = text[: m.start()].strip()
        return en, zh
    return text, ""


def normalize_voice_type(note: str | None) -> str:
    """Normalize screenplay speaker parentheticals to canonical validate_prompt.py VOICE_TYPES."""
    if not note:
        return "同期"
    n = note.strip()
    if not n:
        return "同期"
    if re.search(r"心声|内心|内在独白|独白|inner\s*voice", n, re.IGNORECASE):
        return "心声"
    if re.search(r"旁白|解说|narration|narrator|\bV\.?O\.?\b", n, re.IGNORECASE):
        return "旁白"
    if re.search(r"录音|录制|录好的|回放|voicemail|recording", n, re.IGNORECASE):
        return "录音"
    if re.search(r"电话|听筒|通话|phone", n, re.IGNORECASE):
        return "电话"
    if re.search(r"广播|broadcast", n, re.IGNORECASE):
        return "广播"
    if re.search(r"电视", n):
        return "电视"
    if re.search(r"画外|场外|off[- ]?screen|\bO\.?S\.?\b", n, re.IGNORECASE):
        return "画外同期"
    # Acting / role parentheticals such as (饰母亲) / (轻声) are on-screen synchronous dialogue
    return "同期"


def _estimate_speech_seconds(words: int) -> float:
    return round(words / 3.0, 1)


def _build_segment_meta(
    ep_code: str,
    part: int,
    dialogues: list[dict[str, Any]],
    scene_lookup: dict[str, dict[str, Any]],
    max_words: int,
) -> dict[str, Any]:
    words = sum(int(d.get("english_words") or count_english_words(d.get("text", ""))) for d in dialogues)
    scene_ids = list(dict.fromkeys(d["scene_id"] for d in dialogues if d.get("scene_id")))
    scene_headings = [
        f"场{sid} {scene_lookup[sid]['heading']}" if sid in scene_lookup else f"场{sid}"
        for sid in scene_ids
    ]
    speakers = list(dict.fromkeys(sp for d in dialogues for sp in (d.get("speakers") or [])))
    speech_sec = _estimate_speech_seconds(words)
    buffer_sec = round(max(0.0, 30.0 - speech_sec), 1)

    beat_parts: list[str] = []
    if dialogues:
        first_d = dialogues[0]
        last_d = dialogues[-1]
        first_txt = first_d.get("translation_zh") or first_d.get("text", "")
        last_txt = last_d.get("translation_zh") or last_d.get("text", "")
        if len(dialogues) == 1:
            beat_parts.append(first_txt[:60])
        else:
            beat_parts.append(f"起：{first_txt[:34]}")
            beat_parts.append(f"落：{last_txt[:34]}")
    dramatic_beat = " ｜ ".join(beat_parts) if beat_parts else "纯动作/空镜段落"

    return {
        "segment_id": f"{ep_code}-S{part:02d}",
        "episode": ep_code,
        "part": part,
        "scene_ids": scene_ids,
        "scene_headings": scene_headings,
        "speakers": speakers,
        "english_words": words,
        "dialogue_count": len(dialogues),
        "estimated_speech_seconds": speech_sec,
        "reaction_buffer_seconds": buffer_sec,
        "dramatic_beat": dramatic_beat,
        "over_budget": words > max_words,
        "frozen_dialogue": [
            {
                "scene_id": d.get("scene_id", ""),
                "speakers": d.get("speakers") or [],
                "type": normalize_voice_type(d.get("type")) if d.get("type") == "台词" else (d.get("type") or "同期"),
                "text": d.get("text", ""),
                **({"translation_zh": d["translation_zh"]} if d.get("translation_zh") else {}),
            }
            for d in dialogues
        ],
    }


def _recompute_episode_plan_flags(ep: dict[str, Any], max_words: int) -> None:
    segs = ep.get("segments") or []
    seg_count = len(segs)
    total_words = int(ep.get("total_english_words") or sum(s.get("english_words", 0) for s in segs))
    ep["recommended_segments"] = seg_count
    ep["target_segments_max"] = STANDARD_MAX_SEGMENTS_PER_EP
    ep["exceeds_standard_4"] = seg_count > STANDARD_MAX_SEGMENTS_PER_EP
    if seg_count > STANDARD_MAX_SEGMENTS_PER_EP:
        ep["review_reason"] = (
            f"本集共 {total_words} 个英文词、{len(ep.get('scenes') or [])} 个场次，"
            f"按 ≤{max_words} 词/段拆出 {seg_count} 段（超出标准 3–4 段控本目标）。"
            f"建议在辨别台检查是否有短段可与相邻同场景段合并，或确认保留 {seg_count} 段后再批量写稿。"
        )
    else:
        ep["review_reason"] = ""


def parse_script_markdown(
    script_path: Path,
    max_words_per_segment: int = DEFAULT_COST_CONTROL_MAX_WORDS,
    episode_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Parse a Markdown screenplay into episodes, scenes, dialogues, and cost-controlled segments."""
    if max_words_per_segment < 1:
        raise ValueError("每段词数上限必须为正整数")
    if episode_range is not None and episode_range[0] > episode_range[1]:
        raise ValueError("起始集数不能大于结束集数")
    if not str(script_path).strip() or not script_path.exists() or not script_path.is_file():
        raise FileNotFoundError(f"剧本文件不存在: {script_path}")

    lines = script_path.read_text(encoding="utf-8").splitlines()
    episodes: list[dict[str, Any]] = []
    current_ep: dict[str, Any] | None = None
    current_scene: dict[str, Any] | None = None

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        ep_m = EPISODE_HEADING_RE.match(stripped)
        if ep_m:
            ep_num = int(ep_m.group(1))
            current_ep = {
                "episode_num": ep_num,
                "episode": f"EP{ep_num:02d}",
                "title_zh": ep_m.group(2).strip(),
                "title_en": "",
                "start_line": idx,
                "scenes": [],
                "dialogues": [],
                "raw_lines": [],
            }
            episodes.append(current_ep)
            current_scene = None
            continue

        if current_ep is None:
            continue

        if not current_ep["title_en"]:
            sub_m = EPISODE_SUBTITLE_RE.match(stripped)
            if sub_m and int(sub_m.group(1)) == current_ep["episode_num"]:
                current_ep["title_en"] = sub_m.group(2).strip()
                continue

        sc_m = SCENE_HEADING_RE.match(stripped)
        if sc_m:
            current_scene = {
                "scene_id": sc_m.group(1).strip(),
                "heading": sc_m.group(2).strip(),
                "start_line": idx,
                "dialogue_lines": 0,
                "english_words": 0,
                "dialogues": [],
                "action_lines": [],
            }
            current_ep["scenes"].append(current_scene)
            continue

        current_ep["raw_lines"].append(line)
        if current_scene is None:
            continue

        if stripped.startswith(("-", "•", "*")) or DIALOGUE_LINE_RE.match(stripped):
            dlg_m = DIALOGUE_LINE_RE.match(stripped)
            if dlg_m:
                speaker = dlg_m.group(1).strip()
                note = dlg_m.group(2) or dlg_m.group(3)
                en_text, zh_text = strip_zh_translation(dlg_m.group(4))
                words = count_english_words(en_text)
                if words > 0:
                    entry = {
                        "line_no": idx,
                        "scene_id": current_scene["scene_id"],
                        "speakers": [speaker],
                        "type": normalize_voice_type(note),
                        "text": en_text,
                        "translation_zh": zh_text,
                        "english_words": words,
                    }
                    current_scene["dialogues"].append(entry)
                    current_scene["dialogue_lines"] += 1
                    current_scene["english_words"] += words
                    current_ep["dialogues"].append(entry)
                    continue

        if stripped:
            current_scene["action_lines"].append({"line_no": idx, "text": stripped})

    if episode_range is not None:
        lo, hi = episode_range
        episodes = [e for e in episodes if lo <= e["episode_num"] <= hi]

    result_episodes: list[dict[str, Any]] = []
    for ep in episodes:
        total_words = sum(s["english_words"] for s in ep["scenes"])
        total_lines = sum(s["dialogue_lines"] for s in ep["scenes"])
        segments = _build_recommended_segments(ep, max_words_per_segment)
        ep_entry = {
            "episode_num": ep["episode_num"],
            "episode": ep["episode"],
            "title_zh": ep["title_zh"],
            "title_en": ep["title_en"],
            "start_line": ep["start_line"],
            "total_dialogue_lines": total_lines,
            "total_english_words": total_words,
            "theoretical_min_segments": max(1, math.ceil(total_words / max_words_per_segment)) if total_words > 0 else max(1, len(ep["scenes"])),
            "recommended_segments": len(segments),
            "confirmed": False,
            "scenes": [
                {
                    "scene_id": s["scene_id"],
                    "heading": s["heading"],
                    "start_line": s["start_line"],
                    "dialogue_lines": s["dialogue_lines"],
                    "english_words": s["english_words"],
                }
                for s in ep["scenes"]
            ],
            "segments": segments,
        }
        _recompute_episode_plan_flags(ep_entry, max_words_per_segment)
        result_episodes.append(ep_entry)

    over_4_eps = [e["episode"] for e in result_episodes if e["exceeds_standard_4"]]
    return {
        "source_script": str(script_path),
        "rule": (
            f"控本标准档：每段（30秒）英文原声预算 ≤ {max_words_per_segment} 词（同场景优先连续合并，常规目标 3–4 段/集；"
            f"超 4 段自动高亮进入闸门 0 辨别确认台）"
        ),
        "max_words_per_segment": max_words_per_segment,
        "target_segments_max": STANDARD_MAX_SEGMENTS_PER_EP,
        "total_episodes": len(result_episodes),
        "episodes_exceeding_4": over_4_eps,
        "episodes": result_episodes,
    }


def _build_recommended_segments(ep: dict[str, Any], max_words: int) -> list[dict[str, Any]]:
    """Scene-continuity-aware packing into <=max_words segments (prefers clean scene boundaries)."""
    dialogues = ep["dialogues"]
    ep_code = ep["episode"]
    scene_lookup = {s["scene_id"]: s for s in ep.get("scenes", [])}
    if not dialogues:
        return [
            {
                "segment_id": f"{ep_code}-S01",
                "episode": ep_code,
                "part": 1,
                "scene_ids": [s["scene_id"] for s in ep["scenes"]],
                "scene_headings": [f"场{s['scene_id']} {s['heading']}" for s in ep["scenes"]],
                "speakers": [],
                "english_words": 0,
                "dialogue_count": 0,
                "estimated_speech_seconds": 0.0,
                "reaction_buffer_seconds": 30.0,
                "dramatic_beat": "纯动作/空镜段落",
                "over_budget": False,
                "frozen_dialogue": [],
            }
        ]

    # Precompute total words per scene to prefer breaking cleanly at scene boundaries
    scene_words: dict[str, int] = {}
    for d in dialogues:
        sid = d["scene_id"]
        scene_words[sid] = scene_words.get(sid, 0) + d["english_words"]

    segments: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []
    buf_words = 0

    def flush() -> None:
        nonlocal buf, buf_words
        if not buf:
            return
        part = len(segments) + 1
        segments.append(_build_segment_meta(ep_code, part, buf, scene_lookup, max_words))
        buf = []
        buf_words = 0

    for d in dialogues:
        w = d["english_words"]
        prev_scene = buf[-1]["scene_id"] if buf else None
        cur_scene = d["scene_id"]

        if buf:
            # Hard budget break
            if buf_words + w > max_words:
                flush()
            # Clean scene-boundary break: if we are already >=75% full AND starting a new scene
            # whose full dialogue won't fit in the remaining room, break at the scene boundary
            # instead of tearing the new scene in half.
            elif (
                prev_scene != cur_scene
                and buf_words >= int(max_words * 0.75)
                and buf_words + scene_words.get(cur_scene, w) > max_words
            ):
                flush()

        buf.append(d)
        buf_words += w
    flush()
    return segments


def _render_plan_markdown(parsed: dict[str, Any]) -> str:
    lines = [
        "# 分段与分镜规划表（闸门 0）",
        "",
        f"- 规则：{parsed.get('rule', '')}",
        f"- 总集数：{parsed.get('total_episodes', 0)} · 超 4 段待辨别集：{', '.join(parsed.get('episodes_exceeding_4') or []) or '无'}",
        "",
    ]
    for ep in parsed.get("episodes", []):
        flag = "⚠️ 超 4 段（需导演辨别）" if ep.get("exceeds_standard_4") else "✅ 符合 3–4 段控本目标"
        conf = "已确认" if ep.get("confirmed") else "待确认"
        lines.append(
            f"## {ep['episode']} · {ep.get('title_zh', '')}（{len(ep.get('segments') or [])} 段 · {ep.get('total_english_words', 0)} 词 · {flag} · {conf}）"
        )
        if ep.get("review_reason"):
            lines.append(f"> {ep['review_reason']}")
        lines.append("")
        lines.append("| 段号 | 覆盖场次 | 英文词数 | 预计人声/留白 | 核心角色 | 戏剧起落 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for seg in ep.get("segments", []):
            lines.append(
                f"| {seg['segment_id']} | {', '.join(seg.get('scene_ids') or [])} | "
                f"{seg.get('english_words', 0)} 词 | "
                f"{seg.get('estimated_speech_seconds', 0)}s / 留白 {seg.get('reaction_buffer_seconds', 0)}s | "
                f"{', '.join(seg.get('speakers') or [])} | {seg.get('dramatic_beat', '')} |"
            )
        lines.append("")
    return "\n".join(lines)


def save_segmentation_outputs(project_dir: Path, parsed: dict[str, Any]) -> dict[str, Any]:
    """Persist segmentation & per-segment frozen dialogue JSONs under _workflow/ (and 05_分段规划/ if present)."""
    wf_dir = project_dir / "_workflow"
    dlg_dir = wf_dir / "dialogues"
    dlg_dir.mkdir(parents=True, exist_ok=True)

    seg_file = wf_dir / "segmentation.json"
    seg_file.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")

    # Clean stale dialogue json files for episodes present in this parse
    ep_prefixes = {ep["episode"].upper() for ep in parsed.get("episodes", [])}
    for old_f in dlg_dir.glob("*_dialogue.json"):
        ep_part = old_f.name.split("-")[0].upper()
        if ep_part in ep_prefixes:
            try:
                old_f.unlink()
            except OSError:
                pass

    helper_plan_dir = project_dir / "05_分段规划"
    helper_dlg_dir = helper_plan_dir / "dialogues" if helper_plan_dir.is_dir() else None
    if helper_dlg_dir is not None:
        helper_dlg_dir.mkdir(parents=True, exist_ok=True)
        for old_f in helper_dlg_dir.glob("*_dialogue.json"):
            ep_part = old_f.name.split("-")[0].upper()
            if ep_part in ep_prefixes:
                try:
                    old_f.unlink()
                except OSError:
                    pass

    written_dialogues = []
    for ep in parsed.get("episodes", []):
        for seg in ep.get("segments", []):
            payload = json.dumps(seg["frozen_dialogue"], ensure_ascii=False, indent=2)
            out_path = dlg_dir / f"{seg['segment_id']}_dialogue.json"
            out_path.write_text(payload, encoding="utf-8")
            written_dialogues.append(str(out_path))
            if helper_dlg_dir is not None:
                (helper_dlg_dir / f"{seg['segment_id']}_dialogue.json").write_text(payload, encoding="utf-8")

    plan_md = _render_plan_markdown(parsed)
    md_path = (helper_plan_dir / "分段规划表.md") if helper_plan_dir.is_dir() else (wf_dir / "segmentation_plan.md")
    md_path.write_text(plan_md, encoding="utf-8")
    if helper_plan_dir.is_dir():
        (helper_plan_dir / "segmentation.json").write_text(
            json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return {
        "segmentation_file": str(seg_file),
        "plan_markdown_file": str(md_path),
        "dialogue_files_count": len(written_dialogues),
    }


def _load_segmentation_for_edit(project_dir: Path) -> dict[str, Any]:
    seg_file = project_dir / "_workflow" / "segmentation.json"
    if not seg_file.exists():
        raise FileNotFoundError("尚未生成分段规划，请先执行 0-Token 剧本拆段")
    return json.loads(seg_file.read_text(encoding="utf-8"))


def merge_adjacent_segments(
    project_dir: Path,
    episode_code: str,
    seg_index: int,
) -> dict[str, Any]:
    """Merge segment at seg_index with segment at seg_index + 1, renumber, and persist."""
    parsed = _load_segmentation_for_edit(project_dir)
    max_words = int(parsed.get("max_words_per_segment") or DEFAULT_COST_CONTROL_MAX_WORDS)
    ep = next((e for e in parsed.get("episodes", []) if e["episode"].upper() == episode_code.upper()), None)
    if not ep:
        raise ValueError(f"未找到集数: {episode_code}")
    segs = ep.get("segments") or []
    if seg_index < 0 or seg_index >= len(segs) - 1:
        raise ValueError("只能合并有效范围内的相邻两段")

    scene_lookup = {s["scene_id"]: s for s in ep.get("scenes", [])}
    merged_dialogues = list(segs[seg_index].get("frozen_dialogue") or []) + list(
        segs[seg_index + 1].get("frozen_dialogue") or []
    )
    new_segs_raw = [
        *(s.get("frozen_dialogue") or [] for s in segs[:seg_index]),
        merged_dialogues,
        *(s.get("frozen_dialogue") or [] for s in segs[seg_index + 2 :]),
    ]
    ep["segments"] = [
        _build_segment_meta(ep["episode"], idx, dlgs, scene_lookup, max_words)
        for idx, dlgs in enumerate(new_segs_raw, start=1)
    ]
    ep["confirmed"] = False
    _recompute_episode_plan_flags(ep, max_words)
    parsed["episodes_exceeding_4"] = [e["episode"] for e in parsed["episodes"] if e.get("exceeds_standard_4")]
    saved = save_segmentation_outputs(project_dir, parsed)
    return {"segmentation": parsed, "episode": ep, "saved": saved}


def split_segment(
    project_dir: Path,
    episode_code: str,
    seg_index: int,
    split_after_dialogue_idx: int,
) -> dict[str, Any]:
    """Split a segment into two after dialogue index (0-based inclusive)."""
    parsed = _load_segmentation_for_edit(project_dir)
    max_words = int(parsed.get("max_words_per_segment") or DEFAULT_COST_CONTROL_MAX_WORDS)
    ep = next((e for e in parsed.get("episodes", []) if e["episode"].upper() == episode_code.upper()), None)
    if not ep:
        raise ValueError(f"未找到集数: {episode_code}")
    segs = ep.get("segments") or []
    if seg_index < 0 or seg_index >= len(segs):
        raise ValueError("无效的分段索引")
    dlgs = list(segs[seg_index].get("frozen_dialogue") or [])
    if split_after_dialogue_idx < 0 or split_after_dialogue_idx >= len(dlgs) - 1:
        raise ValueError("切分点必须在段落内部对白之间")

    scene_lookup = {s["scene_id"]: s for s in ep.get("scenes", [])}
    left_dlgs = dlgs[: split_after_dialogue_idx + 1]
    right_dlgs = dlgs[split_after_dialogue_idx + 1 :]
    new_segs_raw = [
        *(s.get("frozen_dialogue") or [] for s in segs[:seg_index]),
        left_dlgs,
        right_dlgs,
        *(s.get("frozen_dialogue") or [] for s in segs[seg_index + 1 :]),
    ]
    ep["segments"] = [
        _build_segment_meta(ep["episode"], idx, item, scene_lookup, max_words)
        for idx, item in enumerate(new_segs_raw, start=1)
    ]
    ep["confirmed"] = False
    _recompute_episode_plan_flags(ep, max_words)
    parsed["episodes_exceeding_4"] = [e["episode"] for e in parsed["episodes"] if e.get("exceeds_standard_4")]
    saved = save_segmentation_outputs(project_dir, parsed)
    return {"segmentation": parsed, "episode": ep, "saved": saved}


def confirm_episode_plan(
    project_dir: Path,
    episode_code: str,
    confirmed: bool = True,
) -> dict[str, Any]:
    """Mark an episode's segment plan as confirmed (Gate 0 approved) before batch generation."""
    parsed = _load_segmentation_for_edit(project_dir)
    ep = next((e for e in parsed.get("episodes", []) if e["episode"].upper() == episode_code.upper()), None)
    if not ep:
        raise ValueError(f"未找到集数: {episode_code}")
    ep["confirmed"] = bool(confirmed)
    saved = save_segmentation_outputs(project_dir, parsed)
    return {"segmentation": parsed, "episode": ep, "saved": saved}


def extract_episode_script_slice(script_path: Path, episode_num: int) -> str:
    """Extract only the single episode markdown slice for clean-context AI writing."""
    if not str(script_path).strip() or not script_path.exists() or not script_path.is_file():
        return ""
    lines = script_path.read_text(encoding="utf-8").splitlines()
    start = None
    end = len(lines)
    for idx, line in enumerate(lines):
        m = EPISODE_HEADING_RE.match(line.strip())
        if m:
            num = int(m.group(1))
            if num == episode_num:
                start = idx
            elif start is not None:
                end = idx
                break
    if start is None:
        return ""
    return "\n".join(lines[start:end]).strip()
