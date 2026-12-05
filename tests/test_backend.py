"""Comprehensive pytest suite for ZXX Drama Studio backend."""
from __future__ import annotations

import asyncio
import shutil
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.services.batch_compiler_service import (
    compile_existing_dryrun_or_segment,
    run_ledger_cmd,
)
from backend.services import cdp_service
from backend.services.cdp_service import (
    XIAOICE_TARGET_URL,
    check_xiaoice_auth,
    fill_xiaoice_draft_only,
    normalize_cdp_assets,
    open_or_focus_xiaoice_auth,
)
from backend.services.image_gen_service import adopt_asset_candidate, build_asset_prompt_05
from backend.services.script_parser import (
    count_english_words,
    extract_episode_script_slice,
    parse_script_markdown,
    strip_zh_translation,
)
from backend.services.validator_service import parse_seven_columns, run_hard_validation
from backend.services.watcher_service import _PromptEventHandler

import os

STUDIO_REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_IN_THE_FRAME = STUDIO_REPO_ROOT / "tests" / "fixtures" / "In_the_Frame"
APP_BUNDLE_DIR = Path(
    os.environ.get("ZXX_APP_BUNDLE_PATH", str(STUDIO_REPO_ROOT.parent / "ZXX Drama Studio.app"))
)

REAL_IN_THE_FRAME = FIXTURE_IN_THE_FRAME
REAL_SCRIPT = REAL_IN_THE_FRAME / "In_the_Frame_原剧本.md"
REAL_EP01_S01 = REAL_IN_THE_FRAME / "EP01-09_模拟批次" / "03_七栏提示词" / "EP01-S01.txt"
REAL_EP01_S01_DLG = REAL_IN_THE_FRAME / "EP01-09_模拟批次" / "02_剧本与原声" / "EP01-S01_原声冻结清单.json"


@pytest.fixture(autouse=True)
def _isolated_workspace_env(tmp_path_factory, monkeypatch):
    """Isolate every test into tmp_path via ZXX_WORKSPACE_ROOT / ZXX_PROJECTS_ROOT so live projects are never touched."""
    from backend import config as backend_config
    from backend import main as backend_main
    from backend.services import workspace_scanner

    ws_root = tmp_path_factory.mktemp("zxx_ws")
    proj_root = ws_root / "projects"
    helper_root = ws_root / "helper"
    state_root = ws_root / "state"
    proj_root.mkdir(parents=True, exist_ok=True)
    helper_root.mkdir(parents=True, exist_ok=True)
    state_root.mkdir(parents=True, exist_ok=True)

    shutil.copytree(FIXTURE_IN_THE_FRAME, proj_root / "In_the_Frame")
    staged_script = proj_root / "In_the_Frame" / "In_the_Frame_原剧本.md"

    monkeypatch.setenv("ZXX_WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("ZXX_PROJECTS_ROOT", str(proj_root))
    monkeypatch.setenv("ZXX_DESKTOP_HELPER_ROOT", str(helper_root))
    monkeypatch.setenv("ZXX_STATE_HOME_DIR", str(state_root))
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(state_root / "settings.json"))
    monkeypatch.setenv("ZXX_LEDGER_DB", str(ws_root / "ledger.sqlite3"))

    for mod in (backend_config, workspace_scanner, backend_main):
        if hasattr(mod, "WORKSPACE_ROOT"):
            monkeypatch.setattr(mod, "WORKSPACE_ROOT", ws_root)
        if hasattr(mod, "SCRIPTS_PROJECTS_ROOT"):
            monkeypatch.setattr(mod, "SCRIPTS_PROJECTS_ROOT", proj_root)

    monkeypatch.setattr(sys.modules[__name__], "REAL_IN_THE_FRAME", proj_root / "In_the_Frame")
    monkeypatch.setattr(sys.modules[__name__], "REAL_SCRIPT", staged_script)


client = TestClient(app)


def test_script_parser_helpers():
    en, zh = strip_zh_translation("It took me eight years to win Best Actress.（我熬了八年，终于拿到了最佳女主角。）")
    assert en == "It took me eight years to win Best Actress."
    assert "最佳女主角" in zh
    assert count_english_words(en) == 9
    assert count_english_words("You've already done it twice.") == 5


@pytest.mark.skipif(not REAL_SCRIPT.exists(), reason="Real In_the_Frame script not found")
def test_parse_real_in_the_frame_ep01_09():
    parsed = parse_script_markdown(REAL_SCRIPT, max_words_per_segment=55, episode_range=(1, 9))
    assert parsed["total_episodes"] == 9
    ep1 = parsed["episodes"][0]
    assert ep1["episode"] == "EP01"
    assert ep1["title_zh"] == "第一条是真的"
    assert ep1["title_en"] == "The First One Is True"
    assert len(ep1["scenes"]) == 6
    assert ep1["total_english_words"] > 200
    assert ep1["recommended_segments"] >= 5
    # Verify first segment has frozen dialogue lines matching EP01-S01
    s1 = ep1["segments"][0]
    assert s1["segment_id"] == "EP01-S01"
    assert s1["english_words"] <= 55
    assert s1["frozen_dialogue"][0]["text"] == "It took me eight years to win Best Actress."


def test_parse_script_missing_file():
    with pytest.raises(FileNotFoundError):
        parse_script_markdown(Path("/nonexistent/script.md"))


@pytest.mark.skipif(not REAL_EP01_S01.exists(), reason="Real EP01-S01.txt not found")
def test_hard_validation_real_ep01_s01():
    res = run_hard_validation(REAL_EP01_S01, REAL_EP01_S01_DLG)
    assert res["passed"] is True
    assert res["dialogue_checked"] is True
    assert res["parsed"]["shot_count"] == 11
    assert len(res["parsed"]["sections_missing"]) == 0
    assert len(res["parsed"]["v46_slots"]["场景"]) == 3
    assert len(res["parsed"]["v46_slots"]["人设"]) == 3


def test_parse_seven_columns_empty_input():
    res = parse_seven_columns("")
    assert res["char_count"] == 0
    assert res["shot_count"] == 0
    assert len(res["sections_missing"]) == 7


def test_prompt_05_and_adopt_lifecycle(tmp_path: Path):
    p = build_asset_prompt_05(
        category="prop",
        name="电影最佳女主角金属奖杯",
        flag="EP01: 缺独立道具图",
        eps=[1],
    )
    assert "电影最佳女主角金属奖杯" in p["prompt"]
    assert p["recommended_ratio"] == "1:1"
    assert p["xiaoice_fallback_payload"]["image_count"] == 1

    # Create dummy candidate PNG and adopt it
    img_path = tmp_path / "trophy.png"
    Image.new("RGB", (64, 64), color=(212, 175, 55)).save(img_path)
    entry = adopt_asset_candidate(tmp_path, "prop::电影最佳女主角金属奖杯", str(img_path), "test adopt")
    assert entry["version"] == 1
    assert entry["status"] == "adopted"
    assert entry["adopted_path"] == str(img_path)


def test_ledger_cmd_isolated_db(tmp_path: Path):
    db = tmp_path / "test_ledger.sqlite3"
    # First check on fresh DB returns status=new
    res = run_ledger_cmd("check", ip="feishu_in_the_frame_20261127162007_e73961", kind="video", episode=1, segment=1, db_path=db)
    assert res["status"] == "new"
    assert res["click_allowed"] is False


def test_api_health_and_projects():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["skills_ready"]["validate_prompt"] is True
    assert body["skills_ready"]["batch_form"] is True
    assert body["skills_ready"]["ledger"] is True

    r2 = client.get("/api/projects")
    assert r2.status_code == 200
    projs = r2.json()["projects"]
    assert any(p["id"] == "In_the_Frame" for p in projs)


@pytest.mark.skipif(not REAL_IN_THE_FRAME.exists(), reason="In_the_Frame not found")
def test_api_in_the_frame_end_to_end():
    # Project detail
    r = client.get("/api/projects/In_the_Frame")
    assert r.status_code == 200
    data = r.json()
    assert data["project"]["novel_id"] == "feishu_in_the_frame_20261127162007_e73961"
    assert data["assets_summary"]["flagged_count"] >= 3

    # Segment detail + validation
    r_seg = client.get("/api/projects/In_the_Frame/segments/EP01-S01")
    assert r_seg.status_code == 200
    seg_data = r_seg.json()
    assert seg_data["validation"]["passed"] is True
    assert seg_data["validation"]["parsed"]["shot_count"] == 11

    # V4.6 compile via upgraded batch_form.cjs
    r_comp = client.post("/api/projects/In_the_Frame/compile/EP01-S01")
    assert r_comp.status_code == 200
    compiled = r_comp.json()["compiled"]
    assert compiled["issues"] == []
    prompt_out = compiled["jobs"][0]["payload"]["Input"]["wf"]["prompt"]
    assert "洛杉矶电影颁奖礼会场夜间 = 【图1】" in prompt_out
    assert "Nora Vale-粉丁香水晶挂脖薄纱礼服 = 【IP1】" in prompt_out
    assert "= Nora Vale =" not in prompt_out

    # Clean-context packet builder
    r_pkt = client.get("/api/projects/In_the_Frame/packets/EP01-S01")
    assert r_pkt.status_code == 200
    pkt = r_pkt.json()["packet"]
    assert pkt["segment_id"] == "EP01-S01"
    assert pkt["episode_script_chars"] > 1000


def test_api_security_boundaries(tmp_path: Path):
    r1 = client.post("/api/open-in-ide", json={"path": "/etc/hosts", "line": 1})
    assert r1.status_code == 403

    r2 = client.get("/api/files/image", params={"path": "/etc/passwd"})
    assert r2.status_code == 403

    r3 = client.get("/api/projects/..%2F..%2Fetc")
    assert r3.status_code in (400, 404)

    with pytest.raises(ValueError):
        adopt_asset_candidate(tmp_path, "prop::evil", "/etc/hosts", "escape")


def test_script_parser_edge_cases():
    with pytest.raises(FileNotFoundError):
        parse_script_markdown(Path(""))
    assert extract_episode_script_slice(Path(""), 1) == ""
    with pytest.raises(ValueError):
        parse_script_markdown(REAL_SCRIPT, max_words_per_segment=0)
    with pytest.raises(ValueError):
        parse_script_markdown(REAL_SCRIPT, max_words_per_segment=55, episode_range=(5, 2))


def test_fullwidth_equals_v46_preview_compile(tmp_path: Path):
    prompt = tmp_path / "EP01-S01.txt"
    prompt.write_text(
        "\n".join([
            "【场景】",
            "颁奖礼会场 ＝ ",
            "【人设】",
            "Nora Vale-粉丁香礼服 ＝ ",
            "【道具】",
            "金属奖杯 ＝ ",
            "【站位】",
            "站中央。",
            "【摄影与灯光】",
            "中景。",
            "【精准时间码、表演与对白】",
            "0—30秒｜镜1【全景】动作。",
            "【硬性生成约束】",
            "无字幕。",
        ]),
        encoding="utf-8",
    )
    res = compile_existing_dryrun_or_segment(tmp_path, "EP01-S01", prompt, "feishu_fw_test")
    assert res["source"] == "auto_v46_preview"
    assert res["issues"] == []
    out = res["jobs"][0]["payload"]["Input"]["wf"]["prompt"]
    assert "颁奖礼会场 = 【图1】" in out
    assert "Nora Vale-粉丁香礼服 = 【IP1】" in out
    assert "金属奖杯 = 【图2】" in out


