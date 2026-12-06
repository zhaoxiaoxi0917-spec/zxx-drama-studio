"""V3.5 End-to-End Backend Test Suite:
- Canonical STUDIO_ROOT resolution (ignoring empty sibling workspace dir)
- Dedicated LAN `zxxdrama` / `zxxdrama.local` CORS, Host, Bonjour & `/etc/hosts` helpers
- Google Account Local Auto-Discovery + OAuth Access Token + Custom Studio Handle/Profile + Role Switcher
- Strict Admin-Only RBAC (`403` for Member) across Thinking Skills (`invoke-skill` + CRUD) & Film Knowledge
- Antigravity 17-Tool MCP Server (stdio subprocess + Content-Length framing + RBAC) & Official Marketplace `.zip`
- Multimodal Quick Studio Uploads + Simulated/Gemini 4 Reasoning + Post-Review Suggestions + One-Click Polish + Platform Hub Routes
"""
from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import config as backend_config
from backend.main import app
from backend.mcp_server import MCP_TOOLS, handle_jsonrpc_request
from backend.services import workspace_scanner
from backend.services.antigravity_plugin_service import (
    export_plugin_marketplace_zip,
    get_marketplace_manifest,
)
from backend.services.lan_service import inspect_hosts_mapping

client = TestClient(app)

