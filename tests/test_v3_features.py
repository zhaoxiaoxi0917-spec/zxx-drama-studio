"""Comprehensive V3.0 test suite: Gemini 4 --effort fix, zxxdrama LAN, Auth/Google & Admin RBAC,
Link Ingestion, Quick Studio Generate+Review, Multi-Platform Hub (Xiaoice/Higgsfield/Liblib),
Skill Automation Builder/Runner, Chrome Extension Bridge, and Antigravity MCP/Plugin Marketplace."""
from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.mcp_server import MCP_TOOLS, handle_jsonrpc_request
from backend.services import llm_provider_service, workspace_scanner
from backend.services.antigravity_plugin_service import (
    export_plugin_marketplace_zip,
    get_antigravity_bridge_status,
    install_plugin_to_antigravity,
)
from backend.services.lan_service import normalize_lan_hostname
from backend.services.llm_provider_service import _model_has_embedded_effort
from backend.services.settings_service import get_server_urls

client = TestClient(app)


def _isolate_v3_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate all persistent JSON files & project root to tmp_path so tests never touch user ~/.zxx-drama-studio."""
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("ZXX_ACCOUNTS_FILE", str(tmp_path / "accounts.json"))
    monkeypatch.setenv("ZXX_PLATFORMS_FILE", str(tmp_path / "platforms.json"))
    monkeypatch.setenv("ZXX_AUTOMATION_SKILLS_FILE", str(tmp_path / "automation_skills.json"))
    monkeypatch.setenv("ZXX_CUSTOM_KNOWLEDGE_ROOT", str(tmp_path / "custom_knowledge"))
    monkeypatch.setenv("ZXX_ANTIGRAVITY_PLUGINS_ROOT", str(tmp_path / "plugins"))
    projects_root = tmp_path / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)
    return projects_root


def test_gemini4_embedded_effort_detection_and_no_conflicting_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify the root-cause fix: agy MUST NOT receive --effort when model already encodes effort suffix."""
    assert _model_has_embedded_effort("gemini-4-neon-medium") is True
    assert _model_has_embedded_effort("gemini-4-neon-high") is True
    assert _model_has_embedded_effort("gemini-4-neon-xhigh") is True
    assert _model_has_embedded_effort("gemini-4-hydrogen-low") is True
    assert _model_has_embedded_effort("claude-sonnet-5-5-medium") is True
    assert _model_has_embedded_effort("gemini-pro-orchestrator") is False

    captured_cmds: list[tuple[str, ...]] = []

    class _FakeStream:
        def __init__(self, lines: list[bytes]) -> None:
            self._lines = list(lines)

        async def readline(self) -> bytes:
            return self._lines.pop(0) if self._lines else b""

        async def read(self) -> bytes:
            return b""

    class _FakeProc:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = _FakeStream([
                json.dumps({"event": "init", "conversation_id": "conv_1"}).encode() + b"\n",
                json.dumps({"event": "step_update", "step_update": {"text_delta": "OK"}}).encode() + b"\n",
                json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "OK", "usage": {"total_tokens": 12}}}).encode() + b"\n",
            ])
            self.stderr = _FakeStream([])

        async def wait(self) -> int:
            return 0

    async def _fake_exec(*cmd, **kwargs):
        captured_cmds.append(tuple(str(c) for c in cmd))
        return _FakeProc()

    fake_agy = tmp_path / "agy"
    fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(llm_provider_service, "_resolve_agy_bin", lambda: fake_agy)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)

    # 1) Suffixed model: MUST NOT include --effort even if effort="low" is passed
    res1 = asyncio.run(
        llm_provider_service._stream_antigravity_cli(
            model="gemini-4-neon-medium",
            system_prompt="sys",
            user_prompt="usr",
            effort="low",
        )
    )
    assert res1["text"] == "OK"
    assert "--effort" not in captured_cmds[0]
    assert "gemini-4-neon-medium" in captured_cmds[0]

    # 2) Non-suffixed model: MAY include --effort when explicitly requested
    res2 = asyncio.run(
        llm_provider_service._stream_antigravity_cli(
            model="gemini-pro-orchestrator",
            system_prompt="sys",
            user_prompt="usr",
            effort="low",
        )
    )
    assert res2["text"] == "OK"
    assert "--effort" in captured_cmds[1]


