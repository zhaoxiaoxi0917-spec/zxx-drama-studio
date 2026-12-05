"""ZXX Drama Studio V2.0 — Local AI Short Drama Cinema-Grade Automation Workbench Backend."""
from __future__ import annotations

import asyncio
import hmac
import json
import re
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from urllib.parse import quote, urlparse

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.config import (
    AGY_CLI_BIN,
    ANTIGRAVITY_IDE_BIN,
    BATCH_FORM_SCRIPT,
    FRONTEND_DIST,
    LEDGER_SCRIPT,
    SCRIPTS_PROJECTS_ROOT,
    SHARED_LEDGER_DB,
    VALIDATE_PROMPT_SCRIPT,
    WORKSPACE_ROOT,
)
from backend.services.batch_compiler_service import (
    compile_existing_dryrun_or_segment,
    list_ledger_events,
    run_ledger_cmd,
)
from backend.services.cdp_service import (
    check_cdp_status,
    check_xiaoice_auth,
    extract_dom_table,
    extract_xiaoice_generated_images,
    fill_xiaoice_draft_only,
    fill_xiaoice_t2i_draft,
    inspect_xiaoice_video_tab,
    launch_studio_chrome,
    normalize_cdp_assets,
    open_or_focus_xiaoice_auth,
)
from backend.services.image_gen_service import (
    adopt_asset_candidate,
    build_asset_prompt_05,
    capture_xiaoice_image_to_project,
    download_project_assets,
    gemini_auth_status,
    generate_image_gemini3,
)
from backend.services.antigravity_plugin_service import (
    export_plugin_marketplace_zip,
    get_antigravity_bridge_status,
    install_plugin_to_antigravity,
)
from backend.services.auth_service import (
    check_knowledge_access,
    configure_google_oauth_client_id,
    extract_bearer_token,
    get_auth_summary,
    list_all_users,
    login_local,
    login_with_google_profile,
    logout_token,
    register_account,
    resolve_user_from_token,
    update_user_profile,
    update_user_role,
    verify_google_id_token,
)
from backend.services.io_export_service import (
    export_project_artifact,
    import_uploaded_asset_image,
    import_uploaded_script,
    list_project_analyses,
)
from backend.services.knowledge_service import (
    analyze_segment_risks,
    build_knowledge_index,
    create_custom_knowledge_doc,
    create_custom_skill,
    delete_custom_knowledge_doc,
    read_knowledge_doc,
    update_knowledge_doc,
)
from backend.services.lan_service import LanMdnsBroadcaster
from backend.services.link_ingest_service import (
    delete_project_link,
    ingest_project_link,
    list_project_links,
)
from backend.services.llm_provider_service import (
    _load_segment_frozen_dialogue,
    analyze_drama_script,
    generate_segment_prompt,
    get_agy_cli_status,
    get_segment_gate2_status,
    probe_agy_inference,
    quick_studio_generate_and_review,
    review_segment_a05,
    sanitize_v46_prompt,
    test_provider_connection,
)
from backend.services.orchestrator_service import (
    CloudPollManager,
    build_clean_context_packet,
    send_macos_notification,
)
from backend.services.pipeline_service import NonBlockingPipelineManager
from backend.services.platform_hub_service import (
    delete_platform,
    fill_platform_browser_prompt,
    get_extension_bridge_status,
    inspect_platform_managed_tab,
    invoke_platform_api,
    list_platforms,
    open_platform_in_managed_chrome,
    queue_extension_command,
    record_extension_heartbeat,
    upsert_platform,
)
from backend.services.skill_automation_service import (
    build_automation_skill_with_llm,
    delete_automation_recipe,
    list_automation_recipes,
    run_automation_recipe,
    save_automation_recipe,
)
from backend.services.script_parser import (
    DEFAULT_COST_CONTROL_MAX_WORDS,
    confirm_episode_plan,
    merge_adjacent_segments,
    parse_script_markdown,
    save_segmentation_outputs,
    split_segment,
)
from backend.services.settings_service import (
    get_desktop_helper_root,
    get_masked_settings,
    get_server_urls,
    load_settings,
    save_settings,
)
from backend.services.validator_service import run_hard_validation
from backend.services.watcher_service import ConnectionManager, WorkspaceWatcher
from backend.services.workspace_scanner import (
    _load_or_init_state,
    create_project,
    discover_segments,
    is_path_in_allowed_roots,
    list_projects,
    load_project_assets,
    load_token_ledger,
    organize_project_structure,
    record_token_event,
    resolve_project_dir,
    save_project_state,
)

ws_manager = ConnectionManager()
watcher = WorkspaceWatcher([SCRIPTS_PROJECTS_ROOT, get_desktop_helper_root()], ws_manager)
poller = CloudPollManager()
pipeline_manager = NonBlockingPipelineManager()
lan_broadcaster = LanMdnsBroadcaster()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    loop = asyncio.get_running_loop()
    watcher.start(loop)
    cfg = load_settings()
    srv = cfg.get("server") or {}
    if srv.get("lan_enabled"):
        lan_broadcaster.start(
            hostname=srv.get("lan_hostname"),
            port=int(srv.get("port") or 8765),
            enabled=True,
        )
    yield
    lan_broadcaster.stop()
    poller.stop()
    watcher.stop()


ALLOWED_LOCAL_ORIGINS = (
    "http://127.0.0.1:8765",
    "http://localhost:8765",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)

app = FastAPI(title="ZXX Drama Studio (zxxdrama)", version="2.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ALLOWED_LOCAL_ORIGINS),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Studio-Pin", "X-Studio-Token"],
)

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "[::1]", "localhost", "testclient", "testserver"}


def _extract_host_name(host_header: str | None) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0]


def _is_trusted_write_origin(request: Request, *, lan_enabled: bool) -> bool:
    host_header = (request.headers.get("host") or "").strip().lower()
    host_name = _extract_host_name(host_header)
    if not lan_enabled and host_name and host_name not in LOOPBACK_HOSTS:
        return False

    origin = request.headers.get("origin")
    if origin is None:
        return True
    origin_clean = origin.strip().rstrip("/")
    if not origin_clean or origin_clean == "null":
        return False
    if origin_clean in ALLOWED_LOCAL_ORIGINS:
        return True
    if origin_clean.startswith("chrome-extension://") and request.url.path == "/api/bridge/extension/heartbeat":
        return True
    if lan_enabled and host_header:
        parsed = urlparse(origin_clean)
        if parsed.scheme in ("http", "https") and parsed.netloc.lower() == host_header:
            return True
    return False


def _current_user_from_request(request: Request) -> dict[str, Any] | None:
    tok = extract_bearer_token(
        request.headers.get("authorization"),
        request.headers.get("x-studio-token") or request.query_params.get("token"),
    )
    return resolve_user_from_token(tok)


def _require_admin_knowledge(request: Request, *, write: bool = False) -> dict[str, Any] | None:
    user = _current_user_from_request(request)
    ok, status_code, msg = check_knowledge_access(user, write=write)
    if not ok:
        raise HTTPException(status_code=status_code, detail=msg)
    return user


def _is_remote_client(peer_host: str | None, forwarded_header: str | None) -> bool:
    """Determine if a request originates from a non-loopback client without trusting XFF from remote peers."""
    peer = (peer_host or "").strip()
    if peer and peer not in LOOPBACK_HOSTS:
        return True
    forwarded = (forwarded_header or "").split(",")[0].strip()
    if forwarded and forwarded not in LOOPBACK_HOSTS:
        return True
    return False


def _is_pin_authorized(pin_required_value: str, provided_pin: str) -> bool:
    return bool(provided_pin) and hmac.compare_digest(provided_pin, pin_required_value)