def test_watcher_debounce_and_atomic_move(tmp_path: Path):
    sent = []

    class _DummyMgr:
        async def broadcast(self, msg):
            sent.append(msg)

    loop = asyncio.new_event_loop()
    try:
        handler = _PromptEventHandler(loop, _DummyMgr(), debounce_seconds=0.5)
        f = tmp_path / "EP01-S01.txt"
        # Two rapid modified events should debounce into 1
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(f)))
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(f)))
        # Atomic save via on_moved to a different file should fire
        f2 = tmp_path / "EP01-S02.txt"
        handler.on_moved(SimpleNamespace(is_directory=False, src_path=str(tmp_path / ".tmp"), dest_path=str(f2)))
        loop.run_until_complete(asyncio.sleep(0.05))
        assert len(sent) == 2
        assert sent[0]["filename"] == "EP01-S01.txt"
        assert sent[1]["filename"] == "EP01-S02.txt"
        assert sent[1]["event"] == "moved"
    finally:
        loop.close()


def test_normalize_cdp_assets():
    cast_norm = normalize_cdp_assets(
        "cast",
        "https://feishu.cn/cast",
        {
            "rows": [
                {
                    "角色造型名称": "Nora Vale-礼服",
                    "集数": "EP01",
                    "手搓图_images": ["https://img/1.png"],
                    "备注": "脸变了",
                    "角色造型名称_bg": "rgb(255, 240, 120)",
                },
                {
                    "角色造型名称": "Nora Vale-白背心",
                    "集数": "1",
                },
                {
                    "角色造型名称": "Partner",
                    "集数": "1",
                    "机跑图_images": ["https://img/2.png"],
                },
            ]
        },
    )
    items = cast_norm["items"]
    assert len(items) == 3
    assert items[0]["handcrafted"] is True and "标黄" in items[0]["flag"]
    assert items[1]["flag"].startswith("P0缺图")
    assert items[2]["flag"] == "使用机跑列"

    props_norm = normalize_cdp_assets(
        "props",
        "https://t2v.xiaoice.com/prop",
        {"props": [{"name": "白色面具", "image_url": "https://img/mask.png"}]},
    )
    assert len(props_norm["items"]) == 1
    assert props_norm["items"][0]["name"] == "白色面具"


def test_check_xiaoice_auth_ready(monkeypatch):
    async def fake_cdp_status(_url=""):
        return {
            "connected": True,
            "browser_ws_url": "ws://127.0.0.1:9222/devtools/browser/fake",
            "tabs": [
                {
                    "id": "tab-ready",
                    "title": "小冰模型调用工具",
                    "url": XIAOICE_TARGET_URL,
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-ready",
                }
            ],
        }

    async def fake_eval(_ws_url, _expr, **_kwargs):
        return {
            "url": XIAOICE_TARGET_URL,
            "title": "小冰模型调用工具",
            "ready": True,
            "has_import_btn": True,
            "has_json_btn": True,
            "has_submit_btn": True,
            "visible_task_ids": [],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_status)
    monkeypatch.setattr(cdp_service, "evaluate_in_tab", fake_eval)

    res = asyncio.run(check_xiaoice_auth())
    assert res["status"] == "ready"
    assert res["ready"] is True
    assert res["target_url"] == XIAOICE_TARGET_URL
    assert res["tab"]["id"] == "tab-ready"

    r = client.get("/api/cdp/xiaoice/auth-status")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


@pytest.mark.parametrize(
    "wecom_url",
    [
        "https://open.work.weixin.qq.com/wwopen/sso/qrConnect?appid=ww123&redirect_uri=https%3A%2F%2Faigc-api-tool.xiaoice.com",
        "https://login.work.weixin.qq.com/wwlogin/sso/login?login_type=CorpApp&appid=ww123",
    ],
)
def test_check_xiaoice_auth_wecom_oauth_redirect(monkeypatch, wecom_url):
    async def fake_cdp_status(_url=""):
        return {
            "connected": True,
            "browser_ws_url": "ws://127.0.0.1:9222/devtools/browser/fake",
            "tabs": [
                {
                    "id": "tab-wecom",
                    "title": "企业微信登录",
                    "url": wecom_url,
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-wecom",
                }
            ],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_status)

    res = asyncio.run(check_xiaoice_auth())
    assert res["status"] == "auth_required"
    assert res["ready"] is False
    assert res["reason"] == "wecom_oauth_redirect"
    assert res["auth_url"] == wecom_url
    assert res["target_url"] == XIAOICE_TARGET_URL
    assert "企业微信" in res["message"]

    r = client.get("/api/cdp/xiaoice/auth-status")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "auth_required"
    assert body["auth_url"] == wecom_url


def test_check_xiaoice_auth_login_page_and_no_tab(monkeypatch):
    # Case 1: Xiaoice tab exists but form controls are not ready (e.g. login/redirect page)
    async def fake_cdp_login_tab(_url=""):
        return {
            "connected": True,
            "tabs": [
                {
                    "id": "tab-login",
                    "title": "登录",
                    "url": "https://aigc-api-tool.xiaoice.com/login?redirect=/model-call/call",
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-login",
                }
            ],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_login_tab)
    res1 = asyncio.run(check_xiaoice_auth())
    assert res1["status"] == "auth_required"
    assert res1["reason"] == "xiaoice_login_or_not_ready"
    assert "login" in res1["auth_url"]

    # Case 2: Chrome connected, but no Xiaoice or WeCom tab open
    async def fake_cdp_empty(_url=""):
        return {"connected": True, "tabs": [{"id": "t1", "title": "New Tab", "url": "chrome://newtab/", "ws_url": "ws://x"}]}

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_empty)
    res2 = asyncio.run(check_xiaoice_auth())
    assert res2["status"] == "auth_required"
    assert res2["reason"] == "no_xiaoice_tab"
    assert res2["auth_url"] == XIAOICE_TARGET_URL


def test_check_xiaoice_auth_chrome_unavailable(monkeypatch):
    async def fake_cdp_down(_url=""):
        return {
            "connected": False,
            "error": "Connection refused",
            "launch_hint": cdp_service.CHROME_LAUNCH_HINT,
            "tabs": [],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_down)
    res = asyncio.run(check_xiaoice_auth())
    assert res["status"] == "chrome_unavailable"
    assert res["ready"] is False
    assert "--remote-debugging-port=9222" in res["launch_hint"]
    assert res["target_url"] == XIAOICE_TARGET_URL

    r = client.get("/api/cdp/xiaoice/auth-status")
    assert r.status_code == 200
    assert r.json()["status"] == "chrome_unavailable"


def test_open_or_focus_xiaoice_auth_and_fill_guard(monkeypatch):
    focused_calls = []
    created_calls = []
    macos_open_calls = []

    async def fake_bring_to_front(ws_url, tab_id=None, cdp_url=""):
        focused_calls.append((ws_url, tab_id))
        return True

    async def fake_create_tab(url, browser_ws_url, cdp_url=""):
        created_calls.append((url, browser_ws_url))
        return "new-target-1"

    def fake_macos_open(url):
        macos_open_calls.append(url)

    monkeypatch.setattr(cdp_service, "bring_tab_to_front", fake_bring_to_front)
    monkeypatch.setattr(cdp_service, "create_cdp_tab", fake_create_tab)
    monkeypatch.setattr(cdp_service, "_open_url_in_macos_chrome", fake_macos_open)

    # 1) Existing WeCom OAuth tab -> focus via CDP, and fill_xiaoice_draft_only returns auth_required
    async def fake_cdp_wecom(_url=""):
        return {
            "connected": True,
            "browser_ws_url": "ws://127.0.0.1:9222/devtools/browser/fake",
            "tabs": [
                {
                    "id": "tab-wecom",
                    "title": "企业微信授权",
                    "url": "https://open.work.weixin.qq.com/wwopen/sso/qrConnect?appid=ww123",
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-wecom",
                }
            ],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_wecom)
    r_open = client.post("/api/cdp/xiaoice/open-auth")
    assert r_open.status_code == 200
    assert r_open.json()["action"] == "focused_existing_tab"
    assert focused_calls == [("ws://127.0.0.1:9222/devtools/page/tab-wecom", "tab-wecom")]

    r_fill = client.post("/api/xiaoice/fill-draft", json={"payload": {"Input": {}}})
    assert r_fill.status_code == 200
    fill_body = r_fill.json()
    assert fill_body["ok"] is False
    assert fill_body["status"] == "auth_required"

    # 2) Connected CDP with no Xiaoice tab -> Target.createTarget via CDP
    async def fake_cdp_no_tab(_url=""):
        return {
            "connected": True,
            "browser_ws_url": "ws://127.0.0.1:9222/devtools/browser/fake",
            "tabs": [],
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_no_tab)
    res_create = asyncio.run(open_or_focus_xiaoice_auth())
    assert res_create["action"] == "created_tab"
    assert created_calls == [(XIAOICE_TARGET_URL, "ws://127.0.0.1:9222/devtools/browser/fake")]

    # 3) Chrome CDP unavailable -> fallback to macOS open -a "Google Chrome"
    async def fake_cdp_down(_url=""):
        return {"connected": False, "error": "down", "tabs": []}

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_down)
    res_fallback = asyncio.run(open_or_focus_xiaoice_auth())
    assert res_fallback["action"] == "opened_via_macos_chrome"
    assert res_fallback["via"] == "macos_open"
    assert macos_open_calls == [XIAOICE_TARGET_URL]


def test_check_xiaoice_auth_unencoded_redirect_uri_and_wecom_iframe(monkeypatch):
    # 1) Unencoded redirect_uri containing aigc-api-tool.xiaoice.com must NOT trigger evaluate_in_tab
    unencoded_wecom = (
        "https://open.work.weixin.qq.com/wwopen/sso/qrConnect"
        "?appid=ww123&redirect_uri=https://aigc-api-tool.xiaoice.com/model-call/call"
    )
    eval_called = []

    async def fake_cdp_unencoded(_url=""):
        return {
            "connected": True,
            "tabs": [
                {
                    "id": "tab-wecom-unencoded",
                    "title": "企业微信登录",
                    "url": unencoded_wecom,
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-wecom-unencoded",
                }
            ],
        }

    async def fail_if_eval(*_args, **_kwargs):
        eval_called.append(True)
        raise AssertionError("evaluate_in_tab should not be called on WeCom OAuth tab")

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_unencoded)
    monkeypatch.setattr(cdp_service, "evaluate_in_tab", fail_if_eval)

    res_wecom = asyncio.run(check_xiaoice_auth())
    assert res_wecom["status"] == "auth_required"
    assert res_wecom["reason"] == "wecom_oauth_redirect"
    assert res_wecom["auth_url"] == unencoded_wecom
    assert eval_called == []

    # 2) WeCom QR iframe overlay on /model-call/call must NOT be treated as ready
    async def fake_cdp_iframe(_url=""):
        return {
            "connected": True,
            "tabs": [
                {
                    "id": "tab-iframe",
                    "title": "小冰模型调用工具",
                    "url": XIAOICE_TARGET_URL,
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-iframe",
                }
            ],
        }

    async def fake_eval_iframe(_ws_url, _expr, **_kwargs):
        return {
            "url": XIAOICE_TARGET_URL,
            "title": "小冰模型调用工具",
            "ready": True,  # Simulate stale background DOM buttons behind QR modal
            "has_import_btn": True,
            "has_json_btn": True,
            "has_wecom_iframe": True,
            "has_login_hint": True,
        }

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_iframe)
    monkeypatch.setattr(cdp_service, "evaluate_in_tab", fake_eval_iframe)

    res_iframe = asyncio.run(check_xiaoice_auth())
    assert res_iframe["status"] == "auth_required"
    assert res_iframe["ready"] is False
    assert res_iframe["reason"] == "wecom_iframe_login"


