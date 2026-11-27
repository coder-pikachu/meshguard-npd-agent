"""Secure runtime credential loader backed by Google Cloud Secret Manager.

Secure Secret Management:
- Zero hardcoded API keys or credentials anywhere in source, tests, or IaC.
- Resolves secrets dynamically from Google Cloud Secret Manager with local
  Application Default Credentials (ADC) and environment variable fallback.
- Skips template placeholder project IDs (e.g., 'your-gcp-project-id') and caches
  resolved values so local development never stalls on unconfigured gRPC endpoints.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from meshguard.config.settings import get_settings

_PLACEHOLDER_PROJECT_IDS = frozenset(
    {
        "",
        "your-gcp-project-id",
        "placeholder",
        "example-project",
        "changeme",
    }
)
_SECRET_CACHE: dict[tuple[str, str, str], str] = {}


def _ensure_tls_ca_bundle() -> None:
    """Ensure `SSL_CERT_FILE` is populated on macOS/POSIX so async `httpx` verifies TLS cleanly."""
    if os.environ.get("SSL_CERT_FILE", "").strip():
        return
    system_ca_bundle = Path("/etc/ssl/cert.pem")
    if system_ca_bundle.is_file():
        os.environ["SSL_CERT_FILE"] = str(system_ca_bundle)
        return
    try:
        import certifi

        certifi_bundle = certifi.where()
        if certifi_bundle and Path(certifi_bundle).is_file():
            os.environ["SSL_CERT_FILE"] = certifi_bundle
    except Exception:
        pass


class SecretResolver:
    """Fetches runtime secrets from Google Cloud Secret Manager with safe env fallback."""

    def __init__(
        self,
        gcp_project: str | None = None,
        client: Any | None = None,
    ) -> None:
        settings = get_settings()
        raw_project = (
            settings.google_cloud_project if gcp_project is None else gcp_project
        ).strip()
        self._gcp_project = "" if raw_project in _PLACEHOLDER_PROJECT_IDS else raw_project
        self._client = client

    def _get_sm_client(self) -> Any | None:
        if self._client is not None:
            return self._client
        if not self._gcp_project:
            return None
        try:
            from google.cloud import secretmanager

            self._client = secretmanager.SecretManagerServiceClient()
            return self._client
        except Exception:
            return None

    def get_secret(
        self,
        secret_id: str,
        env_fallback_name: str | None = None,
        version: str = "latest",
        required: bool = False,
    ) -> str | None:
        """Retrieve a secret from GCP Secret Manager first, falling back to env var if unset.

        Args:
            secret_id: Secret Manager resource ID (e.g., 'meshguard-gemini-api-key').
            env_fallback_name: Optional local environment variable name (e.g., 'GEMINI_API_KEY').
            version: Secret version tag, defaults to 'latest'.
            required: Raise RuntimeError if neither Secret Manager nor env var yields a value.

        Returns:
            Resolved secret string (stripped), or None when optional and unconfigured.
        """
        cache_key = (self._gcp_project, secret_id, version)
        if self._client is None and cache_key in _SECRET_CACHE:
            return _SECRET_CACHE[cache_key]

        client = self._get_sm_client()
        project_for_path = self._gcp_project or "local-project"
        if client is not None and secret_id and (self._gcp_project or self._client is not None):
            resource_name = (
                f"projects/{project_for_path}/secrets/{secret_id}/versions/{version}"
            )
            try:
                response = client.access_secret_version(request={"name": resource_name})
                payload = response.payload.data.decode("utf-8").strip()
                if payload:
                    if self._client is None:
                        _SECRET_CACHE[cache_key] = payload
                    return payload
            except Exception:
                # Fall through to local ADC / environment variable fallback.
                pass

        if env_fallback_name:
            env_val = os.environ.get(env_fallback_name, "").strip()
            if env_val:
                return env_val

        if required:
            raise RuntimeError(
                f"Required credential '{secret_id}' could not be resolved from "
                f"Google Cloud Secret Manager or environment variable '{env_fallback_name}'."
            )
        return None

    def configure_genai_environment(self) -> dict[str, str]:
        """Inject resolved credentials and TLS CA bundle into process environment for ADK / GenAI."""
        _ensure_tls_ca_bundle()
        settings = get_settings()
        if settings.google_genai_use_vertexai:
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
            if self._gcp_project:
                os.environ["GOOGLE_CLOUD_PROJECT"] = self._gcp_project
            if settings.google_cloud_location:
                os.environ["GOOGLE_CLOUD_LOCATION"] = settings.google_cloud_location
            return {
                "auth_mode": "vertex_ai_adc",
                "project": self._gcp_project,
                "location": settings.google_cloud_location,
            }

        if os.environ.get("GOOGLE_API_KEY", "").strip():
            return {"auth_mode": "existing_google_api_key", "configured": "true"}

        resolved_key = self.get_secret(
            secret_id=settings.secret_id_gemini_key,
            env_fallback_name="GEMINI_API_KEY",
            required=False,
        )
        if resolved_key:
            os.environ["GOOGLE_API_KEY"] = resolved_key
            return {"auth_mode": "secret_manager_or_env_key", "configured": "true"}
        return {"auth_mode": "adc_or_unauthenticated_local", "configured": "false"}
