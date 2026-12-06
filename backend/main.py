"""ZXX Drama Studio V2.0 — Local AI Short Drama Cinema-Grade Automation Workbench Backend."""
from __future__ import annotations

import asyncio
import hmac
import inspect
import ipaddress
import json
import os
import re
import secrets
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
    GLOBAL_SKILLS_ROOT,
    LEDGER_SCRIPT,
    QUICK_STUDIO_UPLOADS_DIR,
    SCRIPTS_PROJECTS_ROOT,
    SHARED_LEDGER_DB,
    SKILLS_ROOT,
    STATE_HOME_DIR,
    VALIDATE_PROMPT_SCRIPT,
    WORKSPACE_ROOT,
    get_public_allowed_hosts,
    get_public_allowed_origins,
    is_public_mode,
)
from backend.services import (
    batch_compiler_service,
    cdp_service,
    llm_provider_service,
    platform_hub_service,
    skill_automation_service,
    workspace_scanner,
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
    get_hosted_browser_overview,
    inspect_xiaoice_video_tab,
    launch_studio_chrome,
    normalize_cdp_assets,
    open_hosted_tab,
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
    bootstrap_admin_from_env,
    check_knowledge_access,
    configure_google_oauth_client_id,
    discover_local_google_accounts,
    extract_bearer_token,
    get_auth_summary,
    get_user_google_access_token,
    list_all_users,
    login_local,
    login_with_google_profile,
    logout_token,
    register_account,
    resolve_user_from_token,
    switch_or_provision_role_account,
    update_user_profile,
    update_user_role,
    verify_google_access_token,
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
    invoke_thinking_skill,
    read_knowledge_doc,
    update_knowledge_doc,
)
from backend.services.lan_service import LanMdnsBroadcaster, inspect_hosts_mapping, normalize_lan_hostname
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
    export_chrome_extension_zip,
    fill_platform_browser_prompt,
    get_chrome_extension_guide,
    get_extension_bridge_status,
    inspect_platform_managed_tab,
    invoke_platform_api,
    list_platform_templates,
    list_platforms,
    open_platform_in_managed_chrome,
    queue_extension_command,
    record_extension_heartbeat,
    stage_platform_browser_images,
    test_platform_api,
    upsert_platform,
)
from backend.services.skill_automation_service import (
    build_automation_skill_with_llm,
    delete_automation_recipe,
    export_recipe_skill_markdown,
    list_automation_recipes,
    list_skill_preset_templates,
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
    BYOK_GEMINI_API_KEY,
    get_desktop_helper_root,
    get_masked_settings,
    get_server_urls,
    load_settings,
    save_settings,
)
from backend.services.tts_service import (
    DEFAULT_TTS_MODEL,
    get_segment_table_read_info,
    get_tts_status,
    load_project_voice_cast,
    save_project_voice_cast,
    synthesize_table_read,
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


_PUBLIC_DEMO_SCRIPT = """# Demo Vertical Drama · EP01

## Scene 1 — INT. GRAND BALLROOM - NIGHT
Crystal chandeliers cast soft tungsten light across the marble banquet table.
Nora (V.O.): It took me eight years to win Best Actress.
Martin slides the divorce agreement across the marble table.
Martin: Sign the papers, Nora. Nobody wants yesterday's star.
Nora presses two fingers onto the contract without flinching.
Nora: You think I'm the one losing tonight?
Nora (V.O.): Watch closely, Martin. The real show hasn't even started.
"""

_PUBLIC_DEMO_SEGMENT = """【场景】
宴会厅主厅 =
长条大理石宴会桌居中横贯，正上方悬挂暖色调水晶吊灯，背景深色护墙板与落地窗透入微弱夜色冷光。

【人设】
Nora =
Martin =

【道具】
离婚协议书 =
白色装订纸本，封面印有清晰的“DIVORCE AGREEMENT”字样，初始位于 Martin 右手侧桌面，随后被推至长桌中线并由 Nora 指尖按住。

【站位】
起初站位：Nora 站立于大理石长桌左侧（画面左三分之一，背靠落地窗），Martin 位于长桌右侧（画面右三分之一，背靠深色护墙板），二人隔桌对峙，保持 180° 轴线不越轴。
关键移动与接触：05.00 秒 Martin 右手掌心压住离婚协议书向 Nora 方向平稳滑推至桌中线；12.00 秒 Nora 右手食指与中指轻压协议书上沿并稳住纸页。
段末交接状态卡：1) Nora 仍在长桌左侧正对 Martin；2) Martin 仍在长桌右侧；3) 离婚协议书停在长桌中线被 Nora 右手按住；4) 桌上高脚杯未倾倒；5) 吊灯暖主光方向不变；6) 二人视线保持冷峻平视交锋。

【摄影与灯光】
9:16 竖屏电影写实影调，35mm 与 50mm 镜头衔接正反打，唯一固定物理主光来自头顶水晶吊灯暖钨丝漫射光，落地窗侧微弱夜蓝轮廓光勾勒肩线；人物面部全程保持自然哑光真实肌理，不泛油光不过曝。

【精准时间码、表演与对白】
0.00—5.00 秒｜镜01【开场情绪建立：冷光定调】
中近景（50mm 平视）：Nora 站于大理石长桌左侧，低垂视线轻扫桌面后缓缓抬眸直视右侧的 Martin，呼吸平稳、神情克制，头顶暖光落于眉骨与鼻梁，面部保持自然哑光。
人声：<Nora>（旁白，使用英语，对观众，闭口无唇动）{It took me eight years to win Best Actress.}
声音｜宴会厅远景低沉环境混响，轻缓空气底噪。

5.00—13.00 秒｜镜02【反打交锋：推协议施压】
过肩反打近景（50mm）：Martin 立于长桌右侧，嘴角微扬露出轻蔑冷笑，右手将离婚协议书沿大理石桌面滑推至中线，推定后手指自然收回桌沿；前景虚化的 Nora 肩线保持不动、自然闭口聆听。
人声：<Martin>（同期，使用英语，对<Nora>，口型可见）{Sign the papers, Nora. Nobody wants yesterday's star.}
声音｜纸页摩擦大理石桌面的干脆沙沙声，室内环境底噪。

13.00—22.00 秒｜镜03【正面反击：指尖按纸定势】
正面近景（50mm 缓推）：Nora 目光冷静无波，右手食指与中指轻压协议书上沿将其定在桌中线，眉宇毫无退缩，唇线微收后清晰开口反问；画外右侧的 Martin 保持静默聆听。
人声：<Nora>（同期，使用英语，对<Martin>，口型可见）{You think I'm the one losing tonight?}
声音｜指尖轻落纸面的细微声响，宴会厅安静空气声。

22.00—30.00 秒｜镜04【情绪钩子：暗涌落点】
极近景特写（85mm 固定视点）：聚焦 Nora 双眸与微收的下颌，冷暖对比光自然过渡于哑光面颊，眼底掠过一丝不动声色的锋芒，唇部自然微闭，留下强悬念落点。
人声：<Nora>（心声，使用英语，闭口无唇动）{Watch closely, Martin. The real show hasn't even started.}
声音｜低频紧张氛围延音，极轻环境心跳感底噪。

【硬性生成约束】
人物面部全程保持自然哑光肌理不发亮，严禁越轴与站位跳变，协议书保持完整平整停在桌中线，无多余文字水印、无场外非剧情杂物。
"""


def _ensure_public_demo_project() -> None:
    """In Public Cloud Mode, seed a ready-to-explore showcase drama project if workspace is empty."""
    try:
        if list_projects():
            return
        created = create_project(name="Demo_Vertical_Drama_EP01", use_desktop_helper=False)
        pdir = Path(created["root_dir"])
        script_dir = pdir / "01_原剧本"
        seg_dir = pdir / "06_七栏提示词TXT"
        script_dir.mkdir(parents=True, exist_ok=True)
        seg_dir.mkdir(parents=True, exist_ok=True)
        script_file = script_dir / "EP01_Demo_Script.md"
        script_file.write_text(_PUBLIC_DEMO_SCRIPT, encoding="utf-8")
        (seg_dir / "EP01-S01.txt").write_text(_PUBLIC_DEMO_SEGMENT, encoding="utf-8")
        save_project_state(
            pdir,
            {
                "script_path": str(script_file),
                "episode_range": [1, 1],
                "demo_seeded": True,
            },
        )
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    loop = asyncio.get_running_loop()
    public = is_public_mode()
    if public:
        bootstrap_admin_from_env()
        _ensure_public_demo_project()
    watcher.start(loop)
    cfg = load_settings()
    srv = cfg.get("server") or {}
    if not public and srv.get("lan_enabled"):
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
    "http://zxxdrama:8765",
    "http://zxxdrama:5173",
    "http://zxxdrama",
    "http://zxxdrama.local:8765",
    "http://zxxdrama.local:5173",
    "http://zxxdrama.local",
)

