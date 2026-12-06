"""Account system (Google OAuth2 / Local Mac Google Auto-Discovery + Custom Studio Accounts) & Admin RBAC."""
from __future__ import annotations

import configparser
import copy
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.config import ACCOUNTS_FILE, AGY_CLI_BIN, is_public_mode

_AUTH_LOCK = threading.RLock()
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days
PBKDF2_ITERATIONS = 120_000
_USERNAME_CLEAN_RE = re.compile(r"[^a-zA-Z0-9_\u4e00-\u9fff.-]+")

DEFAULT_UI_THEME: dict[str, Any] = {
    "preset": "zx_ceramic_blue",
    "accent_start": "#0A1E5E",
    "accent_mid": "#1D4ED8",
    "accent_end": "#38BDF8",
    "bg_tint": "#EFF6FF",
    "gradient_angle": 135,
    "gradient_strength": 85,
    "glass_blur": 24,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalize_username(raw: str, fallback: str = "") -> str:
    cand = _USERNAME_CLEAN_RE.sub("_", (raw or "").strip()).strip("._-")
    if not cand and fallback:
        cand = _USERNAME_CLEAN_RE.sub("_", fallback.strip()).strip("._-")
    return cand[:40] or "studio_user"


def get_accounts_path(accounts_file: Path | None = None) -> Path:
    if accounts_file is not None:
        return accounts_file
    env_override = os.environ.get("ZXX_ACCOUNTS_FILE", "").strip()
    if env_override:
        return Path(env_override)
    return ACCOUNTS_FILE


def discover_local_google_accounts() -> dict[str, Any]:
    """Auto-discover Google accounts signed in on this Mac (env / gcloud / Chrome profile metadata)."""
    detected: list[dict[str, str]] = []
    seen_emails: set[str] = set()

    def _add(email: str, name: str, source: str) -> None:
        clean = (email or "").strip().lower()
        if not clean or "@" not in clean or clean in seen_emails:
            return
        # Skip disposable/non-Google placeholder profiles if real Google accounts are found later
        seen_emails.add(clean)
        detected.append({
            "email": clean,
            "name": (name or "").strip() or clean.split("@")[0],
            "source": source,
            "is_gmail": clean.endswith(("@gmail.com", "@googlemail.com", "@google.com")),
        })

    # 1) Explicit env override
    for env_key in ("ZXX_GOOGLE_ACCOUNT_EMAIL", "GOOGLE_ACCOUNT_EMAIL"):
        val = os.environ.get(env_key, "").strip()
        if "@" in val:
            _add(val, val.split("@")[0], f"env:{env_key}")

    # 2) gcloud config file / CLI (non-secret active account email)
    gcloud_cfg = Path.home() / ".config" / "gcloud" / "configurations" / "config_default"
    if gcloud_cfg.exists():
        try:
            cp = configparser.ConfigParser()
            cp.read(gcloud_cfg, encoding="utf-8")
            acct = cp.get("core", "account", fallback="").strip()
            if "@" in acct:
                _add(acct, acct.split("@")[0], "gcloud_config")
        except Exception:
            pass
    elif shutil.which("gcloud"):
        try:
            proc = subprocess.run(
                ["gcloud", "config", "get-value", "account"],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            acct = (proc.stdout or "").strip()
            if proc.returncode == 0 and "@" in acct and acct != "(unset)":
                _add(acct, acct.split("@")[0], "gcloud_cli")
        except Exception:
            pass

    # 3) Local Chrome profile info_cache metadata (Default & Studio Chrome profiles)
    chrome_local_states = [
        (Path.home() / ".zxx-drama-studio" / "chrome-profile" / "Local State", "studio_chrome_profile"),
        (Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / "Local State", "chrome_profile"),
        (Path.home() / ".config" / "google-chrome" / "Local State", "chrome_profile"),
    ]
    for state_path, src_label in chrome_local_states:
        if not state_path.exists():
            continue
        try:
            raw = json.loads(state_path.read_text(encoding="utf-8", errors="ignore"))
            info_cache = ((raw.get("profile") or {}).get("info_cache")) or {}
            if isinstance(info_cache, dict):
                for _prof_key, meta in info_cache.items():
                    if not isinstance(meta, dict):
                        continue
                    uname = str(meta.get("user_name") or "").strip()
                    gname = str(meta.get("gaia_name") or meta.get("name") or "").strip()
                    if "@" in uname:
                        _add(uname, gname, src_label)
        except Exception:
            continue

    # Prioritize genuine Gmail / Google Workspace accounts first
    detected.sort(key=lambda item: (0 if item.get("is_gmail") else 1))
    primary = detected[0] if detected else None

    return {
        "detected_accounts": detected,
        "local_email": primary["email"] if primary else "",
        "local_name": primary["name"] if primary else "",
        "local_source": primary["source"] if primary else "",
        "agy_available": AGY_CLI_BIN.exists(),
    }


def _empty_store() -> dict[str, Any]:
    return {
        "version": 1,
        "users": [],
        "sessions": {},
        "google_oauth": {
            "client_id": os.environ.get("ZXX_GOOGLE_OAUTH_CLIENT_ID", "").strip(),
            "enabled": True,
        },
    }


def _load_store(accounts_file: Path | None = None) -> dict[str, Any]:
    path = get_accounts_path(accounts_file)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                store = _empty_store()
                store.update(raw)
                store.setdefault("users", [])
                store.setdefault("sessions", {})
                store.setdefault("google_oauth", _empty_store()["google_oauth"])
                return store
        except Exception:
            pass
    return _empty_store()


def _save_store(store: dict[str, Any], accounts_file: Path | None = None) -> None:
    path = get_accounts_path(accounts_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return salt.hex(), dk.hex()


def _verify_password(password: str, salt_hex: str, expected_hash: str) -> bool:
    if not password or not salt_hex or not expected_hash:
        return False
    _, actual = _hash_password(password, salt_hex)
    return hmac.compare_digest(actual, expected_hash)


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    email_val = user.get("email") or ""
    fallback_handle = email_val.split("@")[0] if "@" in email_val else (user.get("display_name") or "user")
    return {
        "id": user["id"],
        "username": user.get("username") or _normalize_username(fallback_handle),
        "display_name": user.get("display_name") or user.get("username") or email_val or "用户",
        "email": email_val,
        "google_email": user.get("google_email") or "",
        "google_linked": bool(user.get("google_email") or user.get("auth_provider") == "google"),
        "has_google_access_token": bool(user.get("google_access_token")),
        "auth_provider": user.get("auth_provider") or "local",
        "role": user.get("role") or "member",
        "is_admin": (user.get("role") == "admin"),
        "avatar_url": user.get("avatar_url") or "",
        "avatar_color": user.get("avatar_color") or "#2563EB",
        "bio": user.get("bio") or "",
        "ui_theme": {**DEFAULT_UI_THEME, **(user.get("ui_theme") or {})},
        "created_at": user.get("created_at") or "",
        "last_login_at": user.get("last_login_at") or "",
    }


def _issue_session(store: dict[str, Any], user_id: str) -> str:
    now = int(time.time())
    sessions = {
        tok: meta
        for tok, meta in (store.get("sessions") or {}).items()
        if int(meta.get("expires_at", 0)) > now
    }
    token = secrets.token_urlsafe(36)
    sessions[token] = {
        "user_id": user_id,
        "created_at": now,
        "expires_at": now + SESSION_TTL_SECONDS,
    }
    store["sessions"] = sessions
    return token


def has_any_accounts(accounts_file: Path | None = None) -> bool:
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        return len(store.get("users") or []) > 0


def get_auth_summary(accounts_file: Path | None = None) -> dict[str, Any]:
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store.get("users") or []
        return {
            "has_accounts": len(users) > 0,
            "user_count": len(users),
            "admin_count": sum(1 for u in users if u.get("role") == "admin"),
            "google_oauth_client_id": (store.get("google_oauth") or {}).get("client_id", ""),
        }


def get_user_google_access_token(user_id: str | None, accounts_file: Path | None = None) -> str:
    if not user_id:
        return ""
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        for u in store.get("users") or []:
            if u.get("id") == user_id:
                return str(u.get("google_access_token") or "").strip()
    return ""


def register_account(
    display_name: str = "",
    email: str = "",
    password: str = "",
    google_email: str = "",
    role: str | None = None,
    avatar_color: str = "#2563EB",
    bio: str = "",
    username: str = "",
    avatar_url: str = "",
    ui_theme: dict[str, Any] | None = None,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    raw_username = (username or "").strip()
    clean_name = (display_name or raw_username).strip()
    clean_email = (email or "").strip().lower()
    if not clean_email and raw_username:
        clean_email = f"{_normalize_username(raw_username).lower()}@zxxdrama.local"
    clean_google = (google_email or "").strip().lower()

    if not clean_name:
        raise ValueError("账号名称不能为空")
    if not clean_email or len(clean_email) < 3:
        raise ValueError("登录账号 / 邮箱至少需要 3 个字符")
    if clean_google and "@" not in clean_google:
        raise ValueError("绑定的 Google 邮箱格式不正确")
    if not password or len(password) < 4:
        raise ValueError("密码至少需要 4 位字符")

    clean_handle = _normalize_username(raw_username, fallback=clean_email.split("@")[0] if "@" in clean_email else clean_name)

    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store["users"]
        if any((u.get("email") or "").lower() == clean_email for u in users):
            raise ValueError(f"账号 {clean_email} 已存在，请直接登录或更换账号标识")
        if raw_username and any((u.get("username") or "").lower() == clean_handle.lower() for u in users):
            raise ValueError(f"用户名 @{clean_handle} 已被占用，请更换其他名称")

        # First registered account becomes admin automatically in local mode;
        # in Public Cloud Mode (`ZXX_PUBLIC_MODE=1`), public self-registration is ALWAYS `member`.
        if is_public_mode():
            effective_role = "member"
        else:
            effective_role = "admin" if len(users) == 0 else (role if role in ("admin", "member") else "member")
        salt_hex, pw_hash = _hash_password(password)
        user_id = f"usr_{secrets.token_hex(8)}"
        merged_theme = {**DEFAULT_UI_THEME, **(ui_theme if isinstance(ui_theme, dict) else {})}
        user_rec = {
            "id": user_id,
            "username": clean_handle,
            "display_name": clean_name[:60],
            "email": clean_email,
            "google_email": clean_google,
            "auth_provider": "local",
            "role": effective_role,
            "avatar_url": (avatar_url or "").strip()[:500],
            "avatar_color": (avatar_color or "#2563EB").strip()[:24],
            "bio": (bio or "").strip()[:200],
            "password_salt": salt_hex,
            "password_hash": pw_hash,
            "ui_theme": merged_theme,
            "created_at": _now_iso(),
            "last_login_at": _now_iso(),
        }
        users.append(user_rec)
        token = _issue_session(store, user_id)
        _save_store(store, accounts_file)
        return {"token": token, "user": _public_user(user_rec)}


def bootstrap_admin_from_env(accounts_file: Path | None = None) -> dict[str, Any] | None:
    """Provision an owner Admin account from `ZXX_ADMIN_EMAIL` + `ZXX_ADMIN_PASSWORD` in cloud/public deployments."""
    email = (os.environ.get("ZXX_ADMIN_EMAIL") or "").strip().lower()
    password = os.environ.get("ZXX_ADMIN_PASSWORD") or ""
    if not email or len(password) < 6:
        return None
    display_name = (os.environ.get("ZXX_ADMIN_NAME") or "Studio Admin").strip() or "Studio Admin"
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        for u in store["users"]:
            if (u.get("email") or "").lower() == email:
                if u.get("role") != "admin":
                    u["role"] = "admin"
                    _save_store(store, accounts_file)
                return _public_user(u)
        salt_hex, pw_hash = _hash_password(password)
        user_id = f"usr_{secrets.token_hex(8)}"
        user_rec = {
            "id": user_id,
            "username": _normalize_username(email.split("@")[0], fallback="admin"),
            "display_name": display_name[:60],
            "email": email,
            "google_email": email if "@" in email else "",
            "auth_provider": "local",
            "role": "admin",
            "avatar_url": "",
            "avatar_color": "#0A1E5E",
            "bio": "Studio Owner (Cloud Admin)",
            "password_salt": salt_hex,
            "password_hash": pw_hash,
            "ui_theme": copy.deepcopy(DEFAULT_UI_THEME),
            "created_at": _now_iso(),
            "last_login_at": _now_iso(),
        }
        store["users"].append(user_rec)
        _save_store(store, accounts_file)
        return _public_user(user_rec)


def login_local(
    identifier: str,
    password: str,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    ident = (identifier or "").strip().lower().lstrip("@")
    if not ident or not password:
        raise ValueError("请输入账号和密码")

    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        for u in store["users"]:
            candidates = {
                (u.get("email") or "").lower(),
                (u.get("username") or "").lower(),
                (u.get("google_email") or "").lower(),
                (u.get("display_name") or "").lower(),
            }
            if ident in candidates:
                if not _verify_password(password, u.get("password_salt", ""), u.get("password_hash", "")):
                    raise ValueError("账号或密码不正确")
                u["last_login_at"] = _now_iso()
                token = _issue_session(store, u["id"])
                _save_store(store, accounts_file)
                return {"token": token, "user": _public_user(u)}
    raise ValueError("未找到该账号，请先创建账号或使用 Google 登录")


async def verify_google_id_token(id_token: str, expected_client_id: str = "") -> dict[str, Any]:
    """Verify a real Google Identity Services ID token via Google's tokeninfo endpoint."""
    tok = (id_token or "").strip()
    if not tok:
        raise ValueError("缺少 Google ID Token")
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": tok})
        if resp.status_code != 200:
            raise ValueError(f"Google 令牌校验失败 (HTTP {resp.status_code})")
        info = resp.json()
    if expected_client_id and info.get("aud") != expected_client_id:
        raise ValueError("Google OAuth Client ID 不匹配")
    email = (info.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Google 账号信息缺少邮箱字段")
    return {
        "email": email,
        "name": info.get("name") or email.split("@")[0],
        "sub": info.get("sub") or "",
        "picture": info.get("picture") or "",
        "email_verified": str(info.get("email_verified", "")).lower() == "true",
    }


async def verify_google_access_token(access_token: str) -> dict[str, Any]:
    """Verify a Google OAuth2 access token via Google's userinfo endpoint."""
    tok = (access_token or "").strip()
    if not tok:
        raise ValueError("缺少 Google OAuth Access Token")
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {tok}"},
        )
        if resp.status_code != 200:
            raise ValueError(f"Google OAuth Access Token 校验失败 (HTTP {resp.status_code})")
        info = resp.json()
    email = (info.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Google userinfo 响应缺少邮箱字段")
    return {
        "email": email,
        "name": info.get("name") or email.split("@")[0],
        "sub": info.get("sub") or "",
        "picture": info.get("picture") or "",
    }


def login_with_google_profile(
    google_email: str = "",
    display_name: str = "",
    google_sub: str = "",
    provider_mode: str = "antigravity_google",
    role_if_new: str | None = None,
    username: str = "",
    avatar_url: str = "",
    google_access_token: str = "",
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    """Sign in or auto-provision a user via Google OAuth or Local Mac Google Discovery."""
    clean_email = (google_email or "").strip().lower()
    resolved_name = (display_name or "").strip()

    if not clean_email and provider_mode in ("local_google_auto", "antigravity_google", "local_auto"):
        disc = discover_local_google_accounts()
        if disc.get("local_email"):
            clean_email = disc["local_email"]
            if not resolved_name:
                resolved_name = disc.get("local_name") or ""
            provider_mode = f"local_google_auto:{disc.get('local_source') or 'mac'}"

    if not clean_email or "@" not in clean_email:
        raise ValueError("请输入有效的 Google 邮箱地址（例如 name@gmail.com），或先在本机登录 Google / Chrome")

    clean_name = resolved_name or clean_email.split("@")[0]
    clean_handle = _normalize_username(username, fallback=clean_email.split("@")[0])

    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store["users"]
        existing = next(
            (
                u for u in users
                if (u.get("google_email") or "").lower() == clean_email
                or (u.get("email") or "").lower() == clean_email
            ),
            None,
        )
        if existing:
            verified_oauth = provider_mode in ("google_oauth_id_token", "google_oauth_access_token")
            explicitly_bound_google = (existing.get("google_email") or "").lower() == clean_email
            if (
                not verified_oauth
                and not explicitly_bound_google
                and existing.get("auth_provider") == "local"
                and existing.get("password_hash")
            ):
                raise PermissionError("该邮箱已绑定本地密码账号，请使用密码登录或提供真实 Google OAuth 令牌验证")
            existing["google_email"] = clean_email
            if google_sub:
                existing["google_sub"] = google_sub
            if display_name and display_name.strip():
                existing["display_name"] = display_name.strip()[:60]
            if username and username.strip():
                existing["username"] = clean_handle
            if avatar_url and avatar_url.strip():
                existing["avatar_url"] = avatar_url.strip()[:500]
            if google_access_token and google_access_token.strip():
                existing["google_access_token"] = google_access_token.strip()
            existing["last_login_at"] = _now_iso()
            token = _issue_session(store, existing["id"])
            _save_store(store, accounts_file)
            return {
                "token": token,
                "user": _public_user(existing),
                "created": False,
                "provider_mode": provider_mode,
            }

        effective_role = "admin" if len(users) == 0 else (role_if_new if role_if_new in ("admin", "member") else "member")
        user_id = f"usr_{secrets.token_hex(8)}"
        user_rec = {
            "id": user_id,
            "username": clean_handle,
            "display_name": clean_name[:60],
            "email": clean_email,
            "google_email": clean_email,
            "google_sub": google_sub,
            "google_access_token": (google_access_token or "").strip(),
            "auth_provider": "google",
            "role": effective_role,
            "avatar_url": (avatar_url or "").strip()[:500],
            "avatar_color": "#1D4ED8",
            "bio": "Google / Gemini 4 联动导演账号",
            "password_salt": "",
            "password_hash": "",
            "ui_theme": copy.deepcopy(DEFAULT_UI_THEME),
            "created_at": _now_iso(),
            "last_login_at": _now_iso(),
        }
        users.append(user_rec)
        token = _issue_session(store, user_id)
        _save_store(store, accounts_file)
        return {
            "token": token,
            "user": _public_user(user_rec),
            "created": True,
            "provider_mode": provider_mode,
        }


def switch_or_provision_role_account(
    target_role: str = "member",
    acting_user: dict[str, Any] | None = None,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    """Switch between Admin and Member accounts for permission testing / multi-role workflow."""
    if target_role not in ("admin", "member"):
        raise ValueError("角色必须为 admin 或 member")

    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store["users"]
        # Security: switching TO admin requires either bootstrap (0 users) or an authenticated admin,
        # OR switching back to an existing demo admin when no password-protected admin exists.
        if target_role == "admin" and users:
            has_pw_admin = any(u.get("role") == "admin" and u.get("password_hash") for u in users)
            if has_pw_admin and (not acting_user or acting_user.get("role") != "admin"):
                raise PermissionError("系统已设置受密码保护的管理员账号，请使用管理员密码或 Google 账号登录")

        existing = next((u for u in users if u.get("role") == target_role), None)
        if existing:
            existing["last_login_at"] = _now_iso()
            token = _issue_session(store, existing["id"])
            _save_store(store, accounts_file)
            return {"token": token, "user": _public_user(existing), "created": False}

        # Provision a companion account of target_role (ensuring at least 1 admin exists first)
        if target_role == "member" and not users:
            disc = discover_local_google_accounts()
            admin_email = disc.get("local_email") or "admin@zxxdrama.local"
            admin_rec = {
                "id": f"usr_{secrets.token_hex(8)}",
                "username": "zxx_admin",
                "display_name": disc.get("local_name") or "总导演管理员",
                "email": admin_email,
                "google_email": disc.get("local_email") or "",
                "auth_provider": "google" if disc.get("local_email") else "local",
                "role": "admin",
                "avatar_url": "",
                "avatar_color": "#1D4ED8",
                "bio": "工作台主管理员",
                "password_salt": "",
                "password_hash": "",
                "ui_theme": copy.deepcopy(DEFAULT_UI_THEME),
                "created_at": _now_iso(),
                "last_login_at": _now_iso(),
            }
            users.append(admin_rec)

        rec = {
            "id": f"usr_{secrets.token_hex(8)}",
            "username": "zxx_admin" if target_role == "admin" else "studio_member",
            "display_name": "总导演 (管理员)" if target_role == "admin" else "制片协作员 (普通成员)",
            "email": "admin@zxxdrama.local" if target_role == "admin" else "member@zxxdrama.local",
            "google_email": "",
            "auth_provider": "studio_quick_switch",
            "role": target_role,
            "avatar_url": "",
            "avatar_color": "#1D4ED8" if target_role == "admin" else "#0284C7",
            "bio": "管理员全权限账号" if target_role == "admin" else "普通成员账号（不可调用/修改思考 Skill 与影视知识库）",
            "password_salt": "",
            "password_hash": "",
            "ui_theme": copy.deepcopy(DEFAULT_UI_THEME),
            "created_at": _now_iso(),
            "last_login_at": _now_iso(),
        }
        users.append(rec)
        token = _issue_session(store, rec["id"])
        _save_store(store, accounts_file)
        return {"token": token, "user": _public_user(rec), "created": True}


def resolve_user_from_token(token: str | None, accounts_file: Path | None = None) -> dict[str, Any] | None:
    tok = (token or "").strip()
    if not tok:
        return None
    now = int(time.time())
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        sess = (store.get("sessions") or {}).get(tok)
        if not sess or int(sess.get("expires_at", 0)) <= now:
            return None
        uid = sess.get("user_id")
        for u in store.get("users") or []:
            if u.get("id") == uid:
                return _public_user(u)
    return None


def logout_token(token: str | None, accounts_file: Path | None = None) -> bool:
    tok = (token or "").strip()
    if not tok:
        return False
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        if tok in (store.get("sessions") or {}):
            del store["sessions"][tok]
            _save_store(store, accounts_file)
            return True
    return False


def update_user_profile(
    user_id: str,
    display_name: str | None = None,
    google_email: str | None = None,
    avatar_color: str | None = None,
    bio: str | None = None,
    ui_theme: dict[str, Any] | None = None,
    username: str | None = None,
    avatar_url: str | None = None,
    google_access_token: str | None = None,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store["users"]
        for u in users:
            if u["id"] == user_id:
                if username is not None and username.strip():
                    new_handle = _normalize_username(username)
                    if any(other["id"] != user_id and (other.get("username") or "").lower() == new_handle.lower() for other in users):
                        raise ValueError(f"用户名 @{new_handle} 已被其他账号占用")
                    u["username"] = new_handle
                if display_name is not None:
                    cn = display_name.strip()
                    if not cn:
                        raise ValueError("账号名称不能为空")
                    u["display_name"] = cn[:60]
                if google_email is not None:
                    ge = google_email.strip().lower()
                    if ge and "@" not in ge:
                        raise ValueError("Google 邮箱格式不正确")
                    u["google_email"] = ge
                if avatar_url is not None:
                    u["avatar_url"] = avatar_url.strip()[:500]
                if avatar_color is not None and avatar_color.strip():
                    u["avatar_color"] = avatar_color.strip()[:24]
                if bio is not None:
                    u["bio"] = bio.strip()[:200]
                if google_access_token is not None:
                    u["google_access_token"] = google_access_token.strip()
                if isinstance(ui_theme, dict):
                    merged_theme = {**DEFAULT_UI_THEME, **(u.get("ui_theme") or {}), **ui_theme}
                    u["ui_theme"] = merged_theme
                _save_store(store, accounts_file)
                return _public_user(u)
    raise FileNotFoundError("未找到用户账号")


def list_all_users(accounts_file: Path | None = None) -> list[dict[str, Any]]:
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        return [_public_user(u) for u in store.get("users") or []]


def update_user_role(
    acting_user: dict[str, Any],
    target_user_id: str,
    new_role: str,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    if not acting_user or acting_user.get("role") != "admin":
        raise PermissionError("仅管理员可以调整用户角色权限")
    if new_role not in ("admin", "member"):
        raise ValueError("角色必须为 admin 或 member")
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        users = store["users"]
        target = next((u for u in users if u["id"] == target_user_id), None)
        if not target:
            raise FileNotFoundError("目标用户不存在")
        if target["role"] == "admin" and new_role != "admin":
            admin_count = sum(1 for u in users if u.get("role") == "admin")
            if admin_count <= 1:
                raise ValueError("系统至少需要保留 1 名管理员，无法降级最后一位管理员")
        target["role"] = new_role
        _save_store(store, accounts_file)
        return _public_user(target)


def configure_google_oauth_client_id(
    client_id: str,
    accounts_file: Path | None = None,
) -> dict[str, Any]:
    with _AUTH_LOCK:
        store = _load_store(accounts_file)
        store["google_oauth"] = {
            "client_id": (client_id or "").strip(),
            "enabled": True,
        }
        _save_store(store, accounts_file)
        return store["google_oauth"]


def extract_bearer_token(auth_header: str | None, x_token_header: str | None = None) -> str:
    if x_token_header and x_token_header.strip():
        return x_token_header.strip()
    raw = (auth_header or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return raw


def check_knowledge_access(
    user: dict[str, Any] | None,
    *,
    write: bool = False,
    accounts_file: Path | None = None,
) -> tuple[bool, int, str]:
    """Enforce Admin-Only access for thinking skills & film knowledge.

    Rules:
    - Any write/create/edit/delete/invoke operation ALWAYS requires an authenticated admin (401/403).
    - An authenticated non-admin (`member`) is ALWAYS rejected with 403 on ALL skill/knowledge endpoints.
    - When accounts are registered, anonymous access to skills/knowledge is rejected with 401.
    - Before any account is created (fresh local bootstrap / legacy tests), read-only GET remains accessible.
    """
    if user is not None:
        if user.get("role") == "admin":
            return True, 200, "ok"
        return (
            False,
            403,
            "仅管理员可调用、修改或新增思考 Skill 与影视知识库（当前账号角色：普通成员）",
        )

    if write:
        return (
            False,
            401,
            "请先使用管理员账号登录后，再调用、修改或新增思考 Skill 与影视知识库",
        )

    if has_any_accounts(accounts_file):
        return (
            False,
            401,
            "思考 Skill 与影视知识库已开启管理员权限保护，请先登录管理员账号",
        )

    return True, 200, "bootstrap_read_only"