def test_dedicated_lan_zxxdrama_urls_and_hostname_sanitization(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _isolate_v3_state(tmp_path, monkeypatch)

    assert normalize_lan_hostname("zxxdrama") == "zxxdrama"
    assert normalize_lan_hostname("  ZXXDrama!! ") == "zxxdrama"
    assert normalize_lan_hostname("") == "zxxdrama"
    assert normalize_lan_hostname("@@@") == "zxxdrama"

    urls = get_server_urls()
    assert urls["lan_hostname"] == "zxxdrama"
    assert urls["lan_mdns_url"].startswith("http://zxxdrama.local:")
    assert urls["lan_named_url"].startswith("http://zxxdrama:")

    r = client.get("/api/lan/status")
    assert r.status_code == 200
    body = r.json()
    assert body["lan_hostname"] == "zxxdrama"
    assert "zxxdrama.local" in body["mdns_url"]
    assert "scutil --set LocalHostName zxxdrama" in body["macos_hostname_cmd"]


def test_accounts_google_login_profile_and_strict_admin_rbac_for_skills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_v3_state(tmp_path, monkeypatch)

    # 1) First Google login becomes ADMIN automatically
    r_g1 = client.post(
        "/api/auth/google",
        json={"google_email": "director@gmail.com", "display_name": "赵小惜总导演"},
    )
    assert r_g1.status_code == 200
    admin_data = r_g1.json()
    admin_token = admin_data["token"]
    assert admin_data["user"]["is_admin"] is True
    assert admin_data["user"]["role"] == "admin"
    assert admin_data["user"]["google_email"] == "director@gmail.com"
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Invalid Google email rejected
    r_bad_g = client.post("/api/auth/google", json={"google_email": "not-an-email"})
    assert r_bad_g.status_code == 400

    # 2) Second account created becomes MEMBER automatically
    r_m = client.post(
        "/api/auth/register",
        json={
            "display_name": "剪辑助理",
            "email": "assistant@zxxdrama.local",
            "password": "secret123",
            "google_email": "assistant@gmail.com",
        },
    )
    assert r_m.status_code == 200
    member_data = r_m.json()
    member_token = member_data["token"]
    member_id = member_data["user"]["id"]
    assert member_data["user"]["is_admin"] is False
    assert member_data["user"]["role"] == "member"
    member_headers = {"Authorization": f"Bearer {member_token}"}

    # Local login wrong password -> 401; right password -> 200
    assert client.post("/api/auth/login", json={"identifier": "assistant@zxxdrama.local", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"identifier": "assistant@zxxdrama.local", "password": "secret123"}).status_code == 200

    # 3) Profile update (custom name + blue-white UI theme)
    r_prof = client.patch(
        "/api/auth/profile",
        headers=member_headers,
        json={
            "display_name": "高级分镜助理",
            "ui_theme": {"preset": "zx_aurora_ice", "accent_mid": "#0284C7", "gradient_angle": 120},
        },
    )
    assert r_prof.status_code == 200
    assert r_prof.json()["user"]["display_name"] == "高级分镜助理"
    assert r_prof.json()["user"]["ui_theme"]["accent_mid"] == "#0284C7"

    # 4) STRICT ADMIN RBAC on Skills & Film Knowledge!
    # Anonymous user -> 401
    assert client.get("/api/knowledge/index").status_code == 401
    assert client.post("/api/knowledge/skills", json={"name": "Hack", "content": "x"}).status_code == 401

    # Member user -> 403 Forbidden on ALL knowledge read, risk-route, create, edit, delete!
    assert client.get("/api/knowledge/index", headers=member_headers).status_code == 403
    assert client.post("/api/knowledge/analyze-risks", headers=member_headers, json={"text": "豪车急刹"}).status_code == 403
    assert client.post("/api/knowledge/skills", headers=member_headers, json={"name": "No", "content": "no"}).status_code == 403
    assert client.post("/api/knowledge/docs", headers=member_headers, json={"title": "No", "content": "no"}).status_code == 403
    assert client.get("/api/auth/users", headers=member_headers).status_code == 403

    # Admin user -> FULL read + create + edit + delete!
    r_idx = client.get("/api/knowledge/index", headers=admin_headers)
    assert r_idx.status_code == 200

    r_cs = client.post(
        "/api/knowledge/skills",
        headers=admin_headers,
        json={
            "skill_id": "suspense-reversal",
            "name": "豪门悬疑反转导演法",
            "description": "管理员自定义悬疑反转思考Skill",
            "content": "1. 前3秒制造视听钩子\n2. 严守知情边界",
        },
    )
    assert r_cs.status_code == 200
    skill_path = r_cs.json()["path"]
    assert Path(skill_path).exists()

    # Verify newly created custom skill appears in index
    r_idx2 = client.get("/api/knowledge/index", headers=admin_headers)
    assert any(s["id"] == "suspense-reversal" for s in r_idx2.json()["custom_skills"])

    # Admin edits the skill (automatic backup created!)
    r_edit = client.put(
        "/api/knowledge/doc",
        headers=admin_headers,
        json={"path": skill_path, "content": "# 豪门悬疑反转导演法 V2\n\n更新后的核心规则"},
    )
    assert r_edit.status_code == 200
    assert Path(r_edit.json()["backup_path"]).exists()

    # Admin creates a custom film knowledge doc
    r_doc = client.post(
        "/api/knowledge/docs",
        headers=admin_headers,
        json={"title": "竖屏夜景打光法则", "content": "冷蓝主光+暖金轮廓光，脸部保持哑光肌理不发亮。"},
    )
    assert r_doc.status_code == 200
    doc_path = r_doc.json()["path"]

    # Admin deletes custom skill & custom doc
    assert client.delete(f"/api/knowledge/doc?path={skill_path}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/knowledge/doc?path={doc_path}", headers=admin_headers).status_code == 200

    # Admin cannot demote the last remaining admin
    admin_id = admin_data["user"]["id"]
    assert client.patch(f"/api/auth/users/{admin_id}/role", headers=admin_headers, json={"role": "member"}).status_code == 400

    # Admin promotes member -> now member CAN access knowledge
    r_prom = client.patch(f"/api/auth/users/{member_id}/role", headers=admin_headers, json={"role": "admin"})
    assert r_prom.status_code == 200
    assert client.get("/api/knowledge/index", headers=member_headers).status_code == 200


def test_link_ingestion_ssrf_and_quick_studio_generate_with_suggestions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    projects_root = _isolate_v3_state(tmp_path, monkeypatch)
    proj_dir = projects_root / "Quick_Demo"
    proj_dir.mkdir(parents=True)

    # 1) SSRF guard rejects loopback & private IPs & bad schemes
    for bad_url in ("http://127.0.0.1:8765/api/health", "http://192.168.1.1/secret", "ftp://example.com/a.txt"):
        r_bad = client.post("/api/projects/Quick_Demo/links", json={"url": bad_url})
        assert r_bad.status_code == 400

    # 2) Valid reference link with manual excerpt
    r_lnk = client.post(
        "/api/projects/Quick_Demo/links",
        json={
            "url": "https://example.feishu.cn/docx/demo123",
            "label": "EP01 场景与服装设定表",
            "manual_content": "女主 Nora 穿粉丁香挂脖长裙，场景为雨夜颁奖礼大厅。",
            "prefer_cdp": False,
        },
    )
    assert r_lnk.status_code == 200
    link_id = r_lnk.json()["link"]["id"]
    assert r_lnk.json()["link"]["char_count"] > 10

    # Upload an asset image
    buf = io.BytesIO()
    Image.new("RGB", (128, 224), color=(37, 99, 235)).save(buf, format="PNG")
    r_img = client.post(
        "/api/projects/Quick_Demo/upload/asset",
        files={"file": ("hall_night.png", buf.getvalue(), "image/png")},
        data={"category": "scenes", "asset_name": "雨夜颁奖礼大厅"},
    )
    assert r_img.status_code == 200
    uploaded_img = r_img.json()

    # 3) Run Quick Studio one-shot generate + automatic review suggestions (mocked call_llm)
    async def _mock_call_llm(system_prompt: str, user_prompt: str, role: str = "director", settings=None):
        if role == "qa":
            return {
                "text": json.dumps({
                    "total_score": 96,
                    "p0_count": 0,
                    "passed": True,
                    "summary": "资产绑定完整，参考链接内容已充分融合。",
                    "strengths": ["光影质感统一", "人物反应克制"],
                    "suggestions": [
                        {
                            "severity": "建议",
                            "target": "镜02",
                            "issue": "反打情绪停顿可再延长 0.5 秒",
                            "suggestion": "在 Nora 回眸后增加半秒眼神特写再切全景",
                        }
                    ],
                }, ensure_ascii=False),
                "tokens": 80,
                "model": "gemini-4-hydrogen-medium",
                "provider": "antigravity_cli",
            }
        # Confirm both uploaded asset image and reference link were injected into user_prompt
        assert "雨夜颁奖礼大厅" in user_prompt
        assert "EP01 场景与服装设定表" in user_prompt
        return {
            "text": "【自由高复杂度成品提示词】\n绑定资产：雨夜颁奖礼大厅、Nora 粉丁香礼服。\n0-15秒：推镜近景，冷蓝雨夜窗光映射哑光侧脸。",
            "tokens": 120,
            "model": "gemini-4-neon-medium",
            "provider": "antigravity_cli",
        }

    monkeypatch.setattr(llm_provider_service, "call_llm", _mock_call_llm)

    r_run = client.post(
        "/api/projects/Quick_Demo/quick-studio/run",
        json={
            "script_text": "INT. BALLROOM - NIGHT\nNora steps onto the rainy marble terrace.",
            "output_mode": "free_complex",
            "asset_images": [uploaded_img],
            "include_project_links": True,
            "auto_review": True,
        },
    )
    assert r_run.status_code == 200
    body = r_run.json()
    assert body["ok"] is True
    assert body["asset_count"] == 1
    assert body["link_count"] == 1
    assert body["review"]["total_score"] == 96
    assert len(body["suggestions"]) == 1
    assert body["suggestions"][0]["target"] == "镜02"

    # 4) Delete the last reference link cleanly (must NOT false-404!)
    r_del = client.delete(f"/api/projects/Quick_Demo/links/{link_id}")
    assert r_del.status_code == 200
    assert client.get("/api/projects/Quick_Demo/links").json()["links"] == []


def test_multi_platform_hub_skill_automation_and_chrome_extension_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_v3_state(tmp_path, monkeypatch)

    # 1) Pre-wired platforms include Xiaoice, Higgsfield (exact user URL), and Liblib
    r_list = client.get("/api/platforms")
    assert r_list.status_code == 200
    plats = {p["id"]: p for p in r_list.json()["platforms"]}
    assert "xiaoice" in plats
    assert "higgsfield" in plats
    assert "https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm" == plats["higgsfield"]["web_url"]
    assert "liblib" in plats
    assert "https://www.liblib.tv/" == plats["liblib"]["web_url"]

    # Built-in platform cannot be deleted
    assert client.delete("/api/platforms/higgsfield").status_code == 400

    # 2) Add custom LLM / Video API connector and verify API key masking
    r_add = client.post(
        "/api/platforms",
        json={
            "id": "my_custom_llm",
            "name": "自定义大模型网关",
            "connection_mode": "api",
            "api_endpoint": "https://api.example.com/v1/chat/completions",
            "api_key": "sk-super-secret-998877",
            "default_model": "deepseek-v3",
        },
    )
    assert r_add.status_code == 200
    saved_plat = r_add.json()["platform"]
    assert saved_plat["api_key_configured"] is True
    assert "998877" not in saved_plat["api_key"] or "***" in saved_plat["api_key"]

    # Delete custom connector cleanly
    assert client.delete("/api/platforms/my_custom_llm").status_code == 200

    # 3) Skill Automation Builder & Runner (dry-run + mocked LLM build)
    async def _mock_builder_llm(system_prompt: str, user_prompt: str, role: str = "director", settings=None):
        return {
            "text": json.dumps({
                "name": "Liblib 竖屏角色一键适配",
                "description": "自动改写为 Liblib 提示词并安全填入",
                "skill_markdown": "# Liblib Auto Skill",
                "steps": [
                    {"id": "s1", "type": "llm_transform", "title": "改写为 Liblib 提示词", "instruction": "转为写实提示词"},
                    {"id": "s2", "type": "browser_open", "title": "打开已登录 Liblib", "instruction": "复用 9222 会话"},
                    {"id": "s3", "type": "browser_fill", "title": "安全填入草稿", "instruction": "仅填草稿不提交"},
                ],
            }, ensure_ascii=False),
            "tokens": 60,
            "model": "gemini-4-neon-medium",
            "provider": "antigravity_cli",
        }

    from backend.services import skill_automation_service

    monkeypatch.setattr(skill_automation_service, "call_llm", _mock_builder_llm)

    r_build = client.post(
        "/api/automation/recipes/build",
        json={
            "platform_id": "liblib",
            "skill_goal": "把中文分镜转成 Liblib 写实人像提示词并托管填入",
        },
    )
    assert r_build.status_code == 200
    recipe = r_build.json()["recipe"]
    assert recipe["platform_id"] == "liblib"
    assert len(recipe["steps"]) == 3

    r_dry = client.post(
        f"/api/automation/recipes/{recipe['id']}/run",
        json={"input_text": "女主站在雨夜大厅中央", "dry_run": True},
    )
    assert r_dry.status_code == 200
    assert r_dry.json()["ok"] is True
    assert len(r_dry.json()["steps"]) == 3

    # 4) Chrome Extension Bridge heartbeat & prompt queue
    r_ext = client.get("/api/bridge/extension/status")
    assert r_ext.status_code == 200
    assert r_ext.json()["extension_packaged"] is True

    r_push = client.post(
        "/api/bridge/extension/push-prompt",
        json={"platform_id": "higgsfield", "prompt": "Cinematic dolly-in shot in rain"},
    )
    assert r_push.status_code == 200
    r_hb = client.post(
        "/api/bridge/extension/heartbeat",
        json={"version": "3.0.0", "tab": {"title": "Higgsfield", "url": "https://higgsfield.ai/"}},
    )
    assert r_hb.status_code == 200
    assert any(c.get("command") == "fill_prompt" for c in r_hb.json().get("commands", []))


def test_antigravity_mcp_server_and_plugin_marketplace_packaging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_v3_state(tmp_path, monkeypatch)

    # 1) MCP JSON-RPC 2.0 protocol checks
    init_resp = asyncio.run(handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
    assert init_resp["result"]["serverInfo"]["name"] == "zxx-drama-studio"

    list_resp = asyncio.run(handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    assert len(tool_names) == len(MCP_TOOLS)
    assert "zxx_list_projects" in tool_names
    assert "zxx_run_skill_automation" in tool_names

    call_resp = asyncio.run(
        handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "zxx_list_platforms_and_skills", "arguments": {}},
        })
    )
    assert call_resp["result"]["isError"] is False
    parsed_payload = json.loads(call_resp["result"]["content"][0]["text"])
    assert any(p["id"] == "higgsfield" for p in parsed_payload["platforms"])

    # Unknown tool returns structured MCP isError=True; unknown method returns JSON-RPC -32601
    bad_tool = asyncio.run(
        handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
        })
    )
    assert bad_tool["result"]["isError"] is True
    bad_method = asyncio.run(handle_jsonrpc_request({"jsonrpc": "2.0", "id": 5, "method": "unknown/method"}))
    assert bad_method["error"]["code"] == -32601

    # 2) Install Antigravity plugin into isolated plugins directory
    plugins_dir = tmp_path / "plugins"
    inst = install_plugin_to_antigravity(plugins_root=plugins_dir)
    assert inst["ok"] is True
    assert (plugins_dir / "zxx-drama-studio" / "plugin.json").exists()
    assert (plugins_dir / "zxx-drama-studio" / "mcp_config.json").exists()
    assert (plugins_dir / "zxx-drama-studio" / "skills" / "zxx-drama-studio" / "SKILL.md").exists()

    st = get_antigravity_bridge_status(plugins_root=plugins_dir)
    assert st["installed"] is True

    # 3) Marketplace ZIP export via API
    r_zip = client.get("/api/antigravity/export-plugin-zip")
    assert r_zip.status_code == 200
    assert r_zip.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
        names = set(zf.namelist())
        assert "zxx-drama-studio/plugin.json" in names
        assert "zxx-drama-studio/mcp_config.json" in names
        assert "zxx-drama-studio/skills/zxx-drama-studio/SKILL.md" in names
        assert "zxx-drama-studio/README.md" in names