ALLOWED_ORIGIN_REGEX = (
    r"^(https?://(127\.0\.0\.1|localhost|\[::1\]|zxxdrama|zxxdrama\.local|"
    r"[a-z0-9-]+\.local|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})(:\d+)?|"
    r"chrome-extension://[a-z0-9_-]+)$"
)

app = FastAPI(title="ZXX Drama Studio (zxxdrama)", version="3.5.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*ALLOWED_LOCAL_ORIGINS, *get_public_allowed_origins()],
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Studio-Pin",
        "X-Studio-Token",
        "X-Gemini-Api-Key",
    ],
)

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "[::1]", "localhost", "testclient", "testserver"}


async def _call_compat(func: Any, **kwargs: Any) -> Any:
    """Invoke a service function forwarding only accepted keyword arguments."""
    sig = inspect.signature(func)
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    filtered = kwargs if accepts_var_kw else {k: v for k, v in kwargs.items() if k in sig.parameters}
    res = func(**filtered)
    if inspect.isawaitable(res):
        return await res
    return res


def _is_private_or_loopback_ip(host_val: str) -> bool:
    try:
        addr = ipaddress.ip_address(host_val.strip("[]"))
        return addr.is_loopback or addr.is_private
    except ValueError:
        return False


def _extract_host_name(host_header: str | None) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0]


def _is_public_blocked_route(path: str) -> bool:
    """Block host-only local Mac OS / Chrome CDP / Antigravity IDE endpoints in Public Cloud Mode."""
    exact_blocked = {
        "/api/open-in-ide",
        "/api/open-in-finder",
        "/api/lan/restart",
        "/api/lan/check-hosts",
        "/api/antigravity/install-plugin",
        "/api/agy/probe",
        "/api/xiaoice/inspect",
        "/api/xiaoice/fill-draft",
        "/api/xiaoice/workflow/execute-batch",
        "/api/xiaoice/workflow/claim-and-fill",
    }
    if path in exact_blocked:
        return True
    if path.startswith("/api/cdp/") or path.startswith("/api/browser/"):
        return True
    if path.endswith((
        "/assets/extract-cdp",
        "/assets/xiaoice-t2i",
        "/assets/xiaoice-capture",
        "/open-browser",
        "/inspect-browser",
        "/stage-images",
        "/fill-browser",
    )):
        return True
    return False


def _is_trusted_write_origin(request: Request, *, lan_enabled: bool, lan_hostname: str = "zxxdrama") -> bool:
    host_header = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip().lower()
    host_name = _extract_host_name(host_header)
    clean_lan = normalize_lan_hostname(lan_hostname)
    lan_names = {clean_lan, f"{clean_lan}.local", "zxxdrama", "zxxdrama.local"}
    public = is_public_mode()

    if public:
        allowed_hosts = get_public_allowed_hosts()
        if allowed_hosts and host_name and host_name not in allowed_hosts and host_name not in LOOPBACK_HOSTS:
            return False
    else:
        if not lan_enabled and host_name and host_name not in LOOPBACK_HOSTS:
            return False
        if lan_enabled and host_name:
            if not (
                host_name in LOOPBACK_HOSTS
                or host_name in lan_names
                or host_name.endswith(".local")
                or _is_private_or_loopback_ip(host_name)
            ):
                return False

    origin = request.headers.get("origin")
    if origin is None:
        return True
    origin_clean = origin.strip().rstrip("/")
    if not origin_clean or origin_clean == "null":
        return False
    if origin_clean.startswith("chrome-extension://") and request.url.path.startswith("/api/bridge/extension/"):
        return True
    if origin_clean in ALLOWED_LOCAL_ORIGINS:
        return True
    if public and origin_clean in get_public_allowed_origins():
        return True
    if not lan_enabled and not public:
        return origin_clean in ALLOWED_LOCAL_ORIGINS[:4]

    parsed = urlparse(origin_clean)
    if parsed.scheme not in ("http", "https"):
        return False
    origin_host = _extract_host_name(parsed.netloc)
    if origin_host in LOOPBACK_HOSTS or origin_host in lan_names or origin_host.endswith(".local"):
        return True
    if _is_private_or_loopback_ip(origin_host):
        return True
    if host_header and (parsed.netloc.lower() == host_header or origin_host == host_name):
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
    byok_key = (request.headers.get("x-gemini-api-key") or "").strip()
    byok_token = BYOK_GEMINI_API_KEY.set(byok_key)
    try:
        if path.startswith("/api/"):
            public = is_public_mode()
            if public and _is_public_blocked_route(path):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": "当前为公网云端模式（ZXX_PUBLIC_MODE），已安全禁用本机系统/Finder/IDE/Chrome CDP 操作。",
                        "public_mode_restricted": True,
                    },
                )
            cfg = load_settings()
            srv = cfg.get("server") or {}
            lan_enabled = bool(srv.get("lan_enabled"))
            lan_hostname = str(srv.get("lan_hostname") or "zxxdrama")
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if not _is_trusted_write_origin(request, lan_enabled=lan_enabled, lan_hostname=lan_hostname):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "拒绝跨站写请求：Origin 或 Host 未通过安全白名单校验"},
                    )
            if path not in ("/api/health", "/api/auth/verify-pin"):
                pin = (os.environ.get("ZXX_ACCESS_PIN") or srv.get("access_pin") or "").strip()
                if (lan_enabled or public) and pin:
                    peer_host = request.client.host if request.client else None
                    if public or _is_remote_client(peer_host, request.headers.get("x-forwarded-for")):
                        provided = (
                            request.headers.get("x-studio-pin")
                            or request.cookies.get("zxx_studio_pin")
                            or ""
                        ).strip()
                        if not _is_pin_authorized(pin, provided):
                            return JSONResponse(
                                status_code=401,
                                content={"detail": "访问需要输入正确的访问 PIN 码", "pin_required": True},
                            )
        resp = await call_next(request)
        if is_public_mode():
            req_origin = (request.headers.get("origin") or "").strip().rstrip("/")
            if req_origin and req_origin in get_public_allowed_origins():
                resp.headers.setdefault("Access-Control-Allow-Origin", req_origin)
                resp.headers.setdefault("Access-Control-Allow-Credentials", "true")
                resp.headers.setdefault("Vary", "Origin")
        return resp
    finally:
        BYOK_GEMINI_API_KEY.reset(byok_token)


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


class TableReadGenerateRequest(BaseModel):
    model: str = DEFAULT_TTS_MODEL
    voice_map: dict[str, str] = Field(default_factory=dict)
    style_overrides: dict[str, str] = Field(default_factory=dict)
    pause_ms: int = 220
    target_duration_seconds: float = 30.0
    save_voice_cast: bool = True


class SaveVoiceCastRequest(BaseModel):
    voice_map: dict[str, str] = Field(default_factory=dict)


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
    username: str = ""
    display_name: str = ""
    email: str = ""
    password: str
    google_email: str = ""
    role: str | None = None
    avatar_url: str = ""
    avatar_color: str = "#2563EB"
    bio: str = ""
    ui_theme: dict[str, Any] | None = None


class LoginLocalRequest(BaseModel):
    identifier: str
    password: str


class GoogleLoginRequest(BaseModel):
    google_email: str = ""
    display_name: str = ""
    username: str = ""
    avatar_url: str = ""
    id_token: str = ""
    access_token: str = ""
    provider_mode: str = "local_google_auto"
    role_if_new: str | None = None


class UpdateProfileRequest(BaseModel):
    username: str | None = None
    display_name: str | None = None
    google_email: str | None = None
    avatar_url: str | None = None
    avatar_color: str | None = None
    bio: str | None = None
    google_access_token: str | None = None
    ui_theme: dict[str, Any] | None = None


class SwitchRoleRequest(BaseModel):
    role: str = Field(default="member", pattern="^(admin|member)$")


class UpdateUserRoleRequest(BaseModel):
    role: str = Field(..., pattern="^(admin|member)$")


class GoogleOAuthConfigRequest(BaseModel):
    client_id: str = ""


class CreateSkillRequest(BaseModel):
    skill_id: str = ""
    name: str
    description: str = ""
    content: str


class InvokeSkillRequest(BaseModel):
    skill_id: str
    input_text: str
    extra_instructions: str = ""
    provider_override: str | None = None
    model_override: str | None = None


class CreateKnowledgeDocRequest(BaseModel):
    title: str
    content: str
    filename: str = ""


class UpdateKnowledgeDocRequest(BaseModel):
    path: str
    content: str


class AgyProbeRequest(BaseModel):
    model: str = "gemini-4-neon-medium"


