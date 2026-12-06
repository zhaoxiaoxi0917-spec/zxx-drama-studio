"""Tests for Gemini 3.8 TTS Multi-Speaker Table-Read Audio Preview (Interactions API v1beta)."""
from __future__ import annotations

import base64
import io
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services import tts_service, workspace_scanner
from backend.services.tts_service import (
    DEFAULT_SAMPLE_RATE,
    evaluate_duration_budget,
    extract_dialogue_turns,
    load_project_voice_cast,
    measure_wav_duration,
    save_project_voice_cast,
    synthesize_table_read,
)

client = TestClient(app)

SAMPLE_TWO_SPEAKER_PROMPT = """【场景】
宴会厅主厅 =

【人设】
Nora =
Martin =

【道具】
离婚协议书 =

【站位】
起初站位：Nora 立于水晶吊灯正下方大理石长桌左侧，Martin 位于长桌右侧。

【摄影与灯光】
竖幅 9:16 写实电影布光，人物面部保持自然哑光肌理不发亮。

【精准时间码、表演与对白】
0.00—5.00 秒｜镜01【开场情绪建立】
中近景：Nora 低垂视线后抬眸直视 Martin，神情克制。
人声：<Nora>（旁白，使用英语，对观众，闭口无唇动）{It took me eight years to win Best Actress.}

5.00—12.00 秒｜镜02【正面交锋】
正反打近景：Martin 嘴角冷笑，将协议书推至桌沿。
人声：<Martin>（同期，使用英语，对<Nora>，口型可见）{Sign the papers, Nora. Nobody wants yesterday's star.}

12.00—20.00 秒｜镜03【反击落点】
近景：Nora 指尖轻压纸页，目光冷静无波。
人声：<Nora>（同期，使用英语，对<Martin>，口型可见）{You think I'm the one losing tonight?}

20.00—30.00 秒｜镜04【内心暗涌】
特写：Nora 微微侧首，冷光掠过眼底。
人声：<Nora>（心声，使用英语，闭口无唇动）{Watch closely, Martin. The real show hasn't even started.}

【硬性生成约束】
面部全程自然哑光不发亮，无场外非剧情杂物。
"""

SAMPLE_THREE_SPEAKER_PROMPT = """【精准时间码、表演与对白】
0.00—10.00 秒｜镜01【三人对峙】
人声：<Nora>（同期，使用英语，对<Martin>，口型可见）{Explain this contract.}
人声：<Martin>（同期，使用英语，对<Nora>，口型可见）{It's strictly business.}
人声：<Elena>（电话，使用英语，对<Nora>，画外声）{Nora, get out of the ballroom right now!}
"""