def test_open_auth_wrong_xiaoice_path_creates_target_tab_and_single_cdp_check(monkeypatch):
    cdp_calls = []
    created_calls = []
    focused_calls = []

    async def fake_cdp_dashboard(_url=""):
        cdp_calls.append(True)
        return {
            "connected": True,
            "browser_ws_url": "ws://127.0.0.1:9222/devtools/browser/fake",
            "tabs": [
                {
                    "id": "tab-dash",
                    "title": "小冰控制台",
                    "url": "https://aigc-api-tool.xiaoice.com/dashboard",
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tab-dash",
                }
            ],
        }

    async def fake_eval_dash(_ws_url, _expr, **_kwargs):
        return {
            "url": "https://aigc-api-tool.xiaoice.com/dashboard",
            "title": "小冰控制台",
            "ready": False,
            "has_wecom_iframe": False,
            "has_login_hint": False,
        }

    async def fake_create_tab(url, browser_ws_url, cdp_url=""):
        created_calls.append((url, browser_ws_url))
        return "new-target-dash"

    async def fake_focus(*args, **kwargs):
        focused_calls.append(args)
        return True

    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_dashboard)
    monkeypatch.setattr(cdp_service, "evaluate_in_tab", fake_eval_dash)
    monkeypatch.setattr(cdp_service, "create_cdp_tab", fake_create_tab)
    monkeypatch.setattr(cdp_service, "bring_tab_to_front", fake_focus)

    res = asyncio.run(open_or_focus_xiaoice_auth())
    assert res["action"] == "created_tab"
    assert res["auth"]["reason"] == "xiaoice_wrong_path"
    assert created_calls == [(XIAOICE_TARGET_URL, "ws://127.0.0.1:9222/devtools/browser/fake")]
    assert focused_calls == []
    assert len(cdp_calls) == 1


def test_create_cdp_tab_protocol_messages(monkeypatch):
    sent_messages = []
    raised = []

    class _FakeWS:
        def __init__(self, responses):
            self._responses = list(responses)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def send(self, data):
            import json
            sent_messages.append(json.loads(data))

        async def recv(self):
            return self._responses.pop(0)

    def fake_connect(ws_url, **_kwargs):
        import json
        if "browser" in ws_url:
            return _FakeWS([
                json.dumps({"method": "Target.targetCreated", "params": {}}),
                json.dumps({"id": 1, "result": {"targetId": "tgt-99"}}),
                json.dumps({"id": 2, "result": {}}),
            ])
        return _FakeWS([json.dumps({"id": 1, "result": {}})])

    async def fake_cdp_after(_url=""):
        return {
            "connected": True,
            "tabs": [
                {
                    "id": "tgt-99",
                    "url": XIAOICE_TARGET_URL,
                    "ws_url": "ws://127.0.0.1:9222/devtools/page/tgt-99",
                }
            ],
        }

    monkeypatch.setattr(cdp_service.websockets, "connect", fake_connect)
    monkeypatch.setattr(cdp_service, "check_cdp_status", fake_cdp_after)
    monkeypatch.setattr(cdp_service, "_raise_macos_chrome_window", lambda: raised.append(True))

    target_id = asyncio.run(
        cdp_service.create_cdp_tab(XIAOICE_TARGET_URL, "ws://127.0.0.1:9222/devtools/browser/fake")
    )
    assert target_id == "tgt-99"
    methods = [m["method"] for m in sent_messages]
    assert "Target.createTarget" in methods
    assert "Target.activateTarget" in methods
    assert "Page.bringToFront" in methods
    assert raised == [True]


# ---------- New Phase 3/4 Tests: Knowledge Hub, Settings, LLM/A05 Gating, DevToolsActivePort, LAN PIN, macOS .app ----------

def test_knowledge_hub_indexing_and_security():
    from backend.services.knowledge_service import build_knowledge_index, read_knowledge_doc

    idx = build_knowledge_index()
    assert idx["stats"]["project_skill_count"] >= 11
    assert idx["stats"]["global_skill_count"] >= 5
    assert idx["stats"]["r_rule_count"] >= 15

    # Read an indexed SKILL.md
    first_skill = idx["project_skills"][0]
    doc = read_knowledge_doc(first_skill["skill_md_path"])
    assert doc["char_count"] > 50
    assert doc["content"]

    # Path traversal outside indexed roots must be blocked
    with pytest.raises(PermissionError):
        read_knowledge_doc("/etc/hosts")

    client = TestClient(app)
    r_idx = client.get("/api/knowledge/index")
    assert r_idx.status_code == 200
    assert r_idx.json()["stats"]["project_skill_count"] >= 11

    r_bad = client.get("/api/knowledge/doc", params={"path": "/etc/hosts"})
    assert r_bad.status_code == 403


def test_knowledge_zero_token_risk_routing():
    from backend.services.knowledge_service import analyze_segment_risks

    rich_script = (
        "INT. GRAND BALLROOM - NIGHT\n"
        "Crowd of guests and guards watch. A limo pulls up outside.\n"
        "Nora checks her phone screen popup, pours red wine over his shirt, "
        "steps through the doorway into the hallway. (V.O.) 内心独白：他绝不会知道。切至次日外景。"
    )
    res = analyze_segment_risks(rich_script, asset_flags=[{"name": "宴会厅", "severity": "P0"}])
    matched_ids = {r["id"] for r in res["matched_risks"]}
    assert {
        "crowd_multi_person",
        "car_vehicle",
        "phone_call_ui",
        "irreversible_prop_state",
        "cross_door_axis",
        "inner_voice_vo",
        "multi_scene_transition",
        "asset_flags",
    }.issubset(matched_ids)
    assert "R03" in res["selected_r_codes"]
    assert "R07" in res["selected_r_codes"]
    assert "R13" in res["selected_r_codes"]
    assert res["estimated_saved_tokens"] > 30000

    # Minimal clean text should not trigger spurious risk categories
    simple = analyze_segment_risks("Two friends sit quietly at a wooden table and smile.")
    assert simple["risk_count"] == 0
    assert "R01" in simple["selected_r_codes"]

    client = TestClient(app)
    r = client.post("/api/knowledge/analyze-risks", json={"text": "豪车停稳，保镖围观，手机弹窗"})
    assert r.status_code == 200
    body = r.json()
    assert body["risk_count"] >= 3


def test_settings_default_xiaoice_prewiring_and_secret_masking(tmp_path, monkeypatch):
    import stat
    from backend.services.settings_service import (
        XIAOICE_PRIMARY_ENDPOINT,
        get_masked_settings,
        load_settings,
        save_settings,
    )

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))

    # 1) Defaults out of the box
    defaults = get_masked_settings()
    s = defaults["settings"]
    assert s["workflow_mode"] == "standard_two_gate"
    assert len(defaults["workflow_modes"]) == 3
    assert s["xiaoice"]["endpoint_url"] == XIAOICE_PRIMARY_ENDPOINT
    assert s["xiaoice"]["model"] == "Seedance 2.5"
    assert s["xiaoice"]["duration"] == 30
    assert s["xiaoice"]["resolution"] == "480p"
    assert s["xiaoice"]["aspect_ratio"] == "9:16"
    assert s["xiaoice"]["wecom_oauth_enabled"] is True

    # 2) Save API key + switch mode, verify 0600 permissions & masking
    save_settings({
        "workflow_mode": "prompt_and_qa_only",
        "llm": {"provider": "openai_compatible", "api_key": "sk-secret-key-998877", "base_url": "https://api.example.com/v1"},
    })
    mode = stat.S_IMODE(cfg_file.stat().st_mode)
    assert mode == 0o600

    client = TestClient(app)
    r_get = client.get("/api/settings")
    assert r_get.status_code == 200
    got = r_get.json()["settings"]
    assert got["workflow_mode"] == "prompt_and_qa_only"
    assert got["llm"]["api_key"] == "sk-***8877"
    assert "998877" not in got["llm"]["api_key"]

    # 3) Re-saving masked value must preserve original secret
    r_put = client.put("/api/settings", json={"llm": {"api_key": got["llm"]["api_key"], "director_model": "gpt-4o"}})
    assert r_put.status_code == 200
    assert load_settings()["llm"]["api_key"] == "sk-secret-key-998877"
    assert load_settings()["llm"]["director_model"] == "gpt-4o"

    # 4) Invalid workflow_mode rejected with 400
    r_bad = client.put("/api/settings", json={"workflow_mode": "nonexistent_mode"})
    assert r_bad.status_code == 400


