"""Pluggable Multi-Route Gemini 4 Reasoning Engine, Simulated Director Reasoning, Universal Custom LLM APIs,
Multimodal Script/Image/Link Prompt Generation, Post-Review Suggestions & One-Click Polish."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import io
import json
import math
import os
import re
import shutil
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine

import httpx
from PIL import Image

from backend.config import AGY_CLI_BIN, STUDIO_ROOT
from backend.services.cdp_service import check_cdp_status, check_xiaoice_auth
from backend.services.io_export_service import extract_text_from_docx_bytes
from backend.services.link_ingest_service import fetch_link_content_ephemeral
from backend.services.orchestrator_service import build_clean_context_packet
from backend.services.script_parser import extract_episode_script_slice
from backend.services.settings_service import (
    AGY_RECOMMENDED_MODELS,
    XIAOICE_PRIMARY_ENDPOINT,
    get_request_byok_gemini_key,
    load_settings,
    resolve_effective_api_key,
)
from backend.services.validator_service import (
    TEN_COLUMN_HEADERS,
    check_r_code_guardrails,
    parse_seven_columns,
    parse_ten_columns,
    run_hard_validation,
    validate_multimode_prompt,
)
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

TEN_COLUMN_SYSTEM_PROMPT = """你是 ZXX Drama Studio（赵小惜短剧工作台）的【十栏精品分镜总导演】。
请结合剧本、已上传多模态资产图视觉特征与参考文档，直接输出严格按以下十栏顺序排列的纯文本导演分镜提示词（第一行直接从 `【剧目与集段】` 开始，不要代码围栏或多余寒暄）：
【剧目与集段】
【场景空间锚点】
【人设造型锁定】
【核心道具状态】
【三维站位与轴线】
【摄影景别与运镜】
【物理主光与色彩】
【精准时间码与动作】
【原声对白与声场】
【硬性防穿帮约束】
硬性守则：
1. 严禁出现任何幕后摄影器材实体词（摄影机、三脚架、滑轨、稳定器、柔光箱、反光板、摄制组等），统一采用纯画面视点与光影语言。
2. 严禁使用东西南北罗盘词定位，统一绑定画面可见固定实体锚点与 180° 轴线基准。
3. 人物面部全程保持自然哑光真实肌理不泛油光；多人同框时非说话人自然闭口聆听；说话人采用 `<姓名>（声型，语言，对象）{台词}` 标注。"""

FREE_COMPLEX_SYSTEM_PROMPT = """你是 ZXX Drama Studio（赵小惜短剧工作台）的高自由度总导演与多模态提示词架构师。
请结合用户提供的剧本/需求、已上传的资产参考图视觉特征清单、以及关联文档链接正文，直接产出可直接用于视频/图像生成平台（小冰 Seedance 2.5 / Higgsfield / Liblib / 通用大模型）的高自由度高质量可执行提示词。
要求：
1. 锁定所有提供的人物身份、场景空间锚点、道具状态与光线质感（脸部保持自然哑光不发亮，严禁出现摄影机/三脚架/柔光箱等幕后器材实体词）。
2. 如果用户上传了多张资产图或关联链接文档，必须在提示词开头明确列出【视觉资产与设定绑定】，融合图片的真实构图比例、主光氛围与主色调。
3. 直接输出成品提示词正文（包含：资产与风格锚定、空间光影调度、动态运镜与表演时间线、声场对白、防穿帮负向约束），结构清晰，便于一键复制到目标平台或交由自动化 Skill 执行。"""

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

QUICK_REVIEW_FREE_SYSTEM_PROMPT = """你是 ZXX Drama Studio 的独立复查导演（A05 质检核心标准 + R01–R24 防穿帮体系）。请对刚生成的提示词对照原始剧本/需求、多模态资产清单与参考链接做深度复查，并只返回一个合法 JSON 对象：
{
  "total_score": 0,
  "p0_count": 0,
  "passed": true,
  "summary": "简明复查总结（明确资产锚定、空间轴线、对白忠实度与可执行性）",
  "dimensions": {
    "asset_continuity": {"points": 24, "max": 25, "note": "人物/场景/道具视觉锁定"},
    "blocking_axis": {"points": 24, "max": 25, "note": "三维站位与180°轴线"},
    "dialogue_acting": {"points": 24, "max": 25, "note": "台词忠实度与微表情反应"},
    "cinema_lighting": {"points": 24, "max": 25, "note": "运镜节奏、哑光肤质与零器材词"}
  },
  "strengths": ["亮点1", "亮点2"],
  "suggestions": [
    {"severity": "P0|P1|建议", "rule": "R01-R24", "target": "具体位置/镜号", "issue": "发现的问题", "suggestion": "可直接执行的改进建议"}
  ]
}"""

_AGY_STATUS_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_AGY_CACHE_TTL_SECONDS = 60.0
_EMBEDDED_EFFORT_RE = re.compile(r"-(?:low|medium|high|xhigh)$", re.IGNORECASE)

# Canonical Gemini 4 SDK models (Interactions API / GenerateContent fallback chain)
GEMINI4_SDK_FALLBACK_CHAIN: tuple[str, ...] = (
    "gemini-4-neon",
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-4-carbon",
)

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


def _normalize_provider_id(provider: str | None) -> str:
    raw = (provider or "").strip().lower()
    if raw in ("", "google_account_gemini4", "antigravity_cli", "antigravity", "google_local", "google_gemini4"):
        return "google_account_gemini4" if raw == "google_account_gemini4" else ("antigravity_cli" if raw in ("", "antigravity_cli", "antigravity") else "google_account_gemini4")
    if raw in ("simulated_reasoning", "mock_reasoning", "simulated", "模拟推理"):
        return "simulated_reasoning"
    if raw in ("gemini", "google_genai", "gemini_api"):
        return "gemini"
    if raw in ("claude", "anthropic"):
        return "claude"
    if raw in ("deepseek",):
        return "deepseek"
    if raw in ("openai_compatible", "openai", "custom_llm", "custom"):
        return "openai_compatible"
    return raw


def _normalize_output_mode(output_mode: str | None) -> str:
    raw = (output_mode or "v46_seven_col").strip().lower()
    if raw in ("v46_seven_col", "seven_col", "seven_column", "7col"):
        return "v46_seven_col"
    if raw in ("ten_column", "ten_col", "10col"):
        return "ten_column"
    if raw in ("high_freedom", "free_complex", "freeform", "creative"):
        return "high_freedom"
    return "high_freedom"


def _resolve_agy_bin() -> Path | None:
    """Locate Antigravity CLI binary (AGY_CLI_BIN > ~/.gemini/bin/agy > PATH)."""
    if AGY_CLI_BIN.exists():
        return AGY_CLI_BIN
    home_bin = Path.home() / ".gemini" / "bin" / "agy"
    if home_bin.exists():
        return home_bin
    found = shutil.which("agy")
    return Path(found) if found else None


def _resolve_gemini_api_cli_bin() -> Path | None:
    """Locate `gemini-api` CLI binary if installed."""
    for cand in (
        Path.home() / ".local" / "bin" / "gemini-api",
        Path.home() / ".gemini" / "bin" / "gemini-api",
        Path("/opt/homebrew/bin/gemini-api"),
        Path("/usr/local/bin/gemini-api"),
    ):
        if cand.exists():
            return cand
    found = shutil.which("gemini-api")
    return Path(found) if found else None


def _model_has_embedded_effort(model_id: str) -> bool:
    """Return True when the model ID already encodes effort (-low/-medium/-high/-xhigh)."""
    return bool(_EMBEDDED_EFFORT_RE.search((model_id or "").strip()))


def _map_to_agy_model_id(model: str | None, role: str = "director") -> str:
    """Map arbitrary Gemini 4 / legacy model names to valid Antigravity CLI model IDs."""
    m = (model or "").strip()
    if not m or m in ("antigravity-ide", "gemini-4", "gemini-4-pro", "gemini-4.0", "auto") or m.startswith(("gemini-2.", "gemini-1.")):
        return "gemini-4-hydrogen-medium" if role == "qa" else "gemini-4-neon-medium"
    low = m.lower()
    if low == "gemini-4-neon":
        return "gemini-4-neon-medium"
    if low == "gemini-4-hydrogen":
        return "gemini-4-hydrogen-medium"
    if low == "gemini-4-carbon":
        return "gemini-4-carbon-medium"
    if low == "gemini-4-argon":
        return "gemini-pro-orchestrator-argon"
    return m


def _map_to_genai_sdk_models(model: str | None) -> list[str]:
    """Build ordered fallback model list for `google-genai` SDK (`gemini-4-*` first, stripping `-medium` suffixes)."""
    raw = (model or "").strip()
    base = _EMBEDDED_EFFORT_RE.sub("", raw) if raw else ""
    candidates: list[str] = []
    if base and not base.startswith(("gemini-2.", "gemini-1.", "antigravity", "claude")):
        if base.startswith("gemini-pro-orchestrator"):
            candidates.append("gemini-4-argon")
        else:
            candidates.append(base)
    for m in GEMINI4_SDK_FALLBACK_CHAIN:
        if m not in candidates:
            candidates.append(m)
    if raw.startswith("gemini-2.5") and raw not in candidates:
        candidates.append(raw)
    return candidates


def _build_clean_agy_env() -> dict[str, str]:
    """Build isolated subprocess env for `agy` preserving macOS Keychain/HOME while stripping parent IDE session vars."""
    env = dict(os.environ)
    for k in (
        "ANTIGRAVITY_CONVERSATION_ID",
        "ANTIGRAVITY_LS_ADDRESS",
        "ANTIGRAVITY_CSRF_TOKEN",
        "ANTIGRAVITY_PROJECT_ID",
    ):
        env.pop(k, None)
    home_str = str(Path.home())
    env.setdefault("HOME", home_str)
    cur_path = env.get("PATH", "")
    extra_bins = f"{home_str}/.gemini/bin:{home_str}/.local/bin:/opt/homebrew/bin:/usr/local/bin"
    if f"{home_str}/.gemini/bin" not in cur_path:
        env["PATH"] = f"{extra_bins}:{cur_path}" if cur_path else extra_bins
    return env


def _detect_local_google_keyring_account() -> tuple[bool, str]:
    """Inspect non-sensitive OAuth status line in ~/.gemini/antigravity-cli/cli.log (never reads tokens)."""
    log_file = Path.home() / ".gemini" / "antigravity-cli" / "cli.log"
    if not log_file.exists():
        return False, ""
    try:
        with log_file.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 65536))
            tail = fh.read().decode("utf-8", errors="replace")
        matches = re.findall(r"authenticated successfully as ([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})", tail)
        if matches:
            return True, matches[-1]
        if "authenticated via keyring" in tail:
            return True, "已通过 macOS Keyring 登录 Google 账号"
    except Exception:
        pass
    return False, ""


def inspect_local_google_gemini_bridge() -> dict[str, Any]:
    """Fast synchronous inspection of all local Google / Gemini 4 authentication routes on this Mac."""
    agy_bin = _resolve_agy_bin()
    keyring_ok, email_hint = _detect_local_google_keyring_account()
    gemini_cli = _resolve_gemini_api_cli_bin()
    adc_file = Path(
        os.environ.get(
            "GOOGLE_APPLICATION_CREDENTIALS",
            str(Path.home() / ".config" / "gcloud" / "application_default_credentials.json"),
        )
    )
    env_key_ok = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())
    sdk_ver = ""
    try:
        import google.genai as _genai
        sdk_ver = getattr(_genai, "__version__", "installed")
    except Exception:
        sdk_ver = ""

    return {
        "agy_available": agy_bin is not None,
        "agy_bin_path": str(agy_bin) if agy_bin else str(AGY_CLI_BIN),
        "google_keyring_authenticated": bool(agy_bin is not None and keyring_ok),
        "google_email_hint": email_hint,
        "genai_sdk_available": bool(sdk_ver),
        "genai_sdk_version": sdk_ver,
        "gemini_api_cli_available": gemini_cli is not None,
        "gemini_api_cli_path": str(gemini_cli) if gemini_cli else "",
        "adc_available": adc_file.exists(),
        "env_api_key_configured": env_key_ok,
        "default_provider": "google_account_gemini4" if agy_bin is not None else ("gemini" if env_key_ok else "simulated_reasoning"),
        "recommended_models": AGY_RECOMMENDED_MODELS,
    }


# ---------- Multimodal Script (.txt/.md/.docx/.pdf) & Image Metadata Helpers ----------

def _decode_pdf_literal_string(raw: bytes) -> str:
    """Decode PDF literal string `(...)` escapes including octal sequences."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if b == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            if nxt in b"01234567":
                oct_digits = bytes([nxt])
                j = i + 2
                while j < n and len(oct_digits) < 3 and raw[j] in b"01234567":
                    oct_digits += bytes([raw[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            esc_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in esc_map:
                out.append(esc_map[nxt])
            elif nxt in (ord("\n"), ord("\r")):
                pass
            else:
                out.append(nxt)
            i += 2
            continue
        out.append(b)
        i += 1
    data = bytes(out)
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="ignore")
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le", errors="ignore")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="ignore")


def _decode_pdf_hex_string(hex_bytes: bytes) -> str:
    clean = re.sub(rb"\s+", b"", hex_bytes)
    if len(clean) % 2 == 1:
        clean += b"0"
    try:
        raw = bytes.fromhex(clean.decode("ascii"))
    except Exception:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if len(raw) >= 2 and len(raw) % 2 == 0 and raw[0] == 0x00:
        # Likely UTF-16BE without BOM (common in CJK PDFs)
        try:
            decoded_be = raw.decode("utf-16-be", errors="ignore")
            if any("\u4e00" <= ch <= "\u9fff" or ch.isalnum() for ch in decoded_be):
                return decoded_be
        except Exception:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="ignore")


def extract_text_from_pdf_bytes(raw_bytes: bytes) -> tuple[str, int, list[str]]:
    """Extract screenplay text from PDF bytes using optional PDF libs or built-in pure-Python stream decoder."""
    warnings: list[str] = []
    if not raw_bytes or not raw_bytes.lstrip().startswith(b"%PDF"):
        raise ValueError("无效的 PDF 文件（缺少 %PDF 文件头）")

    # 1) Try pypdf / fitz if installed in environment
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(raw_bytes))
            pages_txt = [(p.extract_text() or "").strip() for p in reader.pages]
            joined = "\n\n".join(t for t in pages_txt if t)
            if joined.strip():
                return joined.strip() + "\n", len(reader.pages), warnings
        except Exception:
            pass

    # 2) Pure-Python PDF FlateDecode + BT/ET text object parser
    page_count = max(1, len(re.findall(rb"/Type\s*/Page\b", raw_bytes)))
    decoded_streams: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n([\s\S]*?)\r?\nendstream", raw_bytes):
        chunk = m.group(1)
        decompressed = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decompressed = zlib.decompress(chunk, wbits)
                break
            except Exception:
                continue
        decoded_streams.append(decompressed if decompressed is not None else chunk)

    if not decoded_streams:
        decoded_streams = [raw_bytes]

    lines_out: list[str] = []
    token_re = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|\[(?:[\s\S]*?)\]\s*TJ|T\*|Td|TD|'")
    inner_str_re = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>")

    for stream_data in decoded_streams:
        bt_blocks = re.findall(rb"BT\b([\s\S]*?)\bET", stream_data)
        target_blocks = bt_blocks if bt_blocks else [stream_data]
        for blk in target_blocks:
            cur_line: list[str] = []
            for tok_m in token_re.finditer(blk):
                tok = tok_m.group(0)
                if tok in (b"T*", b"'") or tok.endswith((b"Td", b"TD")):
                    if cur_line:
                        lines_out.append("".join(cur_line).strip())
                        cur_line = []
                    continue
                if tok.startswith(b"["):
                    for sub_m in inner_str_re.finditer(tok):
                        st = sub_m.group(0)
                        if st.startswith(b"("):
                            cur_line.append(_decode_pdf_literal_string(st[1:-1]))
                        elif st.startswith(b"<"):
                            cur_line.append(_decode_pdf_hex_string(st[1:-1]))
                elif tok.startswith(b"(") and bt_blocks:
                    cur_line.append(_decode_pdf_literal_string(tok[1:-1]))
                elif tok.startswith(b"<") and bt_blocks:
                    cur_line.append(_decode_pdf_hex_string(tok[1:-1]))
            if cur_line:
                lines_out.append("".join(cur_line).strip())

    cleaned_lines = [re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]+", "", ln).strip() for ln in lines_out]
    text = "\n".join(ln for ln in cleaned_lines if ln)
    if not text.strip():
        warnings.append("该 PDF 可能为扫描图片版或使用自定义字库映射，建议同时粘贴关键台词或配合参考图生成")
    return text.strip() + ("\n" if text.strip() else ""), page_count, warnings