class LlmDiagnoseRequest(BaseModel):
    provider: str | None = None
    model: str | None = None
    api_key: str = ""
    base_url: str = ""
    access_token: str = ""
    run_live_probe: bool = True


class IngestLinkRequest(BaseModel):
    url: str
    label: str = ""
    notes: str = ""
    manual_content: str = ""
    prefer_cdp: bool = True


class QuickStudioRunRequest(BaseModel):
    script_text: str = ""
    segment_id: str = ""
    output_mode: str = "v46_seven_col"  # high_freedom | free_complex | v46_seven_col | ten_column
    extra_instructions: str = ""
    custom_system_prompt: str = ""
    freedom_level: float = 0.7
    asset_images: list[dict[str, Any]] = Field(default_factory=list)
    link_docs: list[dict[str, Any]] = Field(default_factory=list)
    reference_links: list[dict[str, Any]] = Field(default_factory=list)
    include_project_links: bool = True
    provider_override: str | None = None
    model_override: str | None = None
    google_access_token: str = ""
    custom_api_config: dict[str, Any] | None = None
    auto_review: bool = True
    auto_repair: bool = False


class ApplyReviewSuggestionsRequest(BaseModel):
    prompt_text: str
    suggestions: list[dict[str, Any]] = Field(default_factory=list)
    review: dict[str, Any] | None = None
    output_mode: str = "v46_seven_col"
    script_text: str = ""
    extra_instructions: str = ""
    asset_images: list[dict[str, Any]] = Field(default_factory=list)
    provider_override: str | None = None
    model_override: str | None = None
    google_access_token: str = ""
    custom_api_config: dict[str, Any] | None = None


class PlatformFillRequest(BaseModel):
    prompt: str
    images: list[str] = Field(default_factory=list)
    confirm_submit: bool = False


class PlatformStageImagesRequest(BaseModel):
    image_paths: list[str] = Field(default_factory=list)


class PlatformOpenBrowserRequest(BaseModel):
    background: bool = False


class HostedOpenUrlRequest(BaseModel):
    url: str
    background: bool = False


class PlatformInvokeApiRequest(BaseModel):
    prompt: str = ""
    api_kind: str = ""  # chat | video | image | audio | custom
    model_override: str = ""
    variables: dict[str, Any] = Field(default_factory=dict)
    images: list[Any] = Field(default_factory=list)
    script: str = ""
    dry_run: bool = False
    confirm: bool = False
    confirm_paid: bool = False
    confirm_submit: bool = False
    wait_for_completion: bool = False
    poll_interval_seconds: float = 2.0
    max_polls: int = 10


class PlatformTestApiRequest(BaseModel):
    platform_id: str = ""
    api_kind: str = ""  # chat | video | image | audio | custom
    inline_config: dict[str, Any] | None = None
    prompt: str = "请用一句话回复：连通性测试成功（9:16 竖屏电影感短剧工作台）"
    images: list[Any] = Field(default_factory=list)
    script: str = "INT. STUDIO - NIGHT"
    variables: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = False
    confirm: bool = False
    confirm_paid: bool = False


class PlatformPollTaskRequest(BaseModel):
    platform_id: str = ""
    task_id: str
    status_url: str = ""
    inline_config: dict[str, Any] | None = None


class XiaoiceBatchCompileRequest(BaseModel):
    project_id: str
    segment_ids: list[str] = Field(default_factory=list)
    episode: str = ""
    novel_id: str = ""


class XiaoiceBatchExecuteRequest(BaseModel):
    project_id: str = ""
    segment_ids: list[str] = Field(default_factory=list)
    items: list[dict[str, Any]] = Field(default_factory=list)
    ip: str = ""
    reuse_same_tab: bool = True
    dry_run: bool = False
    confirm_submit: bool = False


class XiaoiceReconcileRequest(BaseModel):
    ip: str
    episode: int = 1
    segment: int = 1
    kind: str = "video"
    wfid: str = ""
    status: str = "reconciled"
    note: str = ""


class ExtensionHeartbeatRequest(BaseModel):
    tab: dict[str, Any] | None = None
    version: str = "3.5.0"
    tabs: list[dict[str, Any]] | None = None
    receipts: list[dict[str, Any]] | None = None


class ExtensionPushPromptRequest(BaseModel):
    prompt: str
    platform_id: str = ""
    images: list[str] = Field(default_factory=list)


class BuildAutomationRecipeRequest(BaseModel):
    platform_id: str = ""
    target_url: str = ""
    skill_goal: str = ""
    name: str = ""
    reference_skill_id: str = ""
    reference_skill_md: str = ""
    use_api_if_available: bool = False
    use_llm: bool = True


class RunAutomationRecipeRequest(BaseModel):
    input_text: str = ""
    dry_run: bool = False
    confirm_submit: bool = False
    images: list[Any] = Field(default_factory=list)
    asset_images: list[Any] = Field(default_factory=list)
    script_text: str = ""
    variables: dict[str, Any] = Field(default_factory=dict)
    execution_channel: str = "auto"
    execution_mode: str = ""


# ---------- Health & System ----------