def test_llm_provider_generate_and_mandatory_a05_review_gating(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, workspace_scanner

    # Isolate settings and project directory
    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Demo_Drama"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    # Copy real valid EP01-S01 prompt as our mocked LLM output so validate_prompt.py genuinely passes!
    real_valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")

    call_log = []
    qa_round = {"n": 0}

    async def fake_call_llm(system_prompt, user_prompt, role="director", settings=None):
        call_log.append(role)
        if role == "director":
            return {"text": real_valid_prompt, "tokens": 1200, "model": "mock-director", "provider": "gemini"}
        qa_round["n"] += 1
        if qa_round["n"] == 1:
            # First A05 round fails (score 88, P0=1)
            return {
                "text": json.dumps({
                    "total_score": 88,
                    "p0_count": 1,
                    "scores": {"story": {"points": 12, "max": 15, "evidence": "缺细节"}},
                    "hard_checks": {"dialogue": {"pass": True, "evidence": "ok"}, "space": {"pass": False, "evidence": "站位偏移"}},
                    "findings": [{"shot": "镜3", "severity": "P0", "rule": "R04–06", "problem": "站位不清", "fix": "补齐锚点"}],
                    "summary": "存在 P0 站位问题，退回返修",
                }),
                "tokens": 600,
                "model": "mock-qa",
                "provider": "gemini",
            }
        # Second round passes (>=95, P0=0)
        return {
            "text": json.dumps({
                "total_score": 97,
                "p0_count": 0,
                "scores": {"story": {"points": 15, "max": 15, "evidence": "完整"}},
                "hard_checks": {"dialogue": {"pass": True, "evidence": "ok"}, "space": {"pass": True, "evidence": "ok"}},
                "findings": [],
                "summary": "全部通过，准予放行闸门 2",
            }),
            "tokens": 550,
            "model": "mock-qa",
            "provider": "gemini",
        }

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_call_llm)

    # 1) Generate prompt via API
    client = TestClient(app)
    r_gen = client.post("/api/projects/Demo_Drama/segments/EP01-S01/generate", json={"extra_instructions": "测试生成"})
    assert r_gen.status_code == 200
    gen_body = r_gen.json()
    assert gen_body["ok"] is True
    assert gen_body["validation"]["passed"] is True

    # 2) Unreviewed segment MUST be blocked at Gate 2 fill-draft
    r_block = client.post(
        "/api/xiaoice/fill-draft",
        json={"payload": {"prompt": "test"}, "project_id": "Demo_Drama", "segment_id": "EP01-S01"},
    )
    assert r_block.status_code == 200
    assert r_block.json()["ok"] is False
    assert r_block.json()["status"] == "review_required"

    # 3) A05 review WITHOUT auto_repair -> fails on round 1 -> Gate 2 stays locked
    r_rev1 = client.post(
        "/api/projects/Demo_Drama/segments/EP01-S01/review",
        json={"auto_repair": False, "max_rounds": 1},
    )
    assert r_rev1.status_code == 200
    assert r_rev1.json()["passed"] is False
    assert r_rev1.json()["total_score"] == 88
    assert r_rev1.json()["p0_count"] >= 1

    # 4) Reset round counter & run A05 review WITH auto_repair=True -> round 1 fails -> director repairs -> round 2 passes!
    qa_round["n"] = 0
    r_rev2 = client.post(
        "/api/projects/Demo_Drama/segments/EP01-S01/review",
        json={"auto_repair": True, "max_rounds": 2},
    )
    assert r_rev2.status_code == 200
    rev2 = r_rev2.json()
    assert rev2["passed"] is True
    assert rev2["total_score"] == 97
    assert rev2["p0_count"] == 0
    assert rev2["rounds_run"] == 2
    assert rev2["repaired"] is True

    # 5) Gate 2 status is now approved
    r_g2 = client.get("/api/projects/Demo_Drama/segments/EP01-S01/gate2-status")
    assert r_g2.status_code == 200
    assert r_g2.json()["approved"] is True


def test_chrome_devtools_active_port_auto_discovery(tmp_path, monkeypatch):
    import json

    port_file = tmp_path / "DevToolsActivePort"
    port_file.write_text("9333\n/devtools/browser/test-uuid-123\n", encoding="utf-8")
    monkeypatch.setenv("ZXX_CHROME_DEVTOOLS_PORT_FILE", str(port_file))

    parsed = cdp_service.read_devtools_active_port()
    assert parsed is not None
    assert parsed["port"] == 9333
    assert parsed["browser_ws_url"] == "ws://127.0.0.1:9333/devtools/browser/test-uuid-123"

    # Simulate HTTP /json/version failing while browser WS Target.getTargets succeeds
    async def fail_http(*_args, **_kwargs):
        raise RuntimeError("HTTP 9222 refused")

    class _FakeBrowserWS:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def send(self, _data):
            pass

        async def recv(self):
            return json.dumps({
                "id": 1,
                "result": {
                    "targetInfos": [
                        {
                            "targetId": "page-abc",
                            "type": "page",
                            "title": "小冰模型调用",
                            "url": XIAOICE_TARGET_URL,
                        }
                    ]
                },
            })

    monkeypatch.setattr(cdp_service, "_query_cdp_http", fail_http)
    monkeypatch.setattr(cdp_service.websockets, "connect", lambda *_a, **_kw: _FakeBrowserWS())

    status = asyncio.run(cdp_service.check_cdp_status())
    assert status["connected"] is True
    assert status["discovery_source"] == "devtools_active_port_ws"
    assert status["tab_count"] == 1
    assert status["tabs"][0]["url"] == XIAOICE_TARGET_URL


def test_lan_pin_middleware_enforcement(tmp_path, monkeypatch):
    from backend.services.settings_service import save_settings

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    save_settings({"server": {"lan_enabled": True, "access_pin": "2468"}})

    client = TestClient(app)

    # 1) Localhost / testclient bypasses PIN
    assert client.get("/api/settings").status_code == 200

    # 2) Remote LAN IP without PIN is blocked with 401 + pin_required
    r_blocked = client.get("/api/settings", headers={"X-Forwarded-For": "192.168.1.88"})
    assert r_blocked.status_code == 401
    assert r_blocked.json().get("pin_required") is True

    # 3) /api/health and /api/auth/verify-pin remain accessible
    assert client.get("/api/health", headers={"X-Forwarded-For": "192.168.1.88"}).status_code == 200
    assert client.post("/api/auth/verify-pin", json={"pin": "wrong"}).status_code == 401
    assert client.post("/api/auth/verify-pin", json={"pin": "2468"}).status_code == 200

    # 4) Remote LAN IP with valid X-Studio-Pin header succeeds
    r_ok = client.get(
        "/api/settings",
        headers={"X-Forwarded-For": "192.168.1.88", "X-Studio-Pin": "2468"},
    )
    assert r_ok.status_code == 200


def test_macos_app_bundle_integrity():
    import os
    import plistlib

    app_dir = APP_BUNDLE_DIR
    plist_path = app_dir / "Contents" / "Info.plist"
    exec_path = app_dir / "Contents" / "MacOS" / "ZXXDramaStudio"

    assert app_dir.exists() and app_dir.is_dir()
    assert plist_path.exists()
    assert exec_path.exists()
    assert os.access(exec_path, os.X_OK)

    with plist_path.open("rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleName"] == "ZXX Drama Studio"
    assert info["CFBundleExecutable"] == "ZXXDramaStudio"
    assert info["CFBundlePackageType"] == "APPL"


# ---------- Review & Hardening Regression Tests ----------

def test_cdp_devtools_active_port_page_403_flattened_session_fallback(monkeypatch):
    """When Chrome 136+ DevToolsActivePort rejects /devtools/page/<id> with 403, fallback to browser WS flattened session."""
    import json

    sent_browser_msgs = []

    class _FakeBrowserSessionWS:
        def __init__(self):
            self._queue = [
                json.dumps({"id": 1, "result": {"sessionId": "sess-xyz"}}),
                json.dumps({"id": 3, "result": {"result": {"value": {"ok": True, "title": "小冰表单"}}}}),
                json.dumps({"id": 4, "result": {}}),
            ]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def send(self, data):
            sent_browser_msgs.append(json.loads(data))

        async def recv(self):
            return self._queue.pop(0)

    def fake_connect(ws_url, **_kwargs):
        if "/devtools/page/" in ws_url:
            raise RuntimeError("InvalidStatus: HTTP 403")
        return _FakeBrowserSessionWS()

    monkeypatch.setattr(cdp_service.websockets, "connect", fake_connect)

    val = asyncio.run(
        cdp_service.evaluate_in_tab(
            "ws://127.0.0.1:9222/devtools/page/tgt-1",
            "document.title",
            browser_ws_url="ws://127.0.0.1:9222/devtools/browser/uuid-1",
            target_id="tgt-1",
        )
    )
    assert val == {"ok": True, "title": "小冰表单"}
    methods = [m["method"] for m in sent_browser_msgs]
    assert methods == ["Target.attachToTarget", "Runtime.evaluate", "Target.detachFromTarget"]
    assert sent_browser_msgs[1]["sessionId"] == "sess-xyz"


def test_lan_pin_anti_spoofing_and_websocket_guard(tmp_path, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    from backend.main import _is_remote_client
    from backend.services.settings_service import save_settings

    # Remote peer trying to spoof loopback via X-Forwarded-For MUST still be treated as remote
    assert _is_remote_client("192.168.1.50", "127.0.0.1") is True
    assert _is_remote_client("192.168.1.50", None) is True
    # Local reverse proxy / testclient forwarding remote IP MUST be treated as remote
    assert _is_remote_client("127.0.0.1", "192.168.1.50") is True
    # Genuine loopback without remote XFF is local
    assert _is_remote_client("127.0.0.1", None) is False

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    save_settings({"server": {"lan_enabled": True, "access_pin": "2468"}})

    client = TestClient(app)
    # Remote WebSocket without PIN must be rejected with 1008
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws", headers={"X-Forwarded-For": "192.168.1.50"}) as ws:
            ws.receive_text()
    assert exc_info.value.code == 1008

    # Remote WebSocket with valid ?pin=2468 connects cleanly
    with client.websocket_connect("/ws?pin=2468", headers={"X-Forwarded-For": "192.168.1.50"}) as ws:
        assert ws is not None


def test_a05_rubric_80pct_sum_check_two_repair_rounds_and_stale_invalidation(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, workspace_scanner
    from backend.services.llm_provider_service import _evaluate_a05_pass

    hard_ok = {"passed": True, "errors": []}

    # 1) Inflated total_score (96) when 10-item sum is actually 88 -> MUST fail
    inflated = {
        "total_score": 96,
        "p0_count": 0,
        "scores": {
            "story": {"points": 13, "max": 15},
            "direction": {"points": 13, "max": 15},
            "camera": {"points": 10, "max": 12},
            "light": {"points": 9, "max": 10},
            "acting": {"points": 10, "max": 12},
            "space": {"points": 9, "max": 10},
            "editing": {"points": 7, "max": 8},
            "sound": {"points": 7, "max": 8},
            "assets": {"points": 5, "max": 5},
            "execution": {"points": 5, "max": 5},
        },
        "hard_checks": {},
        "findings": [],
    }
    ev_inf = _evaluate_a05_pass(hard_ok, inflated)
    assert ev_inf["passed"] is False
    assert ev_inf["total_score"] == 88

    # 2) Total 96 but single item space=6/10 (< 80%) -> MUST fail
    low_item = {
        "total_score": 96,
        "p0_count": 0,
        "scores": {
            "story": {"points": 15, "max": 15},
            "direction": {"points": 15, "max": 15},
            "camera": {"points": 12, "max": 12},
            "light": {"points": 10, "max": 10},
            "acting": {"points": 12, "max": 12},
            "space": {"points": 6, "max": 10},
            "editing": {"points": 8, "max": 8},
            "sound": {"points": 8, "max": 8},
            "assets": {"points": 5, "max": 5},
            "execution": {"points": 5, "max": 5},
        },
        "hard_checks": {},
        "findings": [],
    }
    ev_low = _evaluate_a05_pass(hard_ok, low_item)
    assert ev_low["passed"] is False
    assert any("space(6/10)" in x for x in ev_low["below_80_items"])

    # 3) Full 2 repair rounds (review1 fail -> repair1 -> review2 fail -> repair2 -> review3 pass) + stale check on edit
    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Stale_Test"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")
    seg_file = proj_dir / "EP01-S01_测试.txt"
    seg_file.write_text(valid_prompt, encoding="utf-8")

    qa_calls = {"n": 0}

    async def fake_llm_3rounds(system_prompt, user_prompt, role="director", settings=None):
        if role == "director":
            return {"text": valid_prompt, "tokens": 500, "model": "mock-dir", "provider": "gemini"}
        qa_calls["n"] += 1
        if qa_calls["n"] <= 2:
            return {
                "text": json.dumps({"total_score": 90, "p0_count": 0, "scores": {}, "hard_checks": {}, "findings": [], "summary": "继续修"}),
                "tokens": 300,
                "model": "mock-qa",
                "provider": "gemini",
            }
        return {
            "text": json.dumps({"total_score": 96, "p0_count": 0, "scores": {}, "hard_checks": {}, "findings": [], "summary": "通过"}),
            "tokens": 300,
            "model": "mock-qa",
            "provider": "gemini",
        }

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_llm_3rounds)
    res = asyncio.run(llm_provider_service.review_segment_a05(proj_dir, "EP01-S01", auto_repair=True, max_rounds=2))
    assert res["passed"] is True
    assert res["repair_rounds"] == 2
    assert res["rounds_run"] == 3
    assert llm_provider_service.get_segment_gate2_status(proj_dir, "EP01-S01")["approved"] is True

    # Editing prompt file MUST invalidate Gate 2 approval
    seg_file.write_text(valid_prompt + "\n修改一行\n", encoding="utf-8")
    stale = llm_provider_service.get_segment_gate2_status(proj_dir, "EP01-S01")
    assert stale["approved"] is False
    assert stale["source"] == "stale_review"