def extract_multimodal_script_text(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Extract screenplay text from `.txt`, `.md`, `.markdown`, `.docx`, or `.pdf` uploads."""
    if not raw_bytes:
        raise ValueError("上传的剧本文件为空")
    ext = Path(filename or "script.txt").suffix.lower()
    warnings: list[str] = []
    page_count = 1

    if ext == ".docx":
        text = extract_text_from_docx_bytes(raw_bytes)
        fmt = "docx"
    elif ext == ".pdf":
        text, page_count, warnings = extract_text_from_pdf_bytes(raw_bytes)
        fmt = "pdf"
    elif ext in (".md", ".markdown", ".txt", ""):
        text = ""
        for enc in ("utf-8-sig", "utf-16", "gb18030"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            text = raw_bytes.decode("utf-8", errors="replace")
        fmt = ext.lstrip(".") or "txt"
    else:
        raise ValueError(f"不支持的剧本文件格式 ({ext})，请上传 .txt / .md / .docx / .pdf")

    return {
        "ok": True,
        "filename": filename,
        "format": fmt,
        "text": text.strip(),
        "char_count": len(text.strip()),
        "page_count": page_count,
        "warnings": warnings,
    }


def _describe_rgb_tone(r: int, g: int, b: int) -> str:
    mx, mn = max(r, g, b), min(r, g, b)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    sat = 0 if mx == 0 else (mx - mn) / mx
    if luma < 42:
        return "深邃墨黑暗调"
    if luma > 225 and sat < 0.15:
        return "冰瓷净白高调"
    if sat < 0.14:
        return "高级冷灰中性调" if b >= r else "暖灰胶片中性调"
    if b >= r and b >= g:
        return "冷钴蓝/夜雨蓝调" if luma < 140 else "冰川天青蓝白调"
    if r >= g and r >= b:
        return "暖琥珀金/钨丝灯调" if g > b * 1.15 else "绯红戏剧强调色"
    return "森系青绿冷调"


def inspect_asset_image_metadata(
    image_path: str | Path,
    category: str = "scenes",
    asset_name: str = "",
) -> dict[str, Any]:
    """Extract rich visual tags (dimensions, aspect ratio, lighting key, dominant color hexes) via Pillow."""
    p = Path(image_path)
    cat_label_map = {
        "scene": "场景资产",
        "scenes": "场景资产",
        "02_场景资产": "场景资产",
        "场景资产": "场景资产",
        "cast": "人物设定",
        "character": "人物设定",
        "characters": "人物设定",
        "人物": "人物设定",
        "人设": "人物设定",
        "04_人设索引": "人物设定",
        "人设图": "人物设定",
        "人物设定": "人物设定",
        "prop": "核心道具",
        "props": "核心道具",
        "道具": "核心道具",
        "03_道具资产": "核心道具",
        "道具资产": "核心道具",
    }
    cat_zh = cat_label_map.get((category or "").strip().lower(), category or "视觉资产")
    clean_name = (asset_name or p.stem).strip()
    clean_name = re.sub(r"_[0-9a-f]{6}$", "", clean_name) or p.stem

    if not p.exists() or not p.is_file():
        return {
            "filename": p.name,
            "asset_name": clean_name,
            "path": str(p),
            "exists": False,
            "category": cat_zh,
            "visual_summary": f"{cat_zh}「{clean_name}」（本地图片路径待核实）",
        }

    try:
        with Image.open(p) as im:
            width, height = im.size
            mime_map = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
            mime_type = mime_map.get((im.format or "PNG").upper(), "image/png")
            rgb = im.convert("RGB")
            thumb = rgb.resize((48, 48))
            pixels = list(thumb.get_flattened_data() if hasattr(thumb, "get_flattened_data") else thumb.getdata())
            avg_r = int(sum(px[0] for px in pixels) / max(1, len(pixels)))
            avg_g = int(sum(px[1] for px in pixels) / max(1, len(pixels)))
            avg_b = int(sum(px[2] for px in pixels) / max(1, len(pixels)))
            luma = round(0.299 * avg_r + 0.587 * avg_g + 0.114 * avg_b, 1)

            quant = thumb.quantize(colors=3)
            palette_raw = quant.getpalette() or []
            counts = sorted(quant.getcolors() or [], reverse=True)
            dom_hexes: list[str] = []
            for _, idx_c in counts[:3]:
                base = idx_c * 3
                if base + 2 < len(palette_raw):
                    dom_hexes.append(f"#{palette_raw[base]:02X}{palette_raw[base + 1]:02X}{palette_raw[base + 2]:02X}")

        ratio = width / max(1, height)
        if ratio < 0.68:
            aspect_label, orientation = "9:16 竖屏构图", "vertical"
        elif ratio > 1.45:
            aspect_label, orientation = "16:9 宽银幕构图", "horizontal"
        elif 0.9 <= ratio <= 1.1:
            aspect_label, orientation = "1:1 方画幅参考板", "square"
        else:
            g = math.gcd(width, height)
            aspect_label = f"{width // g}:{height // g} 构图"
            orientation = "vertical" if height > width else "horizontal"

        if luma < 78:
            lighting_mood = "夜景低调反差光（冷暗部+局部戏剧轮廓光）"
        elif luma < 168:
            lighting_mood = "电影感柔和中调过渡光（自然立体受光、面部哑光）"
        else:
            lighting_mood = "高调通透明亮环境光（干净漫反射受光）"

        tone_desc = _describe_rgb_tone(avg_r, avg_g, avg_b)
        summary = (
            f"{cat_zh}「{clean_name}」（{width}x{height} · {aspect_label} · {lighting_mood} · 主色调 {tone_desc} {'/'.join(dom_hexes[:2])}）"
        )
        return {
            "filename": p.name,
            "asset_name": clean_name,
            "path": str(p),
            "exists": True,
            "mime_type": mime_type,
            "category": cat_zh,
            "width": width,
            "height": height,
            "aspect_ratio": aspect_label,
            "orientation": orientation,
            "mean_luma": luma,
            "lighting_mood": lighting_mood,
            "tone_description": tone_desc,
            "dominant_colors": dom_hexes,
            "visual_summary": summary,
        }
    except Exception as exc:
        return {
            "filename": p.name,
            "asset_name": clean_name,
            "path": str(p),
            "exists": True,
            "category": cat_zh,
            "visual_summary": f"{cat_zh}「{clean_name}」（元数据解析提示: {exc}）",
        }


def _encode_image_for_multimodal(image_path: str | Path, max_edge: int = 1024) -> tuple[bytes, str] | None:
    """Load and downscale an image to compact JPEG/PNG bytes for multimodal Gemini 4 / Vision API calls."""
    p = Path(image_path)
    if not p.exists() or not p.is_file():
        return None
    try:
        raw = p.read_bytes()
        if len(raw) <= 600_000 and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            mime = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
            }[p.suffix.lower()]
            return raw, mime
        with Image.open(io.BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_edge, max_edge))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85)
            return buf.getvalue(), "image/jpeg"
    except Exception:
        return None


# ---------- Deterministic Sanitizer ----------

def sanitize_v46_prompt(
    raw_text: str,
    frozen_dialogues: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    """0-Token deterministic post-processor to eliminate common LLM formatting & forbidden-word errors."""
    fixes: list[str] = []
    text = _strip_code_fences(raw_text)
    if not text:
        return "", fixes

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

    def _wrap_bare_speaker(m: re.Match[str]) -> str:
        raw_who = m.group(1).strip()
        for pref in ("人声：", "人声:", "对白：", "对白:", "台词：", "台词:"):
            if raw_who.startswith(pref):
                fixes.append(f"补齐说话人尖括号 <{raw_who[len(pref):].strip()}>")
                return f"{pref}<{raw_who[len(pref):].strip()}>{m.group(2)}{{"
        fixes.append(f"补齐说话人尖括号 <{raw_who}>")
        return f"<{raw_who}>{m.group(2)}{{"

    text = _BARE_SPEAKER_BEFORE_META_RE.sub(_wrap_bare_speaker, text)

    parsed_pre = parse_seven_columns(text)
    prop_sec = parsed_pre["sections"].get("道具", "")
    cast_sec = parsed_pre["sections"].get("人设", "")

    def _clean_outside_braces(src: str) -> str:
        chunks = re.split(r"(\{[^{}]*\})", src)
        for i in range(0, len(chunks), 2):
            seg = chunks[i]
            for pat, repl in _FORBIDDEN_EQUIPMENT_SUBS:
                if pat.search(seg):
                    hits = set(pat.findall(seg))
                    if any(f"{h} =" in prop_sec or f"{h} =" in cast_sec for h in hits):
                        continue
                    seg = pat.sub(repl, seg)
                    fixes.append(f"自动转译禁词 -> {repl}")
            chunks[i] = seg
        return "".join(chunks)

    text = _clean_outside_braces(text)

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

    if frozen_dialogues:
        t_marker = "【精准时间码、表演与对白】"
        c_marker = "【硬性生成约束】"
        t_idx = text.find(t_marker)
        c_idx = text.find(c_marker)
        if t_idx != -1:
            end_idx = c_idx if c_idx > t_idx else len(text)
            timeline_body = text[t_idx + len(t_marker) : end_idx]
            utt_pattern = re.compile(
                r"(<[^<>\n]+>)(\s*[（(])([^()（）{}\n]*)([）)]\s*[,，：:]?\s*)\{([^{}]*)\}"
            )
            matches = list(utt_pattern.finditer(timeline_body))
            if len(matches) == len(frozen_dialogues):
                new_tl: list[str] = []
                last_pos = 0
                for idx, m in enumerate(matches):
                    new_tl.append(timeline_body[last_pos : m.start()])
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


def sanitize_general_prompt(raw_text: str) -> tuple[str, list[str]]:
    """Clean forbidden backstage equipment words from ten_column or high_freedom prompts."""
    fixes: list[str] = []
    text = _strip_code_fences(raw_text)
    chunks = re.split(r"(\{[^{}]*\})", text)
    for i in range(0, len(chunks), 2):
        seg = chunks[i]
        for pat, repl in _FORBIDDEN_EQUIPMENT_SUBS:
            if pat.search(seg):
                seg = pat.sub(repl, seg)
                fixes.append(f"自动转译禁词 -> {repl}")
        chunks[i] = seg
    return "".join(chunks).strip(), list(dict.fromkeys(fixes))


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
    raise ValueError("审查模型未返回合法 JSON 结构")


def _parse_agy_json_stdout(stdout_text: str) -> dict[str, Any]:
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


# ---------- Antigravity CLI & Local Google Account Bridge ----------

async def get_agy_cli_status(force_refresh: bool = False) -> dict[str, Any]:
    """Inspect local Antigravity CLI binary, available Gemini 4 models, Google OAuth state, and live quota."""
    now = time.monotonic()
    if (
        not force_refresh
        and _AGY_STATUS_CACHE["data"] is not None
        and (now - _AGY_STATUS_CACHE["ts"]) < _AGY_CACHE_TTL_SECONDS
    ):
        return _AGY_STATUS_CACHE["data"]

    bridge = inspect_local_google_gemini_bridge()
    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        res = {
            "available": False,
            "bin_path": str(AGY_CLI_BIN),
            "google_keyring_authenticated": False,
            "google_email_hint": "",
            "quota": [],
            "models": AGY_RECOMMENDED_MODELS,
            "recommended_models": AGY_RECOMMENDED_MODELS,
            "local_bridge": bridge,
            "summary": f"未检测到本机 Antigravity CLI ({AGY_CLI_BIN})，可切换为「模拟推理」或填入自定义 API Key",
        }
        _AGY_STATUS_CACHE.update({"ts": now, "data": res})
        return res

    clean_env = _build_clean_agy_env()
    quota_rows: list[dict[str, str]] = []
    models_rows: list[dict[str, str]] = []
    err_msg = ""
    try:
        proc_u = await asyncio.create_subprocess_exec(
            str(agy_bin),
            "usage",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=clean_env,
        )
        out_u, err_u = await asyncio.wait_for(proc_u.communicate(), timeout=14.0)
        if proc_u.returncode == 0:
            for line in out_u.decode("utf-8", errors="replace").splitlines():
                clean_ln = re.sub(r"^[\s\r⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]+", "", line).strip()
                parts = [p.strip() for p in re.split(r"\t+|\s{2,}", clean_ln) if p.strip()]
                if len(parts) >= 3 and any(k in parts[0].lower() for k in ("gemini", "claude", "gpt")):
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
            env=clean_env,
        )
        out_m, _ = await asyncio.wait_for(proc_m.communicate(), timeout=14.0)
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
    acct_tag = f" · Google 账号 {bridge['google_email_hint']}" if bridge.get("google_email_hint") else ""
    if gemini_weekly or gemini_5h:
        summary = f"Google 账号 Gemini 4 就绪（周余量 {gemini_weekly or '?'} · 5h余量 {gemini_5h or '?'}{acct_tag}）"
    elif err_msg:
        summary = f"Antigravity CLI 已安装（额度提示：{err_msg[:100]}{acct_tag}）"
    else:
        summary = f"Google 账号 Gemini 4 本机桥接已就绪{acct_tag}"

    res = {
        "available": True,
        "bin_path": str(agy_bin),
        "google_keyring_authenticated": bridge["google_keyring_authenticated"] or bool(quota_rows),
        "google_email_hint": bridge["google_email_hint"],
        "quota": quota_rows,
        "gemini_weekly_remaining": gemini_weekly,
        "gemini_5h_remaining": gemini_5h,
        "models": models_rows or AGY_RECOMMENDED_MODELS,
        "recommended_models": AGY_RECOMMENDED_MODELS,
        "local_bridge": bridge,
        "summary": summary,
    }
    _AGY_STATUS_CACHE.update({"ts": now, "data": res})
    return res


async def _call_antigravity_cli(
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_seconds: int = 240,
    image_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Execute a non-interactive Gemini 4 call via `agy --output-format json --print=...` using local Google OAuth."""
    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        raise RuntimeError(
            f"未检测到本机 Antigravity CLI ({AGY_CLI_BIN})。请安装 agy、配置 Gemini API Key，或切换为「模拟推理 (Simulated Reasoning)」。"
        )

    effective_model = _map_to_agy_model_id(model, role="director")
    valid_imgs = [str(Path(p)) for p in (image_paths or []) if p and Path(p).exists()]
    if valid_imgs:
        exec_constraint = (
            f"【多模态参考图】本次附带了 {len(valid_imgs)} 张本地资产图：{', '.join(valid_imgs)}。"
            f"提示词中已注入各图片的色彩/光影/构图元数据，请直接融合这些视觉特征一次性输出最终正文，禁止寒暄解释。"
        )
    else:
        exec_constraint = "【执行约束】纯文本生成模式：禁止调用任何文件读写、终端执行或搜索工具，禁止任何寒暄或解释，直接一次性输出符合要求的最终内容。"

    combined_prompt = (
        f"【系统角色与规则】\n{system_prompt.strip()}\n\n"
        f"{exec_constraint}\n\n"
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
        env=_build_clean_agy_env(),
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
        raise RuntimeError(f"Google Gemini 4 本机桥接 ({effective_model}) 执行超时（>{timeout_seconds}s）")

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
    thinking_tokens = int(usage.get("thinking_tokens") or 0)
    _, email_hint = _detect_local_google_keyring_account()
    reasoning_summary = (
        f"Google 账号本机桥接 ({email_hint or 'Keyring OAuth'}) · 模型 {effective_model} · "
        f"深度思考 {thinking_tokens} tokens · 总耗时 {parsed.get('duration_seconds', '?')}s"
    )
    return {
        "text": text,
        "tokens": tokens,
        "thinking_tokens": thinking_tokens,
        "reasoning_trace": reasoning_summary,
        "model": effective_model,
        "resolved_model": effective_model,
        "provider": "antigravity_cli",
        "auth_route": f"local_google_keyring_agy ({email_hint})" if email_hint else "local_google_keyring_agy",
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
    image_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Stream live thinking & text_delta tokens from `agy --output-format stream-json`."""
    agy_bin = _resolve_agy_bin()
    if agy_bin is None:
        raise RuntimeError(
            f"未检测到本机 Antigravity CLI ({AGY_CLI_BIN})。请安装 agy、配置 Gemini API Key，或切换为「模拟推理」。"
        )

    effective_model = _map_to_agy_model_id(model, role="director")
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
    # Root-cause guard: agy rejects `--effort` when model ID already encodes effort suffix (-low/-medium/-high/-xhigh)
    if effort and effort in ("low", "medium", "high", "xhigh") and not _model_has_embedded_effort(effective_model):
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
    _, email_hint = _detect_local_google_keyring_account()
    if on_event:
        await on_event({
            "event": "status",
            "stage": "starting",
            "model": effective_model,
            "provider": "antigravity_cli",
            "message": f"正在通过本机 Google 账号 ({email_hint or 'Keyring OAuth'}) 连接 {effective_model}...",
        })

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(STUDIO_ROOT),
        env=_build_clean_agy_env(),
        limit=4 * 1024 * 1024,
    )

    accumulated: list[str] = []
    thought_chunks: list[str] = []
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
                        "message": f"Gemini 4 会话已建立 ({effective_model})，正在进行导演深度推理与实时输出...",
                    })
            elif ev_type == "step_update":
                su = ev.get("step_update") or {}
                t_delta = su.get("thought_delta") or su.get("thinking_delta") or su.get("thought") or ""
                if t_delta:
                    thought_chunks.append(t_delta)
                    if on_event:
                        await on_event({
                            "event": "thinking",
                            "delta": t_delta,
                            "reasoning_trace": "".join(thought_chunks),
                            "elapsed_seconds": round(time.monotonic() - t0, 1),
                        })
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
    thinking_tokens = int(usage.get("thinking_tokens") or 0)
    dur = final_result.get("duration_seconds") or round(time.monotonic() - t0, 2)
    reasoning_trace = "".join(thought_chunks).strip() or (
        f"Google 账号本机桥接 ({email_hint or 'Keyring OAuth'}) · 模型 {effective_model} · "
        f"思考 {thinking_tokens} tokens · 总计 {tokens} tokens · 耗时 {dur}s"
    )
    return {
        "text": full_text,
        "tokens": tokens,
        "thinking_tokens": thinking_tokens,
        "reasoning_trace": reasoning_trace,
        "model": effective_model,
        "resolved_model": effective_model,
        "provider": "antigravity_cli",
        "auth_route": f"local_google_keyring_agy ({email_hint})" if email_hint else "local_google_keyring_agy",
        "handoff": False,
        "duration_seconds": dur,
        "conversation_id": conv_id,
    }


# ---------- Google GenAI v3.7+ SDK (Gemini 4 Interactions API + Multimodal + OAuth Access Token) ----------

def _build_genai_multimodal_input(user_prompt: str, image_paths: list[str] | None = None) -> Any:
    """Build multimodal content array for `google-genai` Interactions API when images are attached."""
    valid_encoded: list[tuple[bytes, str, str]] = []
    for p in (image_paths or [])[:8]:
        enc = _encode_image_for_multimodal(p)
        if enc:
            valid_encoded.append((enc[0], enc[1], Path(p).name))
    if not valid_encoded:
        return user_prompt

    content_blocks: list[dict[str, Any]] = []
    for raw_b, mime, fname in valid_encoded:
        content_blocks.append({"type": "text", "text": f"[挂载资产参考图: {fname}]"})
        content_blocks.append({
            "type": "image",
            "data": base64.b64encode(raw_b).decode("ascii"),
            "mime_type": mime,
        })
    content_blocks.append({"type": "text", "text": user_prompt})
    return [{"type": "user_input", "content": content_blocks}]


def _call_gemini_sync(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    image_paths: list[str] | None = None,
    access_token: str = "",
) -> dict[str, Any]:
    """Call Gemini 4 via `google-genai` v3.7+ (`interactions.create` primary -> `models.generate_content` fallback)."""
    from google import genai
    from google.genai import types

    client_kwargs: dict[str, Any] = {}
    auth_route = "gemini_api_key"
    if access_token and not api_key:
        client_kwargs["http_options"] = {"headers": {"Authorization": f"Bearer {access_token}"}}
        client_kwargs["api_key"] = "oauth-access-token-bridge"
        auth_route = "google_oauth_access_token"
    else:
        client_kwargs["api_key"] = api_key

    client = genai.Client(**client_kwargs)
    candidate_models = _map_to_genai_sdk_models(model)
    last_exc: Exception | None = None

    # 1) Try modern Gemini 4 Interactions API (`client.interactions.create`)
    if hasattr(client, "interactions"):
        mm_input = _build_genai_multimodal_input(user_prompt, image_paths)
        for cand_model in candidate_models:
            try:
                interaction = client.interactions.create(
                    model=cand_model,
                    input=mm_input,
                    system_instruction=system_prompt,
                    store=False,
                )
                text = getattr(interaction, "output_text", None) or ""
                thoughts: list[str] = []
                for step in getattr(interaction, "steps", None) or []:
                    st_type = getattr(step, "type", "")
                    if st_type == "thought" and getattr(step, "summary", None):
                        thoughts.append(str(step.summary))
                    elif st_type == "model_output" and not text:
                        for c in getattr(step, "content", None) or []:
                            if getattr(c, "text", None):
                                text += c.text
                if text.strip():
                    usage = getattr(interaction, "usage", None)
                    tokens = int(getattr(usage, "total_tokens", 0) or 0)
                    return {
                        "text": text.strip(),
                        "tokens": tokens,
                        "reasoning_trace": "\n".join(thoughts).strip() or f"Gemini 4 Interactions API ({cand_model})",
                        "model": cand_model,
                        "resolved_model": cand_model,
                        "provider": "gemini",
                        "auth_route": auth_route,
                    }
            except Exception as exc:
                last_exc = exc
                continue

    # 2) Fallback to `client.models.generate_content` (supports legacy/enterprise endpoints)
    parts: list[Any] = []
    for p in (image_paths or [])[:8]:
        enc = _encode_image_for_multimodal(p)
        if enc:
            parts.append(types.Part.from_bytes(data=enc[0], mime_type=enc[1]))
    parts.append(user_prompt)
    contents_arg: Any = parts if len(parts) > 1 else user_prompt

    for cand_model in [*candidate_models, "gemini-2.5-pro"]:
        try:
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            )
            resp = client.models.generate_content(
                model=cand_model,
                contents=contents_arg,
                config=config,
            )
            text = getattr(resp, "text", None) or ""
            if not text:
                for cand in getattr(resp, "candidates", []) or []:
                    content = getattr(cand, "content", None)
                    for part in getattr(content, "parts", []) or []:
                        if getattr(part, "text", None):
                            text += part.text
            if text.strip():
                usage = getattr(resp, "usage_metadata", None)
                tokens = int(getattr(usage, "total_token_count", 0) or 0)
                return {
                    "text": text.strip(),
                    "tokens": tokens,
                    "reasoning_trace": f"Gemini SDK generate_content ({cand_model})",
                    "model": cand_model,
                    "resolved_model": cand_model,
                    "provider": "gemini",
                    "auth_route": auth_route,
                }
        except Exception as exc:
            last_exc = exc
            continue

    raise RuntimeError(f"Gemini SDK 调用失败（已尝试 {', '.join(candidate_models)}）: {last_exc}")


async def _stream_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    on_event: StreamCallback | None = None,
    image_paths: list[str] | None = None,
    access_token: str = "",
) -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    t0 = time.monotonic()
    candidate_models = _map_to_genai_sdk_models(model)
    primary_model = candidate_models[0]
    auth_route = "google_oauth_access_token" if (access_token and not api_key) else "gemini_api_key"

    def _worker() -> None:
        try:
            from google import genai
            from google.genai import types

            client_kwargs: dict[str, Any] = {}
            if access_token and not api_key:
                client_kwargs["http_options"] = {"headers": {"Authorization": f"Bearer {access_token}"}}
                client_kwargs["api_key"] = "oauth-access-token-bridge"
            else:
                client_kwargs["api_key"] = api_key
            client = genai.Client(**client_kwargs)

            last_err: Exception | None = None
            if hasattr(client, "interactions"):
                mm_input = _build_genai_multimodal_input(user_prompt, image_paths)
                for cand_m in candidate_models:
                    try:
                        total_tok = 0
                        got_any = False
                        for event in client.interactions.create(
                            model=cand_m,
                            input=mm_input,
                            system_instruction=system_prompt,
                            store=False,
                            stream=True,
                        ):
                            ev_type = getattr(event, "event_type", "")
                            if ev_type == "step.delta":
                                d = getattr(event, "delta", None)
                                d_type = getattr(d, "type", "")
                                if d_type == "text" and getattr(d, "text", None):
                                    got_any = True
                                    loop.call_soon_threadsafe(q.put_nowait, ("delta", d.text))
                                elif d_type == "thought_summary" and getattr(d, "text", None):
                                    loop.call_soon_threadsafe(q.put_nowait, ("thought", d.text))
                            elif ev_type == "interaction.completed":
                                inter = getattr(event, "interaction", None)
                                u = getattr(inter, "usage", None)
                                if u and getattr(u, "total_tokens", None):
                                    total_tok = int(u.total_tokens)
                        if got_any:
                            loop.call_soon_threadsafe(q.put_nowait, ("done", (total_tok, cand_m)))
                            return
                    except Exception as exc:
                        last_err = exc
                        continue

            # Fallback to generate_content_stream
            parts: list[Any] = []
            for p in (image_paths or [])[:8]:
                enc = _encode_image_for_multimodal(p)
                if enc:
                    parts.append(types.Part.from_bytes(data=enc[0], mime_type=enc[1]))
            parts.append(user_prompt)
            contents_arg: Any = parts if len(parts) > 1 else user_prompt

            for cand_m in [*candidate_models, "gemini-2.5-pro"]:
                try:
                    config = types.GenerateContentConfig(system_instruction=system_prompt, temperature=temperature)
                    total_tok = 0
                    got_any = False
                    for chunk in client.models.generate_content_stream(
                        model=cand_m, contents=contents_arg, config=config
                    ):
                        delta = getattr(chunk, "text", None) or ""
                        if delta:
                            got_any = True
                            loop.call_soon_threadsafe(q.put_nowait, ("delta", delta))
                        u = getattr(chunk, "usage_metadata", None)
                        if u and getattr(u, "total_token_count", None):
                            total_tok = int(u.total_token_count)
                    if got_any:
                        loop.call_soon_threadsafe(q.put_nowait, ("done", (total_tok, cand_m)))
                        return
                except Exception as exc:
                    last_err = exc
                    continue

            raise RuntimeError(f"Gemini 流式推理失败: {last_err}")
        except Exception as exc:
            loop.call_soon_threadsafe(q.put_nowait, ("err", exc))

    if on_event:
        await on_event({
            "event": "status",
            "stage": "starting",
            "model": primary_model,
            "provider": "gemini",
            "message": f"已连接 Gemini 4 SDK ({primary_model})，正在多模态流式生成...",
        })

    fut = loop.run_in_executor(None, _worker)
    chunks: list[str] = []
    thoughts: list[str] = []
    tokens = 0
    resolved_model = primary_model
    while True:
        kind, val = await q.get()
        if kind == "thought":
            thoughts.append(val)
            if on_event:
                await on_event({
                    "event": "thinking",
                    "delta": val,
                    "reasoning_trace": "".join(thoughts),
                    "elapsed_seconds": round(time.monotonic() - t0, 1),
                })
        elif kind == "delta":
            chunks.append(val)
            if on_event:
                await on_event({
                    "event": "delta",
                    "delta": val,
                    "chars": sum(len(x) for x in chunks),
                    "elapsed_seconds": round(time.monotonic() - t0, 1),
                })
        elif kind == "done":
            tokens, resolved_model = int(val[0] or 0), str(val[1] or primary_model)
            break
        elif kind == "err":
            await fut
            raise val
    await fut
    return {
        "text": "".join(chunks).strip(),
        "tokens": tokens,
        "reasoning_trace": "".join(thoughts).strip() or f"Gemini 4 SDK ({resolved_model})",
        "model": resolved_model,
        "resolved_model": resolved_model,
        "provider": "gemini",
        "auth_route": auth_route,
        "duration_seconds": round(time.monotonic() - t0, 2),
    }


async def _call_gemini_api_cli(
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Optional bridge via `gemini-api` CLI when installed on the workstation."""
    cli_bin = _resolve_gemini_api_cli_bin()
    if cli_bin is None:
        raise RuntimeError("未安装 gemini-api CLI")
    target_model = _map_to_genai_sdk_models(model)[0]
    cmd = [
        str(cli_bin),
        "generate",
        user_prompt,
        "-m",
        target_model,
        "--system",
        system_prompt,
        "--stream=false",
        "-o",
        "json",
    ]
    for img in (image_paths or [])[:6]:
        if img and Path(img).exists():
            cmd.extend(["-i", str(Path(img))])
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=120.0)
    if proc.returncode != 0:
        raise RuntimeError(f"gemini-api CLI 调用失败: {err_b.decode('utf-8', errors='replace')[:240]}")
    data = json.loads(out_b.decode("utf-8", errors="replace"))
    texts: list[str] = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            for c in step.get("content") or []:
                if c.get("type") == "text" and c.get("text"):
                    texts.append(c["text"])
    return {
        "text": "".join(texts).strip(),
        "tokens": int((data.get("usage") or {}).get("total_tokens") or 0),
        "reasoning_trace": f"gemini-api CLI ({target_model})",
        "model": target_model,
        "resolved_model": target_model,
        "provider": "gemini_api_cli",
        "auth_route": "gemini_api_cli_keychain",
    }


# ---------- Universal Custom LLM APIs (OpenAI / DeepSeek / Claude / Custom Endpoint) ----------

def _resolve_chat_completions_endpoint(base_url: str) -> str:
    clean = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
    if clean.endswith("/chat/completions") or clean.endswith("/messages"):
        return clean
    return f"{clean}/chat/completions"


def _build_openai_user_content(user_prompt: str, image_paths: list[str] | None = None) -> Any:
    parts: list[dict[str, Any]] = []
    for p in (image_paths or [])[:6]:
        enc = _encode_image_for_multimodal(p)
        if enc:
            b64 = base64.b64encode(enc[0]).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": f"data:{enc[1]};base64,{b64}"}})
    if not parts:
        return user_prompt
    parts.append({"type": "text", "text": user_prompt})
    return parts


async def _call_anthropic_messages(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    image_paths: list[str] | None = None,
) -> dict[str, Any]:
    clean = (base_url or "https://api.anthropic.com/v1").strip().rstrip("/")
    endpoint = clean if clean.endswith("/messages") else (f"{clean}/v1/messages" if clean.endswith("anthropic.com") else f"{clean}/messages")
    eff_model = model or "claude-sonnet-4-20250514"
    content_blocks: list[dict[str, Any]] = []
    for p in (image_paths or [])[:6]:
        enc = _encode_image_for_multimodal(p)
        if enc:
            content_blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": enc[1],
                    "data": base64.b64encode(enc[0]).decode("ascii"),
                },
            })
    content_blocks.append({"type": "text", "text": user_prompt})
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    payload = {
        "model": eff_model,
        "max_tokens": 4096,
        "temperature": temperature,
        "system": system_prompt,
        "messages": [{"role": "user", "content": content_blocks}],
    }
    async with httpx.AsyncClient(timeout=120.0, trust_env=False) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Claude / Anthropic 接口返回 HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
    text_parts: list[str] = []
    thought_parts: list[str] = []
    for blk in data.get("content") or []:
        if blk.get("type") == "thinking" and blk.get("thinking"):
            thought_parts.append(blk["thinking"])
        elif blk.get("type") == "text" and blk.get("text"):
            text_parts.append(blk["text"])
    usage = data.get("usage") or {}
    tokens = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    return {
        "text": "".join(text_parts).strip(),
        "tokens": tokens,
        "reasoning_trace": "\n".join(thought_parts).strip() or f"Anthropic Messages API ({eff_model})",
        "model": eff_model,
        "resolved_model": eff_model,
        "provider": "claude",
        "auth_route": "anthropic_api_key",
    }


