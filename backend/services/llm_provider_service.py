"""Pluggable LLM / QA Provider Service: Real-Time Streaming (agy stream-json / Gemini / OpenAI),
Series & Episode Director Analysis, V4.6 Deterministic Sanitizer, Deduplicated Focused A05 Review & Auto-Repair."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine

import httpx

from backend.config import AGY_CLI_BIN, SKILLS_ROOT, STUDIO_ROOT
from backend.services.cdp_service import check_xiaoice_auth
from backend.services.orchestrator_service import build_clean_context_packet
from backend.services.script_parser import extract_episode_script_slice
from backend.services.settings_service import (
    AGY_RECOMMENDED_MODELS,
    XIAOICE_PRIMARY_ENDPOINT,
    load_settings,
    resolve_effective_api_key,
)
from backend.services.validator_service import parse_seven_columns, run_hard_validation
from backend.services.workspace_scanner import (
    _STATE_LOCK,
    _atomic_write_json,
    _load_or_init_state,
    discover_segments,
    load_project_assets,
    record_token_event,
    save_project_state,
)

StreamCallback = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]

DIRECTOR_V46_SYSTEM_PROMPT = """你是赵小惜 AI 短剧制片工作台的【V4.6 七栏短剧导演】（02-七栏短剧导演-项目版 · 精品控本定稿版）。
你必须严格输出可直接投入 Seedance 2.5 生成的【七栏纯文本视频提示词】，绝对遵守以下硬性规范：
1. 第一行必须直接是 `【场景】`，严禁任何寒暄、解释、Markdown 标题（`#`）、代码围栏（```）或额外栏目。
2. 必须完整包含且仅按以下七栏顺序各出现一次：
   【场景】
   【人设】
   【道具】
   【站位】
   【摄影与灯光】
   【精准时间码、表演与对白】
   【硬性生成约束】
3. 【场景】【人设】【道具】顶部使用 V4.6 绑定槽位格式（`标准资产名 = `），随后写空间固定实体锚点、人物当前状态（注意 V4.7 去重：【人设】不重复写已锁服装款式、不写“站于/坐于/居左/居右”等站位词，站位统一写入【站位】栏）、道具持有归属/不可逆状态与文字识别面。英文剧本全七栏角色名统一使用原稿英文名。
4. 【站位】必须写清：起初站位（固定实体锚点+活动区/禁入区）、关键移动与接触（七步动作因果与承重转移）、段末交接状态卡（6 项硬指标供下段直承，禁用东西南北罗盘词）。
5. 【精准时间码、表演与对白】必须严丝合缝覆盖 `0.00—30.00 秒`（相邻镜首尾时间完全相等，无空档无重叠，单镜 ≥1.5 秒），逐镜首行格式严格为：
   `0.00—3.00 秒｜镜01【镜头功能：本镜变化】`
   每镜写清：景别与一次连续观察、具体动作结果与手位、物理受光（脸保持自然哑光肌理不发亮）。
6. 【最高优先级硬检红线——起音与原声格式】：
   - 凡有台词/旁白/心声/电话起音，说话人姓名**必须用尖括号 `<姓名>` 包裹**，括号内第一项**必须写明标准声型**（仅限：`同期`、`画外同期`、`心声`、`旁白`、`电话`、`录音`、`广播`、`电视`），随后用花括号 `{逐字原句}` 包裹原词！
   - 标准示例：`<Nora>（同期，使用英语，对<Martin>，口型可见）{Excuse me?}` 或 `<Nora>（旁白，使用英语，对观众，闭口无唇动）{It took me eight years to win Best Actress.}`
   - 花括号 `{...}` 内的英文台词与标点（如 `...` 绝不能改成 `……`）必须与【本段冻结原声清单】100% 逐字逐标点一致，起音总次数与顺序 100% 一致！其余六栏严禁出现 `{` 或 `}`。
   - 多人同框镜头必须写明其余在场角色自然闭口聆听；长对白突出人物面部情绪与听者反应，不让手或道具特写挤掉人脸。
7. 【最高优先级硬检红线——零幕后器材实体词】：
   - 全文七栏（**包括【摄影与灯光】与【硬性生成约束】的否定句中！**）严禁出现：`摄影机`、`摄像机`、`相机`、`摄影器材`、`摄影师`、`摄影团队`、`摄制组`、`幕后工作人员`、`三脚架`、`脚架`、`滑轨`、`稳定器`、`斯坦尼康`、`摇臂`、`无人机`、`柔光箱`、`灯架`、`灯旗`、`反光板`！在约束栏请写“无场外杂物、无非剧情物件”，绝不要把上述禁词本身写出来！
   - `声音｜` 中禁止出现具体乐器名（钢琴、小提琴、大提琴、吉他、架子鼓等），改用低频氛围音或环境声。"""

SERIES_ANALYSIS_SYSTEM_PROMPT = """你是赵小惜精品 AI 短剧总导演与剧本医生（融合 01-短剧全流程制作总控、02-七栏短剧导演-项目版、08-电影学与剧集研究）。
请对提供的短剧原剧本进行专业、可直接指导分镜与资产生产的深度导演分析，输出结构清晰的 Markdown 正式文档（不要包裹最外层代码块）：
1. **核心戏剧钩子与竖屏爽点/痛点诊断**（前 3 秒抓人点、情绪升级曲线、付费卡点/集尾钩子设计）
2. **核心角色视觉档案与造型版本拆解**（英文标准名、人物气场、各阶段造型版本、表演克制边界与“脸不发亮”光影调性）
3. **关键场景空间锚点与道具连续性总表**（需要重点核查或补图的场景面、180° 轴线基准、不可逆状态道具与可读文字面）
4. **分集/分段导演节奏与镜头调度方案**（每场核心视点、正反打与长对白反应分配、3–4 段控本切分建议、首尾接戏锚点）
5. **R01–R24 高风险穿帮预警清单**（针对本剧具体剧情提前标出站位跳变、知情越界、多人同框闭口、屏幕/文件字面等防线）"""

A05_REVIEWER_SYSTEM_PROMPT = """你是赵小惜 AI 短剧制片工作台的【独立导演质检 A05】（03-短剧独立导演质检 · 快准狠去重版）。
【机检与 AI 零重叠分工】
格式七栏完整度、30 秒总长与时码步进、英文对白词数、原词逐字比对与闭口基础标注已由本地 0-Token `validate_prompt.py` 一次性完成，请勿重复机械复核这些项！

【你必须集中全部火力只查真正会毁片的三大核心维度】：
1. **道具一致性（Props Consistency，权重核心）**：持物左右手归属与承重交接、不可逆物理状态（破损/泼湿/污渍/开合）、数量上限、文件/手机可读文字面、跨镜与跨段不消失不凭空出现不突变。
2. **站位与空间连续性（Blocking & Spatial Continuity，权重核心）**：固定实体锚点（禁罗盘混算）、人物朝向/视线/180° 轴线、门窗/台上下/活动区与禁入区边界、本段首镜与上段末态交接状态卡 100% 衔接不跳位。
3. **剧情逻辑与 P0 阻断项（Plot Logic & P0 Blockers）**：三层知情边界（禁对画外不可见信息提前反应）、物理因果链完整、本场总人数与阵营/造型锁定不串戏、无摄影器材实体词与机械微表情。

【95 分合格放行门禁】：
- 评分结构（共 100 分，每单项须 ≥ 80% 才算合格）：
  - props_consistency (25): 道具持有、状态不可逆、数量、文字面、跨镜/跨段连续性
  - blocking_space (25): 固定实体锚点、轴线眼线、区域/高度差边界、首尾接戏不跳位
  - plot_logic (15): 剧情因果、知情边界、零漏剧情与人物行动合理性
  - direction_acting (15): 观看距离、反应覆盖、七步动作接触承重、自然表演无机械套话
  - camera_light (10): 竖幅层次、唯一固定物理主光、换位受光、脸不发亮、零器材词
  - sound_execution (10): 听程与画内声源合理性、30秒可执行性与段末交接状态卡完备度
- 八项硬规则（任一为 false 即 P0 一票否决）：
  dialogue, plot, cast, scene, space, props, duration, format
- **快准狠原则**：只要道具与站位一致、0 个 P0 硬伤、各维度扎实达标（总分 ≥ 95），立即给出合格放行结论推进下一环节；只有存在 P0 硬伤或总分 < 95 时，在 `findings` 精准指出具体镜号与最小局部返修方案。

请只返回一个合法 JSON 对象，字段如下：
{
  "total_score": 0,
  "p0_count": 0,
  "scores": {
    "props_consistency": {"points": 0, "max": 25, "evidence": "..."},
    "blocking_space": {"points": 0, "max": 25, "evidence": "..."},
    "plot_logic": {"points": 0, "max": 15, "evidence": "..."},
    "direction_acting": {"points": 0, "max": 15, "evidence": "..."},
    "camera_light": {"points": 0, "max": 10, "evidence": "..."},
    "sound_execution": {"points": 0, "max": 10, "evidence": "..."}
  },
  "hard_checks": {
    "dialogue": {"pass": true, "evidence": "..."},
    "plot": {"pass": true, "evidence": "..."},
    "cast": {"pass": true, "evidence": "..."},
    "scene": {"pass": true, "evidence": "..."},
    "space": {"pass": true, "evidence": "..."},
    "props": {"pass": true, "evidence": "..."},
    "duration": {"pass": true, "evidence": "..."},
    "format": {"pass": true, "evidence": "..."}
  },
  "findings": [
    {"shot": "镜X", "severity": "P0|P1", "rule": "RXX", "problem": "...", "fix": "..."}
  ],
  "summary": "简明独立审读结论（明确道具、站位与首尾接戏结论）"
}"""

_AGY_STATUS_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_AGY_CACHE_TTL_SECONDS = 60.0
_EMBEDDED_EFFORT_RE = re.compile(r"-(?:low|medium|high|xhigh)$", re.IGNORECASE)


def _resolve_agy_bin() -> Path | None:
    """Locate Antigravity CLI binary (AGY_CLI_BIN > ~/.gemini/bin/agy > PATH)."""
    if AGY_CLI_BIN.exists():
        return AGY_CLI_BIN
    home_bin = Path.home() / ".gemini" / "bin" / "agy"
    if home_bin.exists():
        return home_bin
    found = shutil.which("agy")
    return Path(found) if found else None


def _model_has_embedded_effort(model_id: str) -> bool:
    """Return True when the model ID already encodes effort (-low/-medium/-high/-xhigh)."""
    return bool(_EMBEDDED_EFFORT_RE.search((model_id or "").strip()))

# Forbidden backstage equipment replacements (mirrors prompt_checks.EQUIPMENT & NOISE_PATTERNS)
_FORBIDDEN_EQUIPMENT_SUBS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"摄影器材|拍摄器材"), "场外拍摄杂物"),
    (re.compile(r"幕后工作人员|摄影工作人员|摄影团队|摄制组|摄影助理|掌机员|跟焦员|摄影师"), "无关场外人影"),
    (re.compile(r"导演监视器|监看器"), "桌面监看屏"),
    (re.compile(r"摄影机(?:机身)?|摄像机(?:机身)?"), "画外视点"),
    (re.compile(r"(?:照相机|单反相机|无反相机|电影相机|相机机身)"), "记录装置"),
    (re.compile(r"相机(?!行事|而动|角度|视角|高度|运动|位置)"), "视点"),
    (re.compile(r"摄影轨道|摄影推车|摄影车|滑轨"), "平滑横移"),
    (re.compile(r"三[脚角]架|(?<![双两左右只])脚架"), "固定视点"),
    (re.compile(r"斯坦[尼迪]康|斯泰迪康|斯泰尼康|稳定器|肩扛设备"), "平稳跟移"),
    (re.compile(r"摇臂"), "高机位升降视点"),
    (re.compile(r"无人机(?:机体)?|航拍直升机(?:机体)?|直升机机体"), "高空俯瞰视点"),
    (re.compile(r"柔光箱|灯架|灯旗|黑旗|反光板"), "场外布光杂物"),
    (re.compile(r"钢琴|小提琴|大提琴|吉他|萨克斯|架子鼓|交响乐"), "低频氛围声"),
)

# Bare speaker pattern without angle brackets: e.g. `人声：Nora（旁白，使用英语...）{...}` or `Martin (同期...){...}`
_BARE_SPEAKER_BEFORE_META_RE = re.compile(
    r"(?<![<\w])([A-Za-z][A-Za-z0-9 .'\-]{0,36}?|[\u4e00-\u9fff]{1,10})\s*([（(]\s*(?:同期|画外同期|画外|现场|心声|内心|旁白|电话|录音|广播|电视)[^()（）{}\n]*[）)]\s*[,，：:]?\s*)\{"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    return cleaned.strip()


def sanitize_v46_prompt(
    raw_text: str,
    frozen_dialogues: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    """0-Token deterministic post-processor to eliminate common LLM formatting & forbidden-word errors."""
    fixes: list[str] = []
    text = _strip_code_fences(raw_text)
    if not text:
        return "", fixes

    # 1) Strip any preamble before 【场景】 and remove stray markdown fences/headings inside body
    idx_scene = text.find("【场景】")
    if idx_scene > 0:
        text = text[idx_scene:].strip()
        fixes.append("移除【场景】前的多余前缀文字")

    cleaned_lines: list[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("```"):
            fixes.append("移除多余代码块围栏")
            continue
        if s.startswith("#"):
            ln = re.sub(r"^\s*#+\s*", "", ln)
            fixes.append("移除多余 Markdown # 标题符号")
        cleaned_lines.append(ln)
    text = "\n".join(cleaned_lines).strip()

    # 2) Wrap bare speaker names before `(声型...){...}` into `<Speaker>（声型...）{...}`
    def _wrap_bare_speaker(m: re.Match[str]) -> str:
        raw_who = m.group(1).strip()
        # Strip accidental prefixes like "人声：" or "对白：" captured if any
        for pref in ("人声：", "人声:", "对白：", "对白:", "台词：", "台词:"):
            if raw_who.startswith(pref):
                fixes.append(f"补齐说话人尖括号 <{raw_who[len(pref):].strip()}>")
                return f"{pref}<{raw_who[len(pref):].strip()}>{m.group(2)}{{"
        fixes.append(f"补齐说话人尖括号 <{raw_who}>")
        return f"<{raw_who}>{m.group(2)}{{"

    text = _BARE_SPEAKER_BEFORE_META_RE.sub(_wrap_bare_speaker, text)

    # 3) Sanitize accidental backstage equipment words outside `{...}` braces unless registered in 【道具】/【人设】
    parsed_pre = parse_seven_columns(text)
    prop_sec = parsed_pre["sections"].get("道具", "")
    cast_sec = parsed_pre["sections"].get("人设", "")

    def _clean_outside_braces(src: str) -> str:
        chunks = re.split(r"(\{[^{}]*\})", src)
        for i in range(0, len(chunks), 2):
            seg = chunks[i]
            for pat, repl in _FORBIDDEN_EQUIPMENT_SUBS:
                if pat.search(seg):
                    # Skip if exact matched term is explicitly registered in 【道具】 or 【人设】 top slot
                    hits = set(pat.findall(seg))
                    if any(f"{h} =" in prop_sec or f"{h} =" in cast_sec for h in hits):
                        continue
                    seg = pat.sub(repl, seg)
                    fixes.append(f"自动转译禁词 -> {repl}")
            chunks[i] = seg
        return "".join(chunks)

    # Apply equipment cleaning section-by-section (preserving braces only in 精准时间码、表演与对白)
    text = _clean_outside_braces(text)

    # 4) Remove accidental `{` or `}` in non-timeline sections
    sec_parts = re.split(r"(^\s*【[^】]+】\s*$)", text, flags=re.M)
    cur_header = ""
    rebuilt_parts: list[str] = []
    for part in sec_parts:
        hm = re.match(r"^\s*【([^】]+)】\s*$", part)
        if hm:
            cur_header = hm.group(1).strip()
            rebuilt_parts.append(f"【{cur_header}】")
            continue
        if cur_header and cur_header != "精准时间码、表演与对白" and ("{" in part or "}" in part):
            part = part.replace("{", "「").replace("}", "」")
            fixes.append(f"清理【{cur_header}】栏非起音花括号")
        rebuilt_parts.append(part)
    text = "".join(rebuilt_parts).strip()

    # 5) Align frozen dialogue exact text, punctuation, speaker name & voice type when utterance count matches
    if frozen_dialogues:
        t_marker = "【精准时间码、表演与对白】"
        c_marker = "【硬性生成约束】"
        t_idx = text.find(t_marker)
        c_idx = text.find(c_marker)
        if t_idx != -1:
            end_idx = c_idx if c_idx > t_idx else len(text)
            timeline_body = text[t_idx + len(t_marker): end_idx]
            utt_pattern = re.compile(
                r"(<[^<>\n]+>)(\s*[（(])([^()（）{}\n]*)([）)]\s*[,，：:]?\s*)\{([^{}]*)\}"
            )
            matches = list(utt_pattern.finditer(timeline_body))
            if len(matches) == len(frozen_dialogues):
                new_tl: list[str] = []
                last_pos = 0
                for idx, m in enumerate(matches):
                    new_tl.append(timeline_body[last_pos: m.start()])
                    expected = frozen_dialogues[idx]
                    exp_speakers = expected.get("speakers") or []
                    exp_type = (expected.get("type") or "同期").strip()
                    exp_text = expected.get("text", "")

                    who_tag = m.group(1)
                    if exp_speakers:
                        expected_who = " & ".join(f"<{s}>" for s in exp_speakers)
                        if who_tag != expected_who:
                            who_tag = expected_who
                            fixes.append(f"校准第 {idx + 1} 句说话人标签为 {expected_who}")

                    meta_inner = m.group(3)
                    meta_parts = re.split(r"([,，;；])", meta_inner, maxsplit=1)
                    if meta_parts:
                        first_seg = meta_parts[0].strip()
                        if exp_type and exp_type not in first_seg:
                            meta_parts[0] = exp_type
                            meta_inner = "".join(meta_parts)
                            fixes.append(f"校准第 {idx + 1} 句声型为 {exp_type}")

                    actual_words = m.group(5)
                    if exp_text and actual_words != exp_text:
                        actual_words = exp_text
                        fixes.append(f"校准第 {idx + 1} 句原声逐字标点")

                    new_tl.append(f"{who_tag}{m.group(2)}{meta_inner}{m.group(4)}{{{actual_words}}}")
                    last_pos = m.end()
                new_tl.append(timeline_body[last_pos:])
                timeline_body = "".join(new_tl)
                text = text[: t_idx + len(t_marker)] + timeline_body + text[end_idx:]

    # 6) Sync declared shot count (`共 N 镜`) in 【摄影与灯光】 and 【硬性生成约束】 to actual parsed shot count
    parsed_post = parse_seven_columns(text)
    actual_shots = parsed_post.get("shot_count", 0)
    if actual_shots > 0:
        shot_decl_re = re.compile(
            r"((?:共计|总计|合计|共)\s*)(\d+)(\s*(?:个)?镜(?:头)?)(?=\s*[，,。；;、｜|]|\s*$)",
            re.M,
        )

        def _fix_shot_count(m: re.Match[str]) -> str:
            claimed = int(m.group(2))
            if claimed != actual_shots:
                fixes.append(f"同步声明镜数 {claimed} -> {actual_shots} 镜")
                return f"{m.group(1)}{actual_shots}{m.group(3)}"
            return m.group(0)

        text = shot_decl_re.sub(_fix_shot_count, text)

    return text, list(dict.fromkeys(fixes))


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = _strip_code_fences(text)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError("A05 审查模型未返回合法 JSON 结构")