@app.middleware("http")
async def lan_pin_guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        cfg = load_settings()
        srv = cfg.get("server") or {}
        lan_enabled = bool(srv.get("lan_enabled"))
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not _is_trusted_write_origin(request, lan_enabled=lan_enabled):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "拒绝跨站写请求：Origin 或 Host 未通过本机白名单校验"},
                )
        if path not in ("/api/health", "/api/auth/verify-pin"):
            pin = (srv.get("access_pin") or "").strip()
            if lan_enabled and pin:
                peer_host = request.client.host if request.client else None
                if _is_remote_client(peer_host, request.headers.get("x-forwarded-for")):
                    provided = (
                        request.headers.get("x-studio-pin")
                        or request.cookies.get("zxx_studio_pin")
                        or ""
                    ).strip()
                    if not _is_pin_authorized(pin, provided):
                        return JSONResponse(
                            status_code=401,
                            content={"detail": "局域网访问需要输入正确的访问 PIN 码", "pin_required": True},
                        )
    return await call_next(request)


# ---------- Pydantic Models ----------

class CreateProjectRequest(BaseModel):
    name: str
    script_path: str = ""
    novel_id: str = ""
    scene_table_url: str = ""
    cast_table_url: str = ""
    prop_table_url: str = ""
    episode_range: list[int] = Field(default_factory=lambda: [1, 9])
    use_desktop_helper: bool = False


class UpdateProjectStateRequest(BaseModel):
    script_path: str | None = None
    novel_id: str | None = None
    scene_table_url: str | None = None
    cast_table_url: str | None = None
    prop_table_url: str | None = None
    episode_range: list[int] | None = None
    gate1_approved: bool | None = None
    gate2_approved_segments: list[str] | None = None


class ParseScriptRequest(BaseModel):
    max_words: int = DEFAULT_COST_CONTROL_MAX_WORDS
    ep_start: int | None = None
    ep_end: int | None = None
    save: bool = True


class MergeSegmentsRequest(BaseModel):
    episode: str
    seg_index: int


class SplitSegmentRequest(BaseModel):
    episode: str
    seg_index: int
    split_after_dialogue_idx: int


class ConfirmEpisodePlanRequest(BaseModel):
    episode: str
    confirmed: bool = True


class ExtractCdpRequest(BaseModel):
    kind: str = Field(..., pattern="^(scenes|cast|props)$")
    url_hint: str = ""


class DownloadAssetsRequest(BaseModel):
    items: list[dict[str, Any]] | None = None
    categories: list[str] = Field(default_factory=lambda: ["scenes", "props"])
    episode: int | None = None


class AssetPrompt05Request(BaseModel):
    category: str = Field(..., pattern="^(scene|cast|prop)$")
    name: str
    flag: str = ""
    eps: list[int] = Field(default_factory=lambda: [1])
    base_image_path: str = ""
    extra_notes: str = ""


class Gemini3GenerateRequest(BaseModel):
    asset_key: str
    name: str
    prompt: str
    aspect_ratio: str = "9:16"
    model: str | None = None
    base_image_path: str = ""


class XiaoiceT2IRequest(BaseModel):
    prompt: str
    aspect_ratio: str = "9:16"
    model: str = "gemini-3-pro-image-preview"
    base_image_path: str = ""


class AdoptAssetRequest(BaseModel):
    asset_key: str
    candidate_path: str
    note: str = ""


class SaveSegmentTextRequest(BaseModel):
    content: str


class OpenInIdeRequest(BaseModel):
    path: str
    line: int = 1


class OpenInFinderRequest(BaseModel):
    path: str


class FillDraftRequest(BaseModel):
    payload: dict[str, Any]
    project_id: str | None = None
    segment_id: str | None = None
    force_unreviewed: bool = False


class AnalyzeRisksRequest(BaseModel):
    text: str = ""
    dialogue_lines: list[str] = Field(default_factory=list)
    project_id: str | None = None
    segment_id: str | None = None


class GeneratePromptRequest(BaseModel):
    extra_instructions: str = ""


class ReviewSegmentRequest(BaseModel):
    auto_repair: bool = False
    max_rounds: int = 2
    force: bool = False


class PipelineStartRequest(BaseModel):
    segment_ids: list[str] = Field(default_factory=list)
    episode: str | None = None
    mode: str = "parallel_fast"  # parallel_fast | rolling_chain
    concurrency: int | None = None
    auto_review: bool = True
    auto_repair: bool = True
    auto_compile: bool = True
    skip_writing_if_exists: bool = False
    blocked_segments: dict[str, str] = Field(default_factory=dict)
    extra_instructions: str = ""


class TestConnectionRequest(BaseModel):
    target: str = Field(..., pattern="^(xiaoice|llm|image|external_video_api)$")


class VerifyPinRequest(BaseModel):
    pin: str


class LaunchStudioChromeRequest(BaseModel):
    project_id: str | None = None
    urls: list[str] = Field(default_factory=list)
    port: int = 9222


class XiaoiceCaptureRequest(BaseModel):
    asset_key: str
    name: str
    image_url: str = ""
    prompt: str = ""


class AnalyzeScriptRequest(BaseModel):
    scope: str = "EP01"
    extra_instructions: str = ""


class SaveAnalysisContentRequest(BaseModel):
    path: str
    content: str


class RegisterAccountRequest(BaseModel):
    display_name: str
    email: str
    password: str
    google_email: str = ""
    avatar_color: str = "#2563EB"
    bio: str = ""


class LoginLocalRequest(BaseModel):
    identifier: str
    password: str


class GoogleLoginRequest(BaseModel):
    google_email: str = ""
    display_name: str = ""
    id_token: str = ""
    provider_mode: str = "antigravity_google"


class UpdateProfileRequest(BaseModel):
    display_name: str | None = None
    google_email: str | None = None
    avatar_color: str | None = None
    bio: str | None = None
    ui_theme: dict[str, Any] | None = None


class UpdateUserRoleRequest(BaseModel):
    role: str = Field(..., pattern="^(admin|member)$")


class GoogleOAuthConfigRequest(BaseModel):
    client_id: str = ""


class CreateSkillRequest(BaseModel):
    skill_id: str = ""
    name: str
    description: str = ""
    content: str


class CreateKnowledgeDocRequest(BaseModel):
    title: str
    content: str
    filename: str = ""


class UpdateKnowledgeDocRequest(BaseModel):
    path: str
    content: str


class AgyProbeRequest(BaseModel):
    model: str = "gemini-4-neon-medium"


class IngestLinkRequest(BaseModel):
    url: str
    label: str = ""
    notes: str = ""
    manual_content: str = ""
    prefer_cdp: bool = True


class QuickStudioRunRequest(BaseModel):
    script_text: str = ""
    segment_id: str = ""
    output_mode: str = "v46_seven_col"  # v46_seven_col | free_complex
    extra_instructions: str = ""
    asset_images: list[dict[str, Any]] = Field(default_factory=list)
    include_project_links: bool = True
    provider_override: str | None = None
    model_override: str | None = None
    auto_review: bool = True
    auto_repair: bool = False


class PlatformFillRequest(BaseModel):
    prompt: str


class PlatformInvokeApiRequest(BaseModel):
    prompt: str = ""
    variables: dict[str, Any] = Field(default_factory=dict)


class ExtensionHeartbeatRequest(BaseModel):
    tab: dict[str, Any] | None = None
    version: str = "1.0.0"


class ExtensionPushPromptRequest(BaseModel):
    prompt: str
    platform_id: str = ""


class BuildAutomationRecipeRequest(BaseModel):
    platform_id: str
    skill_goal: str
    name: str = ""
    use_api_if_available: bool = False