@app.get("/api/health")
async def health():
    public = is_public_mode()
    cdp = (
        {"connected": False, "tab_count": 0, "discovery_source": "disabled_in_public_mode"}
        if public
        else await check_cdp_status()
    )
    cfg = load_settings()
    llm_cfg = cfg.get("llm") or {}
    return {
        "status": "ok",
        "version": "3.5.0",
        "public_mode": public,
        "byok_supported": True,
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
        "gemini_tts": get_tts_status(),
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


@app.post("/api/llm/diagnose")
async def api_llm_diagnose(request: Request, req: LlmDiagnoseRequest):
    user = _current_user_from_request(request)
    token = req.access_token.strip()
    if not token and user:
        token = get_user_google_access_token(user["id"])
    diag_fn = getattr(llm_provider_service, "diagnose_and_test_provider", None)
    if callable(diag_fn):
        try:
            return await _call_compat(
                diag_fn,
                provider=req.provider,
                model=req.model,
                api_key=req.api_key,
                base_url=req.base_url,
                access_token=token,
                run_live_probe=req.run_live_probe,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Fallback when diagnose_and_test_provider is unavailable
    prov = (req.provider or load_settings().get("llm", {}).get("provider") or "antigravity_cli").strip()
    if prov == "simulated_reasoning":
        return {
            "ok": True,
            "provider": "simulated_reasoning",
            "resolved_model": req.model or "simulated-director-v46",
            "auth_route": "local_simulated_engine",
            "auth_status": "ready",
            "latency_ms": 2,
            "message": "模拟推理引擎已就绪（支持多模态剧本、资产图与参考文档结构化精修）",
        }
    try:
        if prov in ("antigravity_cli", "google_account_gemini4"):
            res = await probe_agy_inference(model=req.model or "gemini-4-neon-medium")
            return {"ok": res.get("ok", True), "provider": prov, "resolved_model": req.model or "gemini-4-neon-medium", **res}
        return await test_provider_connection("llm")
    except Exception as exc:
        return {"ok": False, "provider": prov, "auth_status": "error", "message": str(exc), "fix_hints": ["请检查模型服务或切换为模拟推理"]}


@app.get("/api/lan/status")
async def api_lan_status():
    return lan_broadcaster.status()


@app.get("/api/lan/check-hosts")
async def api_lan_check_hosts(hostname: str = Query("")):
    cfg = load_settings()
    target = hostname or (cfg.get("server") or {}).get("lan_hostname") or "zxxdrama"
    return inspect_hosts_mapping(target)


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

@app.get("/api/auth/google/discover")
async def api_auth_google_discover():
    disc = await asyncio.to_thread(discover_local_google_accounts)
    bridge_fn = getattr(llm_provider_service, "inspect_local_google_gemini_bridge", None)
    gemini_bridge = bridge_fn() if callable(bridge_fn) else {}
    return {"ok": True, **disc, "gemini_bridge": gemini_bridge}


@app.get("/api/auth/me")
async def api_auth_me(request: Request):
    user = _current_user_from_request(request)
    summary = get_auth_summary()
    agy = await get_agy_cli_status()
    disc = await asyncio.to_thread(discover_local_google_accounts)
    bridge_fn = getattr(llm_provider_service, "inspect_local_google_gemini_bridge", None)
    gemini_bridge = bridge_fn() if callable(bridge_fn) else {}
    return {
        "authenticated": user is not None,
        "user": user,
        "auth_summary": summary,
        "google_bridge": {
            "agy_available": bool(agy.get("available")),
            "detected_accounts": disc.get("detected_accounts", []),
            "local_email": disc.get("local_email", ""),
            "local_name": disc.get("local_name", ""),
            "local_source": disc.get("local_source", ""),
            "gemini_weekly_remaining": agy.get("gemini_weekly_remaining"),
            "gemini_5h_remaining": agy.get("gemini_5h_remaining"),
            "oauth_client_id": summary.get("google_oauth_client_id", ""),
            "gemini_routes": gemini_bridge,
        },
    }


@app.post("/api/auth/register")
async def api_auth_register(request: Request, req: RegisterAccountRequest):
    acting = _current_user_from_request(request)
    # Only an authenticated admin can explicitly create another admin when accounts already exist
    requested_role = req.role if (acting and acting.get("role") == "admin") else ("member" if req.role == "member" else None)
    try:
        res = register_account(
            username=req.username,
            display_name=req.display_name,
            email=req.email,
            password=req.password,
            google_email=req.google_email,
            role=requested_role,
            avatar_url=req.avatar_url,
            avatar_color=req.avatar_color,
            bio=req.bio,
            ui_theme=req.ui_theme,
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
                username=req.username,
                avatar_url=req.avatar_url or info.get("picture", ""),
                google_access_token=req.access_token,
            )
            return {"ok": True, **res}

        if req.access_token.strip():
            try:
                info = await verify_google_access_token(req.access_token)
                res = login_with_google_profile(
                    google_email=info["email"],
                    display_name=req.display_name.strip() or info["name"],
                    google_sub=info.get("sub", ""),
                    provider_mode="google_oauth_access_token",
                    username=req.username,
                    avatar_url=req.avatar_url or info.get("picture", ""),
                    google_access_token=req.access_token,
                )
                return {"ok": True, **res}
            except Exception:
                if not req.google_email.strip():
                    raise

        # Local Mac Google auto-discovery / Antigravity Google session bridge
        if is_public_mode():
            raise HTTPException(
                status_code=403,
                detail="公网模式已禁用免验本机 Google 自动登录，请使用账号密码登录或配置真实 Google OAuth。",
            )
        res = login_with_google_profile(
            google_email=req.google_email,
            display_name=req.display_name,
            provider_mode=req.provider_mode or "local_google_auto",
            role_if_new=req.role_if_new,
            username=req.username,
            avatar_url=req.avatar_url,
            google_access_token=req.access_token,
        )
        return {"ok": True, **res}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/switch-role")
@app.post("/api/auth/quick-switch")
@app.post("/api/auth/switch-demo-role")
async def api_auth_switch_role(request: Request, req: SwitchRoleRequest):
    acting = _current_user_from_request(request)
    if is_public_mode() and req.role == "admin" and (not acting or acting.get("role") != "admin"):
        raise HTTPException(
            status_code=403,
            detail="公网模式禁止访客一键切换至管理员角色，请使用管理员账号密码登录。",
        )
    try:
        res = switch_or_provision_role_account(target_role=req.role, acting_user=acting)
        return {"ok": True, **res}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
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
@app.put("/api/auth/profile")
async def api_auth_update_profile(request: Request, req: UpdateProfileRequest):
    user = _current_user_from_request(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录后再编辑账号信息")
    try:
        updated = update_user_profile(
            user_id=user["id"],
            username=req.username,
            display_name=req.display_name,
            google_email=req.google_email,
            avatar_url=req.avatar_url,
            avatar_color=req.avatar_color,
            bio=req.bio,
            google_access_token=req.google_access_token,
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
    if is_public_mode():
        if not user or user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="公网模式下仅管理员可配置 Google OAuth Client ID")
    elif user and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可配置 Google OAuth Client ID")
    return {"ok": True, "google_oauth": configure_google_oauth_client_id(req.client_id)}


# ---------- Module 0: Admin-Gated Knowledge Hub & Pluggable API Settings ----------

@app.get("/api/knowledge/index")
async def api_knowledge_index(request: Request):
    _require_admin_knowledge(request, write=False)
    return await asyncio.to_thread(build_knowledge_index)


@app.get("/api/knowledge/doc")
async def api_knowledge_doc(request: Request, path: str = Query(...)):
    user = _require_admin_knowledge(request, write=False)
    try:
        return await asyncio.to_thread(read_knowledge_doc, path, 30000, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/knowledge/skills")
async def api_knowledge_create_skill(request: Request, req: CreateSkillRequest):
    user = _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(
            create_custom_skill, req.skill_id, req.name, req.description, req.content, user
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/knowledge/invoke-skill")
async def api_knowledge_invoke_skill(request: Request, req: InvokeSkillRequest):
    user = _require_admin_knowledge(request, write=True)
    try:
        return await invoke_thinking_skill(
            skill_id=req.skill_id,
            input_text=req.input_text,
            extra_instructions=req.extra_instructions,
            provider_override=req.provider_override,
            model_override=req.model_override,
            acting_user=user,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/knowledge/docs")
async def api_knowledge_create_doc(request: Request, req: CreateKnowledgeDocRequest):
    user = _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(
            create_custom_knowledge_doc, req.title, req.content, req.filename, user
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/knowledge/doc")
async def api_knowledge_update_doc(request: Request, req: UpdateKnowledgeDocRequest):
    user = _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(update_knowledge_doc, req.path, req.content, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/knowledge/doc")
async def api_knowledge_delete_doc(request: Request, path: str = Query(...)):
    user = _require_admin_knowledge(request, write=True)
    try:
        return await asyncio.to_thread(delete_custom_knowledge_doc, path, user)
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
async def api_put_settings(request: Request, payload: dict[str, Any]):
    if is_public_mode():
        user = _current_user_from_request(request)
        if not user or user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="公网模式下仅管理员可修改全局服务配置；访客请在顶部「自带 Gemini Key (BYOK)」填入个人密钥。",
            )
    try:
        saved = save_settings(payload)
        watcher.ensure_watch(get_desktop_helper_root())
        srv = saved.get("server") or {}
        if not is_public_mode():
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


def _get_quick_uploads_dir() -> Path:
    env_val = os.environ.get("ZXX_QUICK_UPLOADS_DIR", "").strip()
    return Path(env_val) if env_val else QUICK_STUDIO_UPLOADS_DIR


@app.get("/api/files/image")
async def serve_local_image(path: str = Query(...)):
    target = Path(path).resolve()
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    extra_img_roots = (
        workspace_scanner.SCRIPTS_PROJECTS_ROOT.resolve(),
        _get_quick_uploads_dir().resolve(),
        STATE_HOME_DIR.resolve(),
    )
    if not is_path_in_allowed_roots(target, extra_roots=extra_img_roots):
        raise HTTPException(status_code=403, detail="仅允许访问工作区内的图片")
    if target.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"):
        raise HTTPException(status_code=400, detail="不支持的图片格式")
    return FileResponse(str(target))


@app.get("/api/files/audio")
async def serve_local_audio(path: str = Query(...)):
    target = Path(path).resolve()
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="音频文件不存在")
    extra_audio_roots = (
        workspace_scanner.SCRIPTS_PROJECTS_ROOT.resolve(),
        _get_quick_uploads_dir().resolve(),
        STATE_HOME_DIR.resolve(),
    )
    if not is_path_in_allowed_roots(target, extra_roots=extra_audio_roots):
        raise HTTPException(status_code=403, detail="仅允许访问工作区内的音频文件")
    ext = target.suffix.lower()
    mime_map = {
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",
        ".m4a": "audio/mp4",
    }
    if ext not in mime_map:
        raise HTTPException(status_code=400, detail="不支持的音频格式")
    return FileResponse(str(target), media_type=mime_map[ext], filename=target.name)


@app.get("/api/tts/status")
async def api_tts_status():
    return get_tts_status()


def _resolve_or_ensure_quick_project(project_id: str) -> Path:
    pid = (project_id or "").strip()
    if pid in ("_quick", "default", "quick_studio"):
        try:
            return resolve_project_dir("Quick_Studio_Workspace")
        except Exception:
            created = create_project(name="Quick_Studio_Workspace", use_desktop_helper=False)
            return Path(created["root_dir"])
    return resolve_project_dir(pid)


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


# ---------- File Direct Import (Upload) & Multi-Format Export (.txt / .md / .docx / .pdf / .zip) ----------

@app.post("/api/quick-studio/parse-script")
async def api_quick_parse_script(file: UploadFile = File(...)):
    raw = await file.read()
    fname = file.filename or "script.txt"
    ext_fn = getattr(llm_provider_service, "extract_multimodal_script_text", None)
    try:
        if callable(ext_fn):
            res = await asyncio.to_thread(ext_fn, fname, raw)
            return {"ok": True, "filename": fname, **res}
        # Fallback for .txt / .md / .docx
        suffix = Path(fname).suffix.lower()
        if suffix == ".docx":
            import docx, io as _io
            doc = docx.Document(_io.BytesIO(raw))
            txt = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        else:
            txt = raw.decode("utf-8", errors="replace")
        return {"ok": True, "filename": fname, "text": txt, "format": suffix.lstrip(".") or "txt", "char_count": len(txt)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/quick-studio/upload-assets")
async def api_quick_upload_assets(
    files: list[UploadFile] = File(...),
    category: str = Form("scenes"),
    project_id: str = Form(""),
    asset_name: str = Form(""),
):
    uploaded_items: list[dict[str, Any]] = []
    meta_fn = getattr(llm_provider_service, "inspect_asset_image_metadata", None)
    pdir: Path | None = None
    if project_id.strip():
        try:
            pdir = _resolve_or_ensure_quick_project(project_id.strip())
        except Exception:
            pdir = None

    for idx, f in enumerate(files):
        raw = await f.read()
        fname = f.filename or f"asset_{idx + 1}.png"
        label = asset_name.strip() if (asset_name.strip() and len(files) == 1) else Path(fname).stem
        try:
            if pdir is not None:
                rec = await asyncio.to_thread(
                    import_uploaded_asset_image,
                    pdir,
                    fname,
                    raw,
                    category,
                    label,
                    "",
                )
                saved_path = Path(rec["path"])
            else:
                target_dir = _get_quick_uploads_dir() / (category or "scenes")
                target_dir.mkdir(parents=True, exist_ok=True)
                safe_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", fname)
                saved_path = target_dir / f"{secrets.token_hex(4)}_{safe_name}"
                saved_path.write_bytes(raw)
                rec = {
                    "ok": True,
                    "filename": saved_path.name,
                    "asset_name": label,
                    "category": category,
                    "path": str(saved_path.resolve()),
                }

            if callable(meta_fn):
                try:
                    meta = await asyncio.to_thread(meta_fn, saved_path, category, label)
                    rec = {**meta, **rec}
                except Exception:
                    pass
            rec["preview_url"] = f"/api/files/image?path={quote(str(saved_path.resolve()))}"
            uploaded_items.append(rec)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    return {"ok": True, "count": len(uploaded_items), "assets": uploaded_items}


@app.post("/api/projects/{project_id}/upload/script")
async def api_upload_script(
    project_id: str,
    file: UploadFile = File(...),
    auto_parse: bool = Form(True),
    max_words: int = Form(DEFAULT_COST_CONTROL_MAX_WORDS),
):
    try:
        pdir = _resolve_or_ensure_quick_project(project_id)
        raw = await file.read()
        fname = file.filename or "script.md"
        ext_fn = getattr(llm_provider_service, "extract_multimodal_script_text", None)
        if Path(fname).suffix.lower() == ".pdf" and callable(ext_fn):
            extracted = await asyncio.to_thread(ext_fn, fname, raw)
            raw = (extracted.get("text") or "").encode("utf-8")
            fname = f"{Path(fname).stem}.md"
        res = await asyncio.to_thread(
            import_uploaded_script,
            pdir,
            fname,
            raw,
            auto_parse,
            max_words,
        )
        await ws_manager.broadcast({"type": "script_uploaded", "project_id": pdir.name, "script_path": res["script_path"]})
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
        pdir = _resolve_or_ensure_quick_project(project_id)
        raw = await file.read()
        fname = file.filename or "image.png"
        res = await asyncio.to_thread(
            import_uploaded_asset_image,
            pdir,
            fname,
            raw,
            category,
            asset_name,
            as_candidate_for_key,
        )
        meta_fn = getattr(llm_provider_service, "inspect_asset_image_metadata", None)
        if callable(meta_fn) and res.get("path"):
            try:
                meta = await asyncio.to_thread(meta_fn, res["path"], category, asset_name or Path(fname).stem)
                res = {**meta, **res}
            except Exception:
                pass
        if res.get("path"):
            res["preview_url"] = f"/api/files/image?path={quote(str(res['path']))}"
        await ws_manager.broadcast({"type": "assets_downloaded", "project_id": pdir.name, "uploaded": res["filename"]})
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


@app.get("/api/projects/{project_id}/tts/voice-cast")
async def api_get_project_voice_cast(project_id: str):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"ok": True, "voice_map": load_project_voice_cast(pdir), "tts_status": get_tts_status()}


@app.put("/api/projects/{project_id}/tts/voice-cast")
async def api_save_project_voice_cast(project_id: str, req: SaveVoiceCastRequest):
    try:
        pdir = resolve_project_dir(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    saved = save_project_voice_cast(pdir, req.voice_map)
    return {"ok": True, "voice_map": saved}


@app.get("/api/projects/{project_id}/segments/{seg_id}/table-read")
async def api_get_segment_table_read(project_id: str, seg_id: str):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_text = Path(seg["path"]).read_text(encoding="utf-8")
    return await asyncio.to_thread(get_segment_table_read_info, pdir, seg["segment_id"], prompt_text)


@app.post("/api/projects/{project_id}/segments/{seg_id}/table-read")
async def api_generate_segment_table_read(
    project_id: str,
    seg_id: str,
    req: TableReadGenerateRequest,
):
    try:
        pdir = resolve_project_dir(project_id)
        seg = _find_segment(pdir, seg_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    prompt_text = Path(seg["path"]).read_text(encoding="utf-8")
    try:
        res = await asyncio.to_thread(
            synthesize_table_read,
            pdir,
            seg["segment_id"],
            prompt_text,
            model=req.model,
            voice_map=req.voice_map,
            style_overrides=req.style_overrides,
            pause_ms=req.pause_ms,
            target_duration_seconds=req.target_duration_seconds,
            save_voice_cast=req.save_voice_cast,
        )
        await ws_manager.broadcast({
            "type": "table_read_generated",
            "project_id": project_id,
            "segment_id": seg["segment_id"],
            "duration_seconds": res["record"]["duration_seconds"],
            "budget_status": res["record"]["budget"]["status"],
        })
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Gemini 3.8 TTS 生成失败: {exc}")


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


def _normalize_quick_studio_response(res: dict[str, Any]) -> dict[str, Any]:
    """Ensure both `reasoning_trace` and `reasoning_chain` aliases are populated for UI compatibility."""
    trace = res.get("reasoning_trace") or res.get("reasoning_chain") or ""
    res.setdefault("reasoning_trace", trace)
    res.setdefault("reasoning_chain", trace)
    return res


def _merge_request_links(pdir: Path, req: QuickStudioRunRequest) -> list[dict[str, Any]]:
    links = _load_links_with_excerpts(pdir) if req.include_project_links else []
    seen_urls = {str(it.get("url") or "").strip() for it in links if it.get("url")}
    for extra in (req.link_docs or []) + (req.reference_links or []):
        if isinstance(extra, dict):
            u = str(extra.get("url") or "").strip()
            if u and u in seen_urls:
                continue
            if u:
                seen_urls.add(u)
            links.append(extra)
        elif isinstance(extra, str) and extra.strip():
            u = extra.strip()
            if u not in seen_urls:
                seen_urls.add(u)
                links.append({"url": u})
    return links


@app.post("/api/projects/{project_id}/quick-studio/run")
async def api_quick_studio_run(project_id: str, request: Request, req: QuickStudioRunRequest):
    try:
        pdir = _resolve_or_ensure_quick_project(project_id)
        user = _current_user_from_request(request)
        g_tok = req.google_access_token.strip() or (get_user_google_access_token(user["id"]) if user else "")
        links = _merge_request_links(pdir, req)
        res = await _call_compat(
            llm_provider_service.quick_studio_generate_and_review,
            project_dir=pdir,
            script_text=req.script_text,
            segment_id=req.segment_id,
            output_mode=req.output_mode,
            extra_instructions=req.extra_instructions,
            custom_system_prompt=req.custom_system_prompt,
            freedom_level=req.freedom_level,
            asset_images=req.asset_images,
            link_docs=links,
            provider_override=req.provider_override,
            model_override=req.model_override,
            google_access_token=g_tok,
            custom_api_config=req.custom_api_config,
            auto_review=req.auto_review,
            auto_repair=req.auto_repair,
        )
        res = _normalize_quick_studio_response(res)
        await ws_manager.broadcast({"type": "segment_generated", "project_id": pdir.name, "run_id": res.get("run_id")})
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/stream/quick-studio/run")
async def api_stream_quick_studio_run(project_id: str, request: Request, req: QuickStudioRunRequest):
    try:
        pdir = _resolve_or_ensure_quick_project(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    user = _current_user_from_request(request)
    g_tok = req.google_access_token.strip() or (get_user_google_access_token(user["id"]) if user else "")

    async def _sse_gen():
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _on_ev(ev: dict[str, Any]) -> None:
            await q.put(ev)
            await ws_manager.broadcast({"type": "llm_stream", "kind": "quick_studio", "project_id": pdir.name, **ev})

        async def _runner() -> None:
            try:
                links = _merge_request_links(pdir, req)
                res = await _call_compat(
                    llm_provider_service.quick_studio_generate_and_review,
                    project_dir=pdir,
                    script_text=req.script_text,
                    segment_id=req.segment_id,
                    output_mode=req.output_mode,
                    extra_instructions=req.extra_instructions,
                    custom_system_prompt=req.custom_system_prompt,
                    freedom_level=req.freedom_level,
                    asset_images=req.asset_images,
                    link_docs=links,
                    provider_override=req.provider_override,
                    model_override=req.model_override,
                    google_access_token=g_tok,
                    custom_api_config=req.custom_api_config,
                    auto_review=req.auto_review,
                    auto_repair=req.auto_repair,
                    on_event=_on_ev,
                )
                res = _normalize_quick_studio_response(res)
                await q.put({"event": "complete", "result": res})
                await ws_manager.broadcast({"type": "segment_generated", "project_id": pdir.name, "run_id": res.get("run_id")})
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


@app.post("/api/projects/{project_id}/quick-studio/apply-review")
async def api_quick_studio_apply_review(project_id: str, request: Request, req: ApplyReviewSuggestionsRequest):
    try:
        pdir = _resolve_or_ensure_quick_project(project_id)
        user = _current_user_from_request(request)
        g_tok = req.google_access_token.strip() or (get_user_google_access_token(user["id"]) if user else "")
        suggestions = list(req.suggestions or [])
        if not suggestions and isinstance(req.review, dict):
            suggestions = list(req.review.get("suggestions") or req.review.get("findings") or [])

        apply_fn = getattr(llm_provider_service, "apply_review_suggestions", None)
        if callable(apply_fn):
            res = await _call_compat(
                apply_fn,
                project_dir=pdir,
                prompt_text=req.prompt_text,
                suggestions=suggestions,
                output_mode=req.output_mode,
                script_text=req.script_text,
                extra_instructions=req.extra_instructions,
                asset_images=req.asset_images,
                provider_override=req.provider_override,
                model_override=req.model_override,
                google_access_token=g_tok,
                custom_api_config=req.custom_api_config,
            )
            return _normalize_quick_studio_response(res)

        # Fallback polish via quick_studio_generate_and_review
        advice_txt = "\n".join(
            f"- [{s.get('target') or s.get('shot') or '全局'}] {s.get('suggestion') or s.get('fix') or s.get('issue', '')}"
            for s in suggestions
        )
        res = await _call_compat(
            llm_provider_service.quick_studio_generate_and_review,
            project_dir=pdir,
            script_text=req.script_text or req.prompt_text,
            output_mode=req.output_mode,
            extra_instructions=f"请基于原提示词采纳以下复查建议进行精修润色：\n{advice_txt}\n{req.extra_instructions}",
            asset_images=req.asset_images,
            provider_override=req.provider_override,
            model_override=req.model_override,
            auto_review=True,
            auto_repair=True,
        )
        return _normalize_quick_studio_response(res)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/stream/quick-studio/apply-review")
async def api_stream_quick_studio_apply_review(project_id: str, request: Request, req: ApplyReviewSuggestionsRequest):
    try:
        pdir = _resolve_or_ensure_quick_project(project_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    user = _current_user_from_request(request)
    g_tok = req.google_access_token.strip() or (get_user_google_access_token(user["id"]) if user else "")
    suggestions = list(req.suggestions or [])
    if not suggestions and isinstance(req.review, dict):
        suggestions = list(req.review.get("suggestions") or req.review.get("findings") or [])

    async def _sse_gen():
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _on_ev(ev: dict[str, Any]) -> None:
            await q.put(ev)

        async def _runner() -> None:
            try:
                apply_fn = getattr(llm_provider_service, "apply_review_suggestions", None)
                if callable(apply_fn):
                    res = await _call_compat(
                        apply_fn,
                        project_dir=pdir,
                        prompt_text=req.prompt_text,
                        suggestions=suggestions,
                        output_mode=req.output_mode,
                        script_text=req.script_text,
                        extra_instructions=req.extra_instructions,
                        asset_images=req.asset_images,
                        provider_override=req.provider_override,
                        model_override=req.model_override,
                        google_access_token=g_tok,
                        custom_api_config=req.custom_api_config,
                        on_event=_on_ev,
                    )
                    res = _normalize_quick_studio_response(res)
                else:
                    res = {"ok": False, "message": "apply_review_suggestions unavailable"}
                await q.put({"event": "complete", "result": res})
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


# ---------- Module 7: Universal API Hub (chat|video|image|audio|custom), Async Task Polling, Hosted Browser, Extension & Xiaoice/Skill Automation ----------

SUPPORTED_API_KINDS = [
    {"id": "chat", "label": "对话 / 推理大模型 (Chat / LLM)", "paid_default": False},
    {"id": "video", "label": "视频生成 (Seedance / Kling / Runway / Higgsfield)", "paid_default": True},
    {"id": "image", "label": "图像生成 (Gemini Imagen / Liblib / MJ / SD WebUI)", "paid_default": True},
    {"id": "audio", "label": "配音 / 音效 (TTS / Audio)", "paid_default": True},
    {"id": "custom", "label": "自定义网站或第三方接口 (Custom HTTP / Webhook)", "paid_default": False},
]


def _scan_installed_reference_skills() -> list[dict[str, Any]]:
    """List installed local skills (01/10/11/12 Xiaoice & director skills) importable into Skill Builder."""
    svc_fn = (
        getattr(skill_automation_service, "list_installed_reference_skills", None)
        or getattr(skill_automation_service, "list_reference_skills", None)
    )
    if callable(svc_fn):
        res = svc_fn()
        if isinstance(res, list):
            return res

    out: list[dict[str, Any]] = []
    priority_ids = {
        "10-小冰视频批量执行": 0,
        "11-小冰自动制作执行": 1,
        "12-小冰极速视频自动化": 2,
        "01-短剧全流程制作总控": 3,
        "02-七栏短剧导演-项目版": 4,
    }
    for root, group in ((SKILLS_ROOT, "zxx-codex-migration"), (GLOBAL_SKILLS_ROOT, "global-skills")):
        if not root or not root.exists():
            continue
        for child in sorted(root.iterdir()):
            skill_md = child / "SKILL.md"
            if (child.is_dir() or child.is_symlink()) and skill_md.exists():
                try:
                    txt = skill_md.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                first_desc = ""
                for ln in txt.splitlines():
                    s = ln.strip()
                    if s.startswith("description:"):
                        first_desc = s.split(":", 1)[1].strip().strip("\"'")
                        break
                out.append({
                    "id": child.name,
                    "name": child.name,
                    "description": first_desc or txt[:160].replace("\n", " "),
                    "source_group": group,
                    "path": str(skill_md),
                    "char_count": len(txt),
                    "is_xiaoice_workflow": "小冰" in child.name or child.name.startswith(("01-", "10-", "11-", "12-")),
                    "preview": txt[:600],
                })
    out.sort(key=lambda s: (priority_ids.get(s["id"], 99), s["id"]))
    return out


def _read_installed_reference_skill_md(skill_id: str) -> dict[str, Any]:
    target_id = (skill_id or "").strip()
    svc_fn = getattr(skill_automation_service, "get_installed_reference_skill", None)
    if callable(svc_fn):
        return svc_fn(target_id)
    for item in _scan_installed_reference_skills():
        if item["id"] == target_id or item["name"] == target_id:
            p = Path(item["path"])
            full_md = p.read_text(encoding="utf-8", errors="ignore")
            return {**item, "skill_markdown": full_md, "skill_md": full_md}
    raise FileNotFoundError(f"未找到已安装的参考 Skill: {target_id}")


@app.get("/api/platforms")
async def api_list_platforms(api_kind: str = Query("")):
    plats = list_platforms(masked=True)
    if api_kind.strip():
        plats = [
            p for p in plats
            if (p.get("api_kind") or p.get("category") or "").lower().startswith(api_kind.strip().lower())
        ]
    templates = await _call_compat(list_platform_templates, api_kind=api_kind)
    return {
        "platforms": plats,
        "templates": templates,
        "api_kinds": SUPPORTED_API_KINDS,
        "extension_bridge": get_extension_bridge_status(),
    }


@app.get("/api/platforms/templates")
async def api_list_platform_templates(api_kind: str = Query("")):
    templates = await _call_compat(list_platform_templates, api_kind=api_kind)
    return {"templates": templates, "api_kinds": SUPPORTED_API_KINDS}


@app.post("/api/platforms")
async def api_upsert_platform(payload: dict[str, Any]):
    try:
        return {"ok": True, "platform": upsert_platform(payload)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/test")
async def api_test_platform_inline(req: PlatformTestApiRequest):
    try:
        confirmed = bool(req.confirm or req.confirm_paid)
        return await _call_compat(
            test_platform_api,
            platform_id=req.platform_id,
            api_kind=req.api_kind,
            inline_config=req.inline_config,
            prompt=req.prompt,
            images=req.images,
            script=req.script,
            variables=req.variables,
            dry_run=req.dry_run,
            confirm=confirmed,
            confirm_paid=confirmed,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/test")
async def api_test_platform_by_id(platform_id: str, req: PlatformTestApiRequest | None = None):
    body = req or PlatformTestApiRequest()
    try:
        confirmed = bool(body.confirm or body.confirm_paid)
        return await _call_compat(
            test_platform_api,
            platform_id=platform_id,
            api_kind=body.api_kind,
            inline_config=body.inline_config,
            prompt=body.prompt,
            images=body.images,
            script=body.script,
            variables=body.variables,
            dry_run=body.dry_run,
            confirm=confirmed,
            confirm_paid=confirmed,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/platforms/tasks")
async def api_list_platform_async_tasks(platform_id: str = Query("")):
    list_fn = getattr(platform_hub_service, "list_platform_async_tasks", None)
    tasks = list_fn(platform_id=platform_id) if callable(list_fn) else []
    return {"tasks": tasks}


@app.post("/api/platforms/poll-task")
async def api_poll_platform_task_inline(req: PlatformPollTaskRequest):
    return await _handle_poll_platform_task(req.platform_id, req)


@app.post("/api/platforms/{platform_id}/poll-task")
async def api_poll_platform_task(platform_id: str, req: PlatformPollTaskRequest):
    return await _handle_poll_platform_task(platform_id, req)


@app.get("/api/platforms/{platform_id}/tasks/{task_id}")
async def api_get_platform_task_status(platform_id: str, task_id: str, status_url: str = Query("")):
    return await _handle_poll_platform_task(
        platform_id,
        PlatformPollTaskRequest(platform_id=platform_id, task_id=task_id, status_url=status_url),
    )


async def _handle_poll_platform_task(platform_id: str, req: PlatformPollTaskRequest) -> dict[str, Any]:
    poll_fn = (
        getattr(platform_hub_service, "poll_platform_async_task", None)
        or getattr(platform_hub_service, "poll_platform_task", None)
        or getattr(platform_hub_service, "check_platform_task_status", None)
    )
    try:
        if callable(poll_fn):
            return await _call_compat(
                poll_fn,
                platform_id=platform_id,
                task_id=req.task_id,
                status_url=req.status_url,
                inline_config=req.inline_config,
            )

        # Built-in fallback async task poller using status_path / status_url
        import httpx as _httpx

        cfg = dict(req.inline_config or {})
        if platform_id and not cfg:
            cfg = platform_hub_service.get_platform_raw(platform_id)
        raw_status = (req.status_url or cfg.get("status_endpoint") or cfg.get("status_path") or "").strip()
        if not raw_status:
            base_ep = (cfg.get("api_endpoint") or "").rstrip("/")
            raw_status = f"{base_ep}/{req.task_id}" if base_ep else ""
        if "{{task_id}}" in raw_status:
            raw_status = raw_status.replace("{{task_id}}", req.task_id)
        if not raw_status.startswith(("http://", "https://")):
            raise ValueError("未配置有效的异步任务查询地址 (status_url / status_path)")

        headers: dict[str, str] = dict(cfg.get("headers") or {})
        api_key = str(cfg.get("api_key") or "").strip()
        if api_key and "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {api_key}"

        async with _httpx.AsyncClient(timeout=12.0) as hc:
            resp = await hc.get(raw_status, headers=headers)
            try:
                data = resp.json()
            except Exception:
                data = {"raw_text": resp.text[:2000]}

        result_url = ""
        state = "processing"
        if isinstance(data, dict):
            state = str(data.get("status") or data.get("state") or data.get("task_status") or state)
            result_url = str(
                data.get("result_url")
                or data.get("video_url")
                or data.get("image_url")
                or data.get("output_url")
                or ""
            )
        return {
            "ok": 200 <= resp.status_code < 300,
            "platform_id": platform_id,
            "task_id": req.task_id,
            "status_code": resp.status_code,
            "task_status": state,
            "result_url": result_url,
            "response_json": data,
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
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
async def api_open_platform_browser(platform_id: str, req: PlatformOpenBrowserRequest | None = None):
    try:
        bg = bool(req.background) if req else False
        return await open_platform_in_managed_chrome(platform_id, background=bg)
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


@app.post("/api/platforms/{platform_id}/stage-images")
async def api_stage_platform_images(platform_id: str, req: PlatformStageImagesRequest):
    try:
        return await stage_platform_browser_images(platform_id, req.image_paths)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/fill-browser")
async def api_fill_platform_browser(platform_id: str, req: PlatformFillRequest):
    try:
        return await fill_platform_browser_prompt(
            platform_id,
            req.prompt,
            images=req.images or None,
            confirm_submit=req.confirm_submit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/platforms/{platform_id}/invoke-api")
async def api_invoke_platform_api(platform_id: str, req: PlatformInvokeApiRequest):
    try:
        confirmed = bool(req.confirm or req.confirm_paid or req.confirm_submit)
        return await _call_compat(
            invoke_platform_api,
            platform_id=platform_id,
            api_kind=req.api_kind,
            prompt=req.prompt,
            model_override=req.model_override,
            variables=req.variables,
            images=req.images or None,
            script=req.script,
            dry_run=req.dry_run,
            confirm=confirmed,
            confirm_paid=confirmed,
            confirm_submit=confirmed,
            wait_for_completion=req.wait_for_completion,
            poll_interval_seconds=req.poll_interval_seconds,
            max_polls=req.max_polls,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Xiaoice 01/10/11/12 Standard Batch Workflow (Compile -> Same-Drama Tab Reuse -> Dedup Claim -> Draft Fill -> WFId Reconcile) ----------

@app.get("/api/xiaoice/workflow/overview")
async def api_xiaoice_workflow_overview(project_id: str = Query("")):
    ov_fn = getattr(skill_automation_service, "get_xiaoice_workflow_overview", None) or getattr(batch_compiler_service, "get_xiaoice_workflow_overview", None)
    if callable(ov_fn):
        return await _call_compat(ov_fn, project_id=project_id)

    auth = await check_xiaoice_auth()
    tab_info = await inspect_xiaoice_video_tab()
    novel_id = ""
    compiled_segments: list[str] = []
    if project_id.strip():
        try:
            pdir = resolve_project_dir(project_id.strip())
            st = _load_or_init_state(pdir)
            novel_id = st.get("novel_id", "")
            comp_dir = pdir / "_workflow" / "compiled"
            if comp_dir.is_dir():
                compiled_segments = sorted(p.stem for p in comp_dir.glob("*.json"))
        except Exception:
            pass
    return {
        "ok": True,
        "xiaoice_auth": auth,
        "tab_inspect": tab_info,
        "novel_id": novel_id,
        "compiled_segments": compiled_segments,
        "recent_ledger_events": list_ledger_events(ip=novel_id or None, limit=25),
        "installed_xiaoice_skills": [s for s in _scan_installed_reference_skills() if s.get("is_xiaoice_workflow")],
        "draft_only_safety_lock": True,
    }


@app.post("/api/xiaoice/workflow/compile-batch")
@app.post("/api/projects/{project_id}/xiaoice/compile-batch")
async def api_xiaoice_compile_batch(req: XiaoiceBatchCompileRequest, project_id: str = ""):
    target_pid = (project_id or req.project_id or "").strip()
    if not target_pid:
        raise HTTPException(status_code=400, detail="请指定剧目 project_id")
    try:
        pdir = resolve_project_dir(target_pid)
        state = _load_or_init_state(pdir)
        novel_id = (req.novel_id or state.get("novel_id") or pdir.name).strip()

        batch_fn = getattr(batch_compiler_service, "compile_xiaoice_batch", None) or getattr(skill_automation_service, "compile_xiaoice_batch", None)
        if callable(batch_fn):
            return await _call_compat(
                batch_fn,
                project_dir=pdir,
                project_id=target_pid,
                segment_ids=req.segment_ids,
                episode=req.episode,
                novel_id=novel_id,
            )

        all_segs = discover_segments(pdir)
        wanted = {s.upper() for s in req.segment_ids} if req.segment_ids else set()
        ep_filter = req.episode.strip().upper()
        chosen = [
            s for s in all_segs
            if (not wanted or s["segment_id"].upper() in wanted)
            and (not ep_filter or s["segment_id"].upper().startswith(ep_filter))
        ]
        compiled_items: list[dict[str, Any]] = []
        for seg in chosen:
            comp = compile_existing_dryrun_or_segment(
                project_dir=pdir,
                segment_id=seg["segment_id"],
                prompt_path=Path(seg["path"]),
                novel_id=novel_id,
            )
            compiled_items.append({
                "segment_id": seg["segment_id"],
                "compiled": comp,
            })
        return {
            "ok": True,
            "project_id": target_pid,
            "novel_id": novel_id,
            "count": len(compiled_items),
            "items": compiled_items,
            "draft_only_default": True,
        }
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/xiaoice/workflow/execute-batch")
@app.post("/api/xiaoice/workflow/claim-and-fill")
async def api_xiaoice_execute_batch(req: XiaoiceBatchExecuteRequest):
    exec_fn = (
        getattr(skill_automation_service, "execute_xiaoice_batch_workflow", None)
        or getattr(batch_compiler_service, "execute_xiaoice_batch_workflow", None)
    )
    if callable(exec_fn):
        try:
            return await _call_compat(
                exec_fn,
                project_id=req.project_id,
                segment_ids=req.segment_ids,
                items=req.items,
                ip=req.ip,
                reuse_same_tab=req.reuse_same_tab,
                dry_run=req.dry_run,
                confirm_submit=req.confirm_submit,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Built-in safe executor: per-item ledger dedup check -> reuse same Xiaoice tab -> draft-only fill (never submits paid task!)
    results: list[dict[str, Any]] = []
    ip_name = (req.ip or req.project_id or "ZXX_Drama").strip()
    work_items = list(req.items or [])
    if not work_items and req.project_id and req.segment_ids:
        pdir = resolve_project_dir(req.project_id)
        state = _load_or_init_state(pdir)
        ip_name = (req.ip or state.get("novel_id") or pdir.name).strip()
        for sid in req.segment_ids:
            seg = _find_segment(pdir, sid)
            comp = compile_existing_dryrun_or_segment(pdir, seg["segment_id"], Path(seg["path"]), novel_id=ip_name)
            work_items.append({"segment_id": seg["segment_id"], "payload": comp.get("payload") or comp})

    for idx, item in enumerate(work_items):
        sid = str(item.get("segment_id") or f"EP01-S{idx + 1:02d}")
        m = re.match(r"^EP(\d+)-S(\d+)$", sid.upper())
        ep_num, seg_num = (int(m.group(1)), int(m.group(2))) if m else (1, idx + 1)
        dedup_info: dict[str, Any] = {"duplicate": False}
        try:
            chk = run_ledger_cmd("check", ip=ip_name, kind="video", episode=ep_num, segment=seg_num)
            dedup_info = chk if isinstance(chk, dict) else {"raw": chk}
        except Exception:
            pass

        if req.dry_run:
            results.append({
                "segment_id": sid,
                "status": "dry_run_ready",
                "reuse_same_tab": req.reuse_same_tab,
                "draft_only": True,
                "submitted_paid": False,
                "ledger_check": dedup_info,
                "payload_preview": item.get("payload") or item,
            })
        else:
            fill_res = await fill_xiaoice_draft_only(item.get("payload") or item)
            results.append({
                "segment_id": sid,
                "status": "draft_filled",
                "reuse_same_tab": req.reuse_same_tab,
                "draft_only": True,
                "submitted_paid": False,
                "ledger_check": dedup_info,
                "fill_result": fill_res,
            })

    return {
        "ok": True,
        "ip": ip_name,
        "dry_run": req.dry_run,
        "draft_only_enforced": not req.confirm_submit,
        "count": len(results),
        "results": results,
    }


@app.post("/api/xiaoice/workflow/reconcile")
@app.post("/api/ledger/reconcile")
async def api_xiaoice_reconcile_ledger(req: XiaoiceReconcileRequest):
    rec_fn = (
        getattr(batch_compiler_service, "reconcile_xiaoice_ledger", None)
        or getattr(skill_automation_service, "reconcile_xiaoice_ledger", None)
    )
    if callable(rec_fn):
        try:
            return await _call_compat(
                rec_fn,
                ip=req.ip,
                episode=req.episode,
                segment=req.segment,
                kind=req.kind,
                wfid=req.wfid,
                status=req.status,
                note=req.note,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    try:
        chk = run_ledger_cmd("check", ip=req.ip, kind=req.kind, episode=req.episode, segment=req.segment)
    except Exception as exc:
        chk = {"note": str(exc)}
    return {
        "ok": True,
        "ip": req.ip,
        "episode": req.episode,
        "segment": req.segment,
        "wfid": req.wfid,
        "status": req.status,
        "ledger": chk,
    }


@app.get("/api/browser/hosted-status")
async def api_hosted_browser_status():
    return await get_hosted_browser_overview()


@app.post("/api/browser/open-url")
async def api_hosted_open_url(req: HostedOpenUrlRequest):
    try:
        return await open_hosted_tab(req.url, background=req.background)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/bridge/extension/status")
async def api_extension_bridge_status():
    return get_extension_bridge_status()


@app.get("/api/bridge/extension/guide")
async def api_extension_bridge_guide():
    return get_chrome_extension_guide()


@app.get("/api/bridge/extension/download-zip")
async def api_extension_bridge_download_zip():
    filename, zip_bytes = await asyncio.to_thread(export_chrome_extension_zip)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(content=zip_bytes, media_type="application/zip", headers=headers)


@app.post("/api/bridge/extension/heartbeat")
async def api_extension_bridge_heartbeat(req: ExtensionHeartbeatRequest):
    return record_extension_heartbeat(
        tab_info=req.tab,
        version=req.version,
        tabs=req.tabs,
        receipts=req.receipts,
    )


@app.post("/api/bridge/extension/push-prompt")
async def api_extension_bridge_push_prompt(req: ExtensionPushPromptRequest):
    return queue_extension_command(
        "fill_prompt",
        {"prompt": req.prompt, "platform_id": req.platform_id, "images": req.images},
    )


@app.get("/api/automation/installed-skills")
@app.get("/api/automation/reference-skills")
async def api_list_installed_reference_skills():
    skills = await asyncio.to_thread(_scan_installed_reference_skills)
    return {"skills": skills, "count": len(skills)}


@app.get("/api/automation/installed-skills/{skill_id}")
async def api_get_installed_reference_skill(skill_id: str):
    try:
        return await asyncio.to_thread(_read_installed_reference_skill_md, skill_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/automation/templates")
async def api_list_automation_templates():
    return {
        "templates": list_skill_preset_templates(),
        "installed_skills": await asyncio.to_thread(_scan_installed_reference_skills),
    }


@app.get("/api/automation/recipes")
async def api_list_automation_recipes():
    recipes = list_automation_recipes()
    for r in recipes:
        if "skill_markdown" in r and "skill_md" not in r:
            r["skill_md"] = r["skill_markdown"]
    return {"recipes": recipes}


@app.post("/api/automation/recipes")
async def api_save_automation_recipe(payload: dict[str, Any]):
    try:
        if "skill_md" in payload and "skill_markdown" not in payload:
            payload = {**payload, "skill_markdown": payload["skill_md"]}
        saved = save_automation_recipe(payload)
        saved.setdefault("skill_md", saved.get("skill_markdown", ""))
        return {"ok": True, "recipe": saved}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/automation/recipes/build")
async def api_build_automation_recipe(req: BuildAutomationRecipeRequest):
    try:
        ref_md = req.reference_skill_md.strip()
        if not ref_md and req.reference_skill_id.strip():
            loaded_ref = await asyncio.to_thread(_read_installed_reference_skill_md, req.reference_skill_id.strip())
            ref_md = loaded_ref.get("skill_markdown") or ""
        goal = req.skill_goal.strip() or f"基于参考技能 {req.reference_skill_id or req.name or '自动化模板'} 构建可执行工作流"
        res = await _call_compat(
            build_automation_skill_with_llm,
            platform_id=req.platform_id,
            skill_goal=goal,
            name=req.name,
            use_api_if_available=req.use_api_if_available,
            target_url=req.target_url,
            reference_skill_id=req.reference_skill_id,
            reference_skill_md=ref_md,
            use_llm=req.use_llm,
        )
        if isinstance(res.get("recipe"), dict):
            res["recipe"].setdefault("skill_md", res["recipe"].get("skill_markdown", ""))
        return res
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/automation/recipes/{recipe_id}/export")
async def api_export_automation_recipe(recipe_id: str):
    try:
        return export_recipe_skill_markdown(recipe_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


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
            confirm_submit=req.confirm_submit,
            images=req.images or None,
            asset_images=req.asset_images or None,
            script_text=req.script_text,
            variables=req.variables,
            execution_channel=req.execution_channel,
            execution_mode=req.execution_mode,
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