def _make_silence_wav_bytes(duration_seconds: float, sample_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
    frames = int(round(duration_seconds * sample_rate))
    pcm = b"\x00\x00" * frames
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _make_silence_pcm_bytes(duration_seconds: float, sample_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
    frames = int(round(duration_seconds * sample_rate))
    return b"\x00\x00" * frames


class _FakeInteractions:
    def __init__(self, *, wav_seconds: float = 12.0, pcm_seconds: float = 1.5):
        self.calls: list[dict] = []
        self.wav_seconds = wav_seconds
        self.pcm_seconds = pcm_seconds

    def create(self, **kwargs):
        self.calls.append(kwargs)
        resp_fmt = kwargs.get("response_format") or {}
        if resp_fmt.get("mime_type") == "audio/l16":
            raw = _make_silence_pcm_bytes(self.pcm_seconds)
            mime = "audio/l16"
        else:
            raw = _make_silence_wav_bytes(self.wav_seconds)
            mime = "audio/wav"
        b64 = base64.b64encode(raw).decode("ascii")
        return SimpleNamespace(
            id=f"int_{len(self.calls)}",
            output_audio=SimpleNamespace(data=b64, mime_type=mime),
            steps=[],
        )


class _FakeGenAIClient:
    def __init__(self, **kwargs):
        self.interactions = _FakeInteractions(**kwargs)


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("ZXX_ACCOUNTS_FILE", str(tmp_path / "accounts.json"))
    monkeypatch.setenv("ZXX_QUICK_UPLOADS_DIR", str(tmp_path / "quick_uploads"))
    projects_root = tmp_path / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)
    return projects_root


def test_extract_dialogue_turns_and_voice_casting():
    parsed = extract_dialogue_turns(
        SAMPLE_TWO_SPEAKER_PROMPT,
        saved_voice_cast={"Nora": "Sulafat"},
    )
    assert parsed["turn_count"] == 4
    assert parsed["speaker_count"] == 2
    assert parsed["turns"][0]["speaker"] == "Nora"
    assert parsed["turns"][0]["voice_type"] == "旁白"
    assert parsed["turns"][0]["shot_no"] == 1
    assert parsed["turns"][0]["shot_start"] == 0.0
    assert parsed["turns"][0]["shot_end"] == 5.0
    assert parsed["turns"][0]["suggested_style"] == "calm, measured narration"
    assert parsed["turns"][1]["speaker"] == "Martin"
    assert parsed["turns"][1]["voice_type"] == "同期"
    assert parsed["turns"][1]["suggested_style"] == ""
    assert parsed["turns"][3]["voice_type"] == "心声"
    assert parsed["turns"][3]["suggested_style"] == "soft, intimate, hushed"

    cast_by_speaker = {s["speaker"]: s["voice"] for s in parsed["speakers"]}
    assert cast_by_speaker["Nora"] == "Sulafat"
    assert cast_by_speaker["Martin"] != "Sulafat"


def test_synthesize_native_two_speaker_interactions_payload(tmp_path: Path):
    project_dir = tmp_path / "drama_a"
    project_dir.mkdir(parents=True)
    fake_client = _FakeGenAIClient(wav_seconds=18.5)

    res = synthesize_table_read(
        project_dir,
        "EP01-S01",
        SAMPLE_TWO_SPEAKER_PROMPT,
        model="gemini-3.8-flash-tts",
        voice_map={"Nora": "Kore", "Martin": "Orus"},
        style_overrides={"2": "cold, mocking"},
        client_override=fake_client,
    )

    assert res["ok"] is True
    rec = res["record"]
    assert rec["synthesis_mode"] == "native_multi_speaker"
    assert rec["api_calls"] == 1
    assert rec["duration_seconds"] == 18.5
    assert rec["budget"]["status"] == "ok"
    assert rec["budget"]["headroom_seconds"] == 11.5
    assert Path(rec["audio_path"]).exists()

    # Verify exact Gemini 3.8 TTS Interactions API request contract
    assert len(fake_client.interactions.calls) == 1
    call = fake_client.interactions.calls[0]
    assert call["model"] == "gemini-3.8-flash-tts"
    assert call["response_format"] == {"type": "audio"}
    assert call["generation_config"] == {
        "speech_config": {
            "speakers": [
                {"speaker": "Nora", "voice": "Kore"},
                {"speaker": "Martin", "voice": "Orus"},
            ]
        }
    }
    content = call["input"][0]["content"]
    assert len(content) == 4
    # Multi-speaker requests MUST set `speaker` in `speech_metadata` on every turn
    for item in content:
        ann = item["annotations"][0]
        assert ann["type"] == "speech_metadata"
        assert ann["speaker"] in ("Nora", "Martin")
    assert content[1]["annotations"][0]["style"] == "cold, mocking"

    # Voice cast persisted to project
    assert load_project_voice_cast(project_dir) == {"Nora": "Kore", "Martin": "Orus"}


def test_synthesize_three_speakers_stitches_pcm_to_wav(tmp_path: Path):
    project_dir = tmp_path / "drama_b"
    project_dir.mkdir(parents=True)
    fake_client = _FakeGenAIClient(pcm_seconds=2.0)

    res = synthesize_table_read(
        project_dir,
        "EP01-S02",
        SAMPLE_THREE_SPEAKER_PROMPT,
        model="gemini-3.8-flash-lite-tts",
        pause_ms=250,
        client_override=fake_client,
    )

    rec = res["record"]
    assert rec["synthesis_mode"] == "stitched_multi_speaker"
    assert rec["api_calls"] == 3
    # 3 turns * 2.0s + 2 pauses * 0.25s = 6.50s
    assert rec["duration_seconds"] == 6.5
    wav_bytes = Path(rec["audio_path"]).read_bytes()
    assert wav_bytes[:4] == b"RIFF"
    assert measure_wav_duration(wav_bytes)["duration_seconds"] == 6.5

    for call in fake_client.interactions.calls:
        assert call["response_format"] == {
            "type": "audio",
            "mime_type": "audio/l16",
            "sample_rate": 24000,
        }
        assert isinstance(call["generation_config"]["speech_config"], list)


def test_evaluate_duration_budget_thresholds():
    assert evaluate_duration_budget(20.0, 30.0)["status"] == "ok"
    assert evaluate_duration_budget(27.5, 30.0)["status"] == "tight"
    over = evaluate_duration_budget(33.2, 30.0)
    assert over["status"] == "over_budget"
    assert over["headroom_seconds"] == -3.2


def test_api_tts_endpoints_and_audio_serving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects_root = _isolate_env(tmp_path, monkeypatch)
    pdir = projects_root / "Test_Drama"
    seg_dir = pdir / "06_七栏提示词TXT"
    seg_dir.mkdir(parents=True)
    (seg_dir / "EP01-S01.txt").write_text(SAMPLE_TWO_SPEAKER_PROMPT, encoding="utf-8")

    # 1) Status endpoint
    r_status = client.get("/api/tts/status")
    assert r_status.status_code == 200
    body = r_status.json()
    assert body["default_model"] == "gemini-3.8-flash-tts"
    assert len(body["voices"]) == 30

    # 2) Save & read project voice cast
    r_cast = client.put(
        "/api/projects/Test_Drama/tts/voice-cast",
        json={"voice_map": {"Nora": "Aoede", "Martin": "Charon"}},
    )
    assert r_cast.status_code == 200
    assert r_cast.json()["voice_map"] == {"Nora": "Aoede", "Martin": "Charon"}

    # 3) GET segment table-read overview (0 API calls)
    r_info = client.get("/api/projects/Test_Drama/segments/EP01-S01/table-read")
    assert r_info.status_code == 200
    info = r_info.json()
    assert info["turn_count"] == 4
    assert {s["speaker"]: s["voice"] for s in info["speakers"]} == {
        "Nora": "Aoede",
        "Martin": "Charon",
    }

    # 4) POST generate table-read WAV (with mocked Gemini SDK client)
    fake_client = _FakeGenAIClient(wav_seconds=21.0)
    orig_synth = tts_service.synthesize_table_read

    def _patched_synth(*args, **kwargs):
        kwargs["client_override"] = fake_client
        return orig_synth(*args, **kwargs)

    monkeypatch.setattr("backend.main.synthesize_table_read", _patched_synth)

    r_gen = client.post(
        "/api/projects/Test_Drama/segments/EP01-S01/table-read",
        json={"model": "gemini-3.8-flash-tts"},
    )
    assert r_gen.status_code == 200
    gen_data = r_gen.json()
    audio_path = gen_data["record"]["audio_path"]
    assert gen_data["record"]["duration_seconds"] == 21.0

    # 5) Serve generated WAV via /api/files/audio
    r_audio = client.get("/api/files/audio", params={"path": audio_path})
    assert r_audio.status_code == 200
    assert "audio/wav" in r_audio.headers["content-type"]
    assert r_audio.content[:4] == b"RIFF"

    # 6) Reject audio path outside allowed roots
    r_denied = client.get("/api/files/audio", params={"path": "/etc/passwd"})
    assert r_denied.status_code == 403