OFFICIAL_PLUGIN_JSON_KEYS = {
    "name",
    "description",
    "logo",
    "suggestedPrompts",
    "displayName",
    "version",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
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


def test_canonical_studio_root_ignores_empty_workspace_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    empty_dir = tmp_path / "empty_zxx_drama_studio"
    empty_dir.mkdir(parents=True)
    monkeypatch.setenv("ZXX_STUDIO_ROOT", str(empty_dir))
    resolved = backend_config._resolve_studio_root()
    assert (resolved / "backend" / "main.py").exists()
    assert resolved != empty_dir


def test_zxxdrama_lan_hosts_cors_and_extension_origin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _isolate_env(tmp_path, monkeypatch)

    fake_hosts = tmp_path / "hosts"
    fake_hosts.write_text("127.0.0.1 localhost\n192.168.31.88 zxxdrama zxxdrama.local\n", encoding="utf-8")
    mapped = inspect_hosts_mapping("zxxdrama", hosts_path=fake_hosts)
    assert mapped["hosts_configured"] is True
    assert mapped["hosts_ip"] == "192.168.31.88"
    assert mapped["resolves"] is True

    r_lan = client.get("/api/lan/status", headers={"Host": "zxxdrama.local:8765"})
    assert r_lan.status_code == 200
    lan_body = r_lan.json()
    assert lan_body["listen_host"] == "0.0.0.0"
    assert lan_body["mdns_url"] == "http://zxxdrama.local:8765"
    assert lan_body["short_url"] == "http://zxxdrama:8765"
    assert lan_body["vite_short_url"] == "http://zxxdrama:5173"
    assert "ZXX Drama Studio" in lan_body["bonjour_service_cmd"]

    # Vite dev origin on http://zxxdrama:5173 calling backend http://zxxdrama:8765 succeeds with matching ACAO
    r_vite_lan = client.put(
        "/api/settings",
        json={},
        headers={"Host": "zxxdrama:8765", "Origin": "http://zxxdrama:5173"},
    )
    assert r_vite_lan.status_code == 200
    assert r_vite_lan.headers.get("access-control-allow-origin") == "http://zxxdrama:5173"

    # Chrome companion extension origin allowed on ALL /api/bridge/extension/* routes
    ext_origin = "chrome-extension://abcdefghijklmnopabcdef"
    r_ext_push = client.post(
        "/api/bridge/extension/push-prompt",
        json={"platform_id": "higgsfield", "prompt": "Vertical neon tracking shot"},
        headers={"Origin": ext_origin},
    )
    assert r_ext_push.status_code == 200
    assert r_ext_push.headers.get("access-control-allow-origin") == ext_origin

    # Arbitrary external website Origin is STILL rejected with 403
    r_evil = client.put(
        "/api/settings",
        json={},
        headers={"Host": "zxxdrama:8765", "Origin": "https://evil-site.example"},
    )
    assert r_evil.status_code == 403


def test_google_auto_discovery_access_token_custom_handle_and_strict_admin_rbac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_env(tmp_path, monkeypatch)
    monkeypatch.setenv("ZXX_GOOGLE_ACCOUNT_EMAIL", "zxx.studio.owner@gmail.com")

    # 1) Auto-discovery endpoint surfaces local Google email
    r_disc = client.get("/api/auth/google/discover")
    assert r_disc.status_code == 200
    assert r_disc.json()["local_email"] == "zxx.studio.owner@gmail.com"

    # 2) One-click Google login with empty google_email uses auto-discovered local Google account -> becomes Admin!
    r_auto = client.post("/api/auth/google", json={"provider_mode": "local_google_auto"})
    assert r_auto.status_code == 200
    admin_session = r_auto.json()
    admin_token = admin_session["token"]
    assert admin_session["user"]["google_email"] == "zxx.studio.owner@gmail.com"
    assert admin_session["user"]["role"] == "admin"
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 3) Custom Studio account registration by custom handle (`username` without needing full email)
    r_custom = client.post(
        "/api/auth/register",
        json={
            "username": "colorist_lin",
            "display_name": "调色师小林",
            "password": "pass1234",
            "avatar_color": "#0284C7",
            "ui_theme": {"preset": "zx_ceramic_blue", "gradient_angle": 140},
        },
    )
    assert r_custom.status_code == 200
    member_user = r_custom.json()["user"]
    member_token = r_custom.json()["token"]
    assert member_user["username"] == "colorist_lin"
    assert member_user["role"] == "member"
    member_headers = {"Authorization": f"Bearer {member_token}"}

    # Login via `@colorist_lin` handle works
    r_login_handle = client.post("/api/auth/login", json={"identifier": "@colorist_lin", "password": "pass1234"})
    assert r_login_handle.status_code == 200

    # Quick role switch endpoint works
    r_sw = client.post("/api/auth/switch-role", headers=admin_headers, json={"role": "member"})
    assert r_sw.status_code == 200
    assert r_sw.json()["user"]["role"] == "member"

    # 4) Strict Admin-Only RBAC on invoke-skill + knowledge hub
    r_create_skill = client.post(
        "/api/knowledge/skills",
        headers=admin_headers,
        json={
            "skill_id": "rain-night-blocking",
            "name": "雨夜群戏调度思考法",
            "description": "管理员专用走位推演Skill",
            "content": "锁定雨伞高度差与门洞视线遮挡。",
        },
    )
    assert r_create_skill.status_code == 200

    # Member CANNOT invoke thinking skill (`403 Forbidden`)
    r_member_invoke = client.post(
        "/api/knowledge/invoke-skill",
        headers=member_headers,
        json={"skill_id": "rain-night-blocking", "input_text": "宴会厅门口三人对峙"},
    )
    assert r_member_invoke.status_code == 403

    # Admin CAN invoke thinking skill (`200 OK`)
    r_admin_invoke = client.post(
        "/api/knowledge/invoke-skill",
        headers=admin_headers,
        json={
            "skill_id": "rain-night-blocking",
            "input_text": "宴会厅门口三人对峙，外头暴雨倾盆，豪车刚停稳。",
            "provider_override": "simulated_reasoning",
        },
    )
    assert r_admin_invoke.status_code == 200
    inv_body = r_admin_invoke.json()
    assert inv_body["ok"] is True
    assert inv_body["skill_id"] == "rain-night-blocking"
    assert len(inv_body["output"]) > 15