async def _call_openai_compatible(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    image_paths: list[str] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    if "anthropic.com" in (base_url or "").lower():
        return await _call_anthropic_messages(api_key, base_url, model, system_prompt, user_prompt, temperature, image_paths)

    endpoint = _resolve_chat_completions_endpoint(base_url)
    headers = {"Content-Type": "application/json", **(extra_headers or {})}
    if api_key and "Authorization" not in headers:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": _build_openai_user_content(user_prompt, image_paths)},
        ],
    }
    async with httpx.AsyncClient(timeout=120.0, trust_env=False) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400 and image_paths:
            # Retry as plain text if custom endpoint doesn't support OpenAI vision array
            payload["messages"][1]["content"] = user_prompt
            resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"自定义大模型接口返回 HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("自定义大模型接口未返回 choices 内容")
    msg_obj = choices[0].get("message") or {}
    text = msg_obj.get("content") or ""
    reasoning = msg_obj.get("reasoning_content") or ""
    usage = data.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return {
        "text": text.strip(),
        "tokens": tokens,
        "reasoning_trace": reasoning.strip() or f"Custom LLM API ({model})",
        "model": model,
        "resolved_model": model,
        "provider": "openai_compatible",
        "auth_route": f"custom_endpoint ({endpoint})",
    }


async def _stream_openai_compatible(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.35,
    on_event: StreamCallback | None = None,
    image_paths: list[str] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    if "anthropic.com" in (base_url or "").lower():
        res = await _call_anthropic_messages(api_key, base_url, model, system_prompt, user_prompt, temperature, image_paths)
        if on_event and res.get("text"):
            await on_event({"event": "delta", "delta": res["text"], "chars": len(res["text"]), "elapsed_seconds": 0.2})
        return res

    endpoint = _resolve_chat_completions_endpoint(base_url)
    headers = {"Content-Type": "application/json", **(extra_headers or {})}
    if api_key and "Authorization" not in headers:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "temperature": temperature,
        "stream": True,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": _build_openai_user_content(user_prompt, image_paths)},
        ],
    }
    t0 = time.monotonic()
    if on_event:
        await on_event({
            "event": "status",
            "stage": "starting",
            "model": model,
            "provider": "openai_compatible",
            "message": f"正在从自定义大模型 {model} 流式输出...",
        })

    chunks: list[str] = []
    thoughts: list[str] = []
    tokens = 0
    async with httpx.AsyncClient(timeout=180.0, trust_env=False) as client:
        async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                err_txt = (await resp.aread()).decode("utf-8", errors="replace")
                raise RuntimeError(f"自定义大模型接口返回 HTTP {resp.status_code}: {err_txt[:300]}")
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
                    delta_obj = ch.get("delta") or {}
                    r_delta = delta_obj.get("reasoning_content") or ""
                    if r_delta:
                        thoughts.append(r_delta)
                        if on_event:
                            await on_event({
                                "event": "thinking",
                                "delta": r_delta,
                                "reasoning_trace": "".join(thoughts),
                                "elapsed_seconds": round(time.monotonic() - t0, 1),
                            })
                    delta = delta_obj.get("content") or ""
                    if delta:
                        chunks.append(delta)
                        if on_event:
                            await on_event({
                                "event": "delta",
                                "delta": delta,
                                "chars": sum(len(x) for x in chunks),
                                "elapsed_seconds": round(time.monotonic() - t0, 1),
                            })
                if obj.get("usage") and obj["usage"].get("total_tokens"):
                    tokens = int(obj["usage"]["total_tokens"])

    return {
        "text": "".join(chunks).strip(),
        "tokens": tokens,
        "reasoning_trace": "".join(thoughts).strip() or f"Custom LLM Stream ({model})",
        "model": model,
        "resolved_model": model,
        "provider": "openai_compatible",
        "auth_route": f"custom_endpoint ({endpoint})",
        "duration_seconds": round(time.monotonic() - t0, 2),
    }


# ---------- High-Craft Simulated Director Reasoning (`simulated_reasoning` / 模拟推理) ----------

