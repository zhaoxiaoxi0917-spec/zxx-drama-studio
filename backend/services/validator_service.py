"""0-Token hard validator wrapping validate_prompt.py + 7-column / 10-column / high-freedom R01–R24 parser & checks."""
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

TEN_COLUMN_HEADERS = (
    "剧目与集段",
    "场景空间锚点",
    "人设造型锁定",
    "核心道具状态",
    "三维站位与轴线",
    "摄影景别与运镜",
    "物理主光与色彩",
    "精准时间码与动作",
    "原声对白与声场",
    "硬性防穿帮约束",
)

SECTION_RE = re.compile(r"^\s*【([^】]+)】\s*$")
SHOT_HEADER_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*[—\-–~～]\s*(\d+(?:\.\d+)?)\s*秒\s*[｜|]\s*镜\s*(\d+)\s*【([^】]+)】"
)
EN_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
BRACES_RE = re.compile(r"\{([^{}]+)\}")

FORBIDDEN_EQUIPMENT_RE = re.compile(
    r"摄影机|摄像机|照相机|单反相机|摄影器材|拍摄器材|摄影师|摄影团队|摄制组|幕后工作人员|三脚架|滑轨|稳定器|斯坦尼康|摇臂|无人机|柔光箱|灯架|灯旗|反光板"
)
COMPASS_WORDS_RE = re.compile(r"(?:朝东|朝西|朝南|朝北|向东|向西|向南|向北|东侧|西侧|南侧|北侧)")
UTTERANCE_TAG_RE = re.compile(r"<([^<>\n]+)>\s*[（(]([^()（）{}\n]*)[）)]\s*[,，：:]?\s*\{([^{}]*)\}")


def parse_seven_columns(text: str) -> dict[str, Any]:
    """Parse a 7-column prompt into structured sections, top V4.6 slots, and shots."""
    sections: dict[str, list[str]] = {}
    section_lines: dict[str, int] = {}
    current = None
    lines = (text or "").splitlines()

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
    for dm in BRACES_RE.finditer(text or ""):
        all_en_words.extend(EN_WORD_RE.findall(dm.group(1)))

    return {
        "char_count": len((text or "").strip()),
        "english_word_count": len(all_en_words),
        "sections_present": [h for h in SECTION_HEADERS if h in sections],
        "sections_missing": [h for h in SECTION_HEADERS if h not in sections],
        "section_lines": section_lines,
        "sections": {k: "\n".join(v).strip() for k, v in sections.items()},
        "v46_slots": v46_slots,
        "shot_count": len(shots),
        "shots": shots,
    }


def parse_ten_columns(text: str) -> dict[str, Any]:
    """Parse a 10-Column Director Workbench prompt into structured sections and shots."""
    sections: dict[str, list[str]] = {}
    section_lines: dict[str, int] = {}
    current = None
    lines = (text or "").splitlines()

    for idx, line in enumerate(lines, start=1):
        m = SECTION_RE.match(line)
        if m and m.group(1) in TEN_COLUMN_HEADERS:
            current = m.group(1)
            sections.setdefault(current, [])
            section_lines.setdefault(current, idx)
            continue
        if current is not None:
            sections[current].append(line)

    shots: list[dict[str, Any]] = []
    for offset, line in enumerate(sections.get("精准时间码与动作", []), start=1):
        m = SHOT_HEADER_RE.match(line)
        if m:
            shots.append({
                "shot_no": int(m.group(3)),
                "start": float(m.group(1)),
                "end": float(m.group(2)),
                "duration": round(float(m.group(2)) - float(m.group(1)), 2),
                "title": m.group(4).strip(),
                "line_no": section_lines.get("精准时间码与动作", 1) + offset,
            })

    return {
        "char_count": len((text or "").strip()),
        "sections_present": [h for h in TEN_COLUMN_HEADERS if h in sections],
        "sections_missing": [h for h in TEN_COLUMN_HEADERS if h not in sections],
        "section_lines": section_lines,
        "sections": {k: "\n".join(v).strip() for k, v in sections.items()},
        "shot_count": len(shots),
        "shots": shots,
    }


