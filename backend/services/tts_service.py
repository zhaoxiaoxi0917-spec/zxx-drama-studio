"""Gemini 3.8 TTS Multi-Speaker Table-Read Audio Preview service (Interactions API v1beta).

Parses structured `<Speaker>（声型，语言，对象）{台词}` utterances from 7-column / 10-column /
high-freedom drama segments, persists project-wide character voice casting, synthesizes
expressive WAV table reads via `gemini-3.8-flash-tts` or `gemini-3.8-flash-lite-tts`,
and measures real spoken duration against the 30.00s vertical-drama segment budget.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.settings_service import (
    get_request_byok_gemini_key,
    load_settings,
    resolve_effective_api_key,
)
from backend.services.validator_service import SHOT_HEADER_RE, UTTERANCE_TAG_RE

DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_SAMPLE_RATE = 24000
DEFAULT_TARGET_DURATION_SECONDS = 30.0

TTS_MODELS: list[dict[str, str]] = [
    {
        "id": "gemini-3.8-flash-tts",
        "label": "Gemini 3.8 Flash TTS · 高表现力戏剧试读（推荐）",
        "tier": "expressive",
    },
    {
        "id": "gemini-3.8-flash-lite-tts",
        "label": "Gemini 3.8 Flash-Lite TTS · 极速轻量节奏校准",
        "tier": "fast",
    },
]
VALID_TTS_MODELS = {m["id"] for m in TTS_MODELS}

# Official 30 prebuilt Gemini 3.8 TTS studio voices
PREBUILT_TTS_VOICES: list[dict[str, str]] = [
    {"id": "Kore", "descriptor": "Firm", "label": "Kore · Firm（沉稳笃定）"},
    {"id": "Puck", "descriptor": "Upbeat", "label": "Puck · Upbeat（轻快鲜活）"},
    {"id": "Sulafat", "descriptor": "Warm", "label": "Sulafat · Warm（温暖质感）"},
    {"id": "Orus", "descriptor": "Firm", "label": "Orus · Firm（果断低沉）"},
    {"id": "Aoede", "descriptor": "Breezy", "label": "Aoede · Breezy（松弛灵动）"},
    {"id": "Charon", "descriptor": "Informative", "label": "Charon · Informative（叙事清晰）"},
    {"id": "Zephyr", "descriptor": "Bright", "label": "Zephyr · Bright（清亮明快）"},
    {"id": "Fenrir", "descriptor": "Excitable", "label": "Fenrir · Excitable（情绪张力）"},
    {"id": "Leda", "descriptor": "Youthful", "label": "Leda · Youthful（青春细腻）"},
    {"id": "Gacrux", "descriptor": "Mature", "label": "Gacrux · Mature（成熟厚重）"},
    {"id": "Callirrhoe", "descriptor": "Easy-going", "label": "Callirrhoe · Easy-going（自然从容）"},
    {"id": "Autonoe", "descriptor": "Bright", "label": "Autonoe · Bright（爽朗清晰）"},
    {"id": "Enceladus", "descriptor": "Breathy", "label": "Enceladus · Breathy（气声亲密）"},
    {"id": "Iapetus", "descriptor": "Clear", "label": "Iapetus · Clear（字正腔圆）"},
    {"id": "Umbriel", "descriptor": "Easy-going", "label": "Umbriel · Easy-going（松弛克制）"},
    {"id": "Algieba", "descriptor": "Smooth", "label": "Algieba · Smooth（丝滑磁性）"},
    {"id": "Despina", "descriptor": "Smooth", "label": "Despina · Smooth（柔和顺滑）"},
    {"id": "Erinome", "descriptor": "Clear", "label": "Erinome · Clear（清澈干练）"},
    {"id": "Algenib", "descriptor": "Gravelly", "label": "Algenib · Gravelly（沙哑沧桑）"},
    {"id": "Rasalgethi", "descriptor": "Informative", "label": "Rasalgethi · Informative（理性陈述）"},
    {"id": "Laomedeia", "descriptor": "Upbeat", "label": "Laomedeia · Upbeat（明快俏皮）"},
    {"id": "Achernar", "descriptor": "Soft", "label": "Achernar · Soft（轻柔克制）"},
    {"id": "Alnilam", "descriptor": "Firm", "label": "Alnilam · Firm（冷峻强势）"},
    {"id": "Schedar", "descriptor": "Even", "label": "Schedar · Even（平稳克制）"},
    {"id": "Pulcherrima", "descriptor": "Forward", "label": "Pulcherrima · Forward（犀利直率）"},
    {"id": "Achird", "descriptor": "Friendly", "label": "Achird · Friendly（亲和真诚）"},
    {"id": "Zubenelgenubi", "descriptor": "Casual", "label": "Zubenelgenubi · Casual（日常松弛）"},
    {"id": "Vindemiatrix", "descriptor": "Gentle", "label": "Vindemiatrix · Gentle（温柔细腻）"},
    {"id": "Sadachbia", "descriptor": "Lively", "label": "Sadachbia · Lively（生动跳脱）"},
    {"id": "Sadaltager", "descriptor": "Knowledgeable", "label": "Sadaltager · Knowledgeable（沉着知性）"},
]
PREBUILT_VOICE_IDS = {v["id"] for v in PREBUILT_TTS_VOICES}

# Diverse default casting order when a speaker has no saved voice assignment yet
_DEFAULT_CAST_ROTATION = (
    "Kore",
    "Orus",
    "Sulafat",
    "Puck",
    "Aoede",
    "Charon",
    "Leda",
    "Gacrux",
    "Zephyr",
    "Fenrir",
    "Achernar",
    "Alnilam",
)

# Concise Gemini 3.8 TTS turn-level styles per standard ZXX voice type.
# Per Gemini 3.8 TTS guidance, keep `style` short (or empty for plain dialogue)
# and avoid immutable trait/persona paragraphs to prevent voice drift.
_VOICE_TYPE_DEFAULT_STYLE: dict[str, str] = {
    "同期": "",
    "画外同期": "natural, slightly distant",
    "心声": "soft, intimate, hushed",
    "内心": "soft, intimate, hushed",
    "旁白": "calm, measured narration",
    "电话": "crisp, slightly urgent",
    "录音": "crisp, matter-of-fact",
    "广播": "clear, formal announcement",
    "电视": "clear, broadcast delivery",
}

_STANDARD_VOICE_TYPES = (
    "画外同期",
    "同期",
    "心声",
    "内心",
    "旁白",
    "电话",
    "录音",
    "广播",
    "电视",
)

_EN_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", (text or "").strip()).strip("_")
    return slug[:60] or "segment"


def _resolve_gemini_tts_api_key() -> tuple[str, str]:
    """Resolve Gemini API key from per-request BYOK header, settings.json (image/llm), or environment."""
    byok = get_request_byok_gemini_key()
    if byok:
        return byok, "BYOK (当前会话)"
    cfg = load_settings()
    img_key = (cfg.get("image", {}).get("api_key") or "").strip()
    if img_key:
        return img_key, "settings.json (image)"
    llm_cfg = cfg.get("llm") or {}
    llm_key = (llm_cfg.get("api_key") or "").strip()
    if llm_key and llm_cfg.get("provider") in ("gemini", "google_account_gemini4", "antigravity_cli"):
        return llm_key, "settings.json (llm)"
    env_gemini = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_gemini:
        return env_gemini, "GEMINI_API_KEY"
    env_google = (os.environ.get("GOOGLE_API_KEY") or "").strip()
    if env_google:
        return env_google, "GOOGLE_API_KEY"
    fallback = resolve_effective_api_key("image", cfg)
    if fallback:
        return fallback, "settings.json"
    return "", "未配置"


def get_tts_status() -> dict[str, Any]:
    """Return Gemini 3.8 TTS availability, supported models, and 30 prebuilt studio voices."""
    key, source = _resolve_gemini_tts_api_key()
    return {
        "configured": bool(key),
        "source": source,
        "default_model": DEFAULT_TTS_MODEL,
        "models": TTS_MODELS,
        "voices": PREBUILT_TTS_VOICES,
    }


def _detect_voice_type(meta: str) -> str:
    raw = (meta or "").strip()
    for vt in _STANDARD_VOICE_TYPES:
        if vt in raw:
            return "心声" if vt == "内心" else vt
    if "画外" in raw:
        return "画外同期"
    return "同期"


def _is_custom_voice_id(voice_id: str) -> bool:
    v = (voice_id or "").strip()
    return v.startswith(("voice_", "voicekey_")) or (bool(v) and v not in PREBUILT_VOICE_IDS)


def load_project_voice_cast(project_dir: Path) -> dict[str, str]:
    """Load saved project-wide character -> Gemini TTS voice mapping."""
    cast_path = project_dir / "_workflow" / "tts_voice_cast.json"
    if not cast_path.exists():
        return {}
    try:
        data = json.loads(cast_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            mapping = data.get("voices") if isinstance(data.get("voices"), dict) else data
            return {
                str(k).strip(): str(v).strip()
                for k, v in mapping.items()
                if str(k).strip() and str(v).strip()
            }
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_project_voice_cast(project_dir: Path, voice_map: dict[str, str]) -> dict[str, str]:
    """Merge and persist character -> Gemini TTS voice mapping for the project."""
    existing = load_project_voice_cast(project_dir)
    for k, v in (voice_map or {}).items():
        ck = str(k or "").strip()
        cv = str(v or "").strip()
        if ck and cv:
            existing[ck] = cv
    wf_dir = project_dir / "_workflow"
    wf_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": _now_iso(),
        "voices": existing,
    }
    (wf_dir / "tts_voice_cast.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return existing


def _load_table_read_manifest(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "_workflow" / "table_reads" / "manifest.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("segments", {})
                data.setdefault("history", [])
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {"segments": {}, "history": []}


def _save_table_read_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    out_dir = project_dir / "_workflow" / "table_reads"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def extract_dialogue_turns(
    prompt_text: str,
    saved_voice_cast: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Extract ordered dialogue turns and speaker roster from a ZXX Drama Studio segment prompt."""
    turns: list[dict[str, Any]] = []
    speaker_stats: dict[str, dict[str, Any]] = {}
    cur_shot: dict[str, Any] | None = None

    for line_no, line in enumerate((prompt_text or "").splitlines(), start=1):
        sm = SHOT_HEADER_RE.match(line)
        if sm:
            cur_shot = {
                "shot_no": int(sm.group(3)),
                "start": float(sm.group(1)),
                "end": float(sm.group(2)),
                "title": sm.group(4).strip(),
            }
            continue

        for m in UTTERANCE_TAG_RE.finditer(line):
            speaker = re.sub(r"\s+", " ", m.group(1).strip())
            meta = m.group(2).strip()
            verbatim = m.group(3).strip()
            if not speaker or not verbatim:
                continue
            voice_type = _detect_voice_type(meta)
            suggested_style = _VOICE_TYPE_DEFAULT_STYLE.get(voice_type, "")
            en_words = len(_EN_WORD_RE.findall(verbatim))
            turn = {
                "index": len(turns) + 1,
                "speaker": speaker,
                "voice_type": voice_type,
                "meta": meta,
                "text": verbatim,
                "suggested_style": suggested_style,
                "english_words": en_words,
                "char_count": len(verbatim),
                "line_no": line_no,
                "shot_no": cur_shot["shot_no"] if cur_shot else None,
                "shot_start": cur_shot["start"] if cur_shot else None,
                "shot_end": cur_shot["end"] if cur_shot else None,
            }
            turns.append(turn)

            st = speaker_stats.setdefault(
                speaker,
                {
                    "speaker": speaker,
                    "turn_count": 0,
                    "english_words": 0,
                    "voice_types": [],
                },
            )
            st["turn_count"] += 1
            st["english_words"] += en_words
            if voice_type not in st["voice_types"]:
                st["voice_types"].append(voice_type)

    cast = dict(saved_voice_cast or {})
    used_voices: set[str] = set()
    speakers: list[dict[str, Any]] = []
    for idx, st in enumerate(speaker_stats.values()):
        spk = st["speaker"]
        chosen = cast.get(spk, "").strip()
        if not chosen:
            # Pick next unused prebuilt voice in diverse rotation
            for candidate in _DEFAULT_CAST_ROTATION:
                if candidate not in used_voices:
                    chosen = candidate
                    break
            if not chosen:
                chosen = _DEFAULT_CAST_ROTATION[idx % len(_DEFAULT_CAST_ROTATION)]
        used_voices.add(chosen)
        speakers.append({**st, "voice": chosen})

    total_en_words = sum(t["english_words"] for t in turns)
    # Typical dramatic English spoken pacing ~2.4–2.8 words/sec; CJK ~4.2 chars/sec
    cjk_chars = sum(len(re.findall(r"[\u4e00-\u9fff]", t["text"])) for t in turns)
    est_seconds = round(
        (total_en_words / 2.6) + (cjk_chars / 4.2) + max(0, len(turns) - 1) * 0.25,
        1,
    )

    return {
        "turns": turns,
        "turn_count": len(turns),
        "speakers": speakers,
        "speaker_count": len(speakers),
        "total_english_words": total_en_words,
        "estimated_spoken_seconds": est_seconds,
    }