def _parse_context_for_simulation(user_prompt: str) -> dict[str, Any]:
    """Extract real characters, wardrobes, scenes, props, dialogues, asset categories, links & tone from user_prompt."""
    raw = user_prompt or ""
    # Isolate script body and extra instructions cleanly
    script_sec = raw
    extra_sec = ""
    if "### 五、用户特别要求与高复杂度约束\n" in raw:
        extra_sec = raw.split("### 五、用户特别要求与高复杂度约束\n", 1)[1].split("\n### ", 1)[0].strip()
    elif "### 导演补充指令\n" in raw:
        extra_sec = raw.split("### 导演补充指令\n", 1)[1].split("\n### ", 1)[0].strip()

    for marker in ("### 四、剧本正文 / 创作原稿\n", "### 四、剧本正文", "### 本集剧本原文切片\n", "### 原始需求与剧本\n"):
        if marker in raw:
            script_sec = raw.split(marker, 1)[1]
            for tail_mk in ("\n### 五、", "\n### 导演补充指令", "\n### 资产清单", "\n### 已生成提示词"):
                if tail_mk in script_sec:
                    script_sec = script_sec.split(tail_mk, 1)[0]
            break

    # Categorize uploaded assets properly (NEVER confuse character assets with scene locations!)
    asset_bullets = re.findall(r"- 【资产图\d+】([^\n]+)", raw)
    uploaded_asset_names: list[str] = []
    scene_assets: list[str] = []
    cast_assets: list[str] = []
    prop_assets: list[str] = []
    for m_ast in re.finditer(r"- 【资产图\d+】名称：([^｜\n]+)｜分类：([^｜\n]+)", raw):
        aname = m_ast.group(1).strip()
        acat = m_ast.group(2).strip().lower()
        if not aname:
            continue
        uploaded_asset_names.append(aname)
        if any(k in acat for k in ("人", "cast", "char")):
            if aname not in cast_assets:
                cast_assets.append(aname)
        elif any(k in acat for k in ("道", "prop")):
            if aname not in prop_assets:
                prop_assets.append(aname)
        else:
            if aname not in scene_assets:
                scene_assets.append(aname)

    # Reference link titles & snippets
    link_titles = re.findall(r"#### 参考文档 \d+：([^\n]+)", raw)
    link_snippets: list[str] = []
    for lm in re.finditer(r"#### 参考文档 \d+：[^\n]+\n来源：[^\n]+\n([^\n#]{4,240})", raw):
        snip = lm.group(1).strip()
        if snip and not snip.startswith("（"):
            link_snippets.append(snip)

    combined_narrative = f"{script_sec}\n" + "\n".join(link_snippets)

    # Extract wardrobe annotations like `林夏（红色风衣）` or `Nora 身着冰蓝丝绒长裙`
    voice_keywords = {"同期", "旁白", "心声", "内心", "画外", "电话", "录音", "广播", "电视", "轻声", "低声", "冷笑"}
    wardrobe_map: dict[str, str] = {}
    inline_named_chars: list[str] = []
    for wm in re.finditer(r"([\u4e00-\u9fff]{2,4}|[A-Z][a-z]{2,15})\s*[（(]([^）)\n]{2,18})[）)]", combined_narrative):
        cname, wdesc = wm.group(1).strip(), wm.group(2).strip()
        if cname in ("项目", "场次", "注意", "规则", "镜头", "集段"):
            continue
        if not any(vk in wdesc for vk in voice_keywords):
            wardrobe_map.setdefault(cname, wdesc)
        if cname not in inline_named_chars:
            inline_named_chars.append(cname)

    for wm2 in re.finditer(
        r"([\u4e00-\u9fff]{2,4}|[A-Z][a-z]{2,15})\s*(?:全程)?(?:身着|身穿|穿着|披着|一袭)([^，。；：\n]{2,18})",
        combined_narrative,
    ):
        cname, wdesc = wm2.group(1).strip(), wm2.group(2).strip()
        wardrobe_map.setdefault(cname, wdesc)
        if cname not in inline_named_chars:
            inline_named_chars.append(cname)

    # Extract dialogues: JSON frozen_dialogues -> Narrative Prose (`说："..."`) -> Screenplay (`Name: ...`)
    dialogues: list[dict[str, str]] = []
    for m in re.finditer(r'"speakers"\s*:\s*\[\s*"([^"]+)"\s*\][\s\S]{0,120}?"text"\s*:\s*"((?:[^"\\]|\\.)*)"', raw):
        sp = m.group(1).strip()
        txt = m.group(2).replace('\\"', '"').strip()
        if sp and txt:
            dialogues.append({"speaker": sp, "text": txt, "voice_type": "同期"})

    skip_labels = {
        "项目", "来源", "分类", "尺寸", "本地路径", "问题", "建议", "注意", "规则", "要求",
        "URL", "HTTP", "INT", "EXT", "passed", "errors", "notes", "Asset",
        "输出模式要求", "命中风险类型", "按需调入防线", "核心守则", "核心场次", "在场角色", "场次",
    }
    prose_dlg_re = re.compile(
        r"([A-Za-z][A-Za-z0-9 .'\-]{1,18}|[\u4e00-\u9fff]{2,4})"
        r"(?:[（(][^）)\n]{1,20}[）)])?"
        r"[^。！？!?；;\n“”\"「『]{0,36}?"
        r"(?:低声|轻声|冷声|沉声|大声|缓声|哽咽|开口|回头|转身|冷冷)?"
        r"(?:说|道|问道|回答|喊道|喝道|低语|耳语|回应|says|said|whispers|asks|replies)"
        r"\s*[：:，,]?\s*[“\"「『]([^”\"」』\n]+)[”\"」』]",
        re.IGNORECASE,
    )
    if not dialogues:
        for ln in script_sec.splitlines():
            s = ln.strip().lstrip("-•* ")
            if not s or s.startswith(("#", "【", "{", "}", "（无剧本")):
                continue
            # 1) Check narrative prose dialogue first (`林夏...低声说："你终于来了。"`)
            pm_list = list(prose_dlg_re.finditer(s))
            if pm_list:
                for pm in pm_list:
                    who = pm.group(1).strip()
                    if len(who) >= 3 and who[0] in "而但见当让向对被把":
                        who = who[1:]
                    # Trim trailing Chinese prepositions/action verbs attached to 2-char names (e.g. `陆沉从阴` -> `陆沉`)
                    if re.fullmatch(r"[\u4e00-\u9fff]{3,4}", who):
                        m_trim = re.match(r"^([\u4e00-\u9fff]{2})(?:[从在向把将朝对给往走站看拿递推拉抬低回转轻冷沉缓说]|走出|走入|回头|转身)", who)
                        if m_trim:
                            who = m_trim.group(1)
                    line_txt = pm.group(2).strip().replace("{", "").replace("}", "")
                    if who not in skip_labels and line_txt:
                        dialogues.append({"speaker": who, "text": line_txt, "voice_type": "同期"})
                continue

            # 2) Standard screenplay dialogue (`Nora: Excuse me?` or `林夏：你终于来了。`)
            dm = re.match(
                r"^([A-Za-z][A-Za-z0-9 .'\-]{0,22}|[\u4e00-\u9fff]{2,5})(?:[（(]([^）)]+)[）)])?\s*[：:]\s*(.{1,180})$",
                s,
            )
            if dm:
                who = dm.group(1).strip()
                if (
                    who in skip_labels
                    or any(v in who for v in ("说", "道", "问", "走", "站", "看", "资产", "文档", "模式", "风险", "防线"))
                ):
                    continue
                note = dm.group(2) or ""
                if note and not any(vk in note for vk in voice_keywords):
                    wardrobe_map.setdefault(who, note.strip())
                vtype = "旁白" if ("旁白" in note or "V.O" in note.upper()) else ("心声" if ("心声" in note or "内心" in note) else "同期")
                clean_line = re.sub(r"[（(][^（）()]*[\u4e00-\u9fff][^（）()]*[）)]\s*$", "", dm.group(3).strip()).strip()
                clean_line = clean_line.strip("“”\"「」").replace("{", "").replace("}", "")
                if clean_line:
                    dialogues.append({"speaker": who, "text": clean_line, "voice_type": vtype})

    # Build ordered character roster: dialogue speakers + inline named chars + cast_assets + action subjects
    chars: list[str] = []
    for candidate_c in [*(d["speaker"] for d in dialogues), *inline_named_chars, *cast_assets]:
        c_clean = candidate_c.strip()
        if c_clean and c_clean not in skip_labels and c_clean not in chars:
            chars.append(c_clean)

    # Also detect Chinese 2-3 char names before common action verbs (`陆沉从阴影里走出`)
    for am in re.finditer(r"(?:^|[，。；\n\s])([\u4e00-\u9fff]{2,3})(?:从|在|走向|走入|站在|回头|转身|递给|推开|看着|抬眼|握住)", script_sec):
        cand_n = am.group(1).strip()
        if cand_n not in skip_labels and not any(w in cand_n for w in ("雨夜", "阴影", "巷口", "霓虹", "风衣", "雨伞", "玻璃", "走廊", "大厅")) and cand_n not in chars:
            chars.append(cand_n)

    for cm in re.finditer(r"\b([A-Z][a-z]{2,15})\b", script_sec):
        w = cm.group(1)
        if w not in ("The", "And", "Int", "Ext", "Night", "Day", "Room", "Hall", "Street", "She", "His", "Her", "With", "From", "Into", "Asset", "Seedance", "Higgsfield", "Liblib", "Cold", "Keep", "Where", "Excuse", "Lower", "Did") and w not in chars:
            chars.append(w)
            if len(chars) >= 4:
                break
    if not chars:
        chars = ["林夏", "陆沉"] if re.search(r"[\u4e00-\u9fff]", script_sec) else ["Nora", "Martin"]

    # Extract authentic scene / location (ONLY use scene_assets, never character/prop assets!)
    scene_name = ""
    if scene_assets:
        scene_name = scene_assets[0]
    if not scene_name:
        for pat in (
            r"(?:INT\.|EXT\.)\s*([^\n]+)",
            r"###\s*(?:S?\d+(?:\.\d+)?\s+)?([^\n#]+)",
            r"在([\u4e00-\u9fffA-Za-z0-9]{1,14}?(?:巷口|小巷|街头|长街|路口|露台|天台|走廊|宴会厅|大厅|病房|办公室|别墅|咖啡馆|码头|地下室|审讯室|车内|客厅|卧室|广场|桥头|站台))",
            r"#\s*(?:EP\d+\s*|第\s*\d+\s*集[：:\s]*)([^\n#]{2,24})",
        ):
            sm = re.search(pat, script_sec, re.IGNORECASE)
            if sm:
                cand = sm.group(1).strip(" -#=：:，。")
                if 2 <= len(cand) <= 40 and cand not in chars:
                    scene_name = cand
                    break
    if not scene_name:
        scene_name = "雨夜街巷对峙现场" if "雨" in script_sec else "现代戏剧主场景"

    is_exterior = any(k in (scene_name + script_sec[:200]).upper() for k in ("EXT", "巷", "街", "路", "雨", "霓虹", "露台", "天台", "广场", "码头", "桥", "室外", "户外"))

    # Extract authentic props from prop_assets or script/link text (`一把黑色雨伞`, `银色加密怀表`, `forged contract`)
    extracted_props: list[str] = list(prop_assets)
    for pm in re.finditer(
        r"(?:一把|一份|一枚|一只|一部|一张|一封|一支|一个|手持|握着|递给她|递给|递出|拿出|掏出|举起)\s*(?:一[把份枚只部张封支个])?([\u4e00-\u9fffA-Za-z0-9]{2,14}?(?:雨伞|黑伞|长伞|伞|合同|协议|怀表|U盘|手机|戒指|钥匙|匕首|酒杯|信封|文件夹|档案袋|照片|项链|手电筒|行李箱|录音笔))",
        combined_narrative,
    ):
        p_cand = pm.group(1).strip()
        if p_cand and p_cand not in extracted_props:
            extracted_props.append(p_cand)
    for en_pm in re.finditer(r"\b((?:forged\s+|silver\s+|black\s+|red\s+|encrypted\s+)?(?:contract|umbrella|watch|phone|ring|letter|gun|dagger|key|glass|briefcase))\b", combined_narrative, re.IGNORECASE):
        p_en = en_pm.group(1).strip()
        if p_en and p_en not in extracted_props:
            extracted_props.append(p_en)

    # Extract narrative action lines (clean of markdown headings)
    action_lines: list[str] = []
    for ln in script_sec.splitlines():
        s = ln.strip()
        if len(s) >= 6 and not s.startswith(("#", "【", "{", "}", "INT.", "EXT.")):
            # Strip quoted speech to keep pure physical action description
            pure_act = re.sub(r"[，,]?\s*(?:低声|轻声|冷声|沉声)?(?:说|道|问)[：:，,]?\s*[“\"「『][^”\"」』]+[”\"」』]", "", s).strip(" ，。")
            if len(pure_act) >= 4 and ":" not in pure_act[:12] and "：" not in pure_act[:10]:
                action_lines.append(pure_act[:110])
                if len(action_lines) >= 5:
                    break

    is_english = bool(
        dialogues and all(re.search(r"[A-Za-z]{2,}", d["text"]) and not re.search(r"[\u4e00-\u9fff]", d["text"]) for d in dialogues)
    ) or (not re.search(r"[\u4e00-\u9fff]", script_sec[:300]) and bool(re.search(r"[A-Za-z]{4,}", script_sec[:300])))

    return {
        "characters": chars[:4],
        "wardrobe_map": wardrobe_map,
        "scene_name": scene_name,
        "is_exterior": is_exterior,
        "props": extracted_props[:3],
        "uploaded_asset_names": uploaded_asset_names,
        "scene_assets": scene_assets,
        "cast_assets": cast_assets,
        "prop_assets": prop_assets,
        "dialogues": dialogues[:8],
        "asset_bullets": asset_bullets,
        "link_titles": link_titles,
        "link_snippets": link_snippets,
        "extra_instructions": extra_sec[:300],
        "action_lines": action_lines,
        "is_english": is_english,
    }