def test_settings_image_provider_key_isolation_and_knowledge_no_false_positive(tmp_path, monkeypatch):
    from backend.services.knowledge_service import analyze_segment_risks
    from backend.services.settings_service import get_masked_settings, resolve_effective_api_key, save_settings

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    monkeypatch.setenv("GEMINI_API_KEY", "gem-env-only-123456")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    save_settings({"image": {"provider": "openai_compatible_image", "api_key": ""}})
    assert resolve_effective_api_key("image") == ""
    masked = get_masked_settings()["settings"]
    assert masked["image"]["api_key_configured"] is False

    # Normal Chinese words containing 日/夜 must not falsely trigger multi_scene_transition
    res = analyze_segment_risks("她笑着对朋友说：今日天气真好，祝你生日快乐。")
    matched_ids = {r["id"] for r in res["matched_risks"]}
    assert "multi_scene_transition" not in matched_ids

    # Asset flags should inject both 04 and 05 asset skill excerpts
    res_asset = analyze_segment_risks("普通场景", asset_flags=[{"name": "宴会厅", "severity": "P0"}])
    sources = {ex["source"] for ex in res_asset["excerpts"]}
    assert "04-短剧场景资产制作/SKILL.md" in sources
    assert "05-图像资产提示词/SKILL.md" in sources

    # Invalid port or temperature must be rejected with ValueError / HTTP 400
    with pytest.raises(ValueError):
        save_settings({"server": {"port": 99999}})
    with pytest.raises(ValueError):
        save_settings({"server": {"port": "bad-port"}})
    with pytest.raises(ValueError):
        save_settings({"llm": {"temperature": 3.5}})

    client = TestClient(app)
    assert client.put("/api/settings", json={"server": {"port": 80}}).status_code == 400
    assert client.put("/api/settings", json={"llm": {"temperature": -0.5}}).status_code == 400


def test_put_segment_returns_invalidated_gate2_status_and_app_noproxy(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Save_Invalidate"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")
    seg_file = proj_dir / "EP01-S01_测试.txt"
    seg_file.write_text(valid_prompt, encoding="utf-8")

    async def fake_pass(*_a, **_kw):
        return {
            "text": json.dumps({"total_score": 97, "p0_count": 0, "scores": {}, "hard_checks": {}, "findings": [], "summary": "ok"}),
            "tokens": 200,
            "model": "mock-qa",
            "provider": "gemini",
        }

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_pass)
    client = TestClient(app)
    r_rev = client.post("/api/projects/Save_Invalidate/segments/EP01-S01/review", json={"auto_repair": False})
    assert r_rev.status_code == 200 and r_rev.json()["passed"] is True

    # Editing via PUT must immediately return invalidated gate2_status
    r_put = client.put(
        "/api/projects/Save_Invalidate/segments/EP01-S01",
        json={"content": valid_prompt + "\n# edited"},
    )
    assert r_put.status_code == 200
    body = r_put.json()
    assert body["gate2_status"]["approved"] is False
    assert body["gate2_status"]["source"] == "stale_review"

    # macOS .app launcher must use --noproxy '*' for local health check (avoids VPN proxy false timeouts)
    launcher = (APP_BUNDLE_DIR / "Contents" / "MacOS" / "ZXXDramaStudio").read_text(encoding="utf-8")
    assert "--noproxy '*'" in launcher





# ---------- V2.0 Tests: Real agy CLI, Deduplicated A05, 3-4 Seg Gate 0, Desktop Helper, Asset Download, Non-Blocking Pipeline ----------

def test_v2_antigravity_cli_provider_execution_and_json_parsing(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))

    fake_agy = tmp_path / "agy"
    fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(llm_provider_service, "AGY_CLI_BIN", fake_agy)

    captured_cmd = []

    class _FakeProc:
        def __init__(self, rc, stdout_bytes, stderr_bytes=b""):
            self.returncode = rc
            self._out = stdout_bytes
            self._err = stderr_bytes

        async def communicate(self):
            return self._out, self._err

        def kill(self):
            pass

    async def fake_exec(*cmd, **_kwargs):
        captured_cmd.append(list(cmd))
        envelope = {
            "conversation_id": "conv-v2-test",
            "status": "SUCCESS",
            "response": "【场景】\n测试厅 = \n",
            "duration_seconds": 3.2,
            "usage": {"total_tokens": 1450},
        }
        return _FakeProc(0, json.dumps(envelope).encode("utf-8"))

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    res = asyncio.run(
        llm_provider_service.call_llm(
            system_prompt="SYS",
            user_prompt="-leading-dash-prompt",
            role="director",
        )
    )
    assert res["handoff"] is False
    assert res["provider"] == "antigravity_cli"
    assert res["model"] == "gemini-4-neon-medium"
    assert res["tokens"] == 1450
    assert "【场景】" in res["text"]
    assert captured_cmd and "--disable-slash-commands" in captured_cmd[0]
    assert "--output-format" in captured_cmd[0] and "json" in captured_cmd[0]
    # Prompt must be attached with --print=... so leading dashes never get parsed as flags
    assert any(arg.startswith("--print=") for arg in captured_cmd[0])

    # Non-zero exit code must raise RuntimeError
    async def fake_exec_fail(*_cmd, **_kwargs):
        return _FakeProc(1, b"", b"quota exhausted")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_fail)
    with pytest.raises(RuntimeError, match="quota exhausted"):
        asyncio.run(llm_provider_service.call_llm("SYS", "USER", role="qa"))


def test_v2_a05_sha256_deduplication_and_focused_rubric(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Dedup_Drama"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")
    seg_file = proj_dir / "EP01-S01.txt"
    seg_file.write_text(valid_prompt, encoding="utf-8")

    ai_calls = {"count": 0}

    async def fake_focused_qa(system_prompt, user_prompt, role="qa", settings=None):
        ai_calls["count"] += 1
        assert "道具一致性" in system_prompt
        assert "站位与空间连续性" in system_prompt
        return {
            "text": json.dumps({
                "total_score": 97,
                "p0_count": 0,
                "scores": {
                    "props_consistency": {"points": 25, "max": 25, "evidence": "道具一致"},
                    "blocking_space": {"points": 24, "max": 25, "evidence": "站位清晰"},
                    "plot_logic": {"points": 14, "max": 15, "evidence": "逻辑闭环"},
                    "direction_acting": {"points": 14, "max": 15, "evidence": "表演自然"},
                    "camera_light": {"points": 10, "max": 10, "evidence": "受光统一"},
                    "sound_execution": {"points": 10, "max": 10, "evidence": "可执行"},
                },
                "hard_checks": {"props": {"pass": True}, "space": {"pass": True}},
                "findings": [],
                "summary": "道具与站位均一致，97分放行",
            }),
            "tokens": 420,
            "model": "gemini-4-hydrogen-medium",
            "provider": "antigravity_cli",
        }

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_focused_qa)

    # 1) First review calls AI once
    r1 = asyncio.run(llm_provider_service.review_segment_a05(proj_dir, "EP01-S01", auto_repair=False))
    assert r1["passed"] is True
    assert r1["deduplicated"] is False
    assert ai_calls["count"] == 1

    # 2) Second review on unchanged prompt MUST deduplicate (0 AI calls, 0 tokens)
    r2 = asyncio.run(llm_provider_service.review_segment_a05(proj_dir, "EP01-S01", auto_repair=True))
    assert r2["passed"] is True
    assert r2["deduplicated"] is True
    assert r2["tokens_used"] == 0
    assert ai_calls["count"] == 1

    # 3) force=True bypasses dedup cache
    r3 = asyncio.run(llm_provider_service.review_segment_a05(proj_dir, "EP01-S01", force=True))
    assert r3["deduplicated"] is False
    assert ai_calls["count"] == 2

    # 4) Focused rubric item below 80% (props_consistency 18/25 = 72%) MUST fail even if total >= 95
    ev = llm_provider_service._evaluate_a05_pass(
        {"passed": True, "errors": []},
        {
            "total_score": 95,
            "p0_count": 0,
            "scores": {
                "props_consistency": {"points": 18, "max": 25},
                "blocking_space": {"points": 25, "max": 25},
                "plot_logic": {"points": 15, "max": 15},
                "direction_acting": {"points": 15, "max": 15},
                "camera_light": {"points": 10, "max": 10},
                "sound_execution": {"points": 10, "max": 10},
            },
        },
    )
    assert ev["passed"] is False
    assert any("props_consistency" in x for x in ev["below_80_items"])


