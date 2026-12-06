"""End-to-end tests for Public Cloud Mode (`ZXX_PUBLIC_MODE=1`) & per-request BYOK Gemini API key."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import _ensure_public_demo_project, app
from backend.services import workspace_scanner
from backend.services.auth_service import bootstrap_admin_from_env
from backend.services.settings_service import load_settings

client = TestClient(app)


def _setup_public_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ZXX_PUBLIC_MODE", "1")
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("ZXX_ACCOUNTS_FILE", str(tmp_path / "accounts.json"))
    monkeypatch.setenv("ZXX_QUICK_UPLOADS_DIR", str(tmp_path / "quick_uploads"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("ZXX_ACCESS_PIN", raising=False)
    monkeypatch.delenv("ZXX_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("ZXX_PUBLIC_ORIGINS", raising=False)
    projects_root = tmp_path / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)
    return projects_root


def test_public_mode_blocks_local_mac_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_public_env(tmp_path, monkeypatch)

    blocked_calls = [
        ("POST", "/api/open-in-ide", {"path": "/tmp/a.txt", "line": 1}),
        ("POST", "/api/open-in-finder", {"path": "/tmp"}),
        ("GET", "/api/cdp/status", None),
        ("POST", "/api/cdp/launch-studio-chrome", {}),
        ("POST", "/api/lan/restart", {}),
        ("GET", "/api/lan/check-hosts", None),
        ("POST", "/api/antigravity/install-plugin", {}),
        ("POST", "/api/agy/probe", {}),
        ("GET", "/api/xiaoice/inspect", None),
        ("POST", "/api/xiaoice/fill-draft", {"payload": {}}),
        ("GET", "/api/browser/hosted-status", None),
    ]

    for method, url, body in blocked_calls:
        resp = client.request(method, url, json=body)
        assert resp.status_code == 403, f"Expected 403 for {method} {url}, got {resp.status_code}"
        assert resp.json().get("public_mode_restricted") is True


def test_public_mode_health_and_demo_seed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_public_env(tmp_path, monkeypatch)
    _ensure_public_demo_project()

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["public_mode"] is True
    assert body["byok_supported"] is True
    assert body["llm"]["provider"] == "simulated_reasoning"

    r_proj = client.get("/api/projects")
    assert r_proj.status_code == 200
    projs = r_proj.json()["projects"]
    assert any(p["id"] == "Demo_Vertical_Drama_EP01" for p in projs)

    # Demo segment is immediately readable and parseable for TTS table-read
    r_tts = client.get("/api/projects/Demo_Vertical_Drama_EP01/segments/EP01-S01/table-read")
    assert r_tts.status_code == 200
    assert r_tts.json()["turn_count"] == 4
    assert r_tts.json()["speaker_count"] == 2


def test_public_mode_allows_public_https_same_origin_and_configured_origins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _setup_public_env(tmp_path, monkeypatch)
    monkeypatch.setenv("ZXX_PUBLIC_ORIGINS", "https://zhaoxiaoxi0917-spec.github.io")

    # 1) Same-origin public HTTPS host (e.g. HF Spaces / Render / Cloud Run)
    r_same = client.post(
        "/api/projects",
        json={"name": "Cloud_Drama_Test", "use_desktop_helper": False},
        headers={
            "Host": "zxx-drama-studio.hf.space",
            "Origin": "https://zxx-drama-studio.hf.space",
        },
    )
    assert r_same.status_code == 200, r_same.text

    # 2) Explicitly allowed cross-origin (GitHub Pages frontend calling cloud backend)
    r_cors = client.post(
        "/api/projects",
        json={"name": "GitHub_Pages_Drama", "use_desktop_helper": False},
        headers={
            "Host": "zxx-drama-studio.onrender.com",
            "Origin": "https://zhaoxiaoxi0917-spec.github.io",
        },
    )
    assert r_cors.status_code == 200, r_cors.text
    assert r_cors.headers.get("access-control-allow-origin") == "https://zhaoxiaoxi0917-spec.github.io"

    # 3) Untrusted random cross-site origin still blocked (CSRF protection)
    r_evil = client.post(
        "/api/projects",
        json={"name": "Evil_CSRF_Drama", "use_desktop_helper": False},
        headers={
            "Host": "zxx-drama-studio.hf.space",
            "Origin": "https://evil-attacker.example.com",
        },
    )
    assert r_evil.status_code == 403


def test_public_mode_auth_and_settings_lockdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_public_env(tmp_path, monkeypatch)
    monkeypatch.setenv("ZXX_ADMIN_EMAIL", "owner@zxxdrama.dev")
    monkeypatch.setenv("ZXX_ADMIN_PASSWORD", "OwnerSecret123!")

    admin_user = bootstrap_admin_from_env()
    assert admin_user is not None
    assert admin_user["role"] == "admin"

    # 1) Public self-registration ALWAYS creates `member`, even if client asks for `admin`
    r_reg = client.post(
        "/api/auth/register",
        json={
            "email": "visitor@example.com",
            "password": "Password123!",
            "display_name": "Public Visitor",
            "role": "admin",
        },
    )
    assert r_reg.status_code == 200
    visitor_token = r_reg.json()["token"]
    assert r_reg.json()["user"]["role"] == "member"

    # 2) Visitor cannot switch role to admin
    r_elev = client.post(
        "/api/auth/switch-role",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {visitor_token}"},
    )
    assert r_elev.status_code == 403

    # 3) Local Google auto-login without verified token is blocked in Public Mode
    r_google = client.post(
        "/api/auth/google",
        json={"google_email": "spoof@gmail.com", "role_if_new": "admin"},
    )
    assert r_google.status_code == 403

    # 4) Visitor cannot modify global settings
    r_set_denied = client.put(
        "/api/settings",
        json={"llm": {"provider": "gemini"}},
        headers={"Authorization": f"Bearer {visitor_token}"},
    )
    assert r_set_denied.status_code == 403

    # 5) Owner admin CAN log in and update global settings
    r_login = client.post(
        "/api/auth/login",
        json={"identifier": "owner@zxxdrama.dev", "password": "OwnerSecret123!"},
    )
    assert r_login.status_code == 200
    admin_token = r_login.json()["token"]
    assert r_login.json()["user"]["role"] == "admin"

    r_set_ok = client.put(
        "/api/settings",
        json={"workspace": {"default_max_words": 68}},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r_set_ok.status_code == 200


def test_byok_gemini_key_is_ephemeral_per_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _setup_public_env(tmp_path, monkeypatch)

    # Without BYOK header, TTS & image Gemini auth report unconfigured
    r_no_key = client.get("/api/tts/status")
    assert r_no_key.status_code == 200
    assert r_no_key.json()["configured"] is False

    # With X-Gemini-Api-Key header, request sees BYOK configured
    r_with_key = client.get(
        "/api/tts/status",
        headers={"X-Gemini-Api-Key": "AIzaSyDemoVisitorKeyOnlyInMemory"},
    )
    assert r_with_key.status_code == 200
    assert r_with_key.json()["configured"] is True
    assert "BYOK" in r_with_key.json()["source"]

    # Immediately next request without header does NOT retain the previous visitor's key
    r_after = client.get("/api/tts/status")
    assert r_after.status_code == 200
    assert r_after.json()["configured"] is False

    # And the visitor's key was NEVER persisted to settings.json
    settings_file = tmp_path / "settings.json"
    if settings_file.exists():
        assert "AIzaSyDemoVisitorKeyOnlyInMemory" not in settings_file.read_text(encoding="utf-8")
    cfg = load_settings()
    assert cfg["llm"]["api_key"] == ""
    assert cfg["image"]["api_key"] == ""