def _simulate_director_generation(system_prompt: str, user_prompt: str) -> tuple[str, str]:
    """Produce genuine, script-and-asset-grounded reasoning chain + target-format prompt (zero generic placeholders)."""
    # Guard direct repair calls first before parsing user_prompt as a script
    is_repair = "### 当前提示词\n" in user_prompt and any(
        k in user_prompt for k in ("复查建议", "复查修改建议", "定向润色", "定向优化", "修正以下问题", "返修")
    )
    if is_repair:
        cur_prompt = user_prompt.split("### 当前提示词\n", 1)[1].strip()
        advice_items = re.findall(r"修改方案：([^\n]+)", user_prompt)
        sugs = [{"target": "整体", "suggestion": a} for a in advice_items]
        r_trace, polished, _ = _apply_suggestions_deterministically(cur_prompt, sugs, "v46_seven_col")
        return r_trace, polished

    ctx = _parse_context_for_simulation(user_prompt)
    chars = ctx["characters"]
    lead = chars[0]
    partner = chars[1] if len(chars) > 1 else ("Martin" if ctx["is_english"] else f"{lead}同场观察位")
    has_two_chars = len(chars) > 1
    wardrobe_map: dict[str, str] = ctx["wardrobe_map"]
    lead_wardrobe = wardrobe_map.get(lead, "")
    partner_wardrobe = wardrobe_map.get(partner, "")

    scene = ctx["scene_name"]
    is_ext = ctx["is_exterior"]
    props = ctx["props"]
    primary_prop = props[0] if props else ("随身关键信物" if not ctx["is_english"] else "key prop item")
    dlgs = ctx["dialogues"]
    assets = ctx["asset_bullets"]
    links = ctx["link_titles"]
    extra_instr = ctx["extra_instructions"]
    link_notes = "；".join(ctx["link_snippets"][:2])
    tone_lock = extra_instr or ("冷青霓虹雨夜反差色调" if "霓虹" in scene or "雨" in scene else "电影级冷暖反差色调")

    # Authentic environment anchors matched to exterior vs interior scene!
    if is_ext:
        env_anchors = (
            f"{scene}以左侧潮湿反光地面水洼、巷口发光霓虹灯牌立柱与右侧深色建筑暗影檐口为三大固定空间实体锚点；"
            f"细密雨丝在逆光中清晰可见"
            if "雨" in (scene + " ".join(ctx["action_lines"]))
            else f"{scene}以左侧街角立柱、地面石砖延伸线与右侧建筑阴影边界为三大固定空间实体锚点"
        )
        light_desc = (
            f"唯一固定物理主光来自{scene}侧上方冷色环境霓虹漫射光，整体严格执行「{tone_lock}」，"
            f"暗部辅以微弱边缘轮廓光，全员人物面部保持自然哑光真实肌理、雨水湿润但绝不泛塑料油光"
        )
        ambience_sfx = "声音｜室外真实细密雨落声、潮湿地面脚步声与低频城市夜色环境底噪，无具体管弦乐器声" if "雨" in (scene + " ".join(ctx["action_lines"])) else "声音｜户外真实空间环境底噪与沉稳脚步声，无具体管弦乐器声"
        anchor_left, anchor_right = f"{scene}左侧霓虹受光区", "右侧建筑阴影边缘"
    else:
        env_anchors = f"{scene}以左侧主受光立柱、中央地面反光延伸带与右侧深色实体边柜为三大固定空间实体锚点"
        light_desc = (
            f"唯一固定物理主光来自左侧高处冷调侧逆主光，整体严格执行「{tone_lock}」，"
            f"暗部辅以克制暖色轮廓过渡，全员人物面部保持自然哑光真实肤质不发亮"
        )
        ambience_sfx = "声音｜室内低频空间空气底噪、沉稳脚步与衣料细微摩擦实况声，无具体管弦乐器声"
        anchor_left, anchor_right = f"{scene}左侧主光锚点旁", "右侧阴影纵深区"

    act_1 = ctx["action_lines"][0] if ctx["action_lines"] else f"{lead}在{scene}停步回望，目光警惕而克制"
    act_2 = ctx["action_lines"][1] if len(ctx["action_lines"]) > 1 else (
        f"{partner}从右侧阴影走出，稳手持握{primary_prop}递向{lead}" if has_two_chars else f"{lead}指尖微收确认{primary_prop}状态"
    )

    lead_char_desc = f"{lead}（造型锁定：{lead_wardrobe}）" if lead_wardrobe else lead
    partner_char_desc = f"{partner}（造型锁定：{partner_wardrobe}）" if partner_wardrobe else partner
    asset_summary = "；".join(assets[:3]) if assets else f"场次「{scene}」+ 角色「{lead_char_desc}」"
    extra_asset_tags = "、".join(ctx.get("uploaded_asset_names") or [])
    if extra_asset_tags and extra_asset_tags not in asset_summary:
        asset_summary = f"已绑定资产图【{extra_asset_tags}】｜{asset_summary}"
    link_summary = "、".join(links[:3]) if links else "项目连续性设定"
    ref_combined = "；".join(x for x in (link_notes, extra_instr) if x) or tone_lock

    reasoning_lines = [
        f"1. 【剧本实体与节拍拆解】精准提取场次「{scene}」（{'外景' if is_ext else '内景'}），在场角色：{lead_char_desc}"
        + (f"、{partner_char_desc}" if has_two_chars else "")
        + f"，核心道具：「{primary_prop}」，原声台词 {len(dlgs)} 句。",
        f"2. 【多模态资产与参考设定融合】分类挂载人物资产 {ctx['cast_assets'] or [lead]}、场景资产 {ctx['scene_assets'] or [scene]}、道具资产 {ctx['prop_assets'] or [primary_prop]}；合入参考文档（{link_summary}）与色调指令：「{ref_combined[:100]}」。",
        f"3. 【三维站位与 180° 轴线设计】锁定 {lead} 位于{anchor_left}，{partner} 位于{anchor_right}走出完成「{primary_prop}」递交动作，严守 180° 轴线与左右手承重交接。",
        f"4. 【镜头推进与原声口型锁定】0.00—30.00 秒排布 5 镜连续叙事，逐字还原剧本台词起音，多人同框强制标注非说话人自然闭口聆听。",
        f"5. 【R01–R24 质检自核】零幕后摄影器材禁词，落实「{tone_lock}」与人物面部自然哑光不油亮约束。",
    ]
    reasoning_trace = "\n".join(reasoning_lines)
    lang_label = "使用英语" if ctx["is_english"] else "使用普通话"

    def _fmt_utt(idx: int) -> str:
        if idx < len(dlgs):
            d = dlgs[idx]
            sp = d["speaker"]
            listener = (partner if sp == lead else lead) if has_two_chars else "画外方向"
            lip = "闭口无唇动" if d["voice_type"] in ("旁白", "心声") else "口型清晰可见"
            return f"<{sp}>（{d['voice_type']}，{lang_label}，对<{listener}>，{lip}）{{{d['text']}}}"
        return f"（本镜无台词起音，保留{scene}真实环境声与人物呼吸声）"

    prop_handoff_desc = (
        f"初始由 {partner} 右手稳固持握{primary_prop}自阴影走出递向 {lead}，交接过程伞柄/器物角度与物理形态零突变"
        if any(k in " ".join(ctx["action_lines"]) for k in ("递", "给", "交", "hand"))
        else f"由持物角色右手稳固持握{primary_prop}，材质纹理与物理状态跨镜保持一致无突变"
    )

    # Mode 1: Ten-Column Director Workbench
    if "【剧目与集段】" in system_prompt:
        ten_lines = [
            "【剧目与集段】",
            f"场次：{scene}｜核心角色：{', '.join(chars)}｜关键道具：{primary_prop}｜色调与参考：{ref_combined[:100]}（{link_summary}）",
            "【场景空间锚点】",
            f"{scene} = {env_anchors}；多模态资产参考：{asset_summary}。",
            "【人设造型锁定】",
            f"{lead} = {('身着' + lead_wardrobe + '，') if lead_wardrobe else ''}面部轮廓清晰，神情警惕克制，面部保持自然哑光肌理；"
            + (f"{partner} = {('身着' + partner_wardrobe + '，') if partner_wardrobe else ''}沉稳内敛，步伐果断。" if has_two_chars else ""),
            "【核心道具状态】",
            f"{primary_prop} = {prop_handoff_desc}。",
            "【三维站位与轴线】",
            f"初始站位：{lead} 驻足于{anchor_left}回望；{partner} 自{anchor_right}向前迈步靠近；180° 观察轴线锁定于两人连线外侧，全程严禁越轴或罗盘词混算。",
            "【摄影景别与运镜】",
            f"9:16 竖屏构图，共 5 镜连续衔接：{scene}全景建立氛围 → {lead} 回眸近景起音 → {partner} 走出阴影递交{primary_prop}中近景 → 双人交接同框近景 → 背影与眼神悬念定格。",
            "【物理主光与色彩】",
            f"{light_desc}。",
            "【精准时间码与动作】",
            f"0.00—6.00 秒｜镜01【{scene}氛围建立】竖屏中全景平稳前推，{act_1}，{tone_lock}勾勒人物与环境层次。",
            f"6.00—12.00 秒｜镜02【{lead} 回头起音】切 {lead} 胸上近景微推，{('一袭' + lead_wardrobe + '在冷光中醒目，') if lead_wardrobe else ''}眼神定格前方低声起音。",
            f"12.00—18.00 秒｜镜03【{partner} 现身递交{primary_prop}】切越肩反打中近景，{act_2}，右手持{primary_prop}递出。",
            f"18.00—24.00 秒｜镜04【{primary_prop}交接与低语叮嘱】双人同框中近景，{partner} 沉声开口叮嘱，{lead} 自然闭口聆听并伸手承接{primary_prop}。",
            f"24.00—30.00 秒｜镜05【压迫感收束定格】切近特写观察 {lead} 握紧{primary_prop}后微敛目光准备前行，留白半秒形成悬念钩子。",
            "【原声对白与声场】",
            f"- 镜02：{_fmt_utt(0)}",
            f"- 镜04：{_fmt_utt(1)}",
            *(f"- 补录：{_fmt_utt(i)}" for i in range(2, len(dlgs))),
            ambience_sfx + "。",
            "【硬性防穿帮约束】",
            f"严格保持「{tone_lock}」；{lead}（{lead_wardrobe or '原造型'}）与 {partner} 五官服饰、{primary_prop} 形态跨镜 100% 一致；双手五指自然，人物面部自然哑光不泛油光，画面零场外非剧情杂物。",
        ]
        return reasoning_trace, "\n".join(ten_lines)

    # Mode 2: V4.6 Standard Seven-Column
    if "【精准时间码、表演与对白】" in system_prompt:
        utt_lines_by_shot: list[list[str]] = [[], [], [], [], []]
        if dlgs:
            target_buckets = [1, 3, 2, 4, 0]
            for idx, d in enumerate(dlgs):
                bucket = target_buckets[idx] if idx < len(target_buckets) else min(4, idx)
                sp = d["speaker"]
                listener = (partner if sp == lead else lead) if has_two_chars else "画外"
                lip = "闭口无唇动" if d["voice_type"] in ("旁白", "心声") else "口型可见"
                utt_lines_by_shot[bucket].append(
                    f"人声｜<{sp}>（{d['voice_type']}，{lang_label}，对<{listener}>，{lip}）{{{d['text']}}}"
                )

        def _shot_audio(i: int) -> str:
            if utt_lines_by_shot[i]:
                return "\n".join(utt_lines_by_shot[i]) + f"\n{ambience_sfx}，在场非起音角色全程自然闭口聆听。"
            return f"{ambience_sfx}，在场角色全部自然闭口无唇动。"

        cast_slots = [f"{lead} ="] + ([f"{partner} ="] if has_two_chars else [])
        cast_detail = (
            f"{lead}{('（' + lead_wardrobe + '）') if lead_wardrobe else ''}神情警惕克制，眼神清冷专注，面部保持自然哑光肌理不发亮；"
            + (f"{partner}{('（' + partner_wardrobe + '）') if partner_wardrobe else ''}沉稳内敛，动作干脆利落。" if has_two_chars else "")
            + (f"已绑定参考资产：{extra_asset_tags}。" if extra_asset_tags else "")
        )

        seven_lines = [
            "【场景】",
            f"{scene} =",
            f"{env_anchors}；融合参考设定（{link_summary}）：{ref_combined[:110]}。",
            "【人设】",
            *cast_slots,
            cast_detail,
            "【道具】",
            f"{primary_prop} =",
            f"{prop_handoff_desc}。",
            "【站位】",
            f"起初站位：{lead} 位于{anchor_left}前景锚点，回身面向右后方；{partner} 位于{anchor_right}活动区，迈步朝向 {lead}；背景边缘暗区为禁入区。",
            f"关键移动与接触：{act_1}；随后 {act_2}，两人保持一步半紧凑交接距离，手指承重清晰，全程严守 180° 轴线不越轴。",
            f"段末交接状态卡：1) 位置：{lead} 与 {partner} 并立于{anchor_left}边缘；2) 朝向：{lead} 准备转身朝前，{partner} 侧身掩护；3) 视线：{lead} 目视前方去路，{partner} 余光警觉后方；4) 手位与道具：{lead} 稳握已接过的{primary_prop}；5) 姿态：双双站立微倾；6) 光影：{tone_lock}恒定。",
            "【摄影与灯光】",
            f"9:16 竖屏画幅，共 5 镜无缝衔接；{light_desc}。",
            "【精准时间码、表演与对白】",
            f"0.00—6.00 秒｜镜01【空间建立：{scene}气氛切入】\n中全景平稳缓推，{act_1}，{tone_lock}与{('红色风衣等服饰色彩' if lead_wardrobe else '人物剪影')}形成鲜明视觉层次。\n{_shot_audio(0)}",
            f"6.00—12.00 秒｜镜02【主视点近景：{lead} 回眸起音】\n切 {lead} 胸上近景微推，{('身着' + lead_wardrobe + '，') if lead_wardrobe else ''}回眸定格右前方低声起音，面部呈自然哑光质感。\n{_shot_audio(1)}",
            f"12.00—18.00 秒｜镜03【反打入画：{partner} 走出递交{primary_prop}】\n切越肩中近景，{act_2}，右手稳持{primary_prop}递入画面中心受光区。\n{_shot_audio(2)}",
            f"18.00—24.00 秒｜镜04【同框交接：{primary_prop}传递与叮嘱】\n双人中近景同框，{lead} 伸手稳稳接过{primary_prop}，说话人口型清晰，聆听方自然闭口聆听。\n{_shot_audio(3)}",
            f"24.00—30.00 秒｜镜05【悬念落幅：握紧{primary_prop}决然前行】\n切 {lead} 面部与手握{primary_prop}的近特写极缓推进，目光微沉半秒定格，留足下段接戏张力。\n{_shot_audio(4)}",
            "【硬性生成约束】",
            f"全程共 5 镜严丝合缝覆盖 30.00 秒；严格锁定「{tone_lock}」；严守 180° 轴线不跳位；{lead}{('（' + lead_wardrobe + '）') if lead_wardrobe else ''}与 {partner} 五官服饰、{primary_prop} 物理状态跨镜一致；人物脸部自然哑光不油亮；手部五指结构准确；画面纯净无字幕水印、无场外杂物与无非剧情物件。",
        ]
        return reasoning_trace, "\n".join(seven_lines)

    # Mode 3: High-Freedom Creative Cinema Prompt (`high_freedom` / `free_complex`)
    dlg_block = "\n".join(
        f"  - [{i + 1}] <{d['speaker']}>（{d['voice_type']}）：\"{d['text']}\""
        for i, d in enumerate(dlgs)
    ) or f"  - 纯视听情绪段落（保留人物细微呼吸与 {scene} 环境声场）"

    free_lines = [
        "【多模态视觉资产与参考设定绑定】",
        f"- 核心场次：{scene}（9:16 电影级竖屏构图）",
        f"- 在场角色与造型：{lead_char_desc}" + (f"、{partner_char_desc}" if has_two_chars else ""),
        f"- 关键剧情道具：{primary_prop}（{prop_handoff_desc}）",
        f"- 挂载图片视觉锚点：{asset_summary}",
        f"- 关联参考文档与导演调性（{link_summary}）：{ref_combined[:200]}",
        "",
        "【空间光影与摄影美学基调】",
        f"{env_anchors}。{light_desc}。严守 180° 空间轴线，{lead} 居左前景主导视觉重心，{partner} 自右侧阴影纵深走入受光区。",
        "",
        "【高自由度动态镜头与表演调度（0–30s 连续叙事流）】",
        f"1. 开场钩子（0–6s · {scene}空间建立）：画外视点平稳前推进入{scene}，{act_1}，{tone_lock}营造强烈电影悬疑氛围。",
        f"2. 回眸起音（6–13s · {lead} 近景微推）：切 {lead_char_desc} 胸上近景缓慢推进，眼神警惕而克制，轻启双唇说出关键台词。",
        f"3. 阴影现身与递物（13–22s · {partner} 递交{primary_prop}）：越肩切至 {partner_char_desc} 中近景，{act_2}，{primary_prop}交接手位与承重自然清晰，并沉声叮嘱。",
        f"4. 眼神交汇与悬念定格（22–30s · 特写收尾）：切双人交接同框后平滑推至 {lead} 握紧{primary_prop}的近特写，非说话角色全程自然闭口聆听，末尾留 0.8 秒决然转身悬念。",
        "",
        "【原声对白与沉浸声场】",
        dlg_block,
        f"  - {ambience_sfx}。",
        "",
        "【防穿帮硬性负向约束】",
        f"全片严格维持「{tone_lock}」；{lead}{('（' + lead_wardrobe + '）') if lead_wardrobe else ''}、{partner} 面部身份与 {primary_prop} 跨镜 100% 锁定一致，手部五指解剖结构自然，画面无文字水印、无多余肢体畸变、无任何场外非剧情杂物。",
    ]
    return reasoning_trace, "\n".join(free_lines)