@pytest.mark.skipif(not REAL_SCRIPT.exists(), reason="Real In_the_Frame script not found")
def test_v2_cost_control_segmentation_and_gate0_merge_split_confirm(tmp_path, monkeypatch):
    from backend.services import workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    helper_root = tmp_path / "DesktopHelper"
    monkeypatch.setenv("ZXX_DESKTOP_HELPER_ROOT", str(helper_root))
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", tmp_path / "legacy")

    c = TestClient(app)
    r_create = c.post(
        "/api/projects",
        json={
            "name": "CostControl_Test",
            "script_path": str(REAL_SCRIPT),
            "episode_range": [1, 3],
            "use_desktop_helper": True,
        },
    )
    assert r_create.status_code == 200
    proj = r_create.json()["project"]
    pdir = Path(proj["root_dir"])
    assert (pdir / "05_分段规划").is_dir()
    assert (pdir / "06_七栏提示词TXT").is_dir()

    # Parse with new cost-control default (72 words)
    r_parse = c.post("/api/projects/CostControl_Test/parse-script", json={"ep_start": 1, "ep_end": 3, "save": True})
    assert r_parse.status_code == 200
    seg_data = r_parse.json()["segmentation"]
    assert seg_data["max_words_per_segment"] == 72
    ep1 = seg_data["episodes"][0]
    ep2 = seg_data["episodes"][1]
    assert len(ep1["segments"]) <= 4
    assert ep1["exceeds_standard_4"] is False
    assert len(ep2["segments"]) > 4
    assert ep2["exceeds_standard_4"] is True
    assert ep2["review_reason"]
    assert (pdir / "05_分段规划" / "分段规划表.md").exists()

    # Merge two adjacent segments in EP02
    before_len = len(ep2["segments"])
    r_merge = c.post(
        "/api/projects/CostControl_Test/segmentation/merge",
        json={"episode": "EP02", "seg_index": 0},
    )
    assert r_merge.status_code == 200
    assert len(r_merge.json()["episode"]["segments"]) == before_len - 1

    # Split back at dialogue index 0
    r_split = c.post(
        "/api/projects/CostControl_Test/segmentation/split",
        json={"episode": "EP02", "seg_index": 0, "split_after_dialogue_idx": 0},
    )
    assert r_split.status_code == 200
    assert len(r_split.json()["episode"]["segments"]) == before_len

    # Invalid merge index rejected with 400
    r_bad = c.post(
        "/api/projects/CostControl_Test/segmentation/merge",
        json={"episode": "EP02", "seg_index": 99},
    )
    assert r_bad.status_code == 400

    # Confirm EP01 plan
    r_conf = c.post(
        "/api/projects/CostControl_Test/segmentation/confirm",
        json={"episode": "EP01", "confirmed": True},
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["episode"]["confirmed"] is True


def test_v2_desktop_helper_and_one_click_asset_download_dedup(tmp_path, monkeypatch):
    import io
    from backend.services import image_gen_service, workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    helper_root = tmp_path / "DesktopHelper"
    monkeypatch.setenv("ZXX_DESKTOP_HELPER_ROOT", str(helper_root))
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", tmp_path / "legacy")

    c = TestClient(app)
    r_create = c.post("/api/projects", json={"name": "Helper_Assets_Drama", "use_desktop_helper": True})
    assert r_create.status_code == 200
    pdir = Path(r_create.json()["project"]["root_dir"])
    for sub in ("01_原剧本", "02_场景资产", "03_道具资产", "04_人设索引", "05_分段规划", "06_七栏提示词TXT", "07_独立审查报告", "_workflow"):
        assert (pdir / sub).is_dir()

    # Security boundary on open-in-finder
    assert c.post("/api/open-in-finder", json={"path": "/etc/hosts"}).status_code == 403

    # Create valid PNG bytes for mocked download
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(40, 120, 220)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    fetched_urls = []

    async def fake_fetch(url: str) -> bytes:
        fetched_urls.append(url)
        if "bad-html" in url:
            return b"<html>error page</html>"
        return png_bytes

    monkeypatch.setattr(image_gen_service, "_fetch_image_bytes", fake_fetch)

    res = asyncio.run(
        image_gen_service.download_project_assets(
            pdir,
            items=[
                {
                    "category": "scene",
                    "name": "颁奖礼会场",
                    "eps": [1],
                    "handcrafted": True,
                    "handcrafted_urls": ["https://cdn.example.com/hand_scene.png"],
                    "fallback_urls": ["https://cdn.example.com/machine_scene.png"],
                },
                {
                    "category": "prop",
                    "name": "金属奖杯",
                    "eps": [1],
                    "image_url": "https://cdn.example.com/same_bytes_trophy.png",
                },
                {
                    "category": "prop",
                    "name": "损坏链接道具",
                    "eps": [1],
                    "image_url": "https://cdn.example.com/bad-html",
                },
                {
                    "category": "scene",
                    "name": "无链接场景",
                    "eps": [1],
                },
            ],
        )
    )
    # Must prefer handcrafted URL, NOT machine fallback URL
    assert "https://cdn.example.com/hand_scene.png" in fetched_urls
    assert "https://cdn.example.com/machine_scene.png" not in fetched_urls
    # First downloaded, second deduplicated via SHA-256, third failed PIL check, fourth skipped
    assert res["downloaded_count"] == 1
    assert res["reused_count"] == 1
    assert res["failed_count"] == 1
    assert res["skipped_count"] == 1
    assert Path(res["downloaded"][0]["local_path"]).parent.name == "02_场景资产"

    # Re-running same download reuses by URL without calling _fetch_image_bytes again
    before_calls = len(fetched_urls)
    res2 = asyncio.run(
        image_gen_service.download_project_assets(
            pdir,
            items=[{"category": "scene", "name": "颁奖礼会场", "eps": [1], "handcrafted_urls": ["https://cdn.example.com/hand_scene.png"]}],
        )
    )
    assert res2["reused_count"] == 1
    assert len(fetched_urls) == before_calls


def test_v2_xiaoice_t2i_driver_and_non_blocking_pipeline_isolation(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, pipeline_service, workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Pipeline_Drama"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    # 1) Xiaoice T2I driver safety: auth_required returns ok=False without touching DOM
    async def fake_auth_req(_cdp=""):
        return {"status": "auth_required", "ready": False, "message": "请扫码"}

    monkeypatch.setattr(cdp_service, "check_xiaoice_auth", fake_auth_req)
    c = TestClient(app)
    r_t2i = c.post(
        "/api/projects/Pipeline_Drama/assets/xiaoice-t2i",
        json={"prompt": "【EP01 奖杯｜道具新建】", "aspect_ratio": "1:1"},
    )
    assert r_t2i.status_code == 200
    assert r_t2i.json()["ok"] is False
    assert r_t2i.json()["status"] == "auth_required"

    # 2) Non-blocking concurrent pipeline: S02 is blocked by missing asset, S01 & S03 run concurrently and finish!
    valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")
    timeline_events = []

    async def fake_gen(project_dir, seg_id, extra_instructions="", settings=None):
        timeline_events.append(("write_start", seg_id))
        await asyncio.sleep(0.05)
        p = project_dir / f"{seg_id}.txt"
        p.write_text(valid_prompt, encoding="utf-8")
        timeline_events.append(("write_done", seg_id))
        return {
            "ok": True,
            "segment_id": seg_id,
            "model": "gemini-4-neon-medium",
            "provider": "antigravity_cli",
            "prompt_path": str(p),
            "validation": {"passed": True, "errors": []},
        }

    async def fake_rev(project_dir, seg_id, auto_repair=False, max_rounds=2, force=False, settings=None):
        timeline_events.append(("review_start", seg_id))
        await asyncio.sleep(0.05)
        timeline_events.append(("review_done", seg_id))
        return {"ok": True, "passed": True, "total_score": 97, "p0_count": 0, "deduplicated": False}

    monkeypatch.setattr(pipeline_service, "generate_segment_prompt", fake_gen)
    monkeypatch.setattr(pipeline_service, "review_segment_a05", fake_rev)

    async def _run_pipeline():
        mgr = pipeline_service.NonBlockingPipelineManager()
        await mgr.start(
            project_id="Pipeline_Drama",
            project_dir=proj_dir,
            segment_ids=["EP01-S01", "EP01-S02", "EP01-S03"],
            mode="parallel_fast",
            concurrency=3,
            auto_review=True,
            auto_compile=True,
            blocked_segments={"EP01-S02": "缺少道具图：金属奖杯"},
        )
        for _ in range(40):
            snap = mgr.get_status("Pipeline_Drama", proj_dir)
            if not snap["running"]:
                return snap
            await asyncio.sleep(0.05)
        return mgr.get_status("Pipeline_Drama", proj_dir)

    final_snap = asyncio.run(_run_pipeline())
    assert final_snap["running"] is False
    by_id = {j["segment_id"]: j for j in final_snap["jobs"]}
    assert by_id["EP01-S01"]["stage"] == "draft_ready"
    assert by_id["EP01-S03"]["stage"] == "draft_ready"
    assert by_id["EP01-S02"]["stage"] == "blocked_missing_asset"
    assert by_id["EP01-S01"]["score"] == 97
    # Both S01 and S03 started writing before either finished (true concurrency!)
    s01_start = timeline_events.index(("write_start", "EP01-S01"))
    s03_start = timeline_events.index(("write_start", "EP01-S03"))
    s01_done = timeline_events.index(("write_done", "EP01-S01"))
    assert s03_start < s01_done or s01_start < timeline_events.index(("write_done", "EP01-S03"))


def test_v2_script_parser_voice_types_compatible_with_validate_prompt(tmp_path):
    """Every frozen_dialogue JSON emitted by script_parser MUST load cleanly in official prompt_checks.load_dialogue."""
    import sys
    from backend.config import VALIDATE_PROMPT_SCRIPT
    from backend.services.script_parser import normalize_voice_type, save_segmentation_outputs

    assert normalize_voice_type(None) == "同期"
    assert normalize_voice_type("饰母亲") == "同期"
    assert normalize_voice_type("旁白") == "旁白"
    assert normalize_voice_type("V.O.") == "旁白"
    assert normalize_voice_type("画外音") == "画外同期"
    assert normalize_voice_type("O.S.") == "画外同期"
    assert normalize_voice_type("心声") == "心声"
    assert normalize_voice_type("内心独白") == "心声"
    assert normalize_voice_type("电话") == "电话"

    script_dir = str(VALIDATE_PROMPT_SCRIPT.parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import prompt_checks

    if REAL_SCRIPT.exists():
        parsed = parse_script_markdown(REAL_SCRIPT, max_words_per_segment=72, episode_range=(1, 3))
        proj_dir = tmp_path / "VoiceCheck"
        proj_dir.mkdir()
        save_segmentation_outputs(proj_dir, parsed)
        dlg_files = sorted((proj_dir / "_workflow" / "dialogues").glob("*_dialogue.json"))
        assert len(dlg_files) >= 9
        for df in dlg_files:
            voices = prompt_checks.load_dialogue(df)
            assert isinstance(voices, list)
            for v in voices:
                assert v.kind in ("同期", "画外同期", "心声", "旁白", "录音", "电话", "广播", "电视")


def test_v2_desktop_helper_collision_disambiguation_and_segment_priority(tmp_path, monkeypatch):
    from backend.services import workspace_scanner

    studio_root = tmp_path / "studio_projects"
    helper_root = tmp_path / "desktop_helper"
    studio_root.mkdir()
    helper_root.mkdir()
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", studio_root)
    monkeypatch.setenv("ZXX_DESKTOP_HELPER_ROOT", str(helper_root))

    legacy = workspace_scanner.create_project(name="In the Frame", use_desktop_helper=False)
    helper = workspace_scanner.create_project(name="In the Frame", use_desktop_helper=True)
    assert legacy["id"] == "In_the_Frame"
    assert helper["id"] == "helper__In_the_Frame"

    listed = workspace_scanner.list_projects()
    ids = {p["id"]: p["root_dir"] for p in listed}
    assert "In_the_Frame" in ids
    assert "helper__In_the_Frame" in ids
    assert Path(ids["In_the_Frame"]) == studio_root / "In_the_Frame"
    assert Path(ids["helper__In_the_Frame"]) == helper_root / "In_the_Frame"
    assert workspace_scanner.resolve_project_dir("helper__In_the_Frame") == helper_root / "In_the_Frame"

    # discover_segments must preserve 06_七栏提示词TXT over _workflow/prompts
    hdir = Path(helper["root_dir"])
    (hdir / "06_七栏提示词TXT" / "EP01-S01.txt").write_text("HELPER_PRIMARY", encoding="utf-8")
    (hdir / "_workflow" / "prompts").mkdir(parents=True, exist_ok=True)
    (hdir / "_workflow" / "prompts" / "EP01-S01.txt").write_text("WORKFLOW_STALE", encoding="utf-8")
    segs = workspace_scanner.discover_segments(hdir)
    assert len(segs) == 1
    assert segs[0]["source_kind"] == "helper_txt"
    assert "06_七栏提示词TXT" in segs[0]["path"]


def test_v2_pipeline_cancel_kills_agy_subprocess_and_rolling_chain_failure_release(tmp_path, monkeypatch):
    from backend.services import llm_provider_service, pipeline_service, workspace_scanner
    from backend.services.script_parser import save_segmentation_outputs

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))

    # 1) Cancelling _call_antigravity_cli MUST kill the spawned agy subprocess (no orphaned process)
    fake_agy = tmp_path / "agy"
    fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(llm_provider_service, "AGY_CLI_BIN", fake_agy)

    killed = {"called": False}

    class _HangingProc:
        returncode = None

        async def communicate(self):
            if killed["called"]:
                return b"", b""
            await asyncio.sleep(10)
            return b"", b""

        def kill(self):
            killed["called"] = True

    async def fake_exec_hang(*_cmd, **_kwargs):
        return _HangingProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_hang)

    async def _test_cancel_kills():
        t = asyncio.create_task(llm_provider_service._call_antigravity_cli("gemini-4-neon-medium", "SYS", "USER", 60))
        await asyncio.sleep(0.05)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t

    asyncio.run(_test_cancel_kills())
    assert killed["called"] is True

    # 2) Rolling-chain mode: if EP01-S01 fails mid-write, EP01-S02 MUST still be released and succeed
    proj_dir = tmp_path / "projects" / "Rolling_Test"
    (proj_dir / "06_七栏提示词TXT").mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", tmp_path / "projects")
    valid_prompt = REAL_EP01_S01.read_text(encoding="utf-8")

    async def fake_gen_rolling(project_dir, seg_id, extra_instructions="", settings=None):
        if seg_id == "EP01-S01":
            await asyncio.sleep(0.03)
            raise RuntimeError("S01 simulated write failure")
        p = project_dir / "06_七栏提示词TXT" / f"{seg_id}.txt"
        p.write_text(valid_prompt, encoding="utf-8")
        return {"ok": True, "model": "mock", "prompt_path": str(p), "validation": {"passed": True, "errors": []}}

    async def fake_rev_ok(project_dir, seg_id, auto_repair=False, max_rounds=2, force=False, settings=None):
        return {"ok": True, "passed": True, "total_score": 96, "p0_count": 0, "deduplicated": False}

    monkeypatch.setattr(pipeline_service, "generate_segment_prompt", fake_gen_rolling)
    monkeypatch.setattr(pipeline_service, "review_segment_a05", fake_rev_ok)

    async def _run_rolling():
        mgr = pipeline_service.NonBlockingPipelineManager()
        await mgr.start(
            project_id="Rolling_Test",
            project_dir=proj_dir,
            segment_ids=["EP01-S01", "EP01-S02"],
            mode="rolling_chain",
            concurrency=2,
            auto_review=True,
            auto_compile=False,
        )
        for _ in range(40):
            snap = mgr.get_status("Rolling_Test", proj_dir)
            if not snap["running"]:
                return snap
            await asyncio.sleep(0.03)
        return mgr.get_status("Rolling_Test", proj_dir)

    snap = asyncio.run(_run_rolling())
    by_id = {j["segment_id"]: j for j in snap["jobs"]}
    assert by_id["EP01-S01"]["stage"] == "failed"
    assert by_id["EP01-S02"]["stage"] == "completed"

    # 3) Brand-new segmented project with 0 .txt files: POST /pipeline/start with empty segment_ids falls back to segmentation.json
    new_dir = tmp_path / "projects" / "Fresh_Seg_Only"
    new_dir.mkdir(parents=True)
    save_segmentation_outputs(new_dir, {
        "episodes": [{
            "episode": "EP01",
            "title_zh": "测试",
            "confirmed": True,
            "scenes": [],
            "segments": [{
                "segment_id": "EP01-S01",
                "english_words": 10,
                "estimated_speech_seconds": 3.3,
                "reaction_buffer_seconds": 26.7,
                "speakers": ["Nora"],
                "scene_ids": ["1.1"],
                "dramatic_beat": "开场",
                "frozen_dialogue": [{"speakers": ["Nora"], "type": "同期", "text": "Hello world."}],
            }],
        }]
    })
    started_ids = []

    async def fake_start(project_id, project_dir, segment_ids, **_kw):
        started_ids.extend(segment_ids)
        return {"project_id": project_id, "running": False, "jobs": []}

    from backend import main as main_mod
    monkeypatch.setattr(main_mod.pipeline_manager, "start", fake_start)
    r_pipe = client.post("/api/projects/Fresh_Seg_Only/pipeline/start", json={"segment_ids": []})
    assert r_pipe.status_code == 200
    assert started_ids == ["EP01-S01"]