class RunAutomationRecipeRequest(BaseModel):
    input_text: str
    dry_run: bool = False


# ---------- Health & System ----------

@app.get("/api/health")
async def health():
    cdp = await check_cdp_status()
    cfg = load_settings()
    llm_cfg = cfg.get("llm") or {}
    return {
        "status": "ok",
        "version": "3.0.0",
        "studio_name": (cfg.get("server") or {}).get("lan_hostname", "zxxdrama"),
        "workspace_root": str(WORKSPACE_ROOT),
        "scripts_root": str(SCRIPTS_PROJECTS_ROOT),
        "desktop_helper_root": str(get_desktop_helper_root(cfg)),
        "ledger_db_exists": SHARED_LEDGER_DB.exists(),
        "ide_bin_exists": ANTIGRAVITY_IDE_BIN.exists(),
        "agy_cli_available": AGY_CLI_BIN.exists(),
        "llm": {
            "provider": llm_cfg.get("provider", "antigravity_cli"),
            "director_model": llm_cfg.get("director_model", "gemini-4-neon-medium"),
            "qa_model": llm_cfg.get("qa_model", "gemini-4-hydrogen-medium"),
            "max_concurrency": llm_cfg.get("max_concurrency", 3),
        },
        "skills_ready": {
            "validate_prompt": VALIDATE_PROMPT_SCRIPT.exists(),
            "batch_form": BATCH_FORM_SCRIPT.exists(),
            "ledger": LEDGER_SCRIPT.exists(),
        },
        "chrome_cdp": {
            "connected": cdp["connected"],
            "tab_count": cdp["tab_count"],
            "discovery_source": cdp.get("discovery_source"),
        },
        "gemini": gemini_auth_status(),
        "poller": poller.status(),
        "workflow_mode": cfg.get("workflow_mode", "standard_two_gate"),
        "xiaoice_primary_endpoint": (cfg.get("xiaoice") or {}).get("endpoint_url"),
        "server_urls": get_server_urls(cfg),
        "lan_status": lan_broadcaster.status(),
        "auth_summary": get_auth_summary(),
        "antigravity_plugin": get_antigravity_bridge_status(),
    }


@app.get("/api/agy/status")
async def api_agy_status(refresh: bool = False):
    return await get_agy_cli_status(force_refresh=refresh)


@app.post("/api/agy/probe")
async def api_agy_probe(req: AgyProbeRequest):
    try:
        return await probe_agy_inference(model=req.model)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/lan/status")
async def api_lan_status():
    return lan_broadcaster.status()


@app.post("/api/lan/restart")
async def api_lan_restart():
    cfg = load_settings()
    srv = cfg.get("server") or {}
    return lan_broadcaster.start(
        hostname=srv.get("lan_hostname"),
        port=int(srv.get("port") or 8765),
        enabled=bool(srv.get("lan_enabled")),
    )


