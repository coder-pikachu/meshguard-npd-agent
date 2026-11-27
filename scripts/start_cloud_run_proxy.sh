#!/usr/bin/env bash
# ==============================================================================
# MeshGuard NPD — Local Authenticated Cloud Run Proxy Launcher
# Tunnels local browser traffic (`http://127.0.0.1:8080/studio`) to the
# IAM-protected (`--no-allow-unauthenticated`) Cloud Run service using your
# active `gcloud` OIDC identity token.
#
# Dual-Mode Support:
# 1. Defaults on macOS to a pure-Python ASGI OIDC streaming proxy
#    (`.venv/bin/python` + `httpx` + `uvicorn`, auto-refreshing OIDC tokens
#    every 45 minutes and stripping browser `Origin`/`Referer` headers so
#    Cloud Run GFE IAM never rejects ES module scripts or POST requests with
#    `403 Forbidden`).
# 2. Uses native `gcloud run services proxy` when `MESHGUARD_USE_NATIVE_PROXY=1`
#    (or by default on non-macOS Linux environments when `cloud-run-proxy` exists).
# ==============================================================================
set -euo pipefail

# Non-Interactive Automation Mode
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if ! command -v gcloud >/dev/null 2>&1; then
  for sdk_bin in "${HOME}/Developer/downloads/google-cloud-sdk/bin" "${HOME}/google-cloud-sdk/bin" "/opt/homebrew/share/google-cloud-sdk/bin"; do
    if [[ -x "${sdk_bin}/gcloud" ]]; then
      export PATH="${sdk_bin}:${PATH}"
      break
    fi
  done
fi

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "[ERROR] No Google Cloud project ID configured. Set GOOGLE_CLOUD_PROJECT or run 'gcloud config set project <PROJECT_ID>'." >&2
  exit 1
fi
REGION="${CLOUD_RUN_REGION:-us-central1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-meshguard-npd-studio}"
PROXY_PORT="${PROXY_PORT:-8080}"

ACTIVE_ACCOUNT="$(gcloud auth list --filter=status:ACTIVE --format="value(account)" | head -n 1 || true)"
if [[ -z "${ACTIVE_ACCOUNT}" ]]; then
  echo "[ERROR] No active gcloud account found. Authenticate first with: gcloud auth login" >&2
  exit 1
fi

if [[ "${PROXY_PORT}" == "8080" ]] && command -v lsof >/dev/null 2>&1; then
  if lsof -iTCP:8080 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[INFO] Local port 8080 is already bound; auto-selecting fallback port 8081."
    PROXY_PORT="8081"
  fi
fi

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format="value(status.url)")"

if [[ -z "${SERVICE_URL}" ]]; then
  echo "[ERROR] Could not resolve Cloud Run service '${SERVICE_NAME}' in ${PROJECT_ID}/${REGION}." >&2
  exit 1
fi

echo "=============================================================================="
echo " Starting Authenticated Cloud Run Local Proxy"
echo "------------------------------------------------------------------------------"
echo " Active Identity : ${ACTIVE_ACCOUNT}"
echo " Project / Region: ${PROJECT_ID} / ${REGION}"
echo " Cloud Run Origin: ${SERVICE_URL}"
echo " Studio Web UI   : http://127.0.0.1:${PROXY_PORT}/studio"
echo " ADK Dev UI      : http://127.0.0.1:${PROXY_PORT}/dev-ui/"
echo "=============================================================================="

OS_NAME="$(uname -s 2>/dev/null || echo unknown)"
USE_NATIVE_PROXY="${MESHGUARD_USE_NATIVE_PROXY:-}"
if [[ -z "${USE_NATIVE_PROXY}" ]]; then
  if [[ "${OS_NAME}" == "Darwin" ]]; then
    USE_NATIVE_PROXY="0"
  else
    USE_NATIVE_PROXY="1"
  fi
fi

GCLOUD_BIN_DIR="$(dirname "$(command -v gcloud)")"
if [[ "${USE_NATIVE_PROXY}" == "1" ]] && { [[ -x "${GCLOUD_BIN_DIR}/cloud-run-proxy" ]] || command -v cloud-run-proxy >/dev/null 2>&1; }; then
  echo "[INFO] Using native gcloud cloud-run-proxy (MESHGUARD_USE_NATIVE_PROXY=1)..."
  exec gcloud run services proxy "${SERVICE_NAME}" \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --port="${PROXY_PORT}"
fi

echo "[INFO] Starting pure-Python ASGI OIDC streaming proxy (auto-refreshes token every 45m; set MESHGUARD_USE_NATIVE_PROXY=1 for Go proxy)..."
PY_BIN="${REPO_ROOT}/.venv/bin/python"
if [[ ! -x "${PY_BIN}" ]]; then
  PY_BIN="python3"