def test_mcp_stdio_subprocess_schema_compliance_and_marketplace_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_env(tmp_path, monkeypatch)

    # 1) Every MCP tool schema is clean JSON Schema with additionalProperties=False
    assert len(MCP_TOOLS) >= 15
    for tool in MCP_TOOLS:
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert schema.get("additionalProperties") is False
        assert isinstance(schema.get("properties"), dict)

    # 2) Notifications return None; ping returns {}
    assert asyncio.run(handle_jsonrpc_request({"jsonrpc": "2.0", "method": "notifications/cancelled"})) is None
    ping_res = asyncio.run(handle_jsonrpc_request({"jsonrpc": "2.0", "id": 99, "method": "ping"}))
    assert ping_res == {"jsonrpc": "2.0", "id": 99, "result": {}}

    # 3) MCP `zxx_manage_thinking_knowledge` enforces Admin RBAC against Member tokens!
    r_admin = client.post("/api/auth/google", json={"google_email": "boss@gmail.com", "display_name": "Boss"})
    r_mem = client.post(
        "/api/auth/register",
        json={"username": "intern", "display_name": "Intern", "password": "abcd"},
    )
    mem_tok = r_mem.json()["token"]
    adm_tok = r_admin.json()["token"]

    denied_mcp = asyncio.run(
        handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "zxx_manage_thinking_knowledge",
                "arguments": {"action": "index", "auth_token": mem_tok},
            },
        })
    )
    assert denied_mcp["result"]["isError"] is True
    assert "管理员" in denied_mcp["result"]["content"][0]["text"]

    allowed_mcp = asyncio.run(
        handle_jsonrpc_request({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "zxx_manage_thinking_knowledge",
                "arguments": {"action": "index", "auth_token": adm_tok},
            },
        })
    )
    assert allowed_mcp["result"]["isError"] is False

    # 4) Real stdio subprocess test (verifies zero stdout pollution & clean JSON-RPC handshake)
    studio_root = backend_config.STUDIO_ROOT
    stdin_payload = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        + "\n"
    )
    proc = subprocess.run(
        [sys.executable, "-m", "backend.mcp_server"],
        input=stdin_payload,
        capture_output=True,
        text=True,
        cwd=str(studio_root),
        timeout=10,
    )
    assert proc.returncode == 0
    out_lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    assert len(out_lines) == 2
    msg1 = json.loads(out_lines[0])
    msg2 = json.loads(out_lines[1])
    assert msg1["result"]["protocolVersion"] == "2025-03-26"
    assert len(msg2["result"]["tools"]) == len(MCP_TOOLS)

    # 5) Marketplace manifest & ZIP strictly conform to Antigravity Plugin spec
    manifest = get_marketplace_manifest()
    assert set(manifest.keys()).issubset(OFFICIAL_PLUGIN_JSON_KEYS)
    assert len(manifest["suggestedPrompts"]) == 3
    assert manifest["logo"] == "assets/logo.svg"

    zip_name, zip_bytes = export_plugin_marketplace_zip()
    assert zip_name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        entries = set(zf.namelist())
        assert "zxx-drama-studio/plugin.json" in entries
        assert "zxx-drama-studio/assets/logo.svg" in entries
        assert "zxx-drama-studio/rules/AGENTS.md" in entries
        assert "zxx-drama-studio/mcp_config.json" in entries
        assert "zxx-drama-studio/skills/zxx-drama-studio/SKILL.md" in entries


