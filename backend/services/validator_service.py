"""0-Token hard validator wrapping validate_prompt.py + 7-column structured parser."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend.config import VALIDATE_PROMPT_SCRIPT

SECTION_HEADERS = (
    "场景",
    "人设",
    "道具",
    "站位",
    "摄影与灯光",
    "精准时间码、表演与对白",
    "硬性生成约束",
)
SECTION_RE = re.compile(r"^\s*【([^】]+)】\s*$")
SHOT_HEADER_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*[—\-–~～]\s*(\d+(?:\.\d+)?)\s*秒\s*[｜|]\s*镜\s*(\d+)\s*【([^】]+)】"
)
EN_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
BRACES_RE = re.compile(r"\{([^{}]+)\}")


def parse_seven_columns(text: str) -> dict[str, Any]:
    """Parse a 7-column prompt into structured sections, top V4.6 slots, and shots."""
    sections: dict[str, list[str]] = {}
    section_lines: dict[str, int] = {}
    current = None
    lines = text.splitlines()

    for idx, line in enumerate(lines, start=1):
        m = SECTION_RE.match(line)
        if m and m.group(1) in SECTION_HEADERS:
            current = m.group(1)
            sections.setdefault(current, [])
            section_lines.setdefault(current, idx)
            continue
        if current is not None:
            sections[current].append(line)

    # Extract V4.6 top `名称 = ` binding slots from 场景 / 人设 / 道具
    v46_slots: dict[str, list[str]] = {}
    for sec in ("场景", "人设", "道具"):
        slots = []
        for line in sections.get(sec, []):
            s = line.strip()
            if not s:
                continue
            if re.match(r"^.+?\s*[=＝]\s*(?:【(?:IP|图)\d+】)?\s*$", s):
                slots.append(s)
            else:
                break
        v46_slots[sec] = slots

    # Extract shot timeline
    shots: list[dict[str, Any]] = []
    timeline_lines = sections.get("精准时间码、表演与对白", [])
    base_line = section_lines.get("精准时间码、表演与对白", 1)
    cur_shot: dict[str, Any] | None = None
    for offset, line in enumerate(timeline_lines, start=1):
        m = SHOT_HEADER_RE.match(line)
        if m:
            cur_shot = {
                "shot_no": int(m.group(3)),
                "start": float(m.group(1)),
                "end": float(m.group(2)),
                "duration": round(float(m.group(2)) - float(m.group(1)), 2),
                "title": m.group(4).strip(),
                "line_no": base_line + offset,
                "body": [],
                "dialogues": [],
            }
            shots.append(cur_shot)
            continue
        if cur_shot is not None:
            if line.strip():
                cur_shot["body"].append(line.strip())
                for dm in BRACES_RE.finditer(line):
                    cur_shot["dialogues"].append(dm.group(1).strip())

    all_en_words = []
    for dm in BRACES_RE.finditer(text):
        all_en_words.extend(EN_WORD_RE.findall(dm.group(1)))

    return {
        "char_count": len(text.strip()),
        "english_word_count": len(all_en_words),
        "sections_present": [h for h in SECTION_HEADERS if h in sections],
        "sections_missing": [h for h in SECTION_HEADERS if h not in sections],
        "section_lines": section_lines,
        "sections": {k: "\n".join(v).strip() for k, v in sections.items()},
        "v46_slots": v46_slots,
        "shot_count": len(shots),
        "shots": shots,
    }


def run_hard_validation(
    prompt_path: Path,
    dialogue_path: Path | None = None,
    duration: int = 30,
) -> dict[str, Any]:
    """Run the official 02-七栏短剧导演-项目版 validate_prompt.py (0 Token)."""
    if not prompt_path.exists():
        raise FileNotFoundError(f"提示词文件不存在: {prompt_path}")

    cmd = [sys.executable, str(VALIDATE_PROMPT_SCRIPT), str(prompt_path), "--duration", str(duration)]
    if dialogue_path and dialogue_path.exists():
        cmd.extend(["--dialogue", str(dialogue_path)])

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    raw_output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    lines = [l.strip() for l in raw_output.splitlines() if l.strip()]

    errors: list[str] = []
    notes: list[str] = []
    summary = ""
    for line in lines:
        if line.startswith("已核"):
            summary = line
        elif line.startswith(("提示", "注意", "V4.0提示", "未提供")) or "V4.0提示" in line:
            notes.append(line)
        elif proc.returncode != 0:
            errors.append(line)
        else:
            notes.append(line)

    text = prompt_path.read_text(encoding="utf-8")
    parsed = parse_seven_columns(text)

    return {
        "passed": proc.returncode == 0,
        "returncode": proc.returncode,
        "summary": summary or ("校验通过" if proc.returncode == 0 else "存在硬性校验错误"),
        "errors": errors,
        "notes": notes,
        "raw_output": raw_output.strip(),
        "dialogue_checked": bool(dialogue_path and dialogue_path.exists()),
        "parsed": parsed,
    }