fi

export MESHGUARD_REMOTE_ORIGIN="${SERVICE_URL}"
export MESHGUARD_GCLOUD_BIN="$(command -v gcloud)"

exec "${PY_BIN}" - "${PROXY_PORT}" << 'PY'
import os, subprocess, sys, time
import httpx, uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

ORIGIN = os.environ["MESHGUARD_REMOTE_ORIGIN"].rstrip("/")
GCLOUD = os.environ["MESHGUARD_GCLOUD_BIN"]
PORT = int(sys.argv[1])

_token_cache = {"token": "", "expires_at": 0.0}
HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}
# Strip browser Origin, Referer, sec-fetch-*, and incoming Authorization so Cloud Run's
# GFE IAM layer never rejects ES module imports or POST calls with 403 Forbidden.
STRIPPED_REQUEST_HEADERS = HOP_HEADERS | {
    "authorization",
    "origin",
    "referer",
    "sec-fetch-site",
    "sec-fetch-mode",
    "sec-fetch-dest",
}


def get_oidc_token(force_refresh: bool = False) -> str:
    now = time.monotonic()
    if not force_refresh and _token_cache["token"] and now < _token_cache["expires_at"]:
        return _token_cache["token"]
    tok = subprocess.check_output([GCLOUD, "auth", "print-identity-token"], text=True).strip()
    _token_cache["token"] = tok
    _token_cache["expires_at"] = now + 2700.0  # Refresh every 45 minutes
    return tok


client = httpx.AsyncClient(
    base_url=ORIGIN,
    timeout=httpx.Timeout(300.0, connect=20.0),
    follow_redirects=False,
)


def _rewrite_location_header(resp_headers: dict[str, str]) -> None:
    for key in list(resp_headers.keys()):
        if key.lower() == "location" and resp_headers[key].startswith(ORIGIN):
            resp_headers[key] = resp_headers[key][len(ORIGIN):] or "/"


async def proxy_all(request: Request) -> Response:
    path_qs = request.url.path
    if request.url.query:
        path_qs = f"{path_qs}?{request.url.query}"

    fwd_headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in STRIPPED_REQUEST_HEADERS
    }
    fwd_headers["Authorization"] = f"Bearer {get_oidc_token()}"
    body = await request.body()

    req = client.build_request(request.method, path_qs, headers=fwd_headers, content=body)
    upstream = await client.send(req, stream=True)

    if upstream.status_code == 401:
        await upstream.aclose()
        fwd_headers["Authorization"] = f"Bearer {get_oidc_token(force_refresh=True)}"
        req = client.build_request(request.method, path_qs, headers=fwd_headers, content=body)
        upstream = await client.send(req, stream=True)

    content_type = upstream.headers.get("content-type", "").lower()
    is_sse = "text/event-stream" in content_type or request.url.path.endswith("/run_sse")

    if is_sse:
        sse_headers = {
            k: v for k, v in upstream.headers.items() if k.lower() not in HOP_HEADERS
        }
        _rewrite_location_header(sse_headers)
        sse_headers = {
            k: v for k, v in sse_headers.items() if k.lower() != "cache-control"
        }
        sse_headers["Cache-Control"] = "no-cache"
        sse_headers["X-Accel-Buffering"] = "no"

        async def stream_sse():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()

        return StreamingResponse(
            stream_sse(),
            status_code=upstream.status_code,
            headers=sse_headers,
        )

    # httpx.aread() decodes Content-Encoding automatically while preserving raw binary
    # payloads (.stl, .png, .ico) byte-for-byte; strip content-encoding to avoid double decode.
    payload = await upstream.aread()
    await upstream.aclose()

    resp_headers = {
        k: v
        for k, v in upstream.headers.items()
        if k.lower() not in HOP_HEADERS and k.lower() != "content-encoding"
    }
    _rewrite_location_header(resp_headers)

    lower_path = request.url.path.lower()
    if (
        lower_path.endswith((".js", ".mjs", ".css"))
        or lower_path.startswith("/studio/static/")
        or lower_path in {"/studio", "/studio/"}
    ):
        resp_headers = {
            k: v
            for k, v in resp_headers.items()
            if k.lower() not in {"cache-control", "expires", "etag"}
        }
        resp_headers["Cache-Control"] = "no-cache"

    return Response(content=payload, status_code=upstream.status_code, headers=resp_headers)


proxy_app = Starlette(
    routes=[
        Route("/", proxy_all, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]),
        Route("/{path:path}", proxy_all, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]),
    ]
)

if __name__ == "__main__":
    uvicorn.run(proxy_app, host="127.0.0.1", port=PORT, log_level="info")
PY