def get_segment_table_read_info(
    project_dir: Path,
    seg_id: str,
    prompt_text: str,
) -> dict[str, Any]:
    """Return 0-API-call table-read overview: parsed turns, speaker casting, and saved WAV history."""
    norm_seg = (seg_id or "").strip().upper()
    saved_cast = load_project_voice_cast(project_dir)
    extracted = extract_dialogue_turns(prompt_text, saved_voice_cast=saved_cast)
    manifest = _load_table_read_manifest(project_dir)
    raw_takes = manifest.get("segments", {}).get(norm_seg, []) or []
    takes = [t for t in raw_takes if t.get("audio_path") and Path(t["audio_path"]).exists()]
    return {
        "ok": True,
        "segment_id": norm_seg,
        "tts_status": get_tts_status(),
        "saved_voice_cast": saved_cast,
        **extracted,
        "latest_take": takes[0] if takes else None,
        "takes": takes[:12],
    }


def _extract_audio_bytes_from_interaction(interaction: Any) -> tuple[bytes, str]:
    """Decode audio bytes from `interaction.output_audio` (or fallback `steps[].content[]`)."""
    out_audio = getattr(interaction, "output_audio", None)
    if out_audio and getattr(out_audio, "data", None):
        data = out_audio.data
        raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
        mime = getattr(out_audio, "mime_type", None) or "audio/wav"
        return raw, mime

    for step in reversed(getattr(interaction, "steps", None) or []):
        if getattr(step, "type", "") != "model_output":
            continue
        for item in reversed(getattr(step, "content", None) or []):
            if getattr(item, "type", "") == "audio" and getattr(item, "data", None):
                data = item.data
                raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
                mime = getattr(item, "mime_type", None) or "audio/wav"
                return raw, mime

    raise RuntimeError("Gemini TTS 未返回音频数据，请检查 API 密钥配额或台词内容。")