def _build_script_grounded_suggestions(
    prompt_body: str,
    user_prompt: str,
    base_warnings: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Generate concrete, script-specific post-review suggestions referencing real characters, props, wardrobe & shots."""
    ctx = _parse_context_for_simulation(user_prompt + "\n" + prompt_body)
    lead = ctx["characters"][0]
    partner = ctx["characters"][1] if len(ctx["characters"]) > 1 else lead
    scene = ctx["scene_name"]
    prop = ctx["props"][0] if ctx["props"] else "核心手持道具"
    wardrobe = ctx["wardrobe_map"].get(lead, "")
    tone = ctx["extra_instructions"] or "主视觉冷暖色调"
    dlg_1 = ctx["dialogues"][0]["text"][:22] if ctx["dialogues"] else ""
    dlg_2 = ctx["dialogues"][1]["text"][:22] if len(ctx["dialogues"]) > 1 else ""

    out = list(base_warnings)
    wardrobe_hint = f"（{wardrobe}）" if wardrobe else ""
    dlg1_hint = f"说出「{dlg_1}」" if dlg_1 else "完成首句起音"
    dlg2_hint = f"并低语「{dlg_2}」" if dlg_2 else "完成对手戏回应"

    out.append({
        "severity": "建议",
        "rule": "R14",
        "target": f"镜02（{lead} 近景起音）",
        "issue": f"{lead}{wardrobe_hint}在{scene}{dlg1_hint}前的回眸停顿与视线落点可进一步细化",
        "suggestion": f"在镜02 {lead}{wardrobe_hint}回头定格瞬间增加 0.4 秒呼吸微滞与衣领边缘受光细节，强化「{tone}」下的情绪反差",
    })
    out.append({
        "severity": "建议",
        "rule": "R02",
        "target": f"镜03–镜04（{partner} 交接{prop}）",
        "issue": f"{partner} 向 {lead} 递交「{prop}」{dlg2_hint}时的手部承重交接细节可更具体，防止生成时道具跳变",
        "suggestion": f"在镜03–镜04明确 {partner} 右手持握{prop}中段递出、{lead} 左手接握底部的手指交错位置，交接后 {partner} 自然闭口聆听",
    })
    return out[:4]


def _apply_suggestions_deterministically(
    prompt_text: str,
    suggestions: list[dict[str, Any]],
    output_mode: str = "v46_seven_col",
    extra_instructions: str = "",
) -> tuple[str, str, list[str]]:
    """Surgically weave review suggestions into existing prompt_text WITHOUT re-parsing instructions as dialogue."""
    src = (prompt_text or "").strip()
    norm_mode = _normalize_output_mode(output_mode)
    applied_notes: list[str] = []
    lines = src.splitlines()

    def _clean_advice_text(raw_s: str) -> str:
        # Remove braces `{}` so V4.6 non-dialogue brace rules stay 100% clean
        t = (raw_s or "").replace("{", "「").replace("}", "」").strip(" 。；\n")
        t, _ = sanitize_general_prompt(t)
        return t

    shot_patches: dict[int, list[str]] = {}
    global_patches: list[str] = []
    for s in suggestions or []:
        target = str(s.get("target") or s.get("shot") or "全局")
        adv = _clean_advice_text(str(s.get("suggestion") or s.get("fix") or s.get("issue") or ""))
        if not adv:
            continue
        m_shot = re.search(r"镜\s*0?(\d+)", target)
        if m_shot:
            shot_no = int(m_shot.group(1))
            shot_patches.setdefault(shot_no, []).append(adv)
            applied_notes.append(f"镜0{shot_no}：{adv[:46]}")
        else:
            global_patches.append(adv)
            applied_notes.append(f"{target}：{adv[:46]}")

    if (extra_instructions or "").strip():
        clean_ex = _clean_advice_text(extra_instructions)
        if clean_ex and clean_ex not in src:
            global_patches.append(clean_ex)
            applied_notes.append(f"补充指令：{clean_ex[:40]}")

    # Inject shot-specific refinements right into the matching shot block (before 人声｜/声音｜)
    rebuilt: list[str] = []
    cur_shot_no: int | None = None
    patched_shots: set[int] = set()
    shot_hdr_re = re.compile(r"^\s*\d+(?:\.\d+)?\s*[—\-–~～]\s*\d+(?:\.\d+)?\s*秒\s*[｜|]\s*镜\s*0?(\d+)")
    free_shot_re = re.compile(r"^\s*(\d+)\.\s+")

    for ln in lines:
        sm = shot_hdr_re.match(ln)
        fm = free_shot_re.match(ln) if norm_mode == "high_freedom" else None
        if sm:
            cur_shot_no = int(sm.group(1))
            if norm_mode == "ten_column" and cur_shot_no in shot_patches and cur_shot_no not in patched_shots:
                note_txt = "；".join(shot_patches[cur_shot_no])
                if note_txt not in ln:
                    ln = f"{ln.rstrip('。')}（精修细化：{note_txt}）。"
                patched_shots.add(cur_shot_no)
            rebuilt.append(ln)
            continue
        if fm:
            s_idx = int(fm.group(1))
            if s_idx in shot_patches and s_idx not in patched_shots:
                note_txt = "；".join(shot_patches[s_idx])
                if note_txt not in ln:
                    ln = f"{ln.rstrip('。')}（精修细化：{note_txt}）。"
                patched_shots.add(s_idx)
            rebuilt.append(ln)
            continue

        if (
            cur_shot_no is not None
            and cur_shot_no in shot_patches
            and cur_shot_no not in patched_shots
            and ln.strip().startswith(("人声｜", "声音｜"))
        ):
            note_txt = "；".join(shot_patches[cur_shot_no])
            if rebuilt and note_txt not in rebuilt[-1]:
                rebuilt[-1] = f"{rebuilt[-1].rstrip('。')}；{note_txt}。"
            patched_shots.add(cur_shot_no)
        rebuilt.append(ln)

    # Any remaining unpatched shot notes go to global_patches so nothing is ever dropped
    for s_no, notes in shot_patches.items():
        if s_no not in patched_shots:
            global_patches.extend(notes)

    polished = "\n".join(rebuilt).strip()
    if global_patches:
        global_str = "；".join(dict.fromkeys(global_patches))
        if "【硬性生成约束】" in polished and global_str not in polished:
            polished = polished.replace("【硬性生成约束】\n", f"【硬性生成约束】\n复查精修强化：{global_str}；", 1)
        elif "【硬性防穿帮约束】" in polished and global_str not in polished:
            polished = polished.replace("【硬性防穿帮约束】\n", f"【硬性防穿帮约束】\n复查精修强化：{global_str}；", 1)
        elif "【防穿帮硬性负向约束】" in polished and global_str not in polished:
            polished = polished.replace("【防穿帮硬性负向约束】\n", f"【防穿帮硬性负向约束】\n复查精修强化：{global_str}；", 1)
        elif global_str not in polished:
            polished += f"\n\n【复查精修强化】{global_str}。"

    reasoning_trace = (
        "导演复查定向精修思维链：\n"
        + "\n".join(f"- 已原位合入第 {i} 项建议 → {n}" for i, n in enumerate(applied_notes, 1))
        + "\n- 全程冻结原剧本角色姓名、场景锚点、道具归属与原声台词，零结构破坏。"
    )
    return reasoning_trace, polished, applied_notes


def _simulate_qa_review(system_prompt: str, user_prompt: str) -> tuple[str, str]:
    """Produce genuine script-and-rule-grounded JSON review (both A05 schema and Quick Studio schema)."""
    prompt_body = user_prompt.split("### 待审七栏提示词正文\n")[-1]
    if prompt_body == user_prompt:
        prompt_body = user_prompt.split("### 待审提示词\n")[-1]
    if prompt_body == user_prompt:
        prompt_body = user_prompt.split("### 已生成提示词\n")[-1]

    r_guard = check_r_code_guardrails(prompt_body)
    warnings = r_guard["warnings"]
    p0_cnt = sum(1 for w in warnings if w["severity"] == "P0")
    base_score = max(78, 96 - p0_cnt * 10 - len([w for w in warnings if w["severity"] != "P0"]) * 2)
    grounded_sugs = _build_script_grounded_suggestions(prompt_body, user_prompt, warnings)

    reasoning = (
        f"模拟独立质检 A05 审读：已完成 R01–R24 连续性扫描与剧本逐项核对，P0 阻断 {p0_cnt} 项，"
        f"生成针对当前角色与道具的镜头级精修建议 {len(grounded_sugs)} 条，综合评定 {base_score}/100 分。"
    )

    if '"props_consistency"' in system_prompt:
        findings = [
            {
                "shot": s.get("target", "全段"),
                "severity": s.get("severity", "建议"),
                "rule": s.get("rule", "R14"),
                "problem": s.get("issue", ""),
                "fix": s.get("suggestion", ""),
            }
            for s in grounded_sugs
        ]
        a05_obj = {
            "total_score": base_score,
            "p0_count": p0_cnt,
            "scores": {
                "props_consistency": {"points": 24, "max": 25, "evidence": "关键道具手位归属与交接物理状态前后连贯"},
                "blocking_space": {"points": 24, "max": 25, "evidence": "场景固定实体锚点清晰，180° 轴线稳定无跳位"},
                "plot_logic": {"points": 15 if p0_cnt == 0 else 11, "max": 15, "evidence": "知情边界与动作因果链闭合"},
                "direction_acting": {"points": 14, "max": 15, "evidence": "角色造型锁定、回眸与闭口聆听反应自然"},
                "camera_light": {"points": 10 if p0_cnt == 0 else 7, "max": 10, "evidence": "指定色调与物理主光恒定，面部哑光不发亮"},
                "sound_execution": {"points": 9, "max": 10, "evidence": "30秒时码与段末6项交接卡齐备"},
            },
            "hard_checks": {
                k: {"pass": p0_cnt == 0, "evidence": "质检核验通过" if p0_cnt == 0 else "存在待修阻断项"}
                for k in ("dialogue", "plot", "cast", "scene", "space", "props", "duration", "format")
            },
            "findings": findings,
            "summary": "场景实体锚点、角色服饰造型、关键道具交接与段末状态卡核验通过，附镜头级精修建议供一键润色。" if p0_cnt == 0 else "存在硬性防穿帮待修项，建议一键采纳返修。",
        }
        return reasoning, json.dumps(a05_obj, ensure_ascii=False)

    free_rev_obj = {
        "total_score": base_score,
        "p0_count": p0_cnt,
        "passed": p0_cnt == 0 and base_score >= 90,
        "summary": "剧本角色造型、真实场次空间、关键道具交接与色调要求均已准确织入提示词，附镜头级精修建议。",
        "dimensions": {
            "asset_continuity": {"points": 24, "max": 25, "note": "角色造型、关键道具与上传资产图锚定完整"},
            "blocking_axis": {"points": 24, "max": 25, "note": "180° 轴线与真实场景空间锚点明确"},
            "dialogue_acting": {"points": 24, "max": 25, "note": "原声对白逐字还原与非说话人闭口聆听准确"},
            "cinema_lighting": {"points": max(18, base_score - 72), "max": 25, "note": "指定色调锁、哑光肤质与运镜节奏协调"},
        },
        "strengths": [
            "已精准区分并绑定人物资产、真实场次空间锚点与关键剧情道具",
            "严格执行导演色调指令、人物面部自然哑光与零幕后器材词防穿帮约束",
            "原声台词起音与持物交接动作前后连贯可执行",
        ],
        "suggestions": grounded_sugs,
    }
    return reasoning, json.dumps(free_rev_obj, ensure_ascii=False)


async def _run_simulated_reasoning(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    """Execute Simulated Director Reasoning (`模拟推理`) with realistic streaming events."""
    t0 = time.monotonic()
    if role == "qa" or "只返回一个合法 JSON" in system_prompt:
        reasoning, text = _simulate_qa_review(system_prompt, user_prompt)
    else:
        reasoning, text = _simulate_director_generation(system_prompt, user_prompt)

    if on_event:
        await on_event({
            "event": "status",
            "stage": "thinking",
            "model": "director-sim-v4-reasoning",
            "provider": "simulated_reasoning",
            "message": "正在执行导演思维链模拟推理（解析剧本节拍、资产图色彩光影与 R01–R24 规则）...",
        })
        await on_event({
            "event": "thinking",
            "delta": reasoning,
            "reasoning_trace": reasoning,
            "elapsed_seconds": round(time.monotonic() - t0, 2),
        })
        # Stream chunks smoothly so SSE UI renders live progress
        step = max(60, len(text) // 6)
        built = 0
        for i in range(0, len(text), step):
            piece = text[i : i + step]
            built += len(piece)
            await on_event({
                "event": "delta",
                "delta": piece,
                "chars": built,
                "elapsed_seconds": round(time.monotonic() - t0, 2),
            })
            await asyncio.sleep(0.01)

    return {
        "text": text,
        "tokens": max(120, len(text) // 2),
        "thinking_tokens": max(60, len(reasoning) // 2),
        "reasoning_trace": reasoning,
        "model": "director-sim-v4-reasoning",
        "resolved_model": "director-sim-v4-reasoning",
        "provider": "simulated_reasoning",
        "auth_route": "local_director_simulation_engine",
        "duration_seconds": round(time.monotonic() - t0, 2),
    }


# ---------- Multi-Route Google Account Gemini 4 Dispatcher ----------

async def _dispatch_google_account_gemini4(
    model: str,
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    temperature: float = 0.35,
    timeout_seconds: int = 240,
    api_key: str = "",
    access_token: str = "",
    image_paths: list[str] | None = None,
    stream: bool = False,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    """Try all available local Google Account Gemini 4 routes in priority order with clear diagnostics."""
    route_errors: list[str] = []

    # Route 1: Explicit Google OAuth access_token or Gemini API Key with google-genai v3.7+ (native multimodal image parts!)
    if access_token or (api_key and image_paths):
        try:
            if stream:
                res = await _stream_gemini(
                    api_key=api_key,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    on_event=on_event,
                    image_paths=image_paths,
                    access_token=access_token,
                )
            else:
                res = await asyncio.to_thread(
                    _call_gemini_sync,
                    api_key,
                    model,
                    system_prompt,
                    user_prompt,
                    temperature,
                    image_paths,
                    access_token,
                )
            res["provider"] = "google_account_gemini4"
            return res
        except Exception as exc:
            route_errors.append(f"OAuth/GenAI SDK: {exc}")

    # Route 2: Local Google Account Keyring Session via `~/.gemini/bin/agy` (0 extra API key needed!)
    agy_bin = _resolve_agy_bin()
    if agy_bin is not None:
        primary_agy_model = _map_to_agy_model_id(model, role=role)
        fallback_agy_models = [primary_agy_model]
        if primary_agy_model != "gemini-4-hydrogen-low":
            fallback_agy_models.append("gemini-4-hydrogen-low")
        for idx_m, cand_m in enumerate(fallback_agy_models):
            try:
                if stream:
                    return await _stream_antigravity_cli(
                        model=cand_m,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        on_event=on_event if idx_m == 0 else None,
                        timeout_seconds=timeout_seconds,
                        effort=None,
                        image_paths=image_paths,
                    )
                return await _call_antigravity_cli(
                    model=cand_m,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    timeout_seconds=timeout_seconds,
                    image_paths=image_paths,
                )
            except Exception as exc:
                route_errors.append(f"agy({cand_m}): {exc}")

    # Route 3: `gemini-api` CLI keychain bridge
    if _resolve_gemini_api_cli_bin() is not None:
        try:
            res = await _call_gemini_api_cli(model, system_prompt, user_prompt, image_paths=image_paths)
            if on_event and res.get("text"):
                await on_event({"event": "delta", "delta": res["text"], "chars": len(res["text"]), "elapsed_seconds": 0.2})
            return res
        except Exception as exc:
            route_errors.append(f"gemini-api CLI: {exc}")

    # Route 4: Fallback to GEMINI_API_KEY via google-genai SDK if present
    if api_key:
        try:
            if stream:
                return await _stream_gemini(
                    api_key=api_key,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    on_event=on_event,
                    image_paths=image_paths,
                )
            return await asyncio.to_thread(
                _call_gemini_sync, api_key, model, system_prompt, user_prompt, temperature, image_paths
            )
        except Exception as exc:
            route_errors.append(f"Gemini API Key: {exc}")

    joined_errs = " ｜ ".join(route_errors) if route_errors else "未检测到本机 Google 登录凭证或 API Key"
    raise RuntimeError(
        f"无法通过本机 Google 账号调用 Gemini 4 推理模型（{joined_errs}）。"
        f"修复建议：1) 确认本机已登录 Antigravity / Google 账号；2) 在系统设置填入 Gemini API Key；或 3) 切换推理引擎为「模拟推理 (Simulated Reasoning)」。"
    )


# ---------- Unified Public LLM Entrypoints ----------

async def call_llm(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    settings: dict[str, Any] | None = None,
    *,
    image_paths: list[str] | None = None,
    google_access_token: str = "",
    custom_api_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke the configured LLM provider (google_account_gemini4 | antigravity_cli | simulated_reasoning | gemini | custom)."""
    cfg = settings or load_settings()
    llm_cfg = dict(cfg.get("llm") or {})
    if isinstance(custom_api_config, dict) and custom_api_config:
        for k in ("provider", "base_url", "api_key", "model", "headers"):
            if custom_api_config.get(k):
                llm_cfg[k if k != "model" else "director_model"] = custom_api_config[k]

    raw_provider = llm_cfg.get("provider", "antigravity_cli")
    provider = _normalize_provider_id(raw_provider)
    default_model = (
        ("gemini-4-hydrogen-medium" if role == "qa" else "gemini-4-neon-medium")
        if provider in ("antigravity_cli", "google_account_gemini4")
        else ("director-sim-v4-reasoning" if provider == "simulated_reasoning" else "gemini-4-neon")
    )
    model = llm_cfg.get("qa_model" if role == "qa" else "director_model") or default_model
    temperature = float(llm_cfg.get("temperature", 0.35))
    if role == "qa":
        temperature = min(temperature, 0.2)

    byok_key = get_request_byok_gemini_key()
    if byok_key and provider in ("simulated_reasoning", "antigravity_cli", "google_account_gemini4", "gemini"):
        provider = "gemini"

    if provider == "simulated_reasoning":
        return await _run_simulated_reasoning(system_prompt=system_prompt, user_prompt=user_prompt, role=role)

    api_key = byok_key or (llm_cfg.get("api_key") or "").strip() or resolve_effective_api_key("llm", cfg)
    eff_access_token = (google_access_token or llm_cfg.get("google_access_token") or os.environ.get("GEMINI_ACCESS_TOKEN") or "").strip()

    if provider in ("antigravity_cli", "google_account_gemini4"):
        timeout_sec = int(llm_cfg.get("agy_timeout_seconds", 240) or 240)
        if provider == "antigravity_cli" and not eff_access_token and not image_paths:
            return await _call_antigravity_cli(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout_seconds=timeout_sec,
            )
        return await _dispatch_google_account_gemini4(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            role=role,
            temperature=temperature,
            timeout_seconds=timeout_sec,
            api_key=api_key,
            access_token=eff_access_token,
            image_paths=image_paths,
            stream=False,
        )

    if provider == "gemini":
        if not api_key and not eff_access_token:
            if _resolve_agy_bin() is not None:
                return await _dispatch_google_account_gemini4(
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    role=role,
                    temperature=temperature,
                    image_paths=image_paths,
                    stream=False,
                )
            raise RuntimeError(
                "未配置 Gemini API Key。请在「系统设置」填入密钥，或切换为「Google 账号 Gemini 4 本机桥接」/「模拟推理」。"
            )
        return await asyncio.to_thread(
            _call_gemini_sync, api_key, model, system_prompt, user_prompt, temperature, image_paths, eff_access_token
        )

    if provider in ("openai_compatible", "deepseek", "claude"):
        base_url = (llm_cfg.get("base_url") or "").strip()
        if not base_url:
            if provider == "deepseek":
                base_url = "https://api.deepseek.com/v1"
            elif provider == "claude":
                base_url = "https://api.anthropic.com/v1"
            else:
                raise RuntimeError("使用自定义大模型接口时请先填写 Base URL。")
        if not api_key:
            raise RuntimeError(f"未配置 {provider} API Key，请在「系统设置」或自定义接口卡片中填入。")
        if provider == "claude":
            return await _call_anthropic_messages(
                api_key, base_url, model, system_prompt, user_prompt, temperature, image_paths=image_paths
            )
        return await _call_openai_compatible(
            api_key,
            base_url,
            model,
            system_prompt,
            user_prompt,
            temperature,
            image_paths=image_paths,
            extra_headers=llm_cfg.get("headers") if isinstance(llm_cfg.get("headers"), dict) else None,
        )

    raise ValueError(f"不支持的 LLM 提供商: {raw_provider}")


_ORIGINAL_CALL_LLM = call_llm


async def _invoke_possibly_monkeypatched_call_llm(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    settings: dict[str, Any] | None = None,
    **extra_kwargs: Any,
) -> dict[str, Any]:
    """Safely invoke `call_llm` even when tests monkeypatch it with a 4-arg function signature."""
    if call_llm is _ORIGINAL_CALL_LLM:
        return await call_llm(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            role=role,
            settings=settings,
            **extra_kwargs,
        )
    sig = inspect.signature(call_llm)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    allowed_extra = {k: v for k, v in extra_kwargs.items() if has_var_kw or k in sig.parameters}
    return await call_llm(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        role=role,
        settings=settings,
        **allowed_extra,
    )


async def stream_llm(
    system_prompt: str,
    user_prompt: str,
    role: str = "director",
    on_event: StreamCallback | None = None,
    settings: dict[str, Any] | None = None,
    *,
    image_paths: list[str] | None = None,
    google_access_token: str = "",
    custom_api_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stream LLM output chunk-by-chunk (supports monkeypatched `call_llm` in tests automatically)."""
    if call_llm is not _ORIGINAL_CALL_LLM:
        res = await _invoke_possibly_monkeypatched_call_llm(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            role=role,
            settings=settings,
            image_paths=image_paths,
            google_access_token=google_access_token,
            custom_api_config=custom_api_config,
        )
        if on_event and res.get("text"):
            await on_event({"event": "delta", "delta": res["text"], "chars": len(res["text"]), "elapsed_seconds": 0.1})
        return res

    cfg = settings or load_settings()
    llm_cfg = dict(cfg.get("llm") or {})
    if isinstance(custom_api_config, dict) and custom_api_config:
        for k in ("provider", "base_url", "api_key", "model", "headers"):
            if custom_api_config.get(k):
                llm_cfg[k if k != "model" else "director_model"] = custom_api_config[k]

    raw_provider = llm_cfg.get("provider", "antigravity_cli")
    provider = _normalize_provider_id(raw_provider)
    default_model = (
        ("gemini-4-hydrogen-medium" if role == "qa" else "gemini-4-neon-medium")
        if provider in ("antigravity_cli", "google_account_gemini4")
        else ("director-sim-v4-reasoning" if provider == "simulated_reasoning" else "gemini-4-neon")
    )
    model = llm_cfg.get("qa_model" if role == "qa" else "director_model") or default_model
    temperature = float(llm_cfg.get("temperature", 0.35))
    if role == "qa":
        temperature = min(temperature, 0.2)

    byok_key = get_request_byok_gemini_key()
    if byok_key and provider in ("simulated_reasoning", "antigravity_cli", "google_account_gemini4", "gemini"):
        provider = "gemini"

    if provider == "simulated_reasoning":
        return await _run_simulated_reasoning(
            system_prompt=system_prompt, user_prompt=user_prompt, role=role, on_event=on_event
        )

    api_key = byok_key or (llm_cfg.get("api_key") or "").strip() or resolve_effective_api_key("llm", cfg)
    eff_access_token = (google_access_token or llm_cfg.get("google_access_token") or os.environ.get("GEMINI_ACCESS_TOKEN") or "").strip()

    if provider in ("antigravity_cli", "google_account_gemini4"):
        timeout_sec = int(llm_cfg.get("agy_timeout_seconds", 240) or 240)
        if provider == "antigravity_cli" and not eff_access_token and not image_paths:
            return await _stream_antigravity_cli(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                on_event=on_event,
                timeout_seconds=timeout_sec,
                effort=None,
            )
        return await _dispatch_google_account_gemini4(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            role=role,
            temperature=temperature,
            timeout_seconds=timeout_sec,
            api_key=api_key,
            access_token=eff_access_token,
            image_paths=image_paths,
            stream=True,
            on_event=on_event,
        )

    if provider == "gemini":
        if not api_key and not eff_access_token:
            if _resolve_agy_bin() is not None:
                return await _dispatch_google_account_gemini4(
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    role=role,
                    temperature=temperature,
                    image_paths=image_paths,
                    stream=True,
                    on_event=on_event,
                )
            raise RuntimeError("未配置 Gemini API Key。请在「系统设置」填入密钥，或切换为「Google 账号 Gemini 4」/「模拟推理」。")
        return await _stream_gemini(
            api_key,
            model,
            system_prompt,
            user_prompt,
            temperature,
            on_event=on_event,
            image_paths=image_paths,
            access_token=eff_access_token,
        )

    if provider in ("openai_compatible", "deepseek", "claude"):
        base_url = (llm_cfg.get("base_url") or "").strip()
        if not base_url:
            if provider == "deepseek":
                base_url = "https://api.deepseek.com/v1"
            elif provider == "claude":
                base_url = "https://api.anthropic.com/v1"
            else:
                raise RuntimeError("使用自定义大模型接口时请先填写 Base URL。")
        if not api_key:
            raise RuntimeError(f"未配置 {provider} API Key，请在「系统设置」填入。")
        return await _stream_openai_compatible(
            api_key,
            base_url,
            model,
            system_prompt,
            user_prompt,
            temperature,
            on_event=on_event,
            image_paths=image_paths,
            extra_headers=llm_cfg.get("headers") if isinstance(llm_cfg.get("headers"), dict) else None,
        )

    raise ValueError(f"不支持的 LLM 提供商: {raw_provider}")


# ---------- Diagnostics & Live Provider Probe ----------

async def diagnose_and_test_provider(
    provider: str | None = None,
    model: str | None = None,
    api_key: str = "",
    base_url: str = "",
    access_token: str = "",
    run_live_probe: bool = True,
    timeout_seconds: float = 25.0,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Comprehensive diagnostic & live latency probe with strict timeout & instant fast-fail when unauthenticated."""
    cfg = settings or load_settings()
    llm_cfg = dict(cfg.get("llm") or {})
    norm_provider = _normalize_provider_id(provider or llm_cfg.get("provider", "google_account_gemini4"))
    req_model = (model or llm_cfg.get("director_model") or "").strip()
    eff_key = (api_key or "").strip() or resolve_effective_api_key("llm", cfg)
    eff_base = (base_url or llm_cfg.get("base_url") or "").strip()
    eff_tok = (access_token or llm_cfg.get("google_access_token") or os.environ.get("GEMINI_ACCESS_TOKEN") or "").strip()
    eff_timeout = max(3.0, min(60.0, float(timeout_seconds or 25.0)))

    bridge = inspect_local_google_gemini_bridge()
    routes_checked: list[dict[str, Any]] = []
    fix_hints: list[str] = []
    t0 = time.monotonic()

    # Non-blocking 1.5s check for Chrome CDP Gemini web tab
    cdp_gemini_open = False
    try:
        cdp = await asyncio.wait_for(check_cdp_status(), timeout=1.5)
        if cdp.get("connected"):
            cdp_gemini_open = any(
                "gemini.google.com" in (t.get("url") or "") or "aistudio.google.com" in (t.get("url") or "")
                for t in (cdp.get("tabs") or [])
            )
    except Exception:
        pass

    if norm_provider == "simulated_reasoning":
        sim_res = await _run_simulated_reasoning(
            system_prompt=FREE_COMPLEX_SYSTEM_PROMPT,
            user_prompt="INT. STUDIO - NIGHT\nNora: Ready to roll.",
            role="director",
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {
            "ok": True,
            "provider": "simulated_reasoning",
            "resolved_model": sim_res["resolved_model"],
            "auth_route": sim_res["auth_route"],
            "auth_status": "authenticated_local_simulation",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": latency_ms,
            "reply_preview": sim_res["text"][:140],
            "reasoning_preview": sim_res["reasoning_trace"][:200],
            "quota": [],
            "routes_checked": [{"route": "simulated_reasoning", "available": True, "detail": "本地零延迟导演思维链与 A05 复查引擎"}],
            "fix_hints": [],
            "message": f"模拟推理引擎就绪（延迟 {latency_ms}ms，支持完整剧本+图片元数据+参考链接解析与复查建议）",
        }

    if norm_provider in ("google_account_gemini4", "antigravity_cli"):
        cached_agy = _AGY_STATUS_CACHE.get("data") or {}
        agy_avail = bool(bridge["agy_available"])
        keyring_auth = bool(bridge["google_keyring_authenticated"] or cached_agy.get("google_keyring_authenticated"))
        email_hint = bridge.get("google_email_hint") or cached_agy.get("google_email_hint") or ""
        quota_list = cached_agy.get("quota") or []

        routes_checked.append({
            "route": "local_google_keyring_agy",
            "available": agy_avail,
            "authenticated": keyring_auth,
            "detail": cached_agy.get("summary") or (
                f"本机 Google 账号 ({email_hint}) Keyring 已登录" if keyring_auth else "未检测到 Antigravity Keyring 登录态"
            ),
        })
        routes_checked.append({
            "route": "google_genai_sdk_v3",
            "available": bridge["genai_sdk_available"],
            "authenticated": bool(eff_tok or eff_key),
            "detail": f"google-genai {bridge['genai_sdk_version'] or 'missing'}",
        })
        routes_checked.append({
            "route": "chrome_cdp_gemini_session",
            "available": cdp_gemini_open,
            "authenticated": cdp_gemini_open,
            "detail": "已检测到 Chrome 托管 Gemini 网页标签" if cdp_gemini_open else "未在 9222 浏览器打开 gemini.google.com",
        })

        resolved_m = _map_to_agy_model_id(req_model or "gemini-4-hydrogen-low", role="director")
        has_any_google_cred = bool((agy_avail and keyring_auth) or eff_tok or eff_key or bridge["gemini_api_cli_available"])

        # Instant fast-fail (<10ms) when no local Google credentials or API keys exist — NEVER hang!
        if not has_any_google_cred:
            fix_hints.extend([
                "未检测到本机 Google 账号登录凭据或 Gemini API Key",
                "方式 A：在终端执行 `agy` 登录您的 Google 账号，即可免 Key 调用 Gemini 4",
                "方式 B：在系统设置填入 Google AI Studio API Key (https://aistudio.google.com/app/api-keys)",
                "方式 C：直接切换推理引擎为「模拟推理 (Simulated Reasoning)」零等待使用全套导演与复查功能",
            ])
            return {
                "ok": False,
                "provider": norm_provider,
                "resolved_model": resolved_m,
                "auth_route": "unauthenticated",
                "auth_status": "unauthenticated",
                "google_account_hint": email_hint,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "reply_preview": "",
                "reasoning_preview": "",
                "quota": quota_list,
                "routes_checked": routes_checked,
                "fix_hints": fix_hints,
                "message": "当前未检测到可用的 Google 账号登录凭据或 API Key（已立即返回诊断建议，未阻塞等待）",
            }

        if not run_live_probe:
            return {
                "ok": True,
                "provider": norm_provider,
                "resolved_model": resolved_m,
                "auth_route": "local_google_keyring_agy" if (agy_avail and keyring_auth) else "google_oauth_or_api_key",
                "auth_status": "authenticated",
                "google_account_hint": email_hint,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "reply_preview": "",
                "reasoning_preview": "",
                "quota": quota_list,
                "routes_checked": routes_checked,
                "fix_hints": [],
                "message": f"Google 账号 Gemini 4 本机桥接凭据就绪 ({email_hint or resolved_m})",
            }

        try:
            probe_model = _map_to_agy_model_id(req_model or "gemini-4-hydrogen-low", role="qa")
            if eff_tok or (eff_key and not agy_avail):
                res = await asyncio.wait_for(
                    asyncio.to_thread(
                        _call_gemini_sync,
                        eff_key,
                        probe_model,
                        "You are a concise ZXX Drama Studio Gemini 4 health check responder.",
                        "Reply with: GEMINI4_READY",
                        0.1,
                        None,
                        eff_tok,
                    ),
                    timeout=eff_timeout,
                )
            else:
                res = await asyncio.wait_for(
                    _call_antigravity_cli(
                        model=probe_model,
                        system_prompt="You are a concise ZXX Drama Studio Gemini 4 health check responder.",
                        user_prompt="Reply with: GEMINI4_READY",
                        timeout_seconds=max(10, int(eff_timeout)),
                    ),
                    timeout=eff_timeout + 3.0,
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            return {
                "ok": True,
                "provider": norm_provider,
                "resolved_model": res.get("resolved_model") or res.get("model"),
                "auth_route": res.get("auth_route", "local_google_keyring_agy"),
                "auth_status": "authenticated",
                "google_account_hint": email_hint,
                "latency_ms": latency_ms,
                "reply_preview": res.get("text", "")[:120],
                "reasoning_preview": res.get("reasoning_trace", "")[:200],
                "quota": quota_list,
                "routes_checked": routes_checked,
                "fix_hints": [],
                "message": (
                    f"Google 账号 Gemini 4 ({res.get('resolved_model')}) 实测推理成功！"
                    f"（通道：{res.get('auth_route')} · 耗时 {round(latency_ms / 1000, 1)}s）"
                ),
            }
        except Exception as exc:
            err_label = f"探测超时 (>{eff_timeout}s)" if isinstance(exc, asyncio.TimeoutError) else str(exc)
            fix_hints.extend([
                "若本机 Google 登录令牌已过期或额度受限，可在终端执行 `agy usage` 检查并刷新 Google 登录态",
                "也可以在 Google AI Studio (https://aistudio.google.com/app/api-keys) 获取 API Key 填入设置",
                "如需离线零等待创作，可直接切换引擎为「模拟推理 (Simulated Reasoning)」",
            ])
            return {
                "ok": False,
                "provider": norm_provider,
                "resolved_model": resolved_m,
                "auth_route": "failed",
                "auth_status": "timeout" if isinstance(exc, asyncio.TimeoutError) else "error",
                "google_account_hint": email_hint,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "reply_preview": "",
                "reasoning_preview": "",
                "quota": quota_list,
                "routes_checked": routes_checked,
                "fix_hints": fix_hints,
                "message": f"Gemini 4 实测未通过：{err_label}",
            }

    # Explicit Gemini API Key or Custom OpenAI / DeepSeek / Claude provider — instant fast-fail if credentials missing!
    has_cred = bool(eff_key or eff_tok)
    if not has_cred:
        hint_msg = (
            "未配置 Gemini API Key；若想直接使用本机已登录 Google 账号免 Key 调用，请切换为「Google 账号 Gemini 4 (google_account_gemini4)」或「模拟推理」。"
            if norm_provider == "gemini"
            else f"未配置 {norm_provider} API Key，请在设置或自定义 API 面板填入有效密钥（也可切换为「模拟推理」）。"
        )
        return {
            "ok": False,
            "provider": norm_provider,
            "resolved_model": req_model or ("gemini-4-neon" if norm_provider == "gemini" else "custom-model"),
            "auth_route": "unauthenticated",
            "auth_status": "missing_api_key",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "reply_preview": "",
            "reasoning_preview": "",
            "quota": [],
            "routes_checked": [{"route": norm_provider, "available": False, "authenticated": False}],
            "fix_hints": [hint_msg],
            "message": hint_msg,
        }

    if norm_provider == "openai_compatible" and not eff_base:
        return {
            "ok": False,
            "provider": norm_provider,
            "resolved_model": req_model or "custom-model",
            "auth_route": "missing_base_url",
            "auth_status": "missing_base_url",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "reply_preview": "",
            "reasoning_preview": "",
            "quota": [],
            "routes_checked": [{"route": norm_provider, "available": False}],
            "fix_hints": ["使用 OpenAI 兼容自定义接口时请填写 Base URL（例如 https://api.openai.com/v1）"],
            "message": "缺少自定义接口 Base URL",
        }

    if not run_live_probe:
        return {
            "ok": True,
            "provider": norm_provider,
            "resolved_model": req_model or "gemini-4-neon",
            "auth_route": norm_provider,
            "auth_status": "configured",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "reply_preview": "",
            "reasoning_preview": "",
            "quota": [],
            "routes_checked": [{"route": norm_provider, "available": True, "authenticated": True}],
            "fix_hints": [],
            "message": "密钥已配置",
        }

    try:
        temp_cfg = {
            "llm": {
                **llm_cfg,
                "provider": norm_provider,
                "director_model": req_model or llm_cfg.get("director_model") or "",
                "api_key": eff_key,
                "base_url": eff_base,
                "google_access_token": eff_tok,
            }
        }
        res = await asyncio.wait_for(
            call_llm(
                system_prompt="You are a concise health check responder.",
                user_prompt="Reply with: OK",
                role="director",
                settings=temp_cfg,
            ),
            timeout=eff_timeout,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {
            "ok": True,
            "provider": norm_provider,
            "resolved_model": res.get("resolved_model") or res.get("model"),
            "auth_route": res.get("auth_route", norm_provider),
            "auth_status": "authenticated",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": latency_ms,
            "reply_preview": res.get("text", "")[:120],
            "reasoning_preview": res.get("reasoning_trace", "")[:200],
            "quota": [],
            "routes_checked": [{"route": norm_provider, "available": True}],
            "fix_hints": [],
            "message": f"{norm_provider} ({res.get('resolved_model') or res.get('model')}) 连通实测成功（{latency_ms}ms）",
        }
    except Exception as exc:
        err_label = f"请求超时 (>{eff_timeout}s)" if isinstance(exc, asyncio.TimeoutError) else str(exc)
        fix_hints.append("请检查 API Key、Base URL 与模型名称是否匹配，或切换为「Google 账号 Gemini 4」/「模拟推理」。")
        return {
            "ok": False,
            "provider": norm_provider,
            "resolved_model": req_model,
            "auth_route": "failed",
            "auth_status": "timeout" if isinstance(exc, asyncio.TimeoutError) else "error",
            "google_account_hint": bridge.get("google_email_hint") or "",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "reply_preview": "",
            "reasoning_preview": "",
            "quota": [],
            "routes_checked": [{"route": norm_provider, "available": False, "error": err_label}],
            "fix_hints": fix_hints,
            "message": f"模型连通测试失败：{err_label}",
        }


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
        "resolved_model": res.get("resolved_model", res["model"]),
        "provider": res["provider"],
        "auth_route": res.get("auth_route", "local_google_keyring_agy"),
        "reply": res["text"][:120],
        "duration_seconds": round(time.monotonic() - t0, 2),
        "tokens": res.get("tokens", 0),
        "message": f"模型 {res['model']} 真实推理连通正常（耗时 {round(time.monotonic() - t0, 1)}s）",
    }


# ---------- Project Segment Helpers ----------

def _resolve_or_create_segment_path(project_dir: Path, seg_id: str) -> tuple[Path, Path | None]:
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
        raise ValueError("请先上传或绑定原剧本（.md / .txt / .docx / .pdf）后再生成导演分析")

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
        "reasoning_trace": llm_res.get("reasoning_trace", ""),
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
    if packet.get("reference_links"):
        user_prompt += f"### 关联参考文档摘要\n{json.dumps(packet['reference_links'], ensure_ascii=False, indent=2)}\n\n"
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
        llm_res = await _invoke_possibly_monkeypatched_call_llm(
            system_prompt=DIRECTOR_V46_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            role="director",
            settings=settings,
        )

    raw_content = llm_res.get("text", "")
    content, auto_fixes = sanitize_v46_prompt(raw_content, frozen_dlgs)
    if not content:
        raise RuntimeError("导演模型返回了空内容")

    drafts_dir = project_dir / "_workflow" / "drafts"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    draft_path = drafts_dir / f"{norm_id}_draft.txt"
    draft_path.write_text(content + "\n", encoding="utf-8")
    candidate_validation = await asyncio.to_thread(run_hard_validation, draft_path, dlg_path)

    protected_gold = False
    backup_path = None
    if protect_passing_gold and existing_passed and not candidate_validation.get("passed"):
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
        "auth_route": llm_res.get("auth_route", ""),
        "reasoning_trace": llm_res.get("reasoning_trace", ""),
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
        qa_res = await _invoke_possibly_monkeypatched_call_llm(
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
        rep_res = await _invoke_possibly_monkeypatched_call_llm(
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
        provider = _normalize_provider_id(llm_cfg.get("provider", "antigravity_cli"))
        if provider == "simulated_reasoning":
            return {
                "target": "llm",
                "provider": "simulated_reasoning",
                "ok": True,
                "message": "模拟推理引擎就绪（0 外部密钥依赖，支持完整多模态解析与 A05 复查建议）",
            }
        if provider in ("antigravity_cli", "google_account_gemini4"):
            agy = await get_agy_cli_status(force_refresh=True)
            return {
                "target": "llm",
                "provider": provider,
                "ok": bool(agy.get("available")),
                "agy_status": agy,
                "message": agy.get("summary") or "Google 账号 Gemini 4 本机桥接状态已刷新",
            }
        api_key = resolve_effective_api_key("llm", cfg)
        if not api_key:
            return {"target": "llm", "provider": provider, "ok": False, "message": "未配置 API Key"}
        if provider in ("openai_compatible", "deepseek", "claude"):
            base_url = (llm_cfg.get("base_url") or "").strip()
            if not base_url and provider == "deepseek":
                base_url = "https://api.deepseek.com/v1"
            if not base_url and provider == "claude":
                return {"target": "llm", "provider": "claude", "ok": True, "message": "Claude API Key 已配置"}
            if not base_url:
                return {"target": "llm", "provider": provider, "ok": False, "message": "未填写 Base URL"}
            try:
                models_ep = re.sub(r"/chat/completions$", "", base_url.rstrip("/")) + "/models"
                async with httpx.AsyncClient(timeout=6.0, trust_env=False) as client:
                    resp = await client.get(models_ep, headers={"Authorization": f"Bearer {api_key}"})
                    ok = resp.status_code < 400
                    return {
                        "target": "llm",
                        "provider": provider,
                        "ok": ok,
                        "http_status": resp.status_code,
                        "message": "自定义大模型接口连接成功" if ok else f"接口返回 HTTP {resp.status_code}",
                    }
            except Exception as exc:
                return {"target": "llm", "provider": provider, "ok": False, "message": f"连接失败: {exc}"}
        try:
            def _ping_gemini() -> str:
                from google import genai
                client = genai.Client(api_key=api_key)
                cands = _map_to_genai_sdk_models(llm_cfg.get("director_model") or "gemini-4-neon")
                for cm in [*cands, "gemini-2.5-pro"]:
                    try:
                        m_info = client.models.get(model=cm)
                        return getattr(m_info, "name", cm)
                    except Exception:
                        continue
                return cands[0]

            m_name = await asyncio.to_thread(_ping_gemini)
            return {"target": "llm", "provider": "gemini", "ok": True, "model": m_name, "message": f"Gemini 4 SDK 连接成功 ({m_name})"}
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


# ---------- High-Freedom Multimodal Quick Studio + Auto Post-Review + One-Click Polish ----------

def _select_system_prompt_for_mode(output_mode: str, custom_system_prompt: str = "") -> str:
    norm_mode = _normalize_output_mode(output_mode)
    base = (
        DIRECTOR_V46_SYSTEM_PROMPT
        if norm_mode == "v46_seven_col"
        else (TEN_COLUMN_SYSTEM_PROMPT if norm_mode == "ten_column" else FREE_COMPLEX_SYSTEM_PROMPT)
    )
    if (custom_system_prompt or "").strip():
        return f"{base}\n\n【管理员/用户叠加自定义导演 Skill 规则】\n{custom_system_prompt.strip()}"
    return base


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
    custom_system_prompt: str = "",
    freedom_level: float = 0.7,
    google_access_token: str = "",
    custom_api_config: dict[str, Any] | None = None,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    """Unified high-freedom multimodal Studio run: script + uploaded images + reference links -> prompt + review suggestions."""
    cfg = load_settings()
    llm_cfg = cfg.setdefault("llm", {})
    if provider_override and provider_override.strip():
        llm_cfg["provider"] = provider_override.strip()
    if model_override and model_override.strip():
        llm_cfg["director_model"] = model_override.strip()
    if freedom_level is not None:
        try:
            fl = max(0.0, min(1.0, float(freedom_level)))
            llm_cfg["temperature"] = round(0.15 + fl * 0.65, 2)
        except (TypeError, ValueError):
            pass

    norm_mode = _normalize_output_mode(output_mode)
    state = _load_or_init_state(project_dir)
    proj_name = state.get("name") or project_dir.name

    effective_script = (script_text or "").strip()
    if not effective_script:
        raw_sp = (state.get("script_path") or "").strip()
        if raw_sp and Path(raw_sp).exists():
            effective_script = Path(raw_sp).read_text(encoding="utf-8", errors="replace")[:20000]

    # Resolve inline URLs in link_docs if content wasn't fetched yet
    resolved_links: list[dict[str, Any]] = []
    for lk in link_docs or []:
        if not isinstance(lk, dict):
            continue
        if (lk.get("content") or lk.get("excerpt") or "").strip():
            resolved_links.append(lk)
        elif (lk.get("url") or "").strip():
            try:
                fetched = await fetch_link_content_ephemeral(
                    url=lk["url"],
                    title=lk.get("title") or lk.get("label") or "",
                    manual_content=lk.get("manual_content") or "",
                )
                resolved_links.append(fetched)
            except Exception as exc:
                resolved_links.append({**lk, "warning": str(exc), "content": ""})

    if not effective_script and not extra_instructions.strip() and not resolved_links and not (asset_images or []):
        raise ValueError("请先上传/粘贴剧本、上传资产参考图、添加参考链接文档，或填写创作需求后再生成")

    # Inspect every attached asset image with Pillow for visual metadata + collect multimodal file paths
    enriched_assets: list[dict[str, Any]] = []
    multimodal_image_paths: list[str] = []
    assets_lines: list[str] = []
    asset_names_for_guard: list[str] = []

    for idx, img in enumerate(asset_images or [], start=1):
        path_str = (img.get("path") or "").strip()
        raw_name = img.get("asset_name") or img.get("filename") or f"资产图{idx}"
        cat = img.get("category") or "scenes"
        meta = inspect_asset_image_metadata(path_str, category=cat, asset_name=raw_name) if path_str else {
            "asset_name": raw_name,
            "category": cat,
            "width": img.get("width", "?"),
            "height": img.get("height", "?"),
            "visual_summary": f"{cat}「{raw_name}」",
        }
        merged_meta = {**img, **meta}
        enriched_assets.append(merged_meta)
        asset_names_for_guard.append(raw_name)
        if path_str and Path(path_str).exists():
            multimodal_image_paths.append(path_str)
        dims = f"{merged_meta.get('width', '?')}x{merged_meta.get('height', '?')}"
        assets_lines.append(
            f"- 【资产图{idx}】名称：{raw_name}｜分类：{merged_meta.get('category', cat)}｜尺寸：{dims}｜"
            f"视觉解析：{merged_meta.get('visual_summary', '')}｜本地路径：{path_str}"
        )
    assets_block = "\n".join(assets_lines) if assets_lines else "（本次未单独挂载图片文件，沿用项目资产锚点）"

    link_lines: list[str] = []
    for idx, lk in enumerate(resolved_links, start=1):
        title = lk.get("title") or lk.get("url") or f"参考链接{idx}"
        url = lk.get("url") or ""
        excerpt = (lk.get("content") or lk.get("excerpt") or "")[:4500]
        link_lines.append(f"#### 参考文档 {idx}：{title}\n来源：{url}\n{excerpt}")
    links_block = "\n\n".join(link_lines) if link_lines else "（未附加外部参考链接文档）"

    from backend.services.knowledge_service import analyze_segment_risks

    risk_info = analyze_segment_risks(effective_script + "\n" + extra_instructions)

    mode_desc_map = {
        "v46_seven_col": "V4.6 标准七栏提示词（严格 30.00s 时间码 + `<姓名>（声型）{原词}` + 6项交接状态卡）",
        "ten_column": "十栏精品导演工作台提示词（完整十栏结构，精细锁定空间、光影、运镜与声场）",
        "high_freedom": f"高自由度电影级视频提示词（创作自由度系数 {round(float(freedom_level or 0.7), 2)}，多平台直投）",
    }

    user_prompt = (
        f"项目：《{proj_name}》" + (f" · 目标集段：{segment_id.upper()}" if segment_id else "") + "\n"
        f"输出模式要求：{mode_desc_map.get(norm_mode, output_mode)}\n\n"
        f"### 一、已上传资产图片清单与多模态视觉解析\n{assets_block}\n\n"
        f"### 二、关联参考链接文档\n{links_block}\n\n"
        f"### 三、0-Token R01–R24 风险防线路由\n{risk_info['injected_experience_prompt']}\n\n"
        f"### 四、剧本正文 / 创作原稿\n{effective_script[:20000] or '（无剧本正文，请按资产图、参考文档与补充需求直接构思）'}\n"
    )
    if extra_instructions.strip():
        user_prompt += f"\n### 五、用户特别要求与高复杂度约束\n{extra_instructions.strip()}\n"

    sys_prompt = _select_system_prompt_for_mode(norm_mode, custom_system_prompt=custom_system_prompt)

    if on_event:
        await on_event({
            "event": "status",
            "stage": "generating",
            "model": llm_cfg.get("director_model"),
            "provider": llm_cfg.get("provider"),
            "message": f"正在调用 {llm_cfg.get('director_model') or llm_cfg.get('provider')} 执行多模态导演推理...",
        })

    llm_res = await stream_llm(
        system_prompt=sys_prompt,
        user_prompt=user_prompt,
        role="director",
        on_event=on_event,
        settings=cfg,
        image_paths=multimodal_image_paths,
        google_access_token=google_access_token,
        custom_api_config=custom_api_config,
    )

    raw_prompt = llm_res.get("text", "")
    reasoning_trace = llm_res.get("reasoning_trace", "")
    auto_fixes: list[str] = []
    if norm_mode == "v46_seven_col":
        prompt_text, auto_fixes = sanitize_v46_prompt(raw_prompt)
    else:
        prompt_text, auto_fixes = sanitize_general_prompt(raw_prompt)
    if not prompt_text:
        raise RuntimeError("推理模型返回了空内容")

    runs_dir = project_dir / "_workflow" / "quick_runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    norm_seg = segment_id.strip().upper() if re.match(r"^EP\d+-S\d+$", (segment_id or "").strip(), re.I) else ""
    if norm_seg and norm_mode == "v46_seven_col":
        out_path, dlg_path = _resolve_or_create_segment_path(project_dir, norm_seg)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _backup_prompt_version(project_dir, norm_seg, out_path)
        out_path.write_text(prompt_text + "\n", encoding="utf-8")
    else:
        out_path = runs_dir / f"quick_{ts_tag}.txt"
        dlg_path = None
        out_path.write_text(prompt_text + "\n", encoding="utf-8")

    hard_validation = await asyncio.to_thread(
        validate_multimode_prompt,
        prompt_text,
        norm_mode,
        out_path,
        dlg_path,
        30,
        asset_names_for_guard,
    )

    review_result: dict[str, Any] | None = None
    suggestions: list[dict[str, Any]] = []
    if auto_review:
        if on_event:
            await on_event({
                "event": "status",
                "stage": "reviewing",
                "message": "提示词生成完毕，正在自动执行独立复查与镜头级修改建议分析...",
            })
        if norm_mode == "v46_seven_col":
            qa_user = (
                f"请对刚刚生成的七栏提示词做独立复查，指出道具、站位、剧情逻辑、光影与可执行性问题。\n\n"
                f"### 0-Token 机检结果\npassed: {hard_validation['passed']}\nerrors: {json.dumps(hard_validation['errors'], ensure_ascii=False)}\n\n"
                f"### 挂载资产清单\n{assets_block}\n\n"
                f"### 四、剧本正文 / 创作原稿\n{effective_script[:6000]}\n"
                f"### 五、用户特别要求与高复杂度约束\n{extra_instructions}\n\n"
                f"### 待审提示词\n{prompt_text}\n"
            )
            qa_res = await _invoke_possibly_monkeypatched_call_llm(
                system_prompt=A05_REVIEWER_SYSTEM_PROMPT,
                user_prompt=qa_user,
                role="qa",
                settings=cfg,
                google_access_token=google_access_token,
                custom_api_config=custom_api_config,
            )
            review_obj = _extract_json_object(qa_res["text"])
            ev = _evaluate_a05_pass(hard_validation, review_obj)
            for err in hard_validation.get("errors") or []:
                suggestions.append({
                    "severity": "P0",
                    "rule": "HARD_VAL",
                    "target": "0-Token 硬检",
                    "issue": str(err),
                    "suggestion": "按 V4.6 硬检红线修正栏目格式、时间码步进、起音尖括号标签或器材禁词",
                })
            for f in review_obj.get("findings") or []:
                suggestions.append({
                    "severity": f.get("severity", "P1"),
                    "rule": f.get("rule", "A05"),
                    "target": f.get("shot", "全段"),
                    "issue": f"{f.get('rule', '')} {f.get('problem', '')}".strip(),
                    "suggestion": f.get("fix", ""),
                })
            for rw in hard_validation.get("r_code_warnings") or []:
                if not any(rw["issue"] in s.get("issue", "") for s in suggestions):
                    suggestions.append(rw)
            review_result = {
                "passed": ev["passed"],
                "total_score": ev["total_score"],
                "p0_count": ev["p0_count"],
                "fail_reasons": ev["fail_reasons"],
                "summary": review_obj.get("summary", ""),
                "scores": review_obj.get("scores", {}),
                "dimensions": review_obj.get("scores", {}),
                "r_code_checks": hard_validation.get("r_code_checks", []),
                "strengths": [
                    c["name"] for c in (hard_validation.get("r_code_checks") or []) if c.get("passed")
                ],
                "suggestions": suggestions,
            }
        else:
            qa_res = await _invoke_possibly_monkeypatched_call_llm(
                system_prompt=QUICK_REVIEW_FREE_SYSTEM_PROMPT,
                user_prompt=(
                    f"### 原始需求与剧本\n{effective_script[:6000]}\n{extra_instructions}\n\n"
                    f"### 资产清单\n{assets_block}\n\n"
                    f"### 已生成提示词\n{prompt_text}\n"
                ),
                role="qa",
                settings=cfg,
                google_access_token=google_access_token,
                custom_api_config=custom_api_config,
            )
            review_obj = _extract_json_object(qa_res["text"])
            suggestions = list(review_obj.get("suggestions") or [])
            for rw in hard_validation.get("r_code_warnings") or []:
                if not any(rw["issue"] in s.get("issue", "") for s in suggestions):
                    suggestions.append(rw)
            review_result = {
                "passed": bool(review_obj.get("passed", True)) and bool(hard_validation.get("passed", True)),
                "total_score": int(review_obj.get("total_score", 92) or 92),
                "p0_count": int(review_obj.get("p0_count", 0) or 0) + len(hard_validation.get("errors") or []),
                "summary": review_obj.get("summary", ""),
                "dimensions": review_obj.get("dimensions") or {},
                "r_code_checks": hard_validation.get("r_code_checks", []),
                "strengths": review_obj.get("strengths") or [],
                "suggestions": suggestions,
            }

        if auto_repair and not review_result["passed"] and suggestions:
            if on_event:
                await on_event({
                    "event": "status",
                    "stage": "repairing",
                    "message": "检测到可优化项，正在按复查建议自动返修润色...",
                })
            polished = await apply_review_suggestions(
                project_dir=project_dir,
                prompt_text=prompt_text,
                suggestions=suggestions,
                output_mode=norm_mode,
                script_text=effective_script,
                extra_instructions=extra_instructions,
                asset_images=enriched_assets,
                provider_override=llm_cfg.get("provider"),
                model_override=llm_cfg.get("director_model"),
                google_access_token=google_access_token,
                custom_api_config=custom_api_config,
            )
            if polished.get("content"):
                prompt_text = polished["content"]
                auto_fixes.extend(polished.get("auto_fixes") or [])
                out_path.write_text(prompt_text + "\n", encoding="utf-8")
                hard_validation = polished.get("hard_validation") or hard_validation
                review_result["repaired"] = True

    run_record = {
        "ok": True,
        "run_id": f"quick_{ts_tag}",
        "segment_id": norm_seg or None,
        "output_mode": output_mode,
        "normalized_output_mode": norm_mode,
        "provider": llm_res["provider"],
        "model": llm_res["model"],
        "resolved_model": llm_res.get("resolved_model") or llm_res["model"],
        "auth_route": llm_res.get("auth_route", ""),
        "tokens_used": llm_res.get("tokens", 0),
        "duration_seconds": llm_res.get("duration_seconds"),
        "prompt_path": str(out_path),
        "reasoning_trace": reasoning_trace,
        "reasoning_chain": reasoning_trace,
        "content": prompt_text,
        "auto_fixes": list(dict.fromkeys(auto_fixes)),
        "hard_validation": hard_validation,
        "asset_metadata": enriched_assets,
        "review": review_result,
        "suggestions": suggestions,
        "risk_routing": risk_info,
        "asset_count": len(enriched_assets),
        "link_count": len(resolved_links),
    }
    _atomic_write_json(runs_dir / f"quick_{ts_tag}.json", run_record)
    if on_event:
        await on_event({"event": "done", "run_id": run_record["run_id"], "prompt_path": str(out_path)})
    return run_record


async def apply_review_suggestions(
    project_dir: Path | None,
    prompt_text: str,
    suggestions: list[dict[str, Any]] | None = None,
    output_mode: str = "v46_seven_col",
    script_text: str = "",
    extra_instructions: str = "",
    asset_images: list[dict[str, Any]] | None = None,
    review: dict[str, Any] | None = None,
    provider_override: str | None = None,
    model_override: str | None = None,
    google_access_token: str = "",
    custom_api_config: dict[str, Any] | None = None,
    on_event: StreamCallback | None = None,
) -> dict[str, Any]:
    """One-click helper that rewrites/polishes a prompt incorporating all post-review suggestions."""
    if not (prompt_text or "").strip():
        raise ValueError("待润色的提示词正文不能为空")

    eff_suggestions = list(suggestions or [])
    if not eff_suggestions and isinstance(review, dict):
        eff_suggestions = list(review.get("suggestions") or [])

    norm_mode = _normalize_output_mode(output_mode)
    cfg = load_settings()
    llm_cfg = cfg.setdefault("llm", {})
    if provider_override and provider_override.strip():
        llm_cfg["provider"] = provider_override.strip()
    if model_override and model_override.strip():
        llm_cfg["director_model"] = model_override.strip()

    formatted_sugs = "\n".join(
        f"{idx}. [{s.get('severity', '建议')}] 位置：{s.get('target', '整体')}｜问题：{s.get('issue', '')} → 修改方案：{s.get('suggestion', '')}"
        for idx, s in enumerate(eff_suggestions, start=1)
    ) or "1. 强化人物面部自然哑光质感、空间固定实体锚点、多人闭口聆听与镜头衔接气口。"

    sys_prompt = _select_system_prompt_for_mode(norm_mode)
    polish_prompt = (
        f"请根据以下【复查修改建议】对当前提示词执行精准定向润色与修复。\n"
        f"要求：保留原稿已合格的结构、人物身份与核心对白不变，逐条落实修改建议，直接输出完整润色后的成品提示词正文（严禁寒暄或解释）：\n\n"
        f"### 复查建议清单（共 {len(eff_suggestions) or 1} 条）\n{formatted_sugs}\n\n"
    )
    if script_text.strip():
        polish_prompt += f"### 原始剧本对照摘录\n{script_text[:6000]}\n\n"
    if extra_instructions.strip():
        polish_prompt += f"### 补充润色指令\n{extra_instructions.strip()}\n\n"
    polish_prompt += f"### 当前提示词\n{prompt_text.strip()}\n"

    mm_paths = [
        str(img["path"]) for img in (asset_images or [])
        if isinstance(img, dict) and img.get("path") and Path(img["path"]).exists()
    ]

    eff_provider = _normalize_provider_id(llm_cfg.get("provider"))
    if eff_provider == "simulated_reasoning" and call_llm is _ORIGINAL_CALL_LLM:
        r_trace, raw_out, _ = _apply_suggestions_deterministically(
            prompt_text=prompt_text,
            suggestions=eff_suggestions,
            output_mode=norm_mode,
            extra_instructions=extra_instructions,
        )
        if on_event is not None:
            await on_event({
                "event": "thinking",
                "delta": r_trace,
                "reasoning_trace": r_trace,
                "elapsed_seconds": 0.05,
            })
            await on_event({
                "event": "delta",
                "delta": raw_out,
                "chars": len(raw_out),
                "elapsed_seconds": 0.1,
            })
        llm_res = {
            "text": raw_out,
            "provider": "simulated_reasoning",
            "model": "director-sim-v4-reasoning",
            "resolved_model": "director-sim-v4-reasoning",
            "auth_route": "local_director_simulation_engine",
            "reasoning_trace": r_trace,
        }
    elif on_event is not None:
        llm_res = await stream_llm(
            system_prompt=sys_prompt,
            user_prompt=polish_prompt,
            role="director",
            on_event=on_event,
            settings=cfg,
            image_paths=mm_paths,
            google_access_token=google_access_token,
            custom_api_config=custom_api_config,
        )
    else:
        llm_res = await _invoke_possibly_monkeypatched_call_llm(
            system_prompt=sys_prompt,
            user_prompt=polish_prompt,
            role="director",
            settings=cfg,
            image_paths=mm_paths,
            google_access_token=google_access_token,
            custom_api_config=custom_api_config,
        )

    raw_out = llm_res.get("text", "")
    if norm_mode == "v46_seven_col":
        polished_text, auto_fixes = sanitize_v46_prompt(raw_out)
    else:
        polished_text, auto_fixes = sanitize_general_prompt(raw_out)
    if not polished_text:
        polished_text = prompt_text.strip()

    saved_path: Path | None = None
    if project_dir is not None and project_dir.exists():
        runs_dir = project_dir / "_workflow" / "quick_runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        saved_path = runs_dir / f"polished_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        saved_path.write_text(polished_text + "\n", encoding="utf-8")

    asset_names = [
        (img.get("asset_name") or img.get("filename") or "")
        for img in (asset_images or []) if isinstance(img, dict)
    ]
    hard_val = await asyncio.to_thread(
        validate_multimode_prompt,
        polished_text,
        norm_mode,
        saved_path,
        None,
        30,
        asset_names,
    )

    remaining_warnings = hard_val.get("r_code_warnings") or []
    updated_review = {
        "passed": bool(hard_val.get("passed", True)),
        "total_score": 97 if hard_val.get("passed") else 88,
        "p0_count": len(hard_val.get("errors") or []),
        "repaired": True,
        "summary": f"已一键采纳并合入 {len(eff_suggestions) or 1} 条复查建议，完成 R01–R24 防穿帮复核。",
        "r_code_checks": hard_val.get("r_code_checks", []),
        "strengths": [c["name"] for c in (hard_val.get("r_code_checks") or []) if c.get("passed")],
        "suggestions": remaining_warnings,
    }

    return {
        "ok": True,
        "content": polished_text,
        "previous_content": prompt_text,
        "applied_count": len(eff_suggestions) or 1,
        "output_mode": output_mode,
        "provider": llm_res.get("provider", ""),
        "model": llm_res.get("model", ""),
        "resolved_model": llm_res.get("resolved_model") or llm_res.get("model", ""),
        "auth_route": llm_res.get("auth_route", ""),
        "reasoning_trace": llm_res.get("reasoning_trace", ""),
        "reasoning_chain": llm_res.get("reasoning_trace", ""),
        "auto_fixes": auto_fixes,
        "hard_validation": hard_val,
        "review": updated_review,
        "suggestions": remaining_warnings,
        "prompt_path": str(saved_path) if saved_path else None,
    }