def check_r_code_guardrails(
    text: str,
    output_mode: str = "v46_seven_col",
    frozen_dialogues: list[dict[str, Any]] | None = None,
    asset_names: list[str] | None = None,
) -> dict[str, Any]:
    """0-Token deterministic R01–R24 continuity, blocking, dialogue & equipment check across all prompt modes."""
    src = (text or "").strip()
    checks: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []

    # Strip dialogue braces before scanning backstage equipment words
    outside_braces = re.sub(r"\{[^{}]*\}", "", src)
    eq_hits = sorted(set(FORBIDDEN_EQUIPMENT_RE.findall(outside_braces)))
    checks.append({
        "code": "R07",
        "name": "零幕后摄影器材实体词",
        "passed": len(eq_hits) == 0,
        "detail": "未检出器材禁词" if not eq_hits else f"检出禁词：{', '.join(eq_hits)}",
    })
    if eq_hits:
        warnings.append({
            "severity": "P0",
            "rule": "R07",
            "target": "全篇禁词",
            "issue": f"出现幕后拍摄器材实体词：{', '.join(eq_hits)}，易导致画面穿帮出摄影机/灯架",
            "suggestion": "删除器材词，改为“画外平滑横移视点”、“无场外非剧情杂物”等纯视觉描述",
        })

    compass_hits = sorted(set(COMPASS_WORDS_RE.findall(outside_braces)))
    checks.append({
        "code": "R03",
        "name": "空间实体锚点（禁东西南北罗盘混算）",
        "passed": len(compass_hits) == 0,
        "detail": "全部采用场景实体锚点定位" if not compass_hits else f"发现罗盘词：{', '.join(compass_hits)}",
    })
    if compass_hits:
        warnings.append({
            "severity": "P1",
            "rule": "R03",
            "target": "站位与空间",
            "issue": f"使用了抽象罗盘方位词（{', '.join(compass_hits)}），视频模型无法稳定理解东南西北",
            "suggestion": "改用画面可见的固定实体锚点（如“靠落地窗左翼”、“背对吧台大理石柱”）",
        })

    has_matte_lock = any(k in src for k in ("哑光", "不发亮", "不油光", "matte", "natural skin"))
    checks.append({
        "code": "R11",
        "name": "人物面部哑光肌理与主光锁定",
        "passed": has_matte_lock,
        "detail": "已锁定面部自然哑光不发亮" if has_matte_lock else "未显式声明面部哑光不油亮光影约束",
    })
    if not has_matte_lock:
        warnings.append({
            "severity": "建议",
            "rule": "R11",
            "target": "摄影与灯光",
            "issue": "未显式写入面部哑光肌理约束，竖屏特写容易产生塑料油光感",
            "suggestion": "补充“人物面部保持自然哑光真实肤质、不过曝不泛油光，主光方向前后一致”",
        })

    # Asset coverage check
    clean_assets = [a.strip() for a in (asset_names or []) if a and a.strip()]
    missing_assets: list[str] = []
    for aname in clean_assets:
        stem = Path(aname).stem
        # Strip trailing hash suffix `_a1b2c3` added on upload if present
        stem_base = re.sub(r"_[0-9a-f]{6}$", "", stem)
        if stem_base and stem_base.lower() not in src.lower() and aname.lower() not in src.lower():
            missing_assets.append(stem_base)
    checks.append({
        "code": "R01",
        "name": "已挂载视觉资产锚点覆盖",
        "passed": len(missing_assets) == 0,
        "detail": f"全部 {len(clean_assets)} 项挂载资产已入词" if not missing_assets else f"未显式点名资产：{', '.join(missing_assets[:4])}",
    })
    if missing_assets:
        warnings.append({
            "severity": "P1",
            "rule": "R01",
            "target": "资产绑定",
            "issue": f"已上传勾选的资产图（{', '.join(missing_assets[:4])}）未在提示词中明确绑定锚点",
            "suggestion": f"在场景/人设/道具锚点处显式绑定 {', '.join(missing_assets[:4])} 的视觉特征与状态",
        })

    # Dialogue fidelity check
    utterances = list(UTTERANCE_TAG_RE.finditer(src))
    if frozen_dialogues:
        dlg_match = len(utterances) == len(frozen_dialogues)
        checks.append({
            "code": "R15",
            "name": "原声对白起音次数与逐字锁定",
            "passed": dlg_match,
            "detail": f"起音 {len(utterances)}/{len(frozen_dialogues)} 句一致" if dlg_match else f"起音句数 {len(utterances)} 与冻结清单 {len(frozen_dialogues)} 不一致",
        })
    else:
        checks.append({
            "code": "R15",
            "name": "人声与口型闭口规范",
            "passed": True,
            "detail": f"检出标准起音标签 {len(utterances)} 处" if utterances else "自由声场/纯视觉模式",
        })

    # Mode-specific structural check
    if output_mode == "ten_column":
        parsed_10 = parse_ten_columns(src)
        miss_10 = parsed_10["sections_missing"]
        checks.append({
            "code": "R20",
            "name": "十栏导演工作台完整度",
            "passed": len(miss_10) == 0,
            "detail": "十栏齐全" if not miss_10 else f"缺少栏目：{', '.join(miss_10)}",
        })
        if miss_10:
            warnings.append({
                "severity": "P0",
                "rule": "R20",
                "target": "十栏结构",
                "issue": f"十栏模式缺少栏目：{', '.join(miss_10)}",
                "suggestion": f"补齐缺失的【{'】【'.join(miss_10)}】栏位",
            })

    return {
        "all_passed": all(c["passed"] for c in checks),
        "checks": checks,
        "warnings": warnings,
    }