@app.post("/api/auth/verify-pin")
async def api_verify_pin(req: VerifyPinRequest, response: Response):
    cfg = load_settings()
    pin = ((cfg.get("server") or {}).get("access_pin") or "").strip()
    if not pin:
        return {"ok": True, "pin_enabled": False}
    if hmac.compare_digest(req.pin.strip(), pin):
        response.set_cookie(
            key="zxx_studio_pin",
            value=pin,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return {"ok": True, "pin_enabled": True}
    raise HTTPException(status_code=401, detail="PIN 码不正确")


# ---------- Accounts, Google / Antigravity Sign-In & Admin RBAC ----------

@app.get("/api/auth/me")
async def api_auth_me(request: Request):
    user = _current_user_from_request(request)
    summary = get_auth_summary()
    agy = await get_agy_cli_status()
    return {
        "authenticated": user is not None,
        "user": user,
        "auth_summary": summary,
        "google_bridge": {
            "agy_available": bool(agy.get("available")),
            "gemini_weekly_remaining": agy.get("gemini_weekly_remaining"),
            "gemini_5h_remaining": agy.get("gemini_5h_remaining"),
            "oauth_client_id": summary.get("google_oauth_client_id", ""),
        },
    }


@app.post("/api/auth/register")
async def api_auth_register(req: RegisterAccountRequest):
    try:
        res = register_account(
            display_name=req.display_name,
            email=req.email,
            password=req.password,
            google_email=req.google_email,
            avatar_color=req.avatar_color,
            bio=req.bio,
        )
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/login")
async def api_auth_login(req: LoginLocalRequest):
    try:
        res = login_local(req.identifier, req.password)
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/auth/google")
async def api_auth_google(req: GoogleLoginRequest):
    try:
        summary = get_auth_summary()
        if req.id_token.strip():
            info = await verify_google_id_token(req.id_token, expected_client_id=summary.get("google_oauth_client_id", ""))
            res = login_with_google_profile(
                google_email=info["email"],
                display_name=req.display_name.strip() or info["name"],
                google_sub=info.get("sub", ""),
                provider_mode="google_oauth_id_token",
            )
            return {"ok": True, **res}

        # Antigravity local Google session bridge (links user's Google account with Gemini 4 agy quota)
        res = login_with_google_profile(
            google_email=req.google_email,
            display_name=req.display_name,
            provider_mode=req.provider_mode or "antigravity_google",
        )
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/logout")
async def api_auth_logout(request: Request):
    tok = extract_bearer_token(
        request.headers.get("authorization"),
        request.headers.get("x-studio-token"),
    )
    logout_token(tok)
    return {"ok": True}


@app.patch("/api/auth/profile")
async def api_auth_update_profile(request: Request, req: UpdateProfileRequest):
    user = _current_user_from_request(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录后再编辑账号信息")
    try:
        updated = update_user_profile(
            user_id=user["id"],
            display_name=req.display_name,
            google_email=req.google_email,
            avatar_color=req.avatar_color,
            bio=req.bio,
            ui_theme=req.ui_theme,
        )
        return {"ok": True, "user": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/auth/users")
async def api_auth_list_users(request: Request):
    user = _current_user_from_request(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先使用管理员账号登录")
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可查看团队账号列表")
    return {"users": list_all_users()}


@app.patch("/api/auth/users/{user_id}/role")
async def api_auth_update_role(request: Request, user_id: str, req: UpdateUserRoleRequest):
    user = _current_user_from_request(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先使用管理员账号登录")
    try:
        updated = update_user_role(user, user_id, req.role)
        return {"ok": True, "user": updated}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/auth/google-config")
async def api_auth_google_config(request: Request, req: GoogleOAuthConfigRequest):
    user = _current_user_from_request(request)
    if user and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可配置 Google OAuth Client ID")
    return {"ok": True, "google_oauth": configure_google_oauth_client_id(req.client_id)}


# ---------- Module 0: Admin-Gated Knowledge Hub & Pluggable API Settings ----------

@app.get("/api/knowledge/index")
async def api_knowledge_index(request: Request):
    _require_admin_knowledge(request, write=False)
    return await asyncio.to_thread(build_knowledge_index)


@app.get("/api/knowledge/doc")
async def api_knowledge_doc(request: Request, path: str = Query(...)):
    _require_admin_knowledge(request, write=False)
    try:
        return await asyncio.to_thread(read_knowledge_doc, path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/knowledge/skills")
async def api_knowledge_create_skill(request: Request, req: CreateSkillRequest):
    _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(
            create_custom_skill, req.skill_id, req.name, req.description, req.content
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/knowledge/docs")
async def api_knowledge_create_doc(request: Request, req: CreateKnowledgeDocRequest):
    _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(
            create_custom_knowledge_doc, req.title, req.content, req.filename
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/knowledge/doc")
async def api_knowledge_update_doc(request: Request, req: UpdateKnowledgeDocRequest):
    _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(update_knowledge_doc, req.path, req.content)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/knowledge/doc")
async def api_knowledge_delete_doc(request: Request, path: str = Query(...)):
    _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(delete_custom_knowledge_doc, path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/knowledge/analyze-risks")
async def api_analyze_risks(request: Request, req: AnalyzeRisksRequest):
    _require_admin_knowledge(request, write=False)
    text = req.text or ""
    asset_flags: list[dict[str, Any]] = []
    if req.project_id and req.segment_id:
        try:
            pdir = resolve_project_dir(req.project_id)
            seg = _find_segment(pdir, req.segment_id)
            if not text:
                text = Path(seg["path"]).read_text(encoding="utf-8")
            assets = load_project_assets(pdir)
            asset_flags = assets.get("flagged") or []
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    return await asyncio.to_thread(analyze_segment_risks, text, req.dialogue_lines, asset_flags)


@app.get("/api/settings")
async def api_get_settings():
    return get_masked_settings()


@app.put("/api/settings")
async def api_put_settings(payload: dict[str, Any]):
    try:
        saved = save_settings(payload)
        watcher.ensure_watch(get_desktop_helper_root())
        srv = saved.get("server") or {}
        lan_broadcaster.start(
            hostname=srv.get("lan_hostname"),
            port=int(srv.get("port") or 8765),
            enabled=bool(srv.get("lan_enabled")),
        )
        return get_masked_settings()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/settings/test-connection")
async def api_test_connection(req: TestConnectionRequest):
    try:
        return await test_provider_connection(req.target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/cdp/status")
async def cdp_status():
    return await check_cdp_status()


@app.get("/api/cdp/xiaoice/auth-status")
async def api_cdp_xiaoice_auth_status():
    return await check_xiaoice_auth()


@app.post("/api/cdp/xiaoice/open-auth")
async def api_cdp_xiaoice_open_auth():
    return await open_or_focus_xiaoice_auth()


@app.post("/api/cdp/launch-studio-chrome")
async def api_launch_studio_chrome(req: LaunchStudioChromeRequest):
    urls = list(req.urls or [])
    if req.project_id and not urls:
        try:
            pdir = resolve_project_dir(req.project_id)
            st = _load_or_init_state(pdir)
            for k in ("scene_table_url", "cast_table_url", "prop_table_url"):
                u = (st.get(k) or "").strip()
                if u.startswith(("http://", "https://")):
                    urls.append(u)
        except Exception:
            pass
    urls.append("https://aigc-api-tool.xiaoice.com/model-call/call")
    # Deduplicate preserving order
    dedup_urls = list(dict.fromkeys(urls))
    try:
        return await launch_studio_chrome(urls=dedup_urls, port=req.port)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/cdp/xiaoice/images")
async def api_cdp_xiaoice_images():
    try:
        return await extract_xiaoice_generated_images()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/open-in-ide")
async def open_in_ide(req: OpenInIdeRequest):
    target = Path(req.path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {target}")
    if not is_path_in_allowed_roots(target):
        raise HTTPException(status_code=403, detail="仅允许打开工作区内的文件")
    if ANTIGRAVITY_IDE_BIN.exists():
        args = [str(ANTIGRAVITY_IDE_BIN), str(target)] if target.is_dir() else [
            str(ANTIGRAVITY_IDE_BIN), "--goto", f"{target}:{max(1, req.line)}"
        ]
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "opened": str(target), "line": req.line, "via": "antigravity-ide"}
    subprocess.Popen(["open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "opened": str(target), "line": req.line, "via": "macos-open"}


@app.post("/api/open-in-finder")
async def open_in_finder(req: OpenInFinderRequest):
    target = Path(req.path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {target}")
    if not is_path_in_allowed_roots(target):
        raise HTTPException(status_code=403, detail="仅允许打开工作区内的目录或文件")
    cmd = ["open", str(target)] if target.is_dir() else ["open", "-R", str(target)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "opened": str(target), "via": "finder"}


@app.get("/api/files/image")
async def serve_local_image(path: str = Query(...)):
    target = Path(path).resolve()
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    if not is_path_in_allowed_roots(target):
        raise HTTPException(status_code=403, detail="仅允许访问工作区内的图片")
    if target.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="不支持的图片格式")
    return FileResponse(str(target))


# ---------- Projects ----------

@app.get("/api/projects")
async def api_list_projects():
    return {"projects": list_projects(), "desktop_helper_root": str(get_desktop_helper_root())}


@app.post("/api/projects")
async def api_create_project(req: CreateProjectRequest):
    try:
        proj = create_project(
            name=req.name,
            script_path=req.script_path,
            novel_id=req.novel_id,
            scene_table_url=req.scene_table_url,
            cast_table_url=req.cast_table_url,
            prop_table_url=req.prop_table_url,
            episode_range=req.episode_range,
            use_desktop_helper=req.use_desktop_helper,
        )
        watcher.ensure_watch(Path(proj["root_dir"]).parent)
        return {"project": proj}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    state = _load_or_init_state(pdir)
    segments = discover_segments(pdir)
    assets = load_project_assets(pdir)
    token_ledger = load_token_ledger(pdir)
    pipeline = pipeline_manager.get_status(project_id, pdir)
    return {
        "project": state,
        "segments": segments,
        "assets_summary": {
            "flagged_count": len(assets["flagged"]),
            "p0_count": sum(1 for f in assets["flagged"] if f["severity"] == "P0"),
            "warn_count": sum(1 for f in assets["flagged"] if f["severity"] == "WARN"),
            "local_scenes_count": len((assets.get("local_files") or {}).get("scenes") or []),
            "local_props_count": len((assets.get("local_files") or {}).get("props") or []),
        },
        "token_ledger": token_ledger,
        "pipeline": pipeline,
    }


@app.patch("/api/projects/{project_id}/state")
async def api_update_project_state(project_id: str, req: UpdateProjectStateRequest):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    updated = save_project_state(pdir, req.model_dump(exclude_none=True))
    return {"project": updated}


@app.post("/api/projects/{project_id}/organize")
async def api_organize_project(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        return await asyncio.to_thread(organize_project_structure, pdir)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------- File Direct Import (Upload) & Multi-Format Export (.txt / .md / .docx / .zip) ----------

@app.post("/api/projects/{project_id}/upload/script")
async def api_upload_script(
    project_id: str,
    file: UploadFile = File(...),
    auto_parse: bool = Form(True),
    max_words: int = Form(DEFAULT_COST_CONTROL_MAX_WORDS),
):
    try:
        pdir = resolve_project_dir(project_id)
        raw = await file.read()
        res = await asyncio.to_thread(
            import_uploaded_script,
            pdir,
            file.filename or "script.md",
            raw,
            auto_parse,
            max_words,
        )
        await ws_manager.broadcast({"type": "script_uploaded", "project_id": project_id, "script_path": res["script_path"]})
        return res
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/upload/asset")
async def api_upload_asset(
    project_id: str,
    file: UploadFile = File(...),
    category: str = Form("scenes"),
    asset_name: str = Form(""),
    as_candidate_for_key: str = Form(""),
):
    try:
        pdir = resolve_project_dir(project_id)
        raw = await file.read()
        res = await asyncio.to_thread(
            import_uploaded_asset_image,
            pdir,
            file.filename or "image.png",
            raw,
            category,
            asset_name,
            as_candidate_for_key,
        )
        await ws_manager.broadcast({"type": "assets_downloaded", "project_id": project_id, "uploaded": res["filename"]})
        return res
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/export")
async def api_export_artifact(
    project_id: str,
    kind: str = Query(..., description="segment_txt|segment_docx|episode_md|episode_docx|analysis_md|analysis_docx|review_md|review_docx|project_bundle_zip"),
    segment_id: str = Query(""),
    episode: str = Query("EP01"),
    analysis_id: str = Query(""),
):
    try:
        pdir = resolve_project_dir(project_id)
        art = await asyncio.to_thread(
            export_project_artifact,
            pdir,
            kind,
            segment_id,
            episode,
            analysis_id,
        )
        encoded_name = quote(art["filename"])
        ascii_fallback = re.sub(r"[^\x20-\x7e]+", "_", art["filename"]) or "export"
        headers = {
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}',
        }
        return Response(content=art["bytes"], media_type=art["media_type"], headers=headers)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Series & Episode Director Analysis (CRUD + Real-Time SSE Stream) ----------

@app.get("/api/projects/{project_id}/analyses")
async def api_list_analyses(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        return {"analyses": await asyncio.to_thread(list_project_analyses, pdir)}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/projects/{project_id}/analyses/content")
async def api_get_analysis_content(project_id: str, path: str = Query(...)):
    try:
        pdir = resolve_project_dir(project_id)
        target = Path(path).resolve()
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail="分析文档不存在")
        if not is_path_in_allowed_roots(target, extra_roots=(pdir,)):
            raise HTTPException(status_code=403, detail="仅允许读取当前工作区内的分析文档")
        return {"path": str(target), "filename": target.name, "content": target.read_text(encoding="utf-8")}
    except HTTPException:
        raise
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.put("/api/projects/{project_id}/analyses/content")
async def api_save_analysis_content(project_id: str, req: SaveAnalysisContentRequest):
    try:
        pdir = resolve_project_dir(project_id)
        target = Path(req.path).resolve()
        if not is_path_in_allowed_roots(target, extra_roots=(pdir,)):
            raise HTTPException(status_code=403, detail="仅允许保存当前工作区内的分析文档")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(req.content, encoding="utf-8")
        return {"ok": True, "path": str(target)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/analyze-script")
async def api_analyze_script(project_id: str, req: AnalyzeScriptRequest):
    try:
        pdir = resolve_project_dir(project_id)
        res = await analyze_drama_script(
            project_dir=pdir,
            scope=req.scope,
            extra_instructions=req.extra_instructions,
        )
        await ws_manager.broadcast({"type": "analysis_generated", "project_id": project_id, "scope": res["scope"]})
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/stream/analyze-script")
async def api_stream_analyze_script(project_id: str, req: AnalyzeScriptRequest):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    async def _sse_gen():
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _on_ev(ev: dict[str, Any]) -> None:
            await q.put(ev)
            await ws_manager.broadcast({"type": "llm_stream", "kind": "analysis", "project_id": project_id, "scope": req.scope, **ev})

        async def _runner() -> None:
            try:
                res = await analyze_drama_script(
                    project_dir=pdir,
                    scope=req.scope,
                    extra_instructions=req.extra_instructions,
                    on_event=_on_ev,
                )
                await q.put({"event": "complete", "result": res})
                await ws_manager.broadcast({"type": "analysis_generated", "project_id": project_id, "scope": res["scope"]})
            except Exception as exc:
                await q.put({"event": "error", "message": str(exc)})
            finally:
                await q.put(None)

        task = asyncio.create_task(_runner())
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            task.cancel()
            raise

    return StreamingResponse(
        _sse_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------- Module 1: 0-Token Script Segmentation & Gate 0 Segment Plan Review ----------

@app.post("/api/projects/{project_id}/parse-script")
async def api_parse_script(project_id: str, req: ParseScriptRequest):
    try:
        pdir = resolve_project_dir(project_id)
        state = _load_or_init_state(pdir)
        raw_script = (state.get("script_path") or "").strip()
        if not raw_script:
            raise ValueError("请先在剧目配置中绑定原剧本 .md 文件路径")
        script_path = Path(raw_script)
        ep_range = None
        if req.ep_start is not None and req.ep_end is not None:
            ep_range = (req.ep_start, req.ep_end)
        elif state.get("episode_range") and len(state["episode_range"]) == 2:
            ep_range = (int(state["episode_range"][0]), int(state["episode_range"][1]))
        parsed = parse_script_markdown(script_path, max_words_per_segment=req.max_words, episode_range=ep_range)
        saved_meta = save_segmentation_outputs(pdir, parsed) if req.save else None
        record_token_event(pdir, "script_parses", saved_tokens=350000)
        return {"segmentation": parsed, "saved": saved_meta}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/segmentation")
async def api_get_segmentation(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    wf_seg = pdir / "_workflow" / "segmentation.json"
    if wf_seg.exists():
        return {"source": "workflow", "segmentation": json.loads(wf_seg.read_text(encoding="utf-8"))}
    helper_seg = pdir / "05_分段规划" / "segmentation.json"
    if helper_seg.exists():
        return {"source": "helper", "segmentation": json.loads(helper_seg.read_text(encoding="utf-8"))}
    state = _load_or_init_state(pdir)
    if state.get("batch_dir"):
        b = Path(state["batch_dir"]) / "02_剧本与原声"
        for cand in sorted(b.glob("*分段*.json")):
            return {"source": "batch", "segmentation": json.loads(cand.read_text(encoding="utf-8"))}
    return {"source": None, "segmentation": None}


@app.post("/api/projects/{project_id}/segmentation/merge")
async def api_merge_segments(project_id: str, req: MergeSegmentsRequest):
    try:
        pdir = resolve_project_dir(project_id)
        return merge_adjacent_segments(pdir, req.episode, req.seg_index)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/segmentation/split")
async def api_split_segment(project_id: str, req: SplitSegmentRequest):
    try:
        pdir = resolve_project_dir(project_id)
        return split_segment(pdir, req.episode, req.seg_index, req.split_after_dialogue_idx)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/segmentation/confirm")
async def api_confirm_episode_plan(project_id: str, req: ConfirmEpisodePlanRequest):
    try:
        pdir = resolve_project_dir(project_id)
        return confirm_episode_plan(pdir, req.episode, req.confirmed)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Module 2: Gate 1 Assets, Chrome CDP, One-Click Download, Gemini 3 & Xiaoice T2I ----------

@app.get("/api/projects/{project_id}/assets")
async def api_get_assets(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return load_project_assets(pdir)


@app.post("/api/projects/{project_id}/assets/extract-cdp")
async def api_extract_cdp(project_id: str, req: ExtractCdpRequest):
    try:
        pdir = resolve_project_dir(project_id)
        state = _load_or_init_state(pdir)
        hint = req.url_hint
        if not hint:
            hint = {
                "scenes": state.get("scene_table_url", ""),
                "cast": state.get("cast_table_url", ""),
                "props": state.get("prop_table_url", ""),
            }.get(req.kind, "")
        res = await extract_dom_table(req.kind, hint)
        wf_dir = pdir / "_workflow"
        wf_dir.mkdir(parents=True, exist_ok=True)
        out_file = wf_dir / f"{req.kind}_cdp_raw.json"
        out_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        normalized = normalize_cdp_assets(req.kind, res.get("tab_url", ""), res.get("extracted") or {})
        norm_file = None
        if normalized.get("items"):
            norm_file = wf_dir / f"{req.kind}.json"
            norm_file.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
        record_token_event(pdir, "cdp_extractions", saved_tokens=360000)
        return {
            "ok": True,
            "saved_to": str(out_file),
            "normalized_to": str(norm_file) if norm_file else None,
            "normalized_count": len(normalized.get("items", [])),
            **res,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assets/download")
async def api_download_assets(project_id: str, req: DownloadAssetsRequest):
    try:
        pdir = resolve_project_dir(project_id)
        res = await download_project_assets(
            project_dir=pdir,
            items=req.items,
            categories=req.categories,
            episode=req.episode,
        )
        await ws_manager.broadcast({"type": "assets_downloaded", "project_id": project_id, "summary": {
            "downloaded": res["downloaded_count"],
            "reused": res["reused_count"],
            "failed": res["failed_count"],
        }})
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assets/prompt-05")
async def api_build_prompt_05(project_id: str, req: AssetPrompt05Request):
    try:
        resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return build_asset_prompt_05(
        category=req.category,
        name=req.name,
        flag=req.flag,
        eps=req.eps,
        base_image_path=req.base_image_path,
        extra_notes=req.extra_notes,
    )


@app.post("/api/projects/{project_id}/assets/generate-gemini3")
async def api_generate_gemini3(project_id: str, req: Gemini3GenerateRequest):
    try:
        pdir = resolve_project_dir(project_id)
        kwargs: dict[str, Any] = {
            "project_dir": pdir,
            "asset_key": req.asset_key,
            "name": req.name,
            "prompt": req.prompt,
            "aspect_ratio": req.aspect_ratio,
            "base_image_path": req.base_image_path,
        }
        if req.model:
            kwargs["model"] = req.model
        record = await asyncio.to_thread(generate_image_gemini3, **kwargs)
        await ws_manager.broadcast({"type": "asset_generated", "project_id": project_id, "record": record})
        return {"ok": True, "record": record}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assets/xiaoice-t2i")
async def api_xiaoice_t2i(project_id: str, req: XiaoiceT2IRequest):
    try:
        resolve_project_dir(project_id)
        return await fill_xiaoice_t2i_draft(
            prompt=req.prompt,
            aspect_ratio=req.aspect_ratio,
            model=req.model,
            base_image_path=req.base_image_path,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assets/xiaoice-capture")
async def api_xiaoice_capture(project_id: str, req: XiaoiceCaptureRequest):
    try:
        pdir = resolve_project_dir(project_id)
        res = await capture_xiaoice_image_to_project(
            project_dir=pdir,
            asset_key=req.asset_key,
            name=req.name,
            image_url=req.image_url,
            prompt=req.prompt,
        )
        await ws_manager.broadcast({"type": "asset_generated", "project_id": project_id, "record": res["record"]})
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assets/adopt")
async def api_adopt_asset(project_id: str, req: AdoptAssetRequest):
    try:
        pdir = resolve_project_dir(project_id)
        entry = adopt_asset_candidate(pdir, req.asset_key, req.candidate_path, req.note)
        return {"ok": True, "entry": entry}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Module 3: 7-Column Prompts, Hard Validation, Deduplicated A05 & Non-Blocking Pipeline ----------

@app.get("/api/projects/{project_id}/segments")
async def api_list_segments(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"segments": discover_segments(pdir)}


def _find_segment(pdir: Path, seg_id: str) -> dict[str, Any]:
    for seg in discover_segments(pdir):
        if seg["segment_id"].upper() == seg_id.upper():
            return seg
    raise FileNotFoundError(f"未找到集段: {seg_id}")


@app.get("/api/projects/{project_id}/segments/{seg_id}")
async def api_get_segment_detail(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_path = Path(seg["path"])
    dlg_path = Path(seg["dialogue_file"]) if seg.get("dialogue_file") else None
    validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
    studio_md = pdir / "_workflow" / "reviews" / f"{seg['segment_id']}_A05独立审查.md"
    if studio_md.exists():
        qa_text = studio_md.read_text(encoding="utf-8")
    elif seg.get("qa_report") and Path(seg["qa_report"]).exists():
        qa_text = Path(seg["qa_report"]).read_text(encoding="utf-8")
    else:
        qa_text = None
    gate2_status = await asyncio.to_thread(get_segment_gate2_status, pdir, seg["segment_id"])
    return {
        "segment": seg,
        "content": prompt_path.read_text(encoding="utf-8"),
        "validation": validation,
        "qa_report_content": qa_text,
        "gate2_status": gate2_status,
    }


@app.post("/api/projects/{project_id}/segments/{seg_id}/generate")
async def api_generate_segment(project_id: str, seg_id: str, req: GeneratePromptRequest):
    try:
        pdir = resolve_project_dir(project_id)
        res = await generate_segment_prompt(
            project_dir=pdir,
            seg_id=seg_id,
            extra_instructions=req.extra_instructions,
        )
        await ws_manager.broadcast({"type": "segment_generated", "project_id": project_id, "segment_id": seg_id.upper()})
        return res
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/stream/segments/{seg_id}/generate")
async def api_stream_generate_segment(project_id: str, seg_id: str, req: GeneratePromptRequest):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    async def _sse_gen():
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _on_ev(ev: dict[str, Any]) -> None:
            await q.put(ev)
            await ws_manager.broadcast({
                "type": "llm_stream",
                "kind": "segment",
                "project_id": project_id,
                "segment_id": seg_id.upper(),
                **ev,
            })

        async def _runner() -> None:
            try:
                res = await generate_segment_prompt(
                    project_dir=pdir,
                    seg_id=seg_id,
                    extra_instructions=req.extra_instructions,
                    on_event=_on_ev,
                )
                await q.put({"event": "complete", "result": res})
                await ws_manager.broadcast({"type": "segment_generated", "project_id": project_id, "segment_id": seg_id.upper()})
            except Exception as exc:
                await q.put({"event": "error", "message": str(exc)})
            finally:
                await q.put(None)

        task = asyncio.create_task(_runner())
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            task.cancel()
            raise

    return StreamingResponse(
        _sse_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/projects/{project_id}/segments/{seg_id}/sanitize")
async def api_sanitize_segment(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_path = Path(seg["path"])
    dlg_path = Path(seg["dialogue_file"]) if seg.get("dialogue_file") else None
    frozen_dlgs = _load_segment_frozen_dialogue(pdir, seg["segment_id"])
    raw_txt = prompt_path.read_text(encoding="utf-8")
    cleaned, fixes = sanitize_v46_prompt(raw_txt, frozen_dlgs)
    if fixes and cleaned:
        prompt_path.write_text(cleaned + "\n", encoding="utf-8")
    validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
    gate2_status = await asyncio.to_thread(get_segment_gate2_status, pdir, seg["segment_id"])
    return {
        "ok": True,
        "segment_id": seg["segment_id"],
        "fixes": fixes,
        "content": cleaned,
        "validation": validation,
        "gate2_status": gate2_status,
    }


@app.post("/api/projects/{project_id}/segments/{seg_id}/review")
async def api_review_segment(project_id: str, seg_id: str, req: ReviewSegmentRequest):
    try:
        pdir = resolve_project_dir(project_id)
        res = await review_segment_a05(
            project_dir=pdir,
            seg_id=seg_id,
            auto_repair=req.auto_repair,
            max_rounds=req.max_rounds,
            force=req.force,
        )
        await ws_manager.broadcast({
            "type": "segment_reviewed",
            "project_id": project_id,
            "segment_id": seg_id.upper(),
            "passed": res.get("passed"),
            "deduplicated": res.get("deduplicated", False),
        })
        return res
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/segments/{seg_id}/gate2-status")
async def api_segment_gate2_status(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return await asyncio.to_thread(get_segment_gate2_status, pdir, seg_id)


@app.post("/api/projects/{project_id}/segments/{seg_id}/validate")
async def api_validate_segment(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_path = Path(seg["path"])
    dlg_path = Path(seg["dialogue_file"]) if seg.get("dialogue_file") else None
    validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
    record_token_event(pdir, "hard_validations", saved_tokens=15000)
    return {"segment_id": seg["segment_id"], "validation": validation}


@app.put("/api/projects/{project_id}/segments/{seg_id}")
async def api_save_segment(project_id: str, seg_id: str, req: SaveSegmentTextRequest):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_path = Path(seg["path"])
    prompt_path.write_text(req.content, encoding="utf-8")
    dlg_path = Path(seg["dialogue_file"]) if seg.get("dialogue_file") else None
    validation = await asyncio.to_thread(run_hard_validation, prompt_path, dlg_path)
    gate2_status = await asyncio.to_thread(get_segment_gate2_status, pdir, seg["segment_id"])
    return {"ok": True, "validation": validation, "gate2_status": gate2_status}


@app.get("/api/projects/{project_id}/packets/{seg_id}")
async def api_build_clean_packet(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        state = _load_or_init_state(pdir)
        raw_script = (state.get("script_path") or "").strip()
        if not raw_script:
            raise ValueError("请先在剧目配置中绑定原剧本 .md 文件路径")
        m = re.match(r"^EP(\d+)-S(\d+)$", seg_id.upper())
        if not m:
            raise ValueError("集段号格式须为 EP01-S01")
        ep_num, part_num = int(m.group(1)), int(m.group(2))
        prev_path = None
        if part_num > 1:
            prev_id = f"EP{ep_num:02d}-S{part_num - 1:02d}"
            for s in discover_segments(pdir):
                if s["segment_id"] == prev_id:
                    prev_path = Path(s["path"])
                    break
        pkt = build_clean_context_packet(
            project_dir=pdir,
            script_path=Path(raw_script),
            episode_num=ep_num,
            segment_id=seg_id.upper(),
            previous_prompt_path=prev_path,
        )
        return {"packet": pkt}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/pipeline/start")
async def api_pipeline_start(project_id: str, req: PipelineStartRequest):
    try:
        pdir = resolve_project_dir(project_id)
        seg_ids = list(req.segment_ids or [])
        if not seg_ids and req.episode:
            for cand in (pdir / "_workflow" / "segmentation.json", pdir / "05_分段规划" / "segmentation.json"):
                if cand.exists():
                    seg_data = json.loads(cand.read_text(encoding="utf-8"))
                    ep_obj = next(
                        (e for e in seg_data.get("episodes", []) if e["episode"].upper() == req.episode.upper()),
                        None,
                    )
                    if ep_obj:
                        seg_ids = [s["segment_id"] for s in ep_obj.get("segments", [])]
                        break
        if not seg_ids:
            seg_ids = [s["segment_id"] for s in discover_segments(pdir)]
        if not seg_ids:
            # Brand-new project with Gate 0 segmentation saved but no .txt files written yet
            for cand in (pdir / "_workflow" / "segmentation.json", pdir / "05_分段规划" / "segmentation.json"):
                if cand.exists():
                    seg_data = json.loads(cand.read_text(encoding="utf-8"))
                    eps = seg_data.get("episodes") or []
                    confirmed_eps = [e for e in eps if e.get("confirmed")]
                    chosen_eps = confirmed_eps or eps
                    seg_ids = [s["segment_id"] for e in chosen_eps for s in (e.get("segments") or [])]
                    break
        snap = await pipeline_manager.start(
            project_id=project_id,
            project_dir=pdir,
            segment_ids=seg_ids,
            mode=req.mode,
            concurrency=req.concurrency,
            auto_review=req.auto_review,
            auto_repair=req.auto_repair,
            auto_compile=req.auto_compile,
            skip_writing_if_exists=req.skip_writing_if_exists,
            blocked_segments=req.blocked_segments,
            extra_instructions=req.extra_instructions,
            on_update=ws_manager.broadcast,
        )
        return {"ok": True, "pipeline": snap}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/pipeline/status")
async def api_pipeline_status(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return pipeline_manager.get_status(project_id, pdir)


@app.post("/api/projects/{project_id}/pipeline/cancel")
async def api_pipeline_cancel(project_id: str):
    pdir = None
    try:
        pdir = resolve_project_dir(project_id)
    except Exception:
        pass
    snap = await pipeline_manager.cancel(project_id, pdir)
    return {"ok": True, "pipeline": snap}


# ---------- Module 4: V4.6 Compile, Shared Ledger & Xiaoice Gate 2 ----------

@app.post("/api/projects/{project_id}/compile/{seg_id}")
async def api_compile_segment(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        state = _load_or_init_state(pdir)
        seg = _find_segment(pdir, seg_id)
        compiled = compile_existing_dryrun_or_segment(
            project_dir=pdir,
            segment_id=seg["segment_id"],
            prompt_path=Path(seg["path"]),
            novel_id=state.get("novel_id", ""),
        )
        record_token_event(pdir, "batch_compilations", saved_tokens=20000)
        gate2_status = await asyncio.to_thread(get_segment_gate2_status, pdir, seg["segment_id"])
        return {"compiled": compiled, "gate2_status": gate2_status}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/ledger/events")
async def api_ledger_events(ip: str | None = None, limit: int = 100):
    return {"db_path": str(SHARED_LEDGER_DB), "events": list_ledger_events(ip=ip, limit=limit)}


@app.get("/api/ledger/check")
async def api_ledger_check(ip: str, episode: int, segment: int, kind: str = "video"):
    try:
        res = run_ledger_cmd("check", ip=ip, kind=kind, episode=episode, segment=segment)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/xiaoice/inspect")
async def api_xiaoice_inspect():
    return await inspect_xiaoice_video_tab()


@app.post("/api/xiaoice/fill-draft")
async def api_xiaoice_fill_draft(req: FillDraftRequest):
    try:
        if req.project_id and req.segment_id and not req.force_unreviewed:
            pdir = resolve_project_dir(req.project_id)
            g2 = await asyncio.to_thread(get_segment_gate2_status, pdir, req.segment_id)
            if not g2.get("approved"):
                return {
                    "ok": False,
                    "status": "review_required",
                    "reason": f"闸门 2 审查锁拦截：{g2.get('reason')}",
                    "gate2_status": g2,
                }
        res = await fill_xiaoice_draft_only(req.payload)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/poller/status")
async def api_poller_status():
    return poller.status()


@app.post("/api/poller/start")
async def api_poller_start(interval_seconds: int = 60):
    return await poller.start(interval_seconds=interval_seconds, on_update=ws_manager.broadcast)


@app.post("/api/poller/stop")
async def api_poller_stop():
    return poller.stop()


@app.post("/api/notify/test")
async def api_notify_test(title: str = "ZXX Drama Studio", message: str = "本批云端出片检测完成"):
    ok = send_macos_notification(title, message)
    return {"ok": ok}


# ---------- Module 5: Token Ledger ----------

@app.get("/api/projects/{project_id}/token-ledger")
async def api_token_ledger(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return load_token_ledger(pdir)


# ---------- Module 6: Reference Document Links & Quick Studio Direct Flow ----------

@app.get("/api/projects/{project_id}/links")
async def api_list_project_links(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"links": list_project_links(pdir)}


@app.post("/api/projects/{project_id}/links")
async def api_ingest_project_link(project_id: str, req: IngestLinkRequest):
    try:
        pdir = resolve_project_dir(project_id)
        rec = await ingest_project_link(
            project_dir=pdir,
            url=req.url,
            title=req.label,
            note=req.notes,
            manual_content=req.manual_content,
            prefer_chrome_cdp=req.prefer_cdp,
        )
        return {"ok": True, "link": rec}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/projects/{project_id}/links/{link_id}")
async def api_delete_project_link(project_id: str, link_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        before = list_project_links(pdir)
        after = delete_project_link(pdir, link_id)
        if len(after) == len(before):
            raise HTTPException(status_code=404, detail="未找到该参考链接")
        return {"ok": True, "deleted_id": link_id, "links": after}
    except HTTPException:
        raise
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


def _load_links_with_excerpts(pdir: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in list_project_links(pdir):
        content = it.get("content") or ""
        if not content:
            md_p = Path(it.get("saved_path") or it.get("md_path") or "")
            if md_p.exists():
                content = md_p.read_text(encoding="utf-8", errors="ignore")[:4000]
        out.append({**it, "content": content or it.get("excerpt") or it.get("preview", "")})
    return out


@app.post("/api/projects/{project_id}/quick-studio/run")
async def api_quick_studio_run(project_id: str, req: QuickStudioRunRequest):
    try:
        pdir = resolve_project_dir(project_id)
        links = _load_links_with_excerpts(pdir) if req.include_project_links else []
        res = await quick_studio_generate_and_review(
            project_dir=pdir,
            script_text=req.script_text,
            segment_id=req.segment_id,
            output_mode=req.output_mode,
            extra_instructions=req.extra_instructions,
            asset_images=req.asset_images,
            link_docs=links,
            provider_override=req.provider_override,
            model_override=req.model_override,
            auto_review=req.auto_review,
            auto_repair=req.auto_repair,
        )
        await ws_manager.broadcast({"type": "segment_generated", "project_id": project_id, "run_id": res["run_id"]})
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/stream/quick-studio/run")
async def api_stream_quick_studio_run(project_id: str, req: QuickStudioRunRequest):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    async def _sse_gen():
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _on_ev(ev: dict[str, Any]) -> None:
            await q.put(ev)
            await ws_manager.broadcast({"type": "llm_stream", "kind": "quick_studio", "project_id": project_id, **ev})

        async def _runner() -> None:
            try:
                links = _load_links_with_excerpts(pdir) if req.include_project_links else []
                res = await quick_studio_generate_and_review(
                    project_dir=pdir,
                    script_text=req.script_text,
                    segment_id=req.segment_id,
                    output_mode=req.output_mode,
                    extra_instructions=req.extra_instructions,
                    asset_images=req.asset_images,
                    link_docs=links,
                    provider_override=req.provider_override,
                    model_override=req.model_override,
                    auto_review=req.auto_review,
                    auto_repair=req.auto_repair,
                    on_event=_on_ev,
                )
                await q.put({"event": "complete", "result": res})
                await ws_manager.broadcast({"type": "segment_generated", "project_id": project_id, "run_id": res["run_id"]})
            except Exception as exc:
                await q.put({"event": "error", "message": str(exc)})
            finally:
                await q.put(None)

        task = asyncio.create_task(_runner())
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            task.cancel()
            raise

    return StreamingResponse(
        _sse_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------- Module 7: Multi-Platform API Hub, Managed Browser Hosting, Chrome Extension Bridge & Skill Automation ----------

@app.get("/api/platforms")
async def api_list_platforms():
    return {
        "platforms": list_platforms(masked=True),
        "extension_bridge": get_extension_bridge_status(),
    }


@app.post("/api/platforms")
async def api_upsert_platform(payload: dict[str, Any]):
    try:
        return {"ok": True, "platform": upsert_platform(payload)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/platforms/{platform_id}")
async def api_delete_platform(platform_id: str):
    try:
        delete_platform(platform_id)
        return {"ok": True, "deleted_id": platform_id}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/open-browser")
async def api_open_platform_browser(platform_id: str):
    try:
        return await open_platform_in_managed_chrome(platform_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/platforms/{platform_id}/inspect-browser")
async def api_inspect_platform_browser(platform_id: str):
    try:
        return await inspect_platform_managed_tab(platform_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/fill-browser")
async def api_fill_platform_browser(platform_id: str, req: PlatformFillRequest):
    try:
        return await fill_platform_browser_prompt(platform_id, req.prompt)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/invoke-api")
async def api_invoke_platform_api(platform_id: str, req: PlatformInvokeApiRequest):
    try:
        return await invoke_platform_api(platform_id, prompt=req.prompt, variables=req.variables)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/bridge/extension/status")
async def api_extension_bridge_status():
    return get_extension_bridge_status()


@app.post("/api/bridge/extension/heartbeat")
async def api_extension_bridge_heartbeat(req: ExtensionHeartbeatRequest):
    return record_extension_heartbeat(tab_info=req.tab, version=req.version)


@app.post("/api/bridge/extension/push-prompt")
async def api_extension_bridge_push_prompt(req: ExtensionPushPromptRequest):
    return queue_extension_command(
        "fill_prompt",
        {"prompt": req.prompt, "platform_id": req.platform_id},
    )


@app.get("/api/automation/recipes")
async def api_list_automation_recipes():
    return {"recipes": list_automation_recipes()}


@app.post("/api/automation/recipes")
async def api_save_automation_recipe(payload: dict[str, Any]):
    try:
        return {"ok": True, "recipe": save_automation_recipe(payload)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/automation/recipes/build")
async def api_build_automation_recipe(req: BuildAutomationRecipeRequest):
    try:
        return await build_automation_skill_with_llm(
            platform_id=req.platform_id,
            skill_goal=req.skill_goal,
            name=req.name,
            use_api_if_available=req.use_api_if_available,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/automation/recipes/{recipe_id}")
async def api_delete_automation_recipe(recipe_id: str):
    try:
        delete_automation_recipe(recipe_id)
        return {"ok": True, "deleted_id": recipe_id}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/automation/recipes/{recipe_id}/run")
async def api_run_automation_recipe(recipe_id: str, req: RunAutomationRecipeRequest):
    try:
        return await run_automation_recipe(
            recipe_id=recipe_id,
            input_text=req.input_text,
            dry_run=req.dry_run,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Module 8: Antigravity IDE Interoperability & Plugin Marketplace ----------

@app.get("/api/antigravity/plugin-status")
async def api_antigravity_plugin_status():
    return get_antigravity_bridge_status()


@app.post("/api/antigravity/install-plugin")
async def api_antigravity_install_plugin():
    try:
        return await asyncio.to_thread(install_plugin_to_antigravity)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/antigravity/export-plugin-zip")
async def api_antigravity_export_plugin_zip():
    filename, zip_bytes = await asyncio.to_thread(export_plugin_marketplace_zip)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(content=zip_bytes, media_type="application/zip", headers=headers)


# ---------- WebSocket ----------

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    cfg = load_settings()
    srv = cfg.get("server") or {}
    pin = (srv.get("access_pin") or "").strip()
    if srv.get("lan_enabled") and pin:
        peer_host = ws.client.host if ws.client else None
        if _is_remote_client(peer_host, ws.headers.get("x-forwarded-for")):
            provided = (ws.headers.get("x-studio-pin") or ws.query_params.get("pin") or "").strip()
            if not _is_pin_authorized(pin, provided):
                await ws.close(code=1008)
                return
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)


# ---------- Static Frontend Hosting ----------

if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "ws":
            raise HTTPException(status_code=404, detail="Not found")
        dist_root = FRONTEND_DIST.resolve()
        if full_path == "favicon.ico":
            svg_icon = dist_root / "favicon.svg"
            if svg_icon.is_file():
                return FileResponse(str(svg_icon), media_type="image/svg+xml")
            return Response(status_code=204)
        if full_path:
            target = (dist_root / full_path).resolve()
            if dist_root in target.parents and target.is_file():
                return FileResponse(str(target))
        index_file = dist_root / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=503, detail="Frontend bundle not built")
        return FileResponse(str(index_file))
