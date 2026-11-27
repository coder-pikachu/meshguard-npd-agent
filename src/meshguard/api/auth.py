"""Gemini Enterprise ADC / API-Key Auth Health Probe & Loopback-Guarded Local Re-Auth Router.

Provides:
- Non-blocking ADC / API-key credential health status (`/api/studio/auth/status`).
- Hot-flush of cached ADK per-loop GenAI clients (including `summarizer._llm` / `summarizer.llm`)
  upon credential recovery or sign-out.
- Loopback CSRF-guarded local `gcloud` SSO refresh & sign-out controls
  (`/api/studio/auth/refresh`, `/api/studio/auth/signout`), strictly disabled on Cloud Run (`K_SERVICE`).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
import httpx

from meshguard.api.storage import redact_pii
from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.security.secrets import SecretResolver

LOOPBACK_ORIGIN_RE: re.Pattern[str] = re.compile(
    r"^http://(?:127\.0\.0\.1|localhost|\[::1\])(?::(?P<port>\d{1,5}))?$",
    re.IGNORECASE,
)

_AUTH_STATUS_CACHE: dict[str, Any] = {"checked_at": 0.0, "payload": None}
_ACTIVE_REAUTH_PROC: subprocess.Popen[Any] | None = None
_LAST_AUTH_STATE: str | None = None
_MIRRORED_REAUTH_PROC: subprocess.Popen[Any] | None = None
_MIRRORED_AUTH_STATE: str | None = None

router = APIRouter(tags=["MeshGuard Studio"])


def _get_active_reauth_proc() -> subprocess.Popen[Any] | None:
    """Read active local reauth process, honoring test overrides on `meshguard.server` or `auth`."""
    global _ACTIVE_REAUTH_PROC, _MIRRORED_REAUTH_PROC
    server_mod = sys.modules.get("meshguard.server")
    if server_mod is not None and hasattr(server_mod, "_ACTIVE_REAUTH_PROC"):
        srv_val = getattr(server_mod, "_ACTIVE_REAUTH_PROC")
        if _ACTIVE_REAUTH_PROC is not _MIRRORED_REAUTH_PROC:
            setattr(server_mod, "_ACTIVE_REAUTH_PROC", _ACTIVE_REAUTH_PROC)
            _MIRRORED_REAUTH_PROC = _ACTIVE_REAUTH_PROC
            return _ACTIVE_REAUTH_PROC
        if srv_val is not _MIRRORED_REAUTH_PROC:
            _ACTIVE_REAUTH_PROC = srv_val
            _MIRRORED_REAUTH_PROC = srv_val
            return srv_val
    return _ACTIVE_REAUTH_PROC


def _set_active_reauth_proc(proc: subprocess.Popen[Any] | None) -> None:
    """Update active local reauth process across both `meshguard.api.auth` and `meshguard.server`."""
    global _ACTIVE_REAUTH_PROC, _MIRRORED_REAUTH_PROC
    _ACTIVE_REAUTH_PROC = proc
    _MIRRORED_REAUTH_PROC = proc
    server_mod = sys.modules.get("meshguard.server")
    if server_mod is not None and hasattr(server_mod, "_ACTIVE_REAUTH_PROC"):
        setattr(server_mod, "_ACTIVE_REAUTH_PROC", proc)


def _get_last_auth_state() -> str | None:
    """Read last auth state, honoring test resets on `meshguard.server` or `meshguard.api.auth`."""
    global _LAST_AUTH_STATE, _MIRRORED_AUTH_STATE
    server_mod = sys.modules.get("meshguard.server")
    if server_mod is not None and hasattr(server_mod, "_LAST_AUTH_STATE"):
        srv_val = getattr(server_mod, "_LAST_AUTH_STATE")
        if _LAST_AUTH_STATE != _MIRRORED_AUTH_STATE:
            setattr(server_mod, "_LAST_AUTH_STATE", _LAST_AUTH_STATE)
            _MIRRORED_AUTH_STATE = _LAST_AUTH_STATE
            return _LAST_AUTH_STATE
        if srv_val != _MIRRORED_AUTH_STATE:
            _LAST_AUTH_STATE = srv_val
            _MIRRORED_AUTH_STATE = srv_val
            return srv_val
    return _LAST_AUTH_STATE


def _set_last_auth_state(state_val: str | None) -> None:
    """Update last auth state across both `meshguard.api.auth` and `meshguard.server`."""
    global _LAST_AUTH_STATE, _MIRRORED_AUTH_STATE
    _LAST_AUTH_STATE = state_val
    _MIRRORED_AUTH_STATE = state_val
    server_mod = sys.modules.get("meshguard.server")
    if server_mod is not None and hasattr(server_mod, "_LAST_AUTH_STATE"):
        setattr(server_mod, "_LAST_AUTH_STATE", state_val)


def _reset_cached_adk_genai_clients() -> int:
    """Hot-flush cached PerLoopCachedProperty `api_client` instances after ADC reauthentication."""
    cleared = 0
    try:
        from meshguard import agent as meshguard_agent_mod

        models: list[Any] = []
        root = getattr(meshguard_agent_mod, "root_agent", None)
        if root is not None:
            stack = [root]
            seen_ids: set[int] = set()
            while stack:
                node = stack.pop()
                if id(node) in seen_ids:
                    continue
                seen_ids.add(id(node))
                mdl = getattr(node, "model", None)
                if mdl is not None:
                    models.append(mdl)
                for sub in getattr(node, "sub_agents", None) or []:
                    stack.append(sub)
        adk_app_obj = getattr(meshguard_agent_mod, "app", None)
        comp = getattr(adk_app_obj, "events_compaction_config", None)
        summarizer = getattr(comp, "summarizer", None)
        summarizer_llm = (
            getattr(summarizer, "_llm", None) or getattr(summarizer, "llm", None)
            if summarizer is not None
            else None
        )
        if summarizer_llm is not None:
            models.append(summarizer_llm)

        for mdl in models:
            mdl_dict = getattr(mdl, "__dict__", None)
            if isinstance(mdl_dict, dict):
                for cache_key in ("_per_loop_api_client", "_per_loop__live_api_client", "api_client"):
                    if cache_key in mdl_dict:
                        mdl_dict.pop(cache_key, None)
                        cleared += 1
    except Exception as exc:
        log_structured_event(
            event_type="studio_auth_client_reset_warning",
            message=f"Non-fatal warning while flushing cached Gemini clients: {exc}",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={},
        )
    return cleared


def _find_gcloud_binary() -> str | None:
    """Locate the local `gcloud` binary cleanly across PATH, standard SDK dirs, and shell init files."""
    if os.getenv("K_SERVICE"):
        return None
    direct = shutil.which("gcloud")
    if direct:
        return direct

    home = Path.home()
    candidates: list[Path] = [
        home / "google-cloud-sdk" / "bin" / "gcloud",
        Path("/opt/homebrew/bin/gcloud"),
        Path("/opt/homebrew/share/google-cloud-sdk/bin/gcloud"),
        Path("/usr/local/bin/gcloud"),
        Path("/Applications/google-cloud-sdk/bin/gcloud"),
    ]
    for rc_name in (".zshrc", ".zprofile", ".bashrc", ".bash_profile"):
        rc_path = home / rc_name
        if rc_path.is_file():
            try:
                rc_text = rc_path.read_text(encoding="utf-8", errors="ignore")
                for match in re.findall(
                    r"""(['"])([^'"]*google-cloud-sdk)/path\.[^'"]+\1""", rc_text
                ):
                    candidates.insert(0, Path(match[1]) / "bin" / "gcloud")
            except Exception:
                pass

    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


_ORIG_FIND_GCLOUD_BINARY = _find_gcloud_binary


def _resolve_gcloud_binary() -> str | None:
    """Invoke `_find_gcloud_binary`, honoring test monkeypatches on `meshguard.server` or `auth`."""
    server_mod = sys.modules.get("meshguard.server")
    if server_mod is not None:
        srv_fn = getattr(server_mod, "_find_gcloud_binary", None)
        if callable(srv_fn) and srv_fn is not _ORIG_FIND_GCLOUD_BINARY:
            return srv_fn()
    return _find_gcloud_binary()


def _build_gcloud_env() -> dict[str, str]:
    """Return an isolated copy of the current process environment for `gcloud` invocations."""
    return os.environ.copy()


def _resolve_adc_account_label(creds: Any) -> str | None:
    """Resolve the active ADC account email strictly for live local UI display (never logged)."""
    sa_email = getattr(creds, "service_account_email", None)
    if isinstance(sa_email, str) and sa_email.strip():
        return sa_email.strip()

    token = getattr(creds, "token", None)
    if isinstance(token, str) and len(token) > 20:
        try:
            resp = httpx.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"access_token": token},
                timeout=2.0,
            )
            if resp.status_code == 200:
                email = resp.json().get("email")
                if isinstance(email, str) and email.strip():
                    return email.strip()
        except Exception:
            pass
    return None


def _check_gemini_auth_status(
    settings: MeshGuardSettings,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Probe Gemini Enterprise (Google Cloud ADC) or API-key authentication health."""
    if not settings.google_genai_use_vertexai:
        has_key = bool(
            os.environ.get("GOOGLE_API_KEY", "").strip()
            or os.environ.get("GEMINI_API_KEY", "").strip()
        )
        if not has_key:
            try:
                resolved_key = SecretResolver(
                    gcp_project=settings.google_cloud_project
                ).get_secret(
                    settings.secret_id_gemini_key,
                    env_fallback_name="GEMINI_API_KEY",
                    required=False,
                )
                has_key = bool(resolved_key and resolved_key.strip())
            except Exception:
                has_key = False
        return {
            "status": "authenticated" if has_key else "not_configured",
            "auth_mode": "gemini_api_key",
            "account": "API Key" if has_key else None,
            "project_id": settings.google_cloud_project,
            "expires_in_seconds": None,
            "reauth_in_progress": False,
            "can_trigger_local_reauth": False,
            "reauth_command": "export GEMINI_API_KEY=<your-key>",
            "message": (
                "Gemini API key configured."
                if has_key
                else "GEMINI_API_KEY is not configured."
            ),
            "checked_at": time.time(),
        }

    active_proc = _get_active_reauth_proc()
    reauth_running = active_proc is not None and active_proc.poll() is None
    if active_proc is not None and not reauth_running:
        _set_active_reauth_proc(None)

    now = time.time()
    cached_payload = _AUTH_STATUS_CACHE.get("payload")
    if (
        not force
        and not reauth_running
        and isinstance(cached_payload, dict)
        and cached_payload.get("status") == "authenticated"
        and (now - float(_AUTH_STATUS_CACHE.get("checked_at", 0.0))) < 25.0
    ):
        return cached_payload

    is_cloud_run = bool(os.getenv("K_SERVICE"))
    gcloud_bin = _resolve_gcloud_binary()
    auth_mode = "cloud_run_metadata" if is_cloud_run else "gcp_adc"

    try:
        import google.auth
        from google.auth.transport.requests import Request as GoogleAuthRequest

        creds, detected_proj = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        if not creds.valid or creds.expired or force:
            creds.refresh(GoogleAuthRequest())

        expires_in_seconds: int | None = None
        expiry = getattr(creds, "expiry", None)
        if isinstance(expiry, datetime):
            if expiry.tzinfo is None:
                expiry_utc = expiry.replace(tzinfo=timezone.utc)
            else:
                expiry_utc = expiry.astimezone(timezone.utc)
            expires_in_seconds = max(
                0, int((expiry_utc - datetime.now(timezone.utc)).total_seconds())
            )

        status = (
            "expiring_soon"
            if expires_in_seconds is not None and expires_in_seconds < 600
            else "authenticated"
        )
        if _get_last_auth_state() in {"reauth_required", "reauth_in_progress"}:
            flushed = _reset_cached_adk_genai_clients()
            log_structured_event(
                event_type="studio_auth_recovered",
                message=f"Gemini Enterprise ADC credentials refreshed; hot-flushed {flushed} cached ADK client slots.",
                agent_name="studio_server",
                payload={"flushed_clients": flushed, "auth_mode": auth_mode},
            )
        _set_last_auth_state(status)

        account_label = _resolve_adc_account_label(creds)
        payload = {
            "status": status,
            "auth_mode": auth_mode,
            "account": account_label,
            "project_id": settings.google_cloud_project or detected_proj or "",
            "expires_in_seconds": expires_in_seconds,
            "reauth_in_progress": False,
            "can_trigger_local_reauth": bool(gcloud_bin),
            "reauth_command": "gcloud auth application-default login",
            "message": (
                f"Gemini Enterprise credentials expire in {max(1, (expires_in_seconds or 0) // 60)} min — click to refresh."
                if status == "expiring_soon"
                else "Gemini Enterprise Google Cloud credentials active."
            ),
            "checked_at": now,
        }
        _AUTH_STATUS_CACHE["checked_at"] = now
        _AUTH_STATUS_CACHE["payload"] = payload
        return payload
    except Exception as exc:
        err_type = type(exc).__name__
        _set_last_auth_state("reauth_in_progress" if reauth_running else "reauth_required")
        payload = {
            "status": "reauth_in_progress" if reauth_running else "reauth_required",
            "auth_mode": auth_mode,
            "account": None,
            "project_id": settings.google_cloud_project,
            "expires_in_seconds": 0,
            "reauth_in_progress": reauth_running,
            "can_trigger_local_reauth": bool(gcloud_bin),
            "reauth_command": "gcloud auth application-default login",
            "error_type": err_type,
            "message": (
                "Waiting for Google Cloud SSO sign-in in your browser…"
                if reauth_running
                else "Gemini Enterprise ADC credentials expired or signed out — sign in to continue."
            ),
            "checked_at": now,
        }
        _AUTH_STATUS_CACHE["checked_at"] = now
        _AUTH_STATUS_CACHE["payload"] = payload
        return payload


def _sign_out_local_auth(settings: MeshGuardSettings) -> dict[str, Any]:
    """Revoke local Google Cloud ADC credentials and hot-flush cached ADK clients."""
    if os.getenv("K_SERVICE"):
        return {
            "status": "authenticated",
            "auth_mode": "cloud_run_metadata",
            "account": None,
            "project_id": settings.google_cloud_project,
            "expires_in_seconds": None,
            "reauth_in_progress": False,
            "can_trigger_local_reauth": False,
            "reauth_command": "gcloud auth application-default revoke",
            "message": "Cloud Run uses managed IAM service-account credentials and does not support interactive sign-out.",
            "checked_at": time.time(),
        }

    active_proc = _get_active_reauth_proc()
    if active_proc is not None and active_proc.poll() is None:
        try:
            active_proc.terminate()
        except Exception:
            pass
    _set_active_reauth_proc(None)

    gcloud_bin = _resolve_gcloud_binary()
    if gcloud_bin:
        try:
            subprocess.run(
                [gcloud_bin, "auth", "application-default", "revoke", "--quiet"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=_build_gcloud_env(),
                timeout=15,
                check=False,
            )
        except Exception:
            pass

    adc_default_file = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    if adc_default_file.is_file():
        try:
            adc_default_file.unlink()
        except Exception:
            pass

    flushed = _reset_cached_adk_genai_clients()
    _AUTH_STATUS_CACHE["checked_at"] = 0.0
    _AUTH_STATUS_CACHE["payload"] = None
    _set_last_auth_state("reauth_required")

    log_structured_event(
        event_type="studio_auth_signed_out",
        message=f"Revoked local Google Cloud ADC credentials and flushed {flushed} cached ADK client slots.",
        agent_name="studio_server",
        payload={"flushed_clients": flushed},
    )
    payload = {
        "status": "reauth_required",
        "auth_mode": "gcp_adc",
        "account": None,
        "project_id": settings.google_cloud_project,
        "expires_in_seconds": 0,
        "reauth_in_progress": False,
        "can_trigger_local_reauth": bool(gcloud_bin),
        "reauth_command": "gcloud auth application-default login",
        "message": "Signed out of Google Cloud ADC. Click Sign In & Refresh Auth to pick a different Google account.",
        "checked_at": time.time(),
    }
    _AUTH_STATUS_CACHE["checked_at"] = payload["checked_at"]
    _AUTH_STATUS_CACHE["payload"] = payload
    return payload


def _trigger_local_auth_refresh(
    settings: MeshGuardSettings,
    *,
    force_switch: bool = False,
) -> dict[str, Any]:
    """Attempt silent ADC refresh, or revoke & launch interactive browser SSO account chooser."""
    if os.getenv("K_SERVICE"):
        current = _check_gemini_auth_status(settings, force=True)
        return {
            **current,
            "can_trigger_local_reauth": False,
            "message": "Cloud Run manages service-account IAM credentials automatically; check Cloud Run IAM bindings.",
        }

    if not force_switch:
        current = _check_gemini_auth_status(settings, force=True)
        if current["status"] in {"authenticated", "expiring_soon"}:
            _reset_cached_adk_genai_clients()
            return current
    else:
        _sign_out_local_auth(settings)

    gcloud_bin = _resolve_gcloud_binary()
    if not gcloud_bin:
        return {
            "status": "reauth_required",
            "auth_mode": "gcp_adc",
            "account": None,
            "project_id": settings.google_cloud_project,
            "expires_in_seconds": 0,
            "reauth_in_progress": False,
            "can_trigger_local_reauth": False,
            "reauth_command": "gcloud auth application-default login",
            "message": "gcloud CLI not found in PATH. Run `gcloud auth application-default login` in your terminal.",
            "checked_at": time.time(),
        }

    active_proc = _get_active_reauth_proc()
    if active_proc is not None and active_proc.poll() is None:
        return {
            "status": "reauth_in_progress",
            "auth_mode": "gcp_adc",
            "account": None,
            "project_id": settings.google_cloud_project,
            "expires_in_seconds": 0,
            "reauth_in_progress": True,
            "can_trigger_local_reauth": True,
            "reauth_command": "gcloud auth application-default login",
            "message": "Google Cloud SSO sign-in is already open in your browser. Complete login to reconnect.",
            "checked_at": time.time(),
        }

    proc = subprocess.Popen(
        [gcloud_bin, "auth", "application-default", "login"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=_build_gcloud_env(),
    )
    _set_active_reauth_proc(proc)
    _set_last_auth_state("reauth_in_progress")
    log_structured_event(
        event_type="studio_auth_reauth_launched",
        message="Launched local `gcloud auth application-default login` browser SSO flow for Gemini Enterprise.",
        agent_name="studio_server",
        payload={"pid": proc.pid, "force_switch": force_switch},
    )
    return {
        "status": "reauth_in_progress",
        "auth_mode": "gcp_adc",
        "account": None,
        "project_id": settings.google_cloud_project,
        "expires_in_seconds": 0,
        "reauth_in_progress": True,
        "can_trigger_local_reauth": True,
        "reauth_command": "gcloud auth application-default login",
        "message": (
            "Signed out previous account and opened Google Cloud SSO in your browser. Choose your account to reconnect."
            if force_switch
            else "Opened Google Cloud SSO sign-in in your browser. Complete login and Studio will reconnect automatically."
        ),
        "checked_at": time.time(),
    }


def _is_loopback_origin(origin: str) -> bool:
    """Return True strictly for valid loopback HTTP origins (`127.0.0.1`, `localhost`, `[::1]`)."""
    match = LOOPBACK_ORIGIN_RE.fullmatch(origin)
    if not match:
        return False
    port_str = match.group("port")
    if port_str is not None:
        port = int(port_str)
        if not (1 <= port <= 65535):
            return False
    return True


def _enforce_local_auth_control_guard(request: Request) -> None:
    """Block Cloud Run, non-loopback Origin, and cross-site Sec-Fetch-Site auth control calls."""
    if os.environ.get("K_SERVICE"):
        log_structured_event(
            event_type="studio_auth_control_blocked",
            message="Blocked local auth control request on Cloud Run.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"reason": "cloud_run_managed_iam", "path": request.url.path},
        )
        raise HTTPException(
            status_code=403,
            detail="Local gcloud auth control endpoints are disabled on Cloud Run.",
        )

    raw_origin = request.headers.get("origin")
    if raw_origin is not None and not _is_loopback_origin(raw_origin.strip()):
        log_structured_event(
            event_type="studio_auth_control_blocked",
            message="Blocked local auth control request from non-loopback Origin.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={
                "reason": "non_loopback_origin",
                "origin": redact_pii(raw_origin),
                "path": request.url.path,
            },
        )
        raise HTTPException(
            status_code=403,
            detail="Local auth control endpoints accept only loopback origins.",
        )

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        log_structured_event(
            event_type="studio_auth_control_blocked",
            message="Blocked cross-site local auth control request.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={
                "reason": "cross_site_sec_fetch",
                "sec_fetch_site": sec_fetch_site,
                "path": request.url.path,
            },
        )
        raise HTTPException(
            status_code=403,
            detail="Cross-site requests to local auth control endpoints are prohibited.",
        )


@router.get("/api/studio/auth/status")
async def get_studio_auth_status(response: Response, force: bool = False) -> dict[str, Any]:
    """Probe active Gemini Enterprise ADC or API-key credential health."""
    curr = get_settings()
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return await asyncio.to_thread(_check_gemini_auth_status, curr, force=force)


@router.post("/api/studio/auth/refresh")
async def refresh_studio_auth(
    request: Request,
    response: Response,
    force_switch: bool = False,
) -> dict[str, Any]:
    """Refresh or switch local Google Cloud ADC credentials (loopback-only, disabled on Cloud Run)."""
    _enforce_local_auth_control_guard(request)
    curr = get_settings()
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return await asyncio.to_thread(
        _trigger_local_auth_refresh,
        curr,
        force_switch=force_switch,
    )


@router.post("/api/studio/auth/signout")
async def signout_studio_auth(request: Request, response: Response) -> dict[str, Any]:
    """Revoke local Google Cloud ADC credentials (loopback-only, disabled on Cloud Run)."""
    _enforce_local_auth_control_guard(request)
    curr = get_settings()
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return await asyncio.to_thread(_sign_out_local_auth, curr)