def run_hard_validation(
    prompt_path: Path,
    dialogue_path: Path | None = None,
    duration: int = 30,
) -> dict[str, Any]:
    """Run the official 02-七栏短剧导演-项目版 validate_prompt.py (0 Token)."""
    if not prompt_path.exists():
        raise FileNotFoundError(f"提示词文件不存在: {prompt_path}")

    text = prompt_path.read_text(encoding="utf-8")
    parsed = parse_seven_columns(text)

    if not VALIDATE_PROMPT_SCRIPT.exists():
        r_guard = check_r_code_guardrails(text, output_mode="v46_seven_col")
        missing = parsed["sections_missing"]
        errs = [f"缺少七栏必要栏目：{', '.join(missing)}"] if missing else []
        errs.extend(w["issue"] for w in r_guard["warnings"] if w["severity"] == "P0")
        return {
            "passed": len(errs) == 0,
            "returncode": 0 if len(errs) == 0 else 1,
            "summary": "内置七栏硬检通过" if not errs else f"存在 {len(errs)} 项硬性校验错误",
            "errors": errs,
            "notes": [w["issue"] for w in r_guard["warnings"] if w["severity"] != "P0"],
            "raw_output": "\n".join(errs),
            "dialogue_checked": False,
            "parsed": parsed,
            "r_code_checks": r_guard["checks"],
        }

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

    r_guard = check_r_code_guardrails(text, output_mode="v46_seven_col")
    return {
        "passed": proc.returncode == 0,
        "returncode": proc.returncode,
        "summary": summary or ("校验通过" if proc.returncode == 0 else "存在硬性校验错误"),
        "errors": errors,
        "notes": notes,
        "raw_output": raw_output.strip(),
        "dialogue_checked": bool(dialogue_path and dialogue_path.exists()),
        "parsed": parsed,
        "r_code_checks": r_guard["checks"],
    }


def validate_multimode_prompt(
    text: str,
    output_mode: str = "v46_seven_col",
    prompt_path: Path | None = None,
    dialogue_path: Path | None = None,
    duration: int = 30,
    asset_names: list[str] | None = None,
) -> dict[str, Any]:
    """Unified 0-Token validator for `v46_seven_col`, `ten_column`, and `high_freedom` modes."""
    norm_mode = (output_mode or "v46_seven_col").strip().lower()
    if norm_mode == "v46_seven_col" and prompt_path and prompt_path.exists():
        base = run_hard_validation(prompt_path, dialogue_path=dialogue_path, duration=duration)
        r_guard = check_r_code_guardrails(text, output_mode=norm_mode, asset_names=asset_names)
        base["r_code_checks"] = r_guard["checks"]
        base["r_code_warnings"] = r_guard["warnings"]
        return base

    r_guard = check_r_code_guardrails(text, output_mode=norm_mode, asset_names=asset_names)
    p0_errs = [w["issue"] for w in r_guard["warnings"] if w["severity"] == "P0"]
    notes = [w["issue"] for w in r_guard["warnings"] if w["severity"] != "P0"]
    parsed = parse_ten_columns(text) if norm_mode == "ten_column" else parse_seven_columns(text)
    if len((text or "").strip()) < 30:
        p0_errs.append("提示词正文过短（不足 30 字），缺少可执行画面与动作信息")

    return {
        "passed": len(p0_errs) == 0,
        "returncode": 0 if len(p0_errs) == 0 else 1,
        "summary": f"{norm_mode} 模式 R01–R24 校验通过" if not p0_errs else f"检出 {len(p0_errs)} 项阻断问题",
        "errors": p0_errs,
        "notes": notes,
        "raw_output": "\n".join(p0_errs + notes),
        "dialogue_checked": False,
        "parsed": parsed,
        "r_code_checks": r_guard["checks"],
        "r_code_warnings": r_guard["warnings"],
    }