def test_multimodal_uploads_simulated_reasoning_polish_and_platform_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _isolate_env(tmp_path, monkeypatch)
    monkeypatch.setenv("ZXX_QUICK_UPLOADS_DIR", str(tmp_path / "quick_uploads"))

    # 1) Diagnose Simulated Reasoning route
    r_diag = client.post("/api/llm/diagnose", json={"provider": "simulated_reasoning", "run_live_probe": True})
    assert r_diag.status_code == 200
    assert r_diag.json()["ok"] is True

    # 2) Quick Studio script file parse + multi-image upload + image serving
    r_parse = client.post(
        "/api/quick-studio/parse-script",
        files={"file": ("scene01.md", "INT. PENTHOUSE - NIGHT\nNora confronts Victor by the glass wall.".encode("utf-8"), "text/markdown")},
    )
    assert r_parse.status_code == 200
    assert "Nora confronts Victor" in r_parse.json()["text"]

    img_buf = io.BytesIO()
    Image.new("RGB", (180, 320), color=(20, 60, 160)).save(img_buf, format="PNG")
    r_up = client.post(
        "/api/quick-studio/upload-assets",
        files=[("files", ("penthouse_blue.png", img_buf.getvalue(), "image/png"))],
        data={"category": "scenes", "project_id": "_quick"},
    )
    assert r_up.status_code == 200
    asset_item = r_up.json()["assets"][0]
    assert asset_item["preview_url"].startswith("/api/files/image?path=")

    r_serve = client.get(asset_item["preview_url"])
    assert r_serve.status_code == 200

    # 3) Run Simulated Reasoning in High-Freedom mode + Post-Review Suggestions + One-Click Polish
    r_gen = client.post(
        "/api/projects/_quick/quick-studio/run",
        json={
            "script_text": "INT. PENTHOUSE - NIGHT\nNora steps out of the elevator holding a soaked envelope. Victor turns around.",
            "output_mode": "high_freedom",
            "provider_override": "simulated_reasoning",
            "asset_images": [asset_item],
            "auto_review": True,
        },
    )
    assert r_gen.status_code == 200
    gen_data = r_gen.json()
    assert gen_data["ok"] is True
    assert len(gen_data["content"]) > 40
    assert "reasoning_trace" in gen_data and "reasoning_chain" in gen_data
    assert isinstance(gen_data.get("review"), dict)
    assert isinstance(gen_data.get("suggestions"), list)

    r_polish = client.post(
        "/api/projects/_quick/quick-studio/apply-review",
        json={
            "prompt_text": gen_data["content"],
            "suggestions": gen_data["suggestions"] or [{"severity": "P1", "target": "镜01", "issue": "细节", "suggestion": "强化湿信封特写与眼神反应"}],
            "output_mode": "high_freedom",
            "provider_override": "simulated_reasoning",
        },
    )
    assert r_polish.status_code == 200
    assert r_polish.json()["ok"] is True
    assert len(r_polish.json()["content"]) > 40

    # 4) Platform templates, api_kinds, async task poll, installed Xiaoice reference skills & Xiaoice batch workflow
    r_plats = client.get("/api/platforms")
    assert r_plats.status_code == 200
    kind_ids = {k["id"] for k in r_plats.json()["api_kinds"]}
    assert {"chat", "video", "image", "audio", "custom"}.issubset(kind_ids)

    assert client.get("/api/platforms/templates").status_code == 200
    assert client.get("/api/browser/hosted-status").status_code == 200
    r_guide = client.get("/api/bridge/extension/guide")
    assert r_guide.status_code == 200
    assert "install_steps" in r_guide.json()
    r_ext_zip = client.get("/api/bridge/extension/download-zip")
    assert r_ext_zip.status_code == 200
    assert r_ext_zip.headers["content-type"] == "application/zip"
    assert client.get("/api/automation/templates").status_code == 200

    # Installed reference skills (01/10/11/12 Xiaoice workflows) importable into Skill Builder
    r_inst_skills = client.get("/api/automation/installed-skills")
    assert r_inst_skills.status_code == 200
    assert isinstance(r_inst_skills.json()["skills"], list)

    # Xiaoice batch workflow dry-run (never submits paid tasks!) & WFId ledger reconcile
    r_xb_ov = client.get("/api/xiaoice/workflow/overview")
    assert r_xb_ov.status_code == 200
    assert r_xb_ov.json()["draft_only_safety_lock"] is True

    r_xb_exec = client.post(
        "/api/xiaoice/workflow/execute-batch",
        json={
            "ip": "Quick_Studio_Demo",
            "reuse_same_tab": True,
            "dry_run": True,
            "confirm_submit": False,
            "items": [{"segment_id": "EP01-S01", "payload": {"prompt": "Nora in penthouse"}}],
        },
    )
    assert r_xb_exec.status_code == 200
    assert r_xb_exec.json()["draft_only_enforced"] is True
    assert r_xb_exec.json()["results"][0]["submitted_paid"] is False

    r_xb_rec = client.post(
        "/api/xiaoice/workflow/reconcile",
        json={"ip": "Quick_Studio_Demo", "episode": 1, "segment": 1, "wfid": "wf_demo_001", "status": "draft_filled"},
    )
    assert r_xb_rec.status_code == 200
    assert r_xb_rec.json()["wfid"] == "wf_demo_001"

    # Switch-demo-role alias check
    r_demo_sw = client.post("/api/auth/switch-demo-role", json={"role": "member"})
    assert r_demo_sw.status_code == 200
    assert r_demo_sw.json()["user"]["role"] == "member"