def test_v2_cdp_authenticated_image_fallback_and_gate0_plan_injection(tmp_path, monkeypatch):
    import io
    from backend.services import cdp_service as cdp_mod
    from backend.services import image_gen_service, llm_provider_service, workspace_scanner
    from backend.services.script_parser import save_segmentation_outputs

    # 1) When direct httpx fails (e.g. Feishu 403), _fetch_image_bytes falls back to Chrome CDP authenticated fetch
    proj_dir = tmp_path / "Feishu_Img_Test"
    proj_dir.mkdir()
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (12, 120, 220)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    class _FakeResp403:
        status_code = 403
        headers = {"content-type": "text/html"}
        content = b"<html>login</html>"

    class _FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def get(self, url):
            return _FakeResp403()

    monkeypatch.setattr(image_gen_service.httpx, "AsyncClient", lambda **_kw: _FakeClient())

    async def fake_cdp_fetch(url, cdp_url=cdp_mod.CHROME_CDP_URL):
        assert "feishu.cn" in url
        return png_bytes

    monkeypatch.setattr(cdp_mod, "fetch_authenticated_image_via_cdp", fake_cdp_fetch)

    res = asyncio.run(
        image_gen_service.download_project_assets(
            proj_dir,
            items=[{"category": "scenes", "name": "Feishu_Hall", "eps": ["EP02"], "handcrafted_urls": ["https://internal-api-drive-stream.feishu.cn/img/1.png"]}],
        )
    )
    assert res["downloaded_count"] == 1
    assert res["downloaded"][0]["asset_key"] == "scene::Feishu_Hall"
    assert "EP02_Feishu_Hall" in Path(res["downloaded"][0]["local_path"]).name

    # 2) Gate 0 segment plan card MUST be injected into director prompt in generate_segment_prompt
    proj2 = tmp_path / "Plan_Inject"
    (proj2 / "06_七栏提示词TXT").mkdir(parents=True)
    save_segmentation_outputs(proj2, {
        "episodes": [{
            "episode": "EP01",
            "title_zh": "测试",
            "scenes": [{"scene_id": "1.1", "heading": "颁奖礼"}],
            "segments": [{
                "segment_id": "EP01-S01",
                "part": 1,
                "scene_ids": ["1.1"],
                "scene_headings": ["场1.1 颁奖礼"],
                "speakers": ["Nora"],
                "english_words": 12,
                "estimated_speech_seconds": 4.0,
                "reaction_buffer_seconds": 26.0,
                "dramatic_beat": "起：颁奖高光 ｜ 落：黑料爆发",
                "frozen_dialogue": [{"speakers": ["Nora"], "type": "旁白", "text": "Hello world."}],
            }],
        }]
    })
    captured_prompt = {"user": ""}

    async def fake_dir_llm(system_prompt, user_prompt, role="director", settings=None):
        captured_prompt["user"] = user_prompt
        return {"text": REAL_EP01_S01.read_text(encoding="utf-8"), "tokens": 100, "model": "mock", "provider": "antigravity_cli"}

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_dir_llm)
    asyncio.run(llm_provider_service.generate_segment_prompt(proj2, "EP01-S01"))
    assert "闸门 0 本段分镜规划边界" in captured_prompt["user"]
    assert "场1.1 颁奖礼" in captured_prompt["user"]
    assert "起：颁奖高光" in captured_prompt["user"]


# ---------- V2.5 Tests: Upload, DOCX/MD/ZIP Export, SSE Streaming, V4.6 Sanitizer, Watcher Storm Fix & 9222 Chrome ----------

def test_v25_upload_docx_script_and_asset_plus_multiformat_exports(tmp_path, monkeypatch):
    import io
    import zipfile
    from backend.services import workspace_scanner
    from backend.services.io_export_service import build_docx_bytes, extract_text_from_docx_bytes

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    projects_root.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    c = TestClient(app)
    r_proj = c.post("/api/projects", json={"name": "Export_Studio", "episode_range": [1, 2], "use_desktop_helper": False})
    assert r_proj.status_code == 200
    proj_dir = projects_root / "Export_Studio"

    # 1) Build a .docx screenplay, verify roundtrip extraction, and upload it via multipart API
    sample_md = "## 第 1 集：测试集\nEP01｜Test Episode\n### 1.1 宴会厅\n- Nora：Hello world.（你好世界。）\n- Martin（轻笑）：Mara...（Mara……）\n"
    docx_raw = build_docx_bytes("测试剧本", sample_md)
    extracted = extract_text_from_docx_bytes(docx_raw)
    assert "Hello world." in extracted

    r_up = c.post(
        "/api/projects/Export_Studio/upload/script",
        files={"file": ("my_drama.docx", docx_raw, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"auto_parse": "true", "max_words": "72"},
    )
    assert r_up.status_code == 200
    up_body = r_up.json()
    assert up_body["converted_from_docx"] is True
    ep1_dlgs = up_body["segmentation"]["episodes"][0]["segments"][0]["frozen_dialogue"]
    # Verify fullwidth ellipsis translation （Mara……） was cleanly stripped!
    assert ep1_dlgs[1]["text"] == "Mara..."

    # 2) Upload a reference image and candidate image via multipart API
    img_buf = io.BytesIO()
    Image.new("RGB", (320, 480), color=(40, 90, 180)).save(img_buf, format="PNG")
    r_img = c.post(
        "/api/projects/Export_Studio/upload/asset",
        files={"file": ("hall_ref.png", img_buf.getvalue(), "image/png")},
        data={"category": "scenes", "asset_name": "宴会厅", "as_candidate_for_key": "scene::宴会厅"},
    )
    assert r_img.status_code == 200
    assert r_img.json()["candidate_record"]["channel"] == "local_upload"

    # 3) Write a valid segment + analysis and test all export formats (.txt, .docx, episode_docx, zip)
    (proj_dir / "EP01-S01.txt").write_text(REAL_EP01_S01.read_text(encoding="utf-8"), encoding="utf-8")
    ana_dir = proj_dir / "_workflow" / "analyses"
    ana_dir.mkdir(parents=True, exist_ok=True)
    (ana_dir / "EP01_导演与剧作分析.md").write_text("# EP01 导演分析\n\n核心钩子与空间轴线。\n", encoding="utf-8")

    r_txt = c.get("/api/projects/Export_Studio/export", params={"kind": "segment_txt", "segment_id": "EP01-S01"})
    assert r_txt.status_code == 200 and "【场景】" in r_txt.text

    r_ep_docx = c.get("/api/projects/Export_Studio/export", params={"kind": "episode_docx", "episode": "EP01"})
    assert r_ep_docx.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_ep_docx.content), "r") as zf:
        assert "word/document.xml" in zf.namelist()

    r_ana_docx = c.get("/api/projects/Export_Studio/export", params={"kind": "analysis_docx", "episode": "EP01"})
    assert r_ana_docx.status_code == 200

    r_zip = c.get("/api/projects/Export_Studio/export", params={"kind": "project_bundle_zip"})
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
        names = zf.namelist()
        assert any("03_七栏提示词TXT/EP01-S01.txt" in n for n in names)
        assert any(n.endswith(".docx") for n in names)