def _parse_agy_json_stdout(stdout_text: str) -> dict[str, Any]:
    """Parse JSON envelope returned by `agy --output-format json --print=...`."""
    raw = (stdout_text or "").strip()
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    for line in reversed(raw.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return {"status": "RAW_TEXT", "response": raw}


async def get_agy_cli_status(force_refresh: bool = False) -> dict[str, Any]:
    """Inspect local Antigravity CLI binary, available models, and live account quota (cached 60s)."""
    now = time.monotonic()
    if (
        not force_refresh
        and _AGY_STATUS_CACHE["data"] is not None
        and (now - _AGY_STATUS_CACHE["ts"]) < _AGY_CACHE_TTL_SECONDS
    ):
        return _AGY_STATUS_CACHE["data"]

    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        res = {
            "available": False,
            "bin_path": str(AGY_CLI_BIN),
            "quota": [],
            "models": AGY_RECOMMENDED_MODELS,
            "summary": f"未检测到 Antigravity CLI ({AGY_CLI_BIN})",
        }
        _AGY_STATUS_CACHE.update({"ts": now, "data": res})
        return res

    quota_rows: list[dict[str, str]] = []
    models_rows: list[dict[str, str]] = []
    err_msg = ""
    try:
        proc_u = await asyncio.create_subprocess_exec(
            str(agy_bin),
            "usage",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out_u, err_u = await asyncio.wait_for(proc_u.communicate(), timeout=12.0)
        if proc_u.returncode == 0:
            for line in out_u.decode("utf-8", errors="replace").splitlines():
                parts = [p.strip() for p in line.split("\t") if p.strip()]
                if len(parts) >= 3:
                    quota_rows.append({
                        "group": parts[0],
                        "window": parts[1],
                        "remaining": parts[2],
                        "reset_at": parts[3] if len(parts) >= 4 else "",
                    })
        else:
            err_msg = err_u.decode("utf-8", errors="replace").strip()
    except Exception as exc:
        err_msg = str(exc)

    try:
        proc_m = await asyncio.create_subprocess_exec(
            str(agy_bin),
            "models",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out_m, _ = await asyncio.wait_for(proc_m.communicate(), timeout=12.0)
        if proc_m.returncode == 0:
            for line in out_m.decode("utf-8", errors="replace").splitlines():
                parts = [p.strip() for p in line.split("\t") if p.strip()]
                if len(parts) >= 2:
                    models_rows.append({"id": parts[0], "label": parts[1]})
    except Exception:
        pass

    gemini_weekly = next(
        (q["remaining"] for q in quota_rows if "gemini" in q["group"].lower() and "weekly" in q["window"].lower()),
        None,
    )
    gemini_5h = next(
        (q["remaining"] for q in quota_rows if "gemini" in q["group"].lower() and "five hour" in q["window"].lower()),
        None,
    )
    if gemini_weekly or gemini_5h:
        summary = f"Antigravity 额度就绪（Gemini 周余量 {gemini_weekly or '?'} · 5小时余量 {gemini_5h or '?'}）"
    elif err_msg:
        summary = f"Antigravity CLI 已安装（额度读取提示：{err_msg[:120]}）"
    else:
        summary = "Antigravity CLI 已就绪（使用当前登录额度，0 额外 API 费）"

    res = {
        "available": True,
        "bin_path": str(AGY_CLI_BIN),
        "quota": quota_rows,
        "gemini_weekly_remaining": gemini_weekly,
        "gemini_5h_remaining": gemini_5h,
        "models": models_rows or AGY_RECOMMENDED_MODELS,
        "recommended_models": AGY_RECOMMENDED_MODELS,
        "summary": summary,
    }
    _AGY_STATUS_CACHE.update({"ts": now, "data": res})
    return res


async def _call_antigravity_cli(
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_seconds: int = 240,
) -> dict[str, Any]:
    """Execute a non-interactive Antigravity quota call via `agy --output-format json --print=...`."""
    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        raise RuntimeError(
            f"未检测到本机 Antigravity CLI ({AGY_CLI_BIN})。请确认已安装 agy 或在设置中切换为 Gemini / OpenAI API。"
        )

    effective_model = (model or "gemini-4-neon-medium").strip()
    if effective_model in ("antigravity-ide", "gemini-2.5-pro", ""):
        effective_model = "gemini-4-neon-medium"

    combined_prompt = (
        f"【系统角色与规则】\n{system_prompt.strip()}\n\n"
        f"【执行约束】纯文本生成模式：禁止调用任何文件读写、终端执行或搜索工具，禁止任何寒暄或解释，直接一次性输出符合要求的最终内容。\n\n"
        f"【任务输入】\n{user_prompt.strip()}"
    )

    cmd = [
        str(agy_bin),
        "--model",
        effective_model,
        "--disable-slash-commands",
        "--output-format",
        "json",
        "--print-timeout",
        f"{max(30, int(timeout_seconds))}s",
        f"--print={combined_prompt}",
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(STUDIO_ROOT),
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(),
            timeout=max(45, int(timeout_seconds) + 25),
        )
    except asyncio.CancelledError:
        try:
            proc.kill()
            await proc.communicate()
        except Exception:
            pass
        raise
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.communicate()
        except Exception:
            pass
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 执行超时（>{timeout_seconds}s）")

    stdout_text = stdout_b.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
    parsed = _parse_agy_json_stdout(stdout_text)

    if proc.returncode != 0:
        detail = parsed.get("error") or stderr_text or stdout_text[:400] or f"退出码 {proc.returncode}"
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 调用失败: {detail}")

    status = str(parsed.get("status") or "SUCCESS").upper()
    if status not in ("SUCCESS", "RAW_TEXT", "OK"):
        raise RuntimeError(
            f"Antigravity CLI ({effective_model}) 返回异常状态 {status}: {parsed.get('error') or stderr_text[:300]}"
        )

    text = str(parsed.get("response") or "").strip()
    if not text:
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 返回了空内容")

    usage = parsed.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return {
        "text": text,
        "tokens": tokens,
        "model": effective_model,
        "provider": "antigravity_cli",
        "handoff": False,
        "duration_seconds": parsed.get("duration_seconds"),
        "conversation_id": parsed.get("conversation_id"),
    }


async def _stream_antigravity_cli(
    model: str,
    system_prompt: str,
    user_prompt: str,
    on_event: StreamCallback | None = None,
    timeout_seconds: int = 240,
    effort: str | None = None,
) -> dict[str, Any]:
    """Stream live `text_delta` tokens from `agy --output-format stream-json` without waiting minutes in silence."""
    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        raise RuntimeError(
            f"未检测到本机 Antigravity CLI ({AGY_CLI_BIN})。请确认已安装 agy 或在设置中切换为 Gemini / OpenAI API。"
        )

    effective_model = (model or "gemini-4-neon-medium").strip()
    if effective_model in ("antigravity-ide", "gemini-2.5-pro", ""):
        effective_model = "gemini-4-neon-medium"

    combined_prompt = (
        f"【系统角色与规则】\n{system_prompt.strip()}\n\n"
        f"【执行约束】纯文本极速直出模式：严禁调用任何文件读写、终端或搜索工具，禁止寒暄解释，立刻逐字输出最终正文。\n\n"
        f"【任务输入】\n{user_prompt.strip()}"
    )

    cmd = [
        str(agy_bin),
        "--model",
        effective_model,
    ]
    # IMPORTANT: agy rejects `--effort` when model ID already encodes effort suffix (-low/-medium/-high/-xhigh)
    if effort and effort in ("low", "medium", "high") and not _model_has_embedded_effort(effective_model):
        cmd.extend(["--effort", effort])
    cmd.extend([
        "--disable-slash-commands",
        "--output-format",
        "stream-json",
        "--print-timeout",
        f"{max(30, int(timeout_seconds))}s",
        f"--print={combined_prompt}",
    ])

    t0 = time.monotonic()
    if on_event:
        await on_event({
            "event": "status",
            "stage": "starting",
            "model": effective_model,
            "provider": "antigravity_cli",
            "message": f"正在连接 Antigravity ({effective_model}) 建立独立干净上下文...",
        })

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(STUDIO_ROOT),
        limit=4 * 1024 * 1024,
    )

    accumulated: list[str] = []
    final_result: dict[str, Any] = {}
    conv_id = ""
    deadline = t0 + max(45, int(timeout_seconds) + 25)

    try:
        assert proc.stdout is not None
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError()
            line_b = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            if not line_b:
                break
            line = line_b.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue

            ev_type = ev.get("event")
            if ev_type == "init":
                conv_id = ev.get("conversation_id", "")
                if on_event:
                    await on_event({
                        "event": "status",
                        "stage": "thinking",
                        "model": effective_model,
                        "conversation_id": conv_id,
                        "message": f"会话已建立 ({effective_model})，导演模型正在构思并实时输出...",
                    })
            elif ev_type == "step_update":
                su = ev.get("step_update") or {}
                delta = su.get("text_delta") or ""
                if delta:
                    accumulated.append(delta)
                    if on_event:
                        await on_event({
                            "event": "delta",
                            "delta": delta,
                            "chars": sum(len(x) for x in accumulated),
                            "elapsed_seconds": round(time.monotonic() - t0, 1),
                        })
            elif ev_type == "result":
                final_result = ev.get("result") or {}
                conv_id = final_result.get("conversation_id") or conv_id

        stderr_b = await proc.stderr.read() if proc.stderr else b""
        await proc.wait()
    except asyncio.CancelledError:
        try:
            proc.kill()
            await proc.communicate()
        except Exception:
            pass
        raise
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.communicate()
        except Exception:
            pass
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 流式生成超时（>{timeout_seconds}s）")

    stderr_text = stderr_b.decode("utf-8", errors="replace").strip()
    full_text = "".join(accumulated).strip() or str(final_result.get("response") or "").strip()

    res_status = str(final_result.get("status") or "").upper()
    if res_status == "ERROR" and not full_text:
        detail = final_result.get("error") or stderr_text or "Antigravity CLI 返回 ERROR"
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 调用失败: {detail}")

    if proc.returncode != 0 and not full_text:
        detail = final_result.get("error") or stderr_text or f"退出码 {proc.returncode}"
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 调用失败: {detail}")

    if not full_text:
        raise RuntimeError(f"Antigravity CLI ({effective_model}) 返回了空内容")

    usage = final_result.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return {
        "text": full_text,
        "tokens": tokens,
        "model": effective_model,
        "provider": "antigravity_cli",
        "handoff": False,
        "duration_seconds": final_result.get("duration_seconds") or round(time.monotonic() - t0, 2),
        "conversation_id": conv_id,
    }


def _call_gemini_sync(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
    )
    resp = client.models.generate_content(
        model=model,
        contents=user_prompt,
        config=config,
    )
    text = getattr(resp, "text", None) or ""
    if not text:
        for cand in getattr(resp, "candidates", []) or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", []) or []:
                if getattr(part, "text", None):
                    text += part.text
    usage = getattr(resp, "usage_metadata", None)
    tokens = int(getattr(usage, "total_token_count", 0) or 0)
    return {"text": text.strip(), "tokens": tokens, "model": model, "provider": "gemini"}


async def _stream_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    t0 = time.monotonic()

    def _worker() -> None:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            config = types.GenerateContentConfig(system_instruction=system_prompt, temperature=temperature)
            total_tok = 0
            for chunk in client.models.generate_content_stream(model=model, contents=user_prompt, config=config):
                delta = getattr(chunk, "text", None) or ""
                if delta:
                    loop.call_soon_threadsafe(q.put_nowait, ("delta", delta))
                u = getattr(chunk, "usage_metadata", None)
                if u and getattr(u, "total_token_count", None):
                    total_tok = int(u.total_token_count)
            loop.call_soon_threadsafe(q.put_nowait, ("done", total_tok))
        except Exception as exc:
            loop.call_soon_threadsafe(q.put_nowait, ("err", exc))

    if on_event:
        await on_event({"event": "status", "stage": "starting", "model": model, "provider": "gemini", "message": f"已连接 Gemini API ({model})，正在流式生成..."})

    fut = loop.run_in_executor(None, _worker)
    chunks: list[str] = []
    tokens = 0
    while True:
        kind, val = await q.get()
        if kind == "delta":
            chunks.append(val)
            if on_event:
                await on_event({"event": "delta", "delta": val, "chars": sum(len(x) for x in chunks), "elapsed_seconds": round(time.monotonic() - t0, 1)})
        elif kind == "done":
            tokens = int(val or 0)
            break
        elif kind == "err":
            await fut
            raise val
    await fut
    return {
        "text": "".join(chunks).strip(),
        "tokens": tokens,
        "model": model,
        "provider": "gemini",
        "duration_seconds": round(time.monotonic() - t0, 2),
    }


async def _call_openai_compatible(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
) -> dict[str, Any]:
    endpoint = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=120.0, trust_env=False) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenAI 兼容接口返回 HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("OpenAI 兼容接口未返回 choices 内容")
    text = (choices[0].get("message") or {}).get("content") or ""
    usage = data.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return {"text": text.strip(), "tokens": tokens, "model": model, "provider": "openai_compatible"}


async def _stream_openai_compatible(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    endpoint = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "temperature": temperature,
        "stream": True,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    t0 = time.monotonic()
    if on_event:
        await on_event({"event": "status", "stage": "starting", "model": model, "provider": "openai_compatible", "message": f"正在从 {model} 流式输出..."})

    chunks: list[str] = []
    tokens = 0
    async with httpx.AsyncClient(timeout=180.0, trust_env=False) as client:
        async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                err_txt = (await resp.aread()).decode("utf-8", errors="replace")
                raise RuntimeError(f"OpenAI 兼容接口返回 HTTP {resp.status_code}: {err_txt[:300]}")
            async for line in resp.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                data_str = s[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    obj = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                for ch in obj.get("choices") or []:
                    delta = (ch.get("delta") or {}).get("content") or ""
                    if delta:
                        chunks.append(delta)
                        if on_event:
                            await on_event({"event": "delta", "delta": delta, "chars": sum(len(x) for x in chunks), "elapsed_seconds": round(time.monotonic() - t0, 1)})
                if obj.get("usage") and obj["usage"].get("total_tokens"):
                    tokens = int(obj["usage"]["total_tokens"])

    return {
        "text": "".join(chunks).strip(),
        "tokens": tokens,
        "model": model,
        "provider": "openai_compatible",
        "duration_seconds": round(time.monotonic() - t0, 2),
    }


async def call_llm(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke the configured LLM provider (antigravity_cli | gemini | openai_compatible)."""
    cfg = settings or load_settings()
    llm_cfg = cfg.get("llm") or {}
    provider = llm_cfg.get("provider", "antigravity_cli")
    default_model = (
        ("gemini-4-hydrogen-medium" if role == "qa" else "gemini-4-neon-medium")
        if provider == "antigravity_cli"
        else "gemini-2.5-pro"
    )
    model = llm_cfg.get("qa_model" if role == "qa" else "director_model") or default_model
    temperature = float(llm_cfg.get("temperature", 0.35))
    if role == "qa":
        temperature = min(temperature, 0.2)

    if provider == "antigravity_cli":
        timeout_sec = int(llm_cfg.get("agy_timeout_seconds", 240) or 240)
        return await _call_antigravity_cli(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            timeout_seconds=timeout_sec,
        )

    api_key = resolve_effective_api_key("llm", cfg)
    if provider == "gemini":
        if not api_key:
            raise RuntimeError(
                "未配置 Gemini API Key。请在「系统设置」填入密钥，或切换为「Antigravity 额度自动执行 (agy)」。"
            )
        return await asyncio.to_thread(
            _call_gemini_sync, api_key, model, system_prompt, user_prompt, temperature
        )

    if provider == "openai_compatible":
        base_url = (llm_cfg.get("base_url") or "").strip()
        if not base_url:
            raise RuntimeError("使用 OpenAI 兼容接口时请先在设置中填写 Base URL。")
        if not api_key:
            raise RuntimeError("未配置 OpenAI 兼容 API Key，请在「系统设置」填入。")
        return await _call_openai_compatible(
            api_key, base_url, model, system_prompt, user_prompt, temperature
        )

    raise ValueError(f"不支持的 LLM 提供商: {provider}")


_ORIGINAL_CALL_LLM = call_llm


async def stream_llm(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    on_event: StreamCallback | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stream LLM output chunk-by-chunk (supports monkeypatched `call_llm` in tests automatically)."""
    if call_llm is not _ORIGINAL_CALL_LLM:
        res = await call_llm(system_prompt=system_prompt, user_prompt=user_prompt, role=role, settings=settings)
        if on_event and res.get("text"):
            await on_event({"event": "delta", "delta": res["text"], "chars": len(res["text"]), "elapsed_seconds": 0.1})
        return res

    cfg = settings or load_settings()
    llm_cfg = cfg.get("llm") or {}
    provider = llm_cfg.get("provider", "antigravity_cli")
    default_model = (
        ("gemini-4-hydrogen-medium" if role == "qa" else "gemini-4-neon-medium")
        if provider == "antigravity_cli"
        else "gemini-2.5-pro"
    )
    model = llm_cfg.get("qa_model" if role == "qa" else "director_model") or default_model
    temperature = float(llm_cfg.get("temperature", 0.35))
    if role == "qa":
        temperature = min(temperature, 0.2)

    if provider == "antigravity_cli":
        timeout_sec = int(llm_cfg.get("agy_timeout_seconds", 240) or 240)
        return await _stream_antigravity_cli(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            on_event=on_event,
            timeout_seconds=timeout_sec,
            effort=None,
        )

    api_key = resolve_effective_api_key("llm", cfg)
    if provider == "gemini":
        if not api_key:
            raise RuntimeError("未配置 Gemini API Key。请在「系统设置」填入密钥，或切换为「Antigravity 额度自动执行 (agy)」。")
        return await _stream_gemini(api_key, model, system_prompt, user_prompt, temperature, on_event=on_event)

    if provider == "openai_compatible":
        base_url = (llm_cfg.get("base_url") or "").strip()
        if not base_url:
            raise RuntimeError("使用 OpenAI 兼容接口时请先在设置中填写 Base URL。")
        if not api_key:
            raise RuntimeError("未配置 OpenAI 兼容 API Key，请在「系统设置」填入。")
        return await _stream_openai_compatible(api_key, base_url, model, system_prompt, user_prompt, temperature, on_event=on_event)

    raise ValueError(f"不支持的 LLM 提供商: {provider}")


def _resolve_or_create_segment_path(project_dir: Path, seg_id: str) -> tuple[Path, Path | None]:
    """Find existing segment file or create a standard V4.6 target path in 06_七栏提示词TXT/ (or project_dir)."""
    norm_id = seg_id.upper()
    for seg in discover_segments(project_dir):
        if seg["segment_id"].upper() == norm_id:
            dlg = Path(seg["dialogue_file"]) if seg.get("dialogue_file") else None
            return Path(seg["path"]), dlg

    dlg_found: Path | None = None
    for cand in (
        project_dir / "05_分段规划" / "dialogues" / f"{norm_id}_dialogue.json",
        project_dir / "_workflow" / "dialogues" / f"{norm_id}_dialogue.json",
    ):
        if cand.exists():
            dlg_found = cand
            break

    helper_txt_dir = project_dir / "06_七栏提示词TXT"
    if helper_txt_dir.is_dir():
        return helper_txt_dir / f"{norm_id}.txt", dlg_found
    return project_dir / f"{norm_id}_自动生成七栏.txt", dlg_found


def _backup_prompt_version(project_dir: Path, seg_id: str, prompt_path: Path) -> str | None:
    if not prompt_path.exists():
        return None
    hist_dir = project_dir / "_workflow" / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = hist_dir / f"{seg_id.upper()}_{ts}.txt"
    bak.write_text(prompt_path.read_text(encoding="utf-8"), encoding="utf-8")
    return str(bak)


def _find_previous_prompt_path(project_dir: Path, ep_num: int, part_num: int) -> Path | None:
    if part_num <= 1:
        return None
    prev_id = f"EP{ep_num:02d}-S{part_num - 1:02d}"
    for s in discover_segments(project_dir):
        if s["segment_id"].upper() == prev_id:
            return Path(s["path"])
    return None


def _load_segment_frozen_dialogue(project_dir: Path, seg_id: str) -> list[dict[str, Any]]:
    norm_id = seg_id.upper()
    _, dlg_from_seg = _resolve_or_create_segment_path(project_dir, norm_id)
    candidates = [
        *(([dlg_from_seg]) if dlg_from_seg else []),
        project_dir / "05_分段规划" / "dialogues" / f"{norm_id}_dialogue.json",
        project_dir / "_workflow" / "dialogues" / f"{norm_id}_dialogue.json",
    ]
    for cand in candidates:
        if cand and cand.exists():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
    return []


def _load_segment_plan_card(project_dir: Path, seg_id: str) -> dict[str, Any] | None:
    """Read the Gate 0 segment plan card (scenes, word budget, dramatic beat) from segmentation.json."""
    norm_id = seg_id.upper()
    for cand in (
        project_dir / "_workflow" / "segmentation.json",
        project_dir / "05_分段规划" / "segmentation.json",
    ):
        if not cand.exists():
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
            for ep in data.get("episodes") or []:
                segs = ep.get("segments") or []
                for s in segs:
                    if str(s.get("segment_id") or "").upper() == norm_id:
                        return {
                            "episode": ep.get("episode"),
                            "total_segments_in_episode": len(segs),
                            "part": s.get("part"),
                            "scene_ids": s.get("scene_ids") or [],
                            "scene_headings": s.get("scene_headings") or [],
                            "speakers": s.get("speakers") or [],
                            "english_words": s.get("english_words", 0),
                            "estimated_speech_seconds": s.get("estimated_speech_seconds"),
                            "reaction_buffer_seconds": s.get("reaction_buffer_seconds"),
                            "dramatic_beat": s.get("dramatic_beat", ""),
                        }
        except Exception:
            continue
    return None


async def analyze_drama_script(
    project_dir: Path,
    scope: str = "EP01",
    extra_instructions: str = "",
    on_event: StreamCallback | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a full-series ('ALL') or single-episode ('EP01') director analysis document with live streaming."""
    state = _load_or_init_state(project_dir)
    proj_name = state.get("name") or project_dir.name
    raw_script = (state.get("script_path") or "").strip()
    if not raw_script or not Path(raw_script).exists():
        raise ValueError("请先上传或绑定原剧本（.md / .txt / .docx）后再生成导演分析")

    script_path = Path(raw_script)
    norm_scope = (scope or "EP01").strip().upper()
    if norm_scope != "ALL":
        m = re.search(r"\d+", norm_scope)
        ep_num = int(m.group(0)) if m else 1
        norm_scope = f"EP{ep_num:02d}"
        script_excerpt = extract_episode_script_slice(script_path, ep_num)
        if not script_excerpt.strip():
            script_excerpt = script_path.read_text(encoding="utf-8")[:18000]
        scope_label = f"第 {ep_num} 集（{norm_scope}）"
    else:
        full_raw = script_path.read_text(encoding="utf-8")
        script_excerpt = full_raw[:24000]
        scope_label = "全剧总览与前序核心集"

    assets = load_project_assets(project_dir)
    user_prompt = (
        f"请为短剧《{proj_name}》输出【{scope_label}导演与分镜统筹分析报告】。\n\n"
        f"### 已知资产概览\n"
        f"- 场景数：{len((assets.get('scenes') or {}).get('items') or (assets.get('scenes') or {}).get('ep01_scenes') or [])}\n"
        f"- 角色数：{len((assets.get('cast') or {}).get('items') or (assets.get('cast') or {}).get('ep01_cast') or [])}\n"
        f"- 风险/待补项：{json.dumps((assets.get('flagged') or [])[:12], ensure_ascii=False)}\n\n"
        f"### 剧本原文（{scope_label}）\n{script_excerpt}\n"
    )
    if extra_instructions.strip():
        user_prompt += f"\n### 导演特别要求\n{extra_instructions.strip()}\n"

    llm_res = await stream_llm(
        system_prompt=SERIES_ANALYSIS_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        role="director",
        on_event=on_event,
        settings=settings,
    )

    content = _strip_code_fences(llm_res.get("text", ""))
    if not content:
        raise RuntimeError("导演分析模型返回了空内容")

    ana_dir = project_dir / "_workflow" / "analyses"
    ana_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{norm_scope}_导演与剧作分析.md"
    out_path = ana_dir / filename
    out_path.write_text(content + "\n", encoding="utf-8")

    if (project_dir / "01_原剧本").is_dir():
        (project_dir / "01_原剧本" / filename).write_text(content + "\n", encoding="utf-8")

    record_token_event(
        project_dir,
        "director_analyses",
        saved_tokens=45000,
        ai_tokens=llm_res.get("tokens", 0),
        detail={"scope": norm_scope, "provider": llm_res["provider"], "model": llm_res["model"]},
    )
    if on_event:
        await on_event({
            "event": "done",
            "scope": norm_scope,
            "path": str(out_path),
            "filename": filename,
            "chars": len(content),
        })

    return {
        "ok": True,
        "scope": norm_scope,
        "filename": filename,
        "path": str(out_path),
        "content": content,
        "provider": llm_res["provider"],
        "model": llm_res["model"],
        "tokens_used": llm_res.get("tokens", 0),
        "duration_seconds": llm_res.get("duration_seconds"),
    }


async def generate_segment_prompt(
    project_dir: Path,
    seg_id: str,
    extra_instructions: str = "",
    settings: dict[str, Any] | None = None,
    on_event: StreamCallback | None = None,
    protect_passing_gold: bool = False,
) -> dict[str, Any]:
    """Generate a V4.6 7-column prompt with real-time streaming, 0-Token V4.6 sanitizer & gold-file protection."""
    norm_id = seg_id.upper()
    m = re.match(r"^EP(\d+)-S(\d+)$", norm_id)
    if not m:
        raise ValueError("集段号格式须为 EP01-S01")
    ep_num, part_num = int(m.group(1)), int(m.group(2))

    prompt_path, dlg_path = _resolve_or_create_segment_path(project_dir, norm_id)

    # Check if an existing gold file already passes 0-Token hard validation
    existing_passed = False
    if prompt_path.exists():
        try:
            prev_val = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
            existing_passed = bool(prev_val.get("passed"))
        except Exception:
            existing_passed = False

    state = _load_or_init_state(project_dir)
    raw_script = (state.get("script_path") or "").strip()
    script_path = Path(raw_script) if raw_script else project_dir / "_missing_script.md"
    prev_path = _find_previous_prompt_path(project_dir, ep_num, part_num)

    packet = build_clean_context_packet(
        project_dir=project_dir,
        script_path=script_path,
        episode_num=ep_num,
        segment_id=norm_id,
        previous_prompt_path=prev_path,
    )
    frozen_dlgs = _load_segment_frozen_dialogue(project_dir, norm_id)
    plan_card = _load_segment_plan_card(project_dir, norm_id)

    user_prompt = (
        f"请为集段 {norm_id}（第 {ep_num} 集第 {part_num} 段）编写完整 V4.6 七栏视频提示词（30秒）。\n\n"
        f"{packet['injected_experience_prompt']}\n\n"
        f"### 本集锁定资产锚点\n{json.dumps(packet['asset_anchors'], ensure_ascii=False, indent=2)}\n\n"
        f"### 上段末态参考（用于首尾连续性衔接）\n{packet['previous_segment_tail'] or '（本集首段，无上段）'}\n\n"
    )
    if plan_card:
        user_prompt += (
            f"### 闸门 0 本段分镜规划边界（请严格覆盖下列场次与戏剧起落，不越界抢戏下段）\n"
            f"{json.dumps(plan_card, ensure_ascii=False, indent=2)}\n\n"
        )
    if frozen_dlgs:
        user_prompt += (
            f"### 本段冻结原声清单（必须 100% 逐字逐标点、按顺序用 `<说话人>（声型，使用英语，对<对象>，口型可见/闭口无唇动）{{原句}}` 准确起音，不得增删改）\n"
            f"{json.dumps(frozen_dlgs, ensure_ascii=False, indent=2)}\n\n"
        )
    user_prompt += f"### 本集剧本原文切片\n{packet['episode_script_slice'] or '（未绑定剧本文件，请按补充指令创作）'}\n"
    if extra_instructions.strip():
        user_prompt += f"\n### 导演补充指令\n{extra_instructions.strip()}\n"

    if on_event is not None:
        llm_res = await stream_llm(
            system_prompt=DIRECTOR_V46_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            role="director",
            on_event=on_event,
            settings=settings,
        )
    else:
        llm_res = await call_llm(
            system_prompt=DIRECTOR_V46_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            role="director",
            settings=settings,
        )

    raw_content = llm_res.get("text", "")
    content, auto_fixes = sanitize_v46_prompt(raw_content, frozen_dlgs)
    if not content:
        raise RuntimeError("导演模型返回了空内容")

    # Validate in a temp/draft file first if protecting an already-passing gold file
    drafts_dir = project_dir / "_workflow" / "drafts"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    draft_path = drafts_dir / f"{norm_id}_draft.txt"
    draft_path.write_text(content + "\n", encoding="utf-8")
    candidate_validation = await asyncio.to_thread(run_hard_validation, draft_path, dlg_path)

    protected_gold = False
    backup_path = None
    if protect_passing_gold and existing_passed and not candidate_validation.get("passed"):
        # Never overwrite a passing gold file with a failing draft!
        protected_gold = True
        saved_target = draft_path
        validation = candidate_validation
    else:
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        backup_path = _backup_prompt_version(project_dir, norm_id, prompt_path)
        prompt_path.write_text(content + "\n", encoding="utf-8")
        saved_target = prompt_path
        validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)

    record_token_event(
        project_dir,
        "ai_generations",
        saved_tokens=packet["risk_routing"]["estimated_saved_tokens"],
        ai_tokens=llm_res.get("tokens") or packet["estimated_input_tokens"],
        detail={"segment_id": norm_id, "provider": llm_res["provider"], "model": llm_res["model"]},
    )

    result_payload = {
        "ok": True,
        "handoff": False,
        "segment_id": norm_id,
        "provider": llm_res["provider"],
        "model": llm_res["model"],
        "tokens_used": llm_res.get("tokens", 0),
        "duration_seconds": llm_res.get("duration_seconds"),
        "prompt_path": str(saved_target),
        "backup_path": backup_path,
        "protected_gold": protected_gold,
        "auto_fixes": auto_fixes,
        "content": content,
        "validation": validation,
        "risk_routing": packet["risk_routing"],
        "packet_file": packet["packet_file"],
    }
    if on_event:
        await on_event({
            "event": "done",
            "segment_id": norm_id,
            "prompt_path": str(saved_target),
            "passed": validation.get("passed"),
            "auto_fixes": auto_fixes,
        })
    return result_payload


def _evaluate_a05_pass(hard_validation: dict[str, Any], review_obj: dict[str, Any]) -> dict[str, Any]:
    """Compute authoritative Gate 2 pass/fail from hard_validation + A05 JSON."""
    scores = review_obj.get("scores") or {}
    below_80_items: list[str] = []
    computed_total = 0
    computed_max = 0
    if isinstance(scores, dict) and scores:
        for item_name, item_val in scores.items():
            if not isinstance(item_val, dict):
                continue
            pts = int(item_val.get("points", 0) or 0)
            mx = int(item_val.get("max", 0) or 0)
            computed_total += pts
            computed_max += mx
            if mx > 0 and pts < mx * 0.8:
                below_80_items.append(f"{item_name}({pts}/{mx})")

    claimed_raw = review_obj.get("total_score")
    claimed_total = int(claimed_raw) if claimed_raw is not None else computed_total
    if computed_max >= 90:
        total_score = min(claimed_total, computed_total)
    else:
        total_score = claimed_total

    hard_checks = review_obj.get("hard_checks") or {}
    failed_hard = [
        k for k, v in hard_checks.items()
        if isinstance(v, dict) and v.get("pass") is False
    ]
    findings = review_obj.get("findings") or []
    p0_findings = [f for f in findings if str((f or {}).get("severity", "")).upper() == "P0"]
    p0_count = max(int(review_obj.get("p0_count", 0) or 0), len(failed_hard), len(p0_findings))

    hard_ok = bool(hard_validation.get("passed"))
    passed = hard_ok and total_score >= 95 and p0_count == 0 and not failed_hard and not below_80_items
    fail_reasons: list[str] = []
    if not hard_ok:
        fail_reasons.append(f"0-Token 硬检未通过（{len(hard_validation.get('errors') or [])} 项错误）")
    if total_score < 95:
        fail_reasons.append(f"A05 总分 {total_score} < 95 分门槛")
    if below_80_items:
        fail_reasons.append(f"单项未达 80% 门槛：{', '.join(below_80_items)}")
    if p0_count > 0 or failed_hard:
        fail_reasons.append(f"存在 {p0_count} 项 P0 阻断项" + (f" ({', '.join(failed_hard)})" if failed_hard else ""))

    return {
        "passed": passed,
        "total_score": total_score,
        "p0_count": p0_count,
        "failed_hard_rules": failed_hard,
        "below_80_items": below_80_items,
        "fail_reasons": fail_reasons,
    }


def _save_a05_review_artifacts(
    project_dir: Path,
    seg_id: str,
    record: dict[str, Any],
) -> tuple[Path, Path]:
    rev_dir = project_dir / "_workflow" / "reviews"
    rev_dir.mkdir(parents=True, exist_ok=True)
    json_path = rev_dir / f"{seg_id}_a05_review.json"
    md_path = rev_dir / f"{seg_id}_A05独立审查.md"

    _atomic_write_json(json_path, record)

    md_lines = [
        f"# {seg_id} · A05 独立导演审查报告（聚焦道具与站位）",
        "",
        f"- 审查时间：{record['reviewed_at']}",
        f"- 结论：**{'通过（已解锁闸门 2，立即推进）' if record['passed'] else '退回（闸门 2 锁定）'}**",
        f"- 总分：**{record['total_score']} / 100** · P0 阻断数：**{record['p0_count']}** · 0-Token 硬检：{'通过' if record['hard_validation']['passed'] else '未通过'}",
        f"- 审查轮次：{record['rounds_run']}（自动返修：{'开启' if record['auto_repair'] else '关闭'}）· 内容指纹：`{record.get('prompt_sha256', '')[:12]}`",
        "",
        "## 审查结论",
        record.get("review", {}).get("summary", ""),
        "",
    ]
    findings = record.get("review", {}).get("findings") or []
    if findings:
        md_lines.append("## 待修问题清单")
        for f in findings:
            md_lines.append(
                f"- **[{f.get('severity', 'P1')}] {f.get('shot', '全段')} ({f.get('rule', '')})**：{f.get('problem', '')} → 建议：{f.get('fix', '')}"
            )
    md_text = "\n".join(md_lines) + "\n"
    md_path.write_text(md_text, encoding="utf-8")

    helper_rev_dir = project_dir / "07_独立审查报告"
    if helper_rev_dir.is_dir():
        (helper_rev_dir / f"{seg_id}_A05独立审查.md").write_text(md_text, encoding="utf-8")

    with _STATE_LOCK:
        state = _load_or_init_state(project_dir)
        reviews_map = dict(state.get("segment_reviews") or {})
        reviews_map[seg_id] = {
            "passed": record["passed"],
            "total_score": record["total_score"],
            "p0_count": record["p0_count"],
            "hard_passed": record["hard_validation"]["passed"],
            "prompt_sha256": record.get("prompt_sha256", ""),
            "reviewed_at": record["reviewed_at"],
            "report_json": str(json_path),
            "report_md": str(md_path),
        }
        approved_list = list(state.get("gate2_approved_segments") or [])
        if record["passed"] and seg_id not in approved_list:
            approved_list.append(seg_id)
        elif not record["passed"] and seg_id in approved_list:
            approved_list.remove(seg_id)
        save_project_state(
            project_dir,
            {"segment_reviews": reviews_map, "gate2_approved_segments": approved_list},
        )
    return json_path, md_path


async def review_segment_a05(
    project_dir: Path,
    seg_id: str,
    auto_repair: bool = False,
    max_rounds: int = 2,
    force: bool = False,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run deduplicated 0-Token hard validation + focused A05 review (>=95, P0=0, optional targeted repair <=2 rounds)."""
    norm_id = seg_id.upper()
    prompt_path, dlg_path = _resolve_or_create_segment_path(project_dir, norm_id)
    if not prompt_path.exists():
        raise FileNotFoundError(f"未找到集段提示词文件: {norm_id}")

    frozen_dlgs = _load_segment_frozen_dialogue(project_dir, norm_id)
    initial_text = prompt_path.read_text(encoding="utf-8")
    initial_sha = _sha256_text(initial_text)
    initial_validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)

    existing_rev_file = project_dir / "_workflow" / "reviews" / f"{norm_id}_a05_review.json"
    if not force and existing_rev_file.exists():
        try:
            existing = json.loads(existing_rev_file.read_text(encoding="utf-8"))
            if existing.get("prompt_sha256") == initial_sha:
                existing_passed = bool(existing.get("passed"))
                hard_matches = bool((existing.get("hard_validation") or {}).get("passed")) == bool(initial_validation["passed"])
                if (existing_passed and initial_validation["passed"]) or (not existing_passed and not auto_repair and hard_matches):
                    cached = dict(existing)
                    cached["deduplicated"] = True
                    cached["tokens_used"] = 0
                    cached["hard_validation"] = initial_validation
                    return cached
        except Exception:
            pass

    prev_tail = ""
    m_seg = re.match(r"^EP(\d+)-S(\d+)$", norm_id)
    if m_seg:
        prev_path = _find_previous_prompt_path(project_dir, int(m_seg.group(1)), int(m_seg.group(2)))
        if prev_path and prev_path.exists():
            prev_tail = "\n".join(prev_path.read_text(encoding="utf-8").splitlines()[-35:])

    capped_repairs = max(0, min(int(max_rounds), 2)) if auto_repair else 0
    max_review_attempts = 1 + capped_repairs
    history: list[dict[str, Any]] = []
    final_validation: dict[str, Any] = initial_validation
    final_review_obj: dict[str, Any] = {}
    final_eval: dict[str, Any] = {}
    reviewed_prompt_sha256 = initial_sha
    total_tokens = 0
    repaired = False
    repair_rounds_done = 0

    for round_idx in range(1, max_review_attempts + 1):
        prompt_text = prompt_path.read_text(encoding="utf-8") if round_idx > 1 else initial_text
        reviewed_prompt_sha256 = _sha256_text(prompt_text) if round_idx > 1 else initial_sha
        validation = (
            await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
            if round_idx > 1
            else initial_validation
        )
        final_validation = validation

        qa_user_prompt = (
            f"请独立审读集段 {norm_id} 的七栏视频提示词（第 {round_idx} 轮，聚焦道具一致性、站位/空间连续性与 P0 阻断）。\n\n"
            f"### 0-Token 机检已核结论（请跳过重复检查格式/词数/时码/原词）\n"
            f"- passed: {validation['passed']}\n"
            f"- errors: {json.dumps(validation['errors'], ensure_ascii=False)}\n"
            f"- notes: {json.dumps(validation['notes'], ensure_ascii=False)}\n\n"
            f"### 上段末态参考（用于核对本段首镜接戏是否跳位/道具突变）\n"
            f"{prev_tail or '（本集首段，无上段）'}\n\n"
            f"### 待审七栏提示词正文\n{prompt_text}\n"
        )
        qa_res = await call_llm(
            system_prompt=A05_REVIEWER_SYSTEM_PROMPT,
            user_prompt=qa_user_prompt,
            role="qa",
            settings=settings,
        )

        total_tokens += qa_res.get("tokens", 0)
        review_obj = _extract_json_object(qa_res["text"])
        ev = _evaluate_a05_pass(validation, review_obj)
        final_review_obj = review_obj
        final_eval = ev
        history.append({
            "round": round_idx,
            "hard_passed": validation["passed"],
            "total_score": ev["total_score"],
            "p0_count": ev["p0_count"],
            "passed": ev["passed"],
            "fail_reasons": ev["fail_reasons"],
        })

        if ev["passed"] or not auto_repair or repair_rounds_done >= capped_repairs:
            break

        repair_user_prompt = (
            f"集段 {norm_id} 在第 {round_idx} 轮 A05 独立审查中未通过（重点修复道具一致性、站位连续性与下方具体镜号问题）。\n"
            f"请只做精准局部返修，冻结其余合格镜头，保持七栏结构从【场景】开头，说话人必须带 `<姓名>` 尖括号，严禁改动原英文对白，直接输出完整返修后的七栏纯文本：\n\n"
            f"### 0-Token 硬检错误\n{json.dumps(validation['errors'], ensure_ascii=False, indent=2)}\n\n"
            f"### A05 审读问题清单（按镜号定向修复）\n{json.dumps(review_obj.get('findings') or [], ensure_ascii=False, indent=2)}\n\n"
            f"### 当前提示词原文\n{prompt_text}\n"
        )
        rep_res = await call_llm(
            system_prompt=DIRECTOR_V46_SYSTEM_PROMPT,
            user_prompt=repair_user_prompt,
            role="director",
            settings=settings,
        )
        repaired_text, _ = sanitize_v46_prompt(rep_res.get("text", ""), frozen_dlgs)
        if repaired_text:
            _backup_prompt_version(project_dir, norm_id, prompt_path)
            prompt_path.write_text(repaired_text + "\n", encoding="utf-8")
            repaired = True
            repair_rounds_done += 1
            total_tokens += rep_res.get("tokens", 0)
        else:
            break

    record = {
        "ok": True,
        "handoff": False,
        "deduplicated": False,
        "segment_id": norm_id,
        "reviewed_at": _now_iso(),
        "prompt_sha256": reviewed_prompt_sha256,
        "passed": final_eval["passed"],
        "total_score": final_eval["total_score"],
        "p0_count": final_eval["p0_count"],
        "failed_hard_rules": final_eval["failed_hard_rules"],
        "below_80_items": final_eval.get("below_80_items", []),
        "fail_reasons": final_eval["fail_reasons"],
        "rounds_run": len(history),
        "repair_rounds": repair_rounds_done,
        "auto_repair": auto_repair,
        "repaired": repaired,
        "tokens_used": total_tokens,
        "history": history,
        "hard_validation": final_validation,
        "review": final_review_obj,
    }
    json_path, md_path = _save_a05_review_artifacts(project_dir, norm_id, record)
    record["report_json"] = str(json_path)
    record["report_md"] = str(md_path)
    record_token_event(project_dir, "a05_reviews", saved_tokens=18000, ai_tokens=total_tokens)
    return record


def get_segment_gate2_status(project_dir: Path, seg_id: str) -> dict[str, Any]:
    """Check if a segment satisfies mandatory Gate 2 approval (hard validation 0 errors + A05 >=95 & P0=0)."""
    norm_id = seg_id.upper()
    rev_file = project_dir / "_workflow" / "reviews" / f"{norm_id}_a05_review.json"
    if rev_file.exists():
        try:
            data = json.loads(rev_file.read_text(encoding="utf-8"))
            passed = bool(data.get("passed"))
            recorded_sha = (data.get("prompt_sha256") or "").strip()
            if passed and recorded_sha:
                prompt_path, _ = _resolve_or_create_segment_path(project_dir, norm_id)
                if prompt_path.exists():
                    current_sha = _sha256_text(prompt_path.read_text(encoding="utf-8"))
                    if current_sha != recorded_sha:
                        return {
                            "segment_id": norm_id,
                            "approved": False,
                            "source": "stale_review",
                            "total_score": data.get("total_score"),
                            "p0_count": data.get("p0_count"),
                            "hard_passed": False,
                            "reason": "提示词在 A05 审查后已被修改，请重新执行 0-Token 硬检与 A05 独立终审",
                        }
            return {
                "segment_id": norm_id,
                "approved": passed,
                "source": "studio_a05_review",
                "total_score": data.get("total_score"),
                "p0_count": data.get("p0_count"),
                "hard_passed": bool((data.get("hard_validation") or {}).get("passed")),
                "reason": "已通过 0-Token 硬检与 A05 独立审查（道具与站位一致，≥95分）" if passed else "；".join(data.get("fail_reasons") or ["A05 审查未通过"]),
            }
        except Exception:
            pass

    for seg in discover_segments(project_dir):
        if seg["segment_id"].upper() == norm_id:
            qa_score = seg.get("qa_score")
            if qa_score is not None and int(qa_score) >= 95:
                return {
                    "segment_id": norm_id,
                    "approved": True,
                    "source": "existing_qa_report",
                    "total_score": int(qa_score),
                    "p0_count": 0,
                    "hard_passed": True,
                    "reason": f"已有线下 A05 质检通过凭据（{qa_score} 分）",
                }
            break

    return {
        "segment_id": norm_id,
        "approved": False,
        "source": "unreviewed",
        "total_score": None,
        "p0_count": None,
        "hard_passed": False,
        "reason": "尚未完成 A05 独立终审（须满足 0-Token 硬检通过 + A05 ≥ 95 分且 P0 = 0）",
    }


async def test_provider_connection(
    target: str,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only / zero-cost connection test for xiaoice | llm | image | external_video_api."""
    cfg = settings or load_settings()

    if target == "xiaoice":
        endpoint = (cfg.get("xiaoice", {}).get("endpoint_url") or XIAOICE_PRIMARY_ENDPOINT).strip()
        auth = await check_xiaoice_auth()
        http_reachable = False
        http_status = None
        http_err = ""
        try:
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
                resp = await client.get(endpoint)
                http_status = resp.status_code
                http_reachable = resp.status_code < 500
        except Exception as exc:
            http_err = str(exc)
        return {
            "target": "xiaoice",
            "ok": auth["status"] == "ready" or http_reachable,
            "endpoint_url": endpoint,
            "http_reachable": http_reachable,
            "http_status": http_status,
            "http_error": http_err,
            "chrome_auth_status": auth["status"],
            "message": auth["message"],
        }

    if target == "llm":
        llm_cfg = cfg.get("llm") or {}
        provider = llm_cfg.get("provider", "antigravity_cli")
        if provider == "antigravity_cli":
            agy = await get_agy_cli_status(force_refresh=True)
            return {
                "target": "llm",
                "provider": provider,
                "ok": bool(agy.get("available")),
                "agy_status": agy,
                "message": agy.get("summary") or "Antigravity CLI 状态已刷新",
            }
        api_key = resolve_effective_api_key("llm", cfg)
        if not api_key:
            return {"target": "llm", "provider": provider, "ok": False, "message": "未配置 API Key"}
        if provider == "openai_compatible":
            base_url = (llm_cfg.get("base_url") or "").strip()
            if not base_url:
                return {"target": "llm", "provider": provider, "ok": False, "message": "未填写 Base URL"}
            try:
                async with httpx.AsyncClient(timeout=6.0, trust_env=False) as client:
                    resp = await client.get(
                        f"{base_url.rstrip('/')}/models",
                        headers={"Authorization": f"Bearer {api_key}"},
                    )
                    ok = resp.status_code < 400
                    return {
                        "target": "llm",
                        "provider": provider,
                        "ok": ok,
                        "http_status": resp.status_code,
                        "message": "OpenAI 兼容接口连接成功" if ok else f"接口返回 HTTP {resp.status_code}",
                    }
            except Exception as exc:
                return {"target": "llm", "provider": provider, "ok": False, "message": f"连接失败: {exc}"}
        try:
            def _ping_gemini() -> str:
                from google import genai
                client = genai.Client(api_key=api_key)
                m_info = client.models.get(model=llm_cfg.get("director_model") or "gemini-2.5-pro")
                return getattr(m_info, "name", llm_cfg.get("director_model") or "gemini-2.5-pro")
            m_name = await asyncio.to_thread(_ping_gemini)
            return {"target": "llm", "provider": "gemini", "ok": True, "model": m_name, "message": f"Gemini 连接成功 ({m_name})"}
        except Exception as exc:
            return {"target": "llm", "provider": "gemini", "ok": False, "message": f"Gemini 连接失败: {exc}"}

    if target == "image":
        img_cfg = cfg.get("image") or {}
        provider = img_cfg.get("provider", "gemini_3")
        if provider == "xiaoice_chrome":
            return {"target": "image", "provider": provider, "ok": True, "message": "小冰文生图浏览器辅助通道就绪"}
        api_key = resolve_effective_api_key("image", cfg)
        if not api_key:
            return {"target": "image", "provider": provider, "ok": False, "message": "未配置图像生成 API Key（可改用小冰文生图回抓或本地上传）"}
        return {"target": "image", "provider": provider, "ok": True, "message": f"图像通道 ({provider}) 密钥已配置"}

    if target == "external_video_api":
        ext = cfg.get("external_video_api") or {}
        endpoint = (ext.get("endpoint_url") or "").strip()
        if not endpoint:
            return {"target": "external_video_api", "ok": False, "message": "未填写自定义外部视频 API 地址"}
        try:
            async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
                resp = await client.head(endpoint)
                return {
                    "target": "external_video_api",
                    "ok": resp.status_code < 500,
                    "http_status": resp.status_code,
                    "message": f"外部视频 API 可达 (HTTP {resp.status_code}，仅探活未提交任务)",
                }
        except Exception as exc:
            return {"target": "external_video_api", "ok": False, "message": f"外部视频 API 不可达: {exc}"}

    raise ValueError(f"未知测试目标: {target}")


FREE_COMPLEX_SYSTEM_PROMPT = """你是 ZXX Drama Studio（赵小惜短剧工作台）的高自由度总导演与多模态提示词架构师。
请结合用户提供的剧本/需求、已上传的资产参考图清单、以及关联文档链接正文，直接产出可直接用于视频/图像生成平台（小冰 Seedance 2.5 / Higgsfield / Liblib / 通用大模型）的高质量可执行提示词。
要求：
1. 锁定所有提供的人物身份、场景空间锚点、道具状态与光线质感（脸部保持自然哑光不发亮，禁摄影器材实体词）。
2. 如果用户上传了多张资产图或关联链接文档，必须在提示词开头明确列出资产绑定与参考依据。
3. 直接输出成品提示词正文，结构清晰，便于一键复制到目标平台或交由自动化 Skill 执行。"""

QUICK_REVIEW_FREE_SYSTEM_PROMPT = """你是 ZXX Drama Studio 的独立复查导演。请对刚生成的提示词对照原始剧本/需求、资产清单与参考链接做深度复查，并只返回一个合法 JSON 对象：
{
  "total_score": 0,
  "p0_count": 0,
  "passed": true,
  "summary": "简明复查总结",
  "strengths": ["亮点1", "亮点2"],
  "suggestions": [
    {"severity": "P0|P1|建议", "target": "具体位置/镜号", "issue": "发现的问题", "suggestion": "可直接执行的改进建议"}
  ]
}"""


async def probe_agy_inference(model: str = "gemini-4-neon-medium") -> dict[str, Any]:
    """Run a tiny real inference probe through `agy` to confirm Gemini 4 reasoning works end-to-end."""
    t0 = time.monotonic()
    res = await _call_antigravity_cli(
        model=model,
        system_prompt="You are a minimal health check responder.",
        user_prompt="Reply with exactly: OK",
        timeout_seconds=45,
    )
    return {
        "ok": True,
        "model": res["model"],
        "provider": res["provider"],
        "reply": res["text"][:120],
        "duration_seconds": round(time.monotonic() - t0, 2),
        "tokens": res.get("tokens", 0),
        "message": f"模型 {res['model']} 真实推理连通正常（耗时 {round(time.monotonic() - t0, 1)}s）",
    }


async def quick_studio_generate_and_review(
    project_dir: Path,
    script_text: str = "",
    segment_id: str = "",
    output_mode: str = "v46_seven_col",
    extra_instructions: str = "",
    asset_images: list[dict[str, Any]] | None = None,
    link_docs: list[dict[str, Any]] | None = None,
    provider_override: str | None = None,
    model_override: str | None = None,
    auto_review: bool = True,
    auto_repair: bool = False,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    """Unified high-freedom Quick Studio run: script + uploaded images + reference links -> prompt + review suggestions."""
    cfg = load_settings()
    if provider_override and provider_override.strip():
        cfg.setdefault("llm", {})["provider"] = provider_override.strip()
    if model_override and model_override.strip():
        cfg.setdefault("llm", {})["director_model"] = model_override.strip()

    state = _load_or_init_state(project_dir)
    proj_name = state.get("name") or project_dir.name

    # Resolve script source: explicit text > bound project script_path
    effective_script = (script_text or "").strip()
    if not effective_script:
        raw_sp = (state.get("script_path") or "").strip()
        if raw_sp and Path(raw_sp).exists():
            effective_script = Path(raw_sp).read_text(encoding="utf-8")[:16000]

    if not effective_script and not extra_instructions.strip() and not (link_docs or []):
        raise ValueError("请先上传/粘贴剧本、添加参考链接文档，或填写创作需求后再生成")

    # Build structured asset image block
    assets_lines: list[str] = []
    for idx, img in enumerate(asset_images or [], start=1):
        name = img.get("asset_name") or img.get("filename") or f"资产图{idx}"
        cat = img.get("category") or "asset"
        dims = f"{img.get('width', '?')}x{img.get('height', '?')}"
        path_str = img.get("path") or ""
        assets_lines.append(f"- 【资产图{idx}】名称：{name}｜分类：{cat}｜尺寸：{dims}｜本地路径：{path_str}")
    assets_block = "\n".join(assets_lines) if assets_lines else "（本次未单独指定资产图片，沿用项目已有资产锚点）"

    # Build structured reference link block
    link_lines: list[str] = []
    for idx, lk in enumerate(link_docs or [], start=1):
        title = lk.get("title") or lk.get("url") or f"参考链接{idx}"
        url = lk.get("url") or ""
        excerpt = (lk.get("content") or lk.get("excerpt") or "")[:3500]
        link_lines.append(f"#### 参考文档 {idx}：{title}\n来源：{url}\n{excerpt}")
    links_block = "\n\n".join(link_lines) if link_lines else "（未附加外部参考链接文档）"

    # Optional 0-Token risk routing
    from backend.services.knowledge_service import analyze_segment_risks

    risk_info = analyze_segment_risks(effective_script + "\n" + extra_instructions)

    user_prompt = (
        f"项目：《{proj_name}》" + (f" · 目标集段：{segment_id.upper()}" if segment_id else "") + "\n\n"
        f"### 一、已上传资产图片清单\n{assets_block}\n\n"
        f"### 二、关联参考链接文档\n{links_block}\n\n"
        f"### 三、0-Token 风险防线路由\n{risk_info['injected_experience_prompt']}\n\n"
        f"### 四、剧本正文 / 创作原稿\n{effective_script[:18000] or '（无正文，按补充需求执行）'}\n"
    )
    if extra_instructions.strip():
        user_prompt += f"\n### 五、用户特别要求与高复杂度约束\n{extra_instructions.strip()}\n"

    sys_prompt = DIRECTOR_V46_SYSTEM_PROMPT if output_mode == "v46_seven_col" else FREE_COMPLEX_SYSTEM_PROMPT

    if on_event:
        await on_event({
            "event": "status",
            "stage": "generating",
            "model": cfg["llm"].get("director_model"),
            "provider": cfg["llm"].get("provider"),
            "message": f"正在调用 {cfg['llm'].get('director_model')} 生成提示词...",
        })

    llm_res = await stream_llm(
        system_prompt=sys_prompt,
        user_prompt=user_prompt,
        role="director",
        on_event=on_event,
        settings=cfg,
    )

    raw_prompt = llm_res.get("text", "")
    auto_fixes: list[str] = []
    if output_mode == "v46_seven_col":
        prompt_text, auto_fixes = sanitize_v46_prompt(raw_prompt)
    else:
        prompt_text = _strip_code_fences(raw_prompt)
    if not prompt_text:
        raise RuntimeError("推理模型返回了空内容")

    # Save output
    runs_dir = project_dir / "_workflow" / "quick_runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    norm_seg = segment_id.strip().upper() if re.match(r"^EP\d+-S\d+$", (segment_id or "").strip(), re.I) else ""
    if norm_seg and output_mode == "v46_seven_col":
        out_path, dlg_path = _resolve_or_create_segment_path(project_dir, norm_seg)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _backup_prompt_version(project_dir, norm_seg, out_path)
        out_path.write_text(prompt_text + "\n", encoding="utf-8")
    else:
        out_path = runs_dir / f"quick_{ts_tag}.txt"
        dlg_path = None
        out_path.write_text(prompt_text + "\n", encoding="utf-8")

    hard_validation = None
    if output_mode == "v46_seven_col":
        hard_validation = await asyncio.to_thread(run_hard_validation, out_path, dlg_path)

    review_result: dict[str, Any] | None = None
    suggestions: list[dict[str, Any]] = []
    if auto_review:
        if on_event:
            await on_event({
                "event": "status",
                "stage": "reviewing",
                "message": "提示词生成完毕，正在自动执行独立复查与改进建议分析...",
            })
        if output_mode == "v46_seven_col":
            qa_user = (
                f"请对刚刚生成的七栏提示词做独立复查，指出道具、站位、剧情逻辑、光影与可执行性问题。\n\n"
                f"### 0-Token 机检结果\npassed: {hard_validation['passed']}\nerrors: {json.dumps(hard_validation['errors'], ensure_ascii=False)}\n\n"
                f"### 待审提示词\n{prompt_text}\n"
            )
            qa_res = await call_llm(
                system_prompt=A05_REVIEWER_SYSTEM_PROMPT,
                user_prompt=qa_user,
                role="qa",
                settings=cfg,
            )
            review_obj = _extract_json_object(qa_res["text"])
            ev = _evaluate_a05_pass(hard_validation, review_obj)
            for err in hard_validation.get("errors") or []:
                suggestions.append({
                    "severity": "P0",
                    "target": "0-Token 硬检",
                    "issue": str(err),
                    "suggestion": "按硬检红线修正格式/时间码/起音标签或禁词",
                })
            for f in review_obj.get("findings") or []:
                suggestions.append({
                    "severity": f.get("severity", "P1"),
                    "target": f.get("shot", "全段"),
                    "issue": f"{f.get('rule', '')} {f.get('problem', '')}".strip(),
                    "suggestion": f.get("fix", ""),
                })
            review_result = {
                "passed": ev["passed"],
                "total_score": ev["total_score"],
                "p0_count": ev["p0_count"],
                "fail_reasons": ev["fail_reasons"],
                "summary": review_obj.get("summary", ""),
                "scores": review_obj.get("scores", {}),
                "suggestions": suggestions,
            }
            if auto_repair and not ev["passed"] and suggestions:
                if on_event:
                    await on_event({
                        "event": "status",
                        "stage": "repairing",
                        "message": "检测到可优化项，正在按复查建议自动返修...",
                    })
                rep_res = await call_llm(
                    system_prompt=DIRECTOR_V46_SYSTEM_PROMPT,
                    user_prompt=(
                        f"请按以下复查建议定向优化当前提示词，保持七栏完整且不改原对白：\n"
                        f"{json.dumps(suggestions, ensure_ascii=False, indent=2)}\n\n"
                        f"### 当前提示词\n{prompt_text}\n"
                    ),
                    role="director",
                    settings=cfg,
                )
                repaired_txt, rep_fixes = sanitize_v46_prompt(rep_res.get("text", ""))
                if repaired_txt:
                    prompt_text = repaired_txt
                    auto_fixes.extend(rep_fixes)
                    out_path.write_text(prompt_text + "\n", encoding="utf-8")
                    hard_validation = await asyncio.to_thread(run_hard_validation, out_path, dlg_path)
                    review_result["repaired"] = True
        else:
            qa_res = await call_llm(
                system_prompt=QUICK_REVIEW_FREE_SYSTEM_PROMPT,
                user_prompt=(
                    f"### 原始需求与剧本\n{effective_script[:6000]}\n{extra_instructions}\n\n"
                    f"### 资产清单\n{assets_block}\n\n"
                    f"### 已生成提示词\n{prompt_text}\n"
                ),
                role="qa",
                settings=cfg,
            )
            review_obj = _extract_json_object(qa_res["text"])
            suggestions = review_obj.get("suggestions") or []
            review_result = {
                "passed": bool(review_obj.get("passed", True)),
                "total_score": int(review_obj.get("total_score", 90) or 90),
                "p0_count": int(review_obj.get("p0_count", 0) or 0),
                "summary": review_obj.get("summary", ""),
                "strengths": review_obj.get("strengths") or [],
                "suggestions": suggestions,
            }

    run_record = {
        "ok": True,
        "run_id": f"quick_{ts_tag}",
        "segment_id": norm_seg or None,
        "output_mode": output_mode,
        "provider": llm_res["provider"],
        "model": llm_res["model"],
        "tokens_used": llm_res.get("tokens", 0),
        "duration_seconds": llm_res.get("duration_seconds"),
        "prompt_path": str(out_path),
        "content": prompt_text,
        "auto_fixes": list(dict.fromkeys(auto_fixes)),
        "hard_validation": hard_validation,
        "review": review_result,
        "suggestions": suggestions,
        "risk_routing": risk_info,
        "asset_count": len(asset_images or []),
        "link_count": len(link_docs or []),
    }
    _atomic_write_json(runs_dir / f"quick_{ts_tag}.json", run_record)
    if on_event:
        await on_event({"event": "done", "run_id": run_record["run_id"], "prompt_path": str(out_path)})
    return run_record