def _pcm_from_audio_bytes(raw: bytes, mime_type: str = "") -> tuple[bytes, int, int, int]:
    """Return (pcm_frames, sample_rate, channels, sampwidth) from WAV or raw L16 PCM bytes."""
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        with wave.open(io.BytesIO(raw), "rb") as wf:
            return (
                wf.readframes(wf.getnframes()),
                wf.getframerate(),
                wf.getnchannels(),
                wf.getsampwidth(),
            )
    # Headerless 24kHz mono 16-bit signed little-endian linear PCM (`audio/l16`)
    return raw, DEFAULT_SAMPLE_RATE, 1, 2


def _wrap_pcm_as_wav(
    pcm_bytes: bytes,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    channels: int = 1,
    sampwidth: int = 2,
) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def measure_wav_duration(wav_bytes: bytes) -> dict[str, Any]:
    """Inspect a WAV byte buffer and return exact duration, sample rate, and channels."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate() or DEFAULT_SAMPLE_RATE
        channels = wf.getnchannels() or 1
        sampwidth = wf.getsampwidth() or 2
    duration = round(frames / float(rate), 2)
    return {
        "duration_seconds": duration,
        "sample_rate": rate,
        "channels": channels,
        "sample_width_bytes": sampwidth,
        "frame_count": frames,
    }


def evaluate_duration_budget(
    duration_seconds: float,
    target_duration_seconds: float = DEFAULT_TARGET_DURATION_SECONDS,
) -> dict[str, Any]:
    """Compare measured spoken audio duration against the 30.00s vertical drama segment budget."""
    target = max(1.0, float(target_duration_seconds))
    dur = round(max(0.0, float(duration_seconds)), 2)
    headroom = round(target - dur, 2)
    pct = round((dur / target) * 100.0, 1)
    if dur > target:
        status = "over_budget"
        verdict = f"对白超时 {abs(headroom):.2f}s（超出 {target:.0f}s 单段上限，建议精简台词或拆段）"
    elif dur >= target * 0.87:
        status = "tight"
        verdict = f"节奏偏紧（仅剩 {headroom:.2f}s 动作/呼吸留白，注意镜间气口）"
    else:
        status = "ok"
        verdict = f"节奏健康（预留 {headroom:.2f}s 画面表演与情绪留白）"
    return {
        "target_seconds": round(target, 2),
        "duration_seconds": dur,
        "headroom_seconds": headroom,
        "budget_percent": pct,
        "status": status,
        "verdict": verdict,
    }


def _build_speech_annotation(speaker: str | None, style: str) -> dict[str, Any]:
    ann: dict[str, Any] = {"type": "speech_metadata"}
    if speaker:
        ann["speaker"] = speaker
    clean_style = (style or "").strip()
    if clean_style:
        ann["style"] = clean_style
    return ann


def synthesize_table_read(
    project_dir: Path,
    seg_id: str,
    prompt_text: str,
    *,
    model: str = DEFAULT_TTS_MODEL,
    voice_map: dict[str, str] | None = None,
    style_overrides: dict[str, str] | None = None,
    pause_ms: int = 220,
    target_duration_seconds: float = DEFAULT_TARGET_DURATION_SECONDS,
    save_voice_cast: bool = True,
    client_override: Any = None,
) -> dict[str, Any]:
    """Synthesize a multi-speaker WAV table-read preview using Gemini 3.8 TTS via Interactions API.

    Automatically selects:
    - Single-speaker unary WAV (`speech_config: [{"voice": ...}]`) when 1 speaker
    - Single-request native multi-speaker WAV (`speech_config: {"speakers": [...]}`) when 2 speakers
      both use prebuilt studio voices
    - Turn-by-turn 24kHz L16 PCM synthesis + clean silence stitching when 3+ speakers or any
      custom `voice_...` / `voicekey_...` ID is used (per Gemini 3.8 TTS documentation)
    """
    norm_seg = (seg_id or "").strip().upper()
    chosen_model = (model or DEFAULT_TTS_MODEL).strip()
    if chosen_model not in VALID_TTS_MODELS:
        raise ValueError(
            f"不支持的 Gemini TTS 模型 ({chosen_model})，仅支持: {', '.join(sorted(VALID_TTS_MODELS))}"
        )

    saved_cast = load_project_voice_cast(project_dir)
    merged_cast = {**saved_cast, **{str(k).strip(): str(v).strip() for k, v in (voice_map or {}).items() if str(k).strip() and str(v).strip()}}
    extracted = extract_dialogue_turns(prompt_text, saved_voice_cast=merged_cast)
    turns = extracted["turns"]
    speakers = extracted["speakers"]

    if not turns:
        raise ValueError(
            f"{norm_seg} 未检测到标准原声对白标签（格式：<角色名>（同期，...）{{台词}}），无法生成对白试听。"
        )

    effective_voice_map = {s["speaker"]: s["voice"] for s in speakers}
    if save_voice_cast and effective_voice_map:
        save_project_voice_cast(project_dir, effective_voice_map)

    overrides = {str(k): str(v).strip() for k, v in (style_overrides or {}).items()}
    resolved_turns: list[dict[str, Any]] = []
    for t in turns:
        idx_key = str(t["index"])
        style = overrides[idx_key] if idx_key in overrides else t["suggested_style"]
        resolved_turns.append({
            **t,
            "voice": effective_voice_map[t["speaker"]],
            "style": style,
        })

    if client_override is not None:
        client = client_override
    else:
        api_key, _ = _resolve_gemini_tts_api_key()
        if not api_key:
            raise RuntimeError(
                "未检测到 Gemini API 密钥。请在「API 与自动化设置」填入 Gemini API Key，或在终端 export GEMINI_API_KEY=... 后重试。"
            )
        from google import genai

        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})

    any_custom_voice = any(_is_custom_voice_id(v) for v in effective_voice_map.values())
    speaker_count = len(speakers)
    api_calls = 0

    if speaker_count == 1:
        synthesis_mode = "single_speaker"
        only_voice = speakers[0]["voice"]
        content_blocks = [
            {
                "type": "text",
                "text": t["text"],
                "annotations": [_build_speech_annotation(None, t["style"])],
            }
            for t in resolved_turns
        ]
        interaction = client.interactions.create(
            model=chosen_model,
            input=[{"type": "user_input", "content": content_blocks}],
            response_format={"type": "audio"},
            generation_config={"speech_config": [{"voice": only_voice}]},
        )
        api_calls = 1
        raw_audio, mime = _extract_audio_bytes_from_interaction(interaction)
        if raw_audio[:4] == b"RIFF" and raw_audio[8:12] == b"WAVE":
            wav_bytes = raw_audio
        else:
            pcm, sr, ch, sw = _pcm_from_audio_bytes(raw_audio, mime)
            wav_bytes = _wrap_pcm_as_wav(pcm, sr, ch, sw)

    elif speaker_count == 2 and not any_custom_voice:
        synthesis_mode = "native_multi_speaker"
        content_blocks = [
            {
                "type": "text",
                "text": t["text"],
                "annotations": [_build_speech_annotation(t["speaker"], t["style"])],
            }
            for t in resolved_turns
        ]
        interaction = client.interactions.create(
            model=chosen_model,
            input=[{"type": "user_input", "content": content_blocks}],
            response_format={"type": "audio"},
            generation_config={
                "speech_config": {
                    "speakers": [
                        {"speaker": s["speaker"], "voice": s["voice"]}
                        for s in speakers
                    ]
                }
            },
        )
        api_calls = 1
        raw_audio, mime = _extract_audio_bytes_from_interaction(interaction)
        if raw_audio[:4] == b"RIFF" and raw_audio[8:12] == b"WAVE":
            wav_bytes = raw_audio
        else:
            pcm, sr, ch, sw = _pcm_from_audio_bytes(raw_audio, mime)
            wav_bytes = _wrap_pcm_as_wav(pcm, sr, ch, sw)

    else:
        # 3+ speakers or custom voice_* / voicekey_* IDs: synthesize per-turn L16 PCM and stitch cleanly
        synthesis_mode = "stitched_multi_speaker"
        clamped_pause_ms = max(0, min(1500, int(pause_ms)))
        pcm_chunks: list[bytes] = []
        sample_rate = DEFAULT_SAMPLE_RATE
        channels = 1
        sampwidth = 2

        for idx, t in enumerate(resolved_turns):
            interaction = client.interactions.create(
                model=chosen_model,
                input=[
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": t["text"],
                                "annotations": [_build_speech_annotation(None, t["style"])],
                            }
                        ],
                    }
                ],
                response_format={
                    "type": "audio",
                    "mime_type": "audio/l16",
                    "sample_rate": DEFAULT_SAMPLE_RATE,
                },
                generation_config={"speech_config": [{"voice": t["voice"]}]},
            )
            api_calls += 1
            raw_turn, mime_turn = _extract_audio_bytes_from_interaction(interaction)
            turn_pcm, sr, ch, sw = _pcm_from_audio_bytes(raw_turn, mime_turn)
            if idx == 0:
                sample_rate, channels, sampwidth = sr, ch, sw
            pcm_chunks.append(turn_pcm)
            if idx < len(resolved_turns) - 1 and clamped_pause_ms > 0:
                silence_frames = int(sample_rate * (clamped_pause_ms / 1000.0))
                pcm_chunks.append(b"\x00" * (silence_frames * channels * sampwidth))

        wav_bytes = _wrap_pcm_as_wav(b"".join(pcm_chunks), sample_rate, channels, sampwidth)

    audio_meta = measure_wav_duration(wav_bytes)
    budget = evaluate_duration_budget(
        audio_meta["duration_seconds"],
        target_duration_seconds=target_duration_seconds,
    )

    out_dir = project_dir / "_workflow" / "table_reads"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_short = "lite" if "lite" in chosen_model else "flash"
    filename = f"{_safe_slug(norm_seg)}_{ts}_{model_short}.wav"
    out_path = out_dir / filename
    out_path.write_bytes(wav_bytes)

    record = {
        "segment_id": norm_seg,
        "model": chosen_model,
        "synthesis_mode": synthesis_mode,
        "api_calls": api_calls,
        "audio_path": str(out_path),
        "filename": filename,
        "file_size_bytes": len(wav_bytes),
        "voice_map": effective_voice_map,
        "turn_count": len(resolved_turns),
        "speaker_count": speaker_count,
        "speakers": speakers,
        "turns": resolved_turns,
        **audio_meta,
        "budget": budget,
        "created_at": _now_iso(),
    }

    manifest = _load_table_read_manifest(project_dir)
    seg_takes = manifest["segments"].setdefault(norm_seg, [])
    seg_takes.insert(0, record)
    manifest["segments"][norm_seg] = seg_takes[:20]
    manifest["history"].insert(
        0,
        {
            "segment_id": norm_seg,
            "filename": filename,
            "model": chosen_model,
            "duration_seconds": audio_meta["duration_seconds"],
            "budget_status": budget["status"],
            "created_at": record["created_at"],
        },
    )
    manifest["history"] = manifest["history"][:100]
    _save_table_read_manifest(project_dir, manifest)

    return {
        "ok": True,
        "record": record,
        "takes": manifest["segments"][norm_seg][:12],
    }