def test_platform_invoke_api_endpoint_and_masked_secret_preservation(tmp_path: Path, monkeypatch):
    import httpx as _httpx

    plat_file = tmp_path / "platforms.json"
    monkeypatch.setenv("ZXX_PLATFORMS_FILE", str(plat_file))

    r_add = client.post(
        "/api/platforms",
        json={
            "name": "Custom Video API",
            "connection_mode": "api",
            "api_endpoint": "https://api.example.com/v1/generate",
            "api_key": "sk-live-secret-123456",
            "default_model": "cinema-v2",
            "body_template": '{"model": "{{model}}", "prompt": "{{prompt}}", "tone": "{{tone}}"}',
        },
    )
    assert r_add.status_code == 200
    created = r_add.json()["platform"]
    masked_key = created["api_key"]
    assert "***" in masked_key

    # Re-saving with the masked key echoed back must preserve the real secret
    r_edit = client.post(
        "/api/platforms",
        json={
            "id": created["id"],
            "name": "Custom Video API Updated",
            "api_endpoint": "https://api.example.com/v1/generate",
            "api_key": masked_key,
            "default_model": "cinema-v2",
            "body_template": '{"model": "{{model}}", "prompt": "{{prompt}}", "tone": "{{tone}}"}',
        },
    )
    assert r_edit.status_code == 200

    class _FakeResp:
        status_code = 200
        text = '{"task_id": "vid_999"}'

        def json(self):
            return {"task_id": "vid_999"}

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            assert url == "https://api.example.com/v1/generate"
            assert headers.get("Authorization") == "Bearer sk-live-secret-123456"
            assert json["prompt"] == "Vertical shot of Nora"
            assert json["tone"] == "cinematic"
            return _FakeResp()

    monkeypatch.setattr(_httpx, "AsyncClient", _FakeAsyncClient)
    r_inv = client.post(
        f"/api/platforms/{created['id']}/invoke-api",
        json={"prompt": "Vertical shot of Nora", "variables": {"tone": "cinematic"}},
    )
    assert r_inv.status_code == 200
    body = r_inv.json()
    assert body["ok"] is True
    assert body["status_code"] == 200
    assert body["http_status"] == 200
    assert body["response_json"]["task_id"] == "vid_999"