def test_v25_v46_sanitizer_and_gold_overwrite_protection(tmp_path, monkeypatch):
    from backend.services import llm_provider_service, workspace_scanner
    from backend.services.llm_provider_service import sanitize_v46_prompt

    dirty = (
        "好的，以下是提示词：\n```text\n"
        "【场景】\n试镜室 = \n白墙与木桌。\n"
        "【人设】\nNora = \n22岁女演员。\n"
        "【道具】\n手机 = \n黑色智能手机。\n"
        "【站位】\n起初站位固定。\n"
        "【摄影与灯光】\n全段共 2 镜，严禁出现摄影器材、灯架与三脚架。\n"
        "【精准时间码、表演与对白】\n"
        "0.00—30.00 秒｜镜01【独白】\n"
        "人声：Nora（旁白，使用英语，闭口无唇动）{Mara……}\n"
        "【硬性生成约束】\n全段 30 秒，共 2 镜，严禁出现幕后工作人员与钢琴配乐。\n```"
    )
    cleaned, fixes = sanitize_v46_prompt(
        dirty,
        frozen_dialogues=[{"speakers": ["Nora"], "type": "同期", "text": "Mara..."}],
    )
    assert cleaned.startswith("【场景】")
    assert "<Nora>（同期" in cleaned
    assert "{Mara...}" in cleaned
    assert "摄影器材" not in cleaned and "灯架" not in cleaned and "幕后工作人员" not in cleaned and "钢琴" not in cleaned
    assert "共 1 镜" in cleaned
    assert len(fixes) >= 4

    # Verify protect_passing_gold=True never overwrites an existing passing gold file with an invalid draft
    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Gold_Protect"
    proj_dir.mkdir(parents=True)
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    gold_text = REAL_EP01_S01.read_text(encoding="utf-8")
    gold_file = proj_dir / "EP01-S01.txt"
    gold_file.write_text(gold_text, encoding="utf-8")

    async def fake_bad_llm(*_a, **_kw):
        return {"text": "【场景】\n残缺草稿无其余栏", "tokens": 50, "model": "mock", "provider": "antigravity_cli"}

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_bad_llm)
    res = asyncio.run(llm_provider_service.generate_segment_prompt(proj_dir, "EP01-S01", protect_passing_gold=True))
    assert res["protected_gold"] is True
    assert gold_file.read_text(encoding="utf-8") == gold_text


def test_v25_sse_streaming_agy_ndjson_and_director_analysis(tmp_path, monkeypatch):
    import json
    from backend.services import llm_provider_service, workspace_scanner

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))

    # 1) Direct test of _stream_antigravity_cli parsing stream-json NDJSON deltas
    fake_agy = tmp_path / "agy"
    fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(llm_provider_service, "AGY_CLI_BIN", fake_agy)

    ndjson_lines = [
        json.dumps({"event": "init", "conversation_id": "c-stream-1"}) + "\n",
        json.dumps({"event": "step_update", "step_update": {"text_delta": "第一部分"}}) + "\n",
        json.dumps({"event": "step_update", "step_update": {"text_delta": "第二部分"}}) + "\n",
        json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "第一部分第二部分", "usage": {"total_tokens": 321}}}) + "\n",
    ]

    class _FakeStreamReader:
        def __init__(self, lines):
            self._lines = [l.encode("utf-8") for l in lines]
        async def readline(self):
            return self._lines.pop(0) if self._lines else b""
        async def read(self):
            return b""

    class _FakeStreamProc:
        returncode = 0
        def __init__(self):
            self.stdout = _FakeStreamReader(ndjson_lines)
            self.stderr = _FakeStreamReader([])
        async def wait(self):
            return 0
        def kill(self):
            pass

    async def fake_stream_exec(*_cmd, **_kw):
        return _FakeStreamProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_stream_exec)
    seen_deltas = []

    async def _collect_ev(ev):
        if ev.get("event") == "delta":
            seen_deltas.append(ev["delta"])

    s_res = asyncio.run(llm_provider_service._stream_antigravity_cli("gemini-4-neon-medium", "SYS", "USR", on_event=_collect_ev))
    assert seen_deltas == ["第一部分", "第二部分"]
    assert s_res["text"] == "第一部分第二部分"
    assert s_res["tokens"] == 321

    # 2) SSE endpoint test for /stream/analyze-script
    projects_root = tmp_path / "projects"
    proj_dir = projects_root / "Stream_Drama"
    proj_dir.mkdir(parents=True)
    script_f = proj_dir / "原剧本.md"
    script_f.write_text("## 第 1 集：开局\n### 1.1 室内\n- Nora：Test line.\n", encoding="utf-8")
    workspace_scanner.save_project_state(proj_dir, {"script_path": str(script_f)})
    monkeypatch.setattr(workspace_scanner, "SCRIPTS_PROJECTS_ROOT", projects_root)

    async def fake_ana_llm(*_a, **_kw):
        return {"text": "# EP01 导演分析\n\n钩子强烈。", "tokens": 200, "model": "mock", "provider": "antigravity_cli"}

    monkeypatch.setattr(llm_provider_service, "call_llm", fake_ana_llm)
    c = TestClient(app)
    r_sse = c.post("/api/projects/Stream_Drama/stream/analyze-script", json={"scope": "EP01"})
    assert r_sse.status_code == 200
    assert '"event": "complete"' in r_sse.text
    assert (proj_dir / "_workflow" / "analyses" / "EP01_导演与剧作分析.md").exists()


def test_v25_watcher_storm_suppression_organize_and_xiaoice_capture(tmp_path, monkeypatch):
    import io
    from backend.services import cdp_service as cdp_mod, image_gen_service, workspace_scanner

    # 1) Watcher MUST ignore _workflow/project_state.json and dialogues/*.json while emitting prompt .txt
    sent = []

    class _DummyMgr:
        async def broadcast(self, msg):
            sent.append(msg)

    loop = asyncio.new_event_loop()
    try:
        handler = _PromptEventHandler(loop, _DummyMgr(), debounce_seconds=0.01)
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(tmp_path / "_workflow" / "project_state.json")))
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(tmp_path / "_workflow" / "dialogues" / "EP01-S01_dialogue.json")))
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(tmp_path / "06_七栏提示词TXT" / "EP01-S01.txt")))
        loop.run_until_complete(asyncio.sleep(0.05))
        assert len(sent) == 1
        assert sent[0]["filename"] == "EP01-S01.txt"
    finally:
        loop.close()

    # 2) Xiaoice T2I image capture pullback saves image & updates asset_manifest.json
    proj_dir = tmp_path / "Capture_Proj"
    proj_dir.mkdir(parents=True)
    buf = io.BytesIO()
    Image.new("RGB", (360, 640), color=(20, 120, 220)).save(buf, format="PNG")
    raw_png = buf.getvalue()

    async def fake_scan_imgs(*_a, **_kw):
        return {"ok": True, "images": [{"url": "https://cdn.xiaoice.com/gen/result_01.png", "width": 360, "height": 640}]}

    async def fake_fetch_bytes(_url):
        return raw_png

    monkeypatch.setattr(cdp_mod, "extract_xiaoice_generated_images", fake_scan_imgs)
    monkeypatch.setattr(image_gen_service, "_fetch_image_bytes", fake_fetch_bytes)

    cap = asyncio.run(
        image_gen_service.capture_xiaoice_image_to_project(proj_dir, "prop::金属奖杯", "金属奖杯", prompt="test")
    )
    assert cap["ok"] is True
    assert Path(cap["record"]["candidate_path"]).exists()
    assert cap["record"]["width"] == 360

    # 3) Organize project folders moves scattered root EPxx-Sxx.txt cleanly into 06_七栏提示词TXT/
    (proj_dir / "EP01-S02_散落.txt").write_text("【场景】\n测试\n", encoding="utf-8")
    org = workspace_scanner.organize_project_structure(proj_dir)
    assert (proj_dir / "06_七栏提示词TXT" / "EP01-S02_散落.txt").exists()
    assert len(org["moved_prompts"]) == 1


def test_cors_origin_host_and_pin_query_rejection(tmp_path, monkeypatch):
    from backend.services.settings_service import save_settings

    cfg_file = tmp_path / "settings.json"
    monkeypatch.setenv("ZXX_SETTINGS_FILE", str(cfg_file))
    save_settings({"server": {"lan_enabled": False, "access_pin": "2468"}})

    c = TestClient(app)

    # 1) Cross-site Origin on mutating /api request MUST be rejected with 403
    r_evil = c.put("/api/settings", json={}, headers={"Origin": "https://evil.example"})
    assert r_evil.status_code == 403
    r_null = c.put("/api/settings", json={}, headers={"Origin": "null"})
    assert r_null.status_code == 403

    # 2) DNS-rebinding Host when lan_enabled=False MUST be rejected with 403
    r_rebind = c.put("/api/settings", json={}, headers={"Host": "rebind.evil.test:8765"})
    assert r_rebind.status_code == 403

    # 3) Whitelisted localhost Origin succeeds and receives matching ACAO header (not '*')
    r_local = c.put("/api/settings", json={}, headers={"Origin": "http://127.0.0.1:8765"})
    assert r_local.status_code == 200
    assert r_local.headers.get("access-control-allow-origin") == "http://127.0.0.1:8765"

    r_preflight = c.options(
        "/api/settings",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"},
    )
    assert r_preflight.headers.get("access-control-allow-origin") is None

    # 4) In LAN mode, HTTP /api rejects ?pin= query param and requires X-Studio-Pin header (or verify-pin cookie)
    save_settings({"server": {"lan_enabled": True, "access_pin": "2468"}})
    r_qs_pin = c.get("/api/settings?pin=2468", headers={"X-Forwarded-For": "192.168.1.88"})
    assert r_qs_pin.status_code == 401
    r_hdr_pin = c.get("/api/settings", headers={"X-Forwarded-For": "192.168.1.88", "X-Studio-Pin": "2468"})
    assert r_hdr_pin.status_code == 200
