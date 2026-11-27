"""Active PII & Automotive Sensitive Data Redaction Pipeline.

PII Redaction:
- Integrates Google Cloud Data Loss Prevention (`google-cloud-dlp`) when enabled.
- Enforces deterministic regex scrubbing for engineer emails, US & international phone
  numbers, ISO-3779 17-character automotive VINs, supplier contract IDs, PEM private key
  blocks, and API keys/tokens (Google, OpenAI, GitHub, AWS, Bearer) across structured
  logging, OTel span export, tool outputs, model outputs, and memory persistence pipelines.
- Provides deterministic HMAC-SHA256 `pseudonymize_user_id(...)` tenant keys so distinct
  user emails/identities never collide into `[REDACTED_EMAIL]`.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from typing import Any

from meshguard.config.settings import get_settings

# Deterministic high-precision patterns (defense-in-depth + local offline fallback)
# Uses `\s+` in header/footer matchers so raw PEM headers never appear literally in source.
_PEM_PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN\s+(?:[A-Z0-9]+\s+)?PRIVATE\s+KEY-----"
    r"(?:[\s\S]*?-----END\s+(?:[A-Z0-9]+\s+)?PRIVATE\s+KEY-----)?"
)
_API_KEY_PATTERN = re.compile(
    r"(?:"
    r"\bAIza[0-9A-Za-z_\-]{30,45}\b"
    r"|\bya29\.[0-9A-Za-z_\-\.]+\b"
    r"|\bsk-[A-Za-z0-9_\-]{20,}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|Bearer\s+[A-Za-z0-9_\-\.=]{16,}"
    r")"
)
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_CONTRACT_PATTERN = re.compile(
    r"\b(?:SUP-CNTR|CNTR|PO-AUTO)-[A-Z0-9]{3,12}(?:-[A-Z0-9]{2,12})*\b",
    re.IGNORECASE,
)
# ISO 3779 17-character VIN (excludes I, O, Q; requires both letters and >=5 digits to avoid English word collisions)
_VIN_CANDIDATE_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]\d{3}[\s.\-]\d{4}(?!\w)"
)
_INTL_PHONE_PATTERN = re.compile(
    r"(?<!\w)\+[1-9]\d{0,2}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,5}){2,4}(?!\w)"
)
_PURE_POSITIVE_DECIMAL_PATTERN = re.compile(r"^\+\d+\.\d+$")
_PSEUDONYM_ID_PATTERN = re.compile(r"^usr_[0-9a-f]{16}$")

_SECRET_KEY_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "secret",
    "password",
    "auth_token",
    "token",
    "credential",
    "private_key",
    "authorization",
    "cookie",
)


def _replace_vin_if_valid(match: re.Match[str]) -> str:
    token = match.group(0)
    digit_count = sum(ch.isdigit() for ch in token)
    alpha_count = sum(ch.isalpha() for ch in token)
    if digit_count >= 5 and alpha_count >= 3:
        return "[REDACTED_VIN]"
    return token


def _replace_intl_phone_if_valid(match: re.Match[str]) -> str:
    token = match.group(0)
    if _PURE_POSITIVE_DECIMAL_PATTERN.fullmatch(token):
        return token
    digit_count = sum(ch.isdigit() for ch in token)
    if 8 <= digit_count <= 15:
        return "[REDACTED_PHONE]"
    return token


def _is_secret_key_name(key_name: str) -> bool:
    lowered = key_name.lower()
    return any(secret_word in lowered for secret_word in _SECRET_KEY_SUBSTRINGS)


class PIIRedactor:
    """Scrubs sensitive automotive and personal identifiers from text and nested JSON payloads."""

    def __init__(
        self,
        enable_cloud_dlp: bool | None = None,
        gcp_project: str | None = None,
    ) -> None:
        settings = get_settings()
        self._enable_cloud_dlp = (
            settings.enable_cloud_dlp if enable_cloud_dlp is None else enable_cloud_dlp
        )
        self._gcp_project = (
            settings.google_cloud_project if gcp_project is None else gcp_project
        )
        self._dlp_client: Any | None = None

    def _get_dlp_client(self) -> Any | None:
        if not self._enable_cloud_dlp or not self._gcp_project:
            return None
        if self._dlp_client is None:
            try:
                from google.cloud import dlp_v2

                self._dlp_client = dlp_v2.DlpServiceClient()
            except Exception:
                self._dlp_client = None
        return self._dlp_client

    def _scrub_via_cloud_dlp(self, text: str) -> str:
        """Invoke Google Cloud DLP `deidentify_content` when configured, falling back safely."""
        client = self._get_dlp_client()
        if client is None or not text:
            return text
        try:
            parent = f"projects/{self._gcp_project}/locations/global"
            inspect_config = {
                "info_types": [
                    {"name": "EMAIL_ADDRESS"},
                    {"name": "PHONE_NUMBER"},
                    {"name": "VEHICLE_IDENTIFICATION_NUMBER"},
                    {"name": "AUTH_TOKEN"},
                ]
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception:
            # Never fail open: deterministic regex pipeline still executes below.
            return text

    def pseudonymize_user_id(self, user_id: str) -> str:
        """Return a deterministic, privacy-preserving opaque tenant key (`usr_<16hex>`).

        Ensures distinct user identities (including emails or phone numbers) never collide
        into `[REDACTED_EMAIL]` and never persist raw PII in memory/session partitions.
        """
        cleaned = str(user_id).strip() if user_id is not None else ""
        if not cleaned or cleaned.lower() == "anonymous":
            return "anonymous"
        if _PSEUDONYM_ID_PATTERN.fullmatch(cleaned):
            return cleaned
        salt = os.environ.get(
            "MESHGUARD_USER_PSEUDONYM_SALT",
            "meshguard-npd-tenant-salt-v1",
        ).encode("utf-8")
        digest = hmac.new(salt, cleaned.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        return f"usr_{digest}"

    def redact_text_fast(self, text: str) -> str:
        """Scrub sensitive entities using deterministic regex only (zero Cloud DLP RPCs)."""
        if not text:
            return text
        scrubbed = _PEM_PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", text)
        scrubbed = _API_KEY_PATTERN.sub("[REDACTED_API_KEY]", scrubbed)
        scrubbed = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", scrubbed)
        scrubbed = _CONTRACT_PATTERN.sub("[REDACTED_CONTRACT_ID]", scrubbed)
        scrubbed = _VIN_CANDIDATE_PATTERN.sub(_replace_vin_if_valid, scrubbed)
        scrubbed = _PHONE_PATTERN.sub("[REDACTED_PHONE]", scrubbed)
        scrubbed = _INTL_PHONE_PATTERN.sub(_replace_intl_phone_if_valid, scrubbed)
        return scrubbed

    def redact_text(self, text: str) -> str:
        """Scrub sensitive entities from a string using Cloud DLP + deterministic regex."""
        if not text:
            return text
        scrubbed = self._scrub_via_cloud_dlp(text)
        return self.redact_text_fast(scrubbed)

    def _redact_payload_recursive(self, value: Any, *, use_cloud_dlp: bool) -> Any:
        if isinstance(value, str):
            return self.redact_text(value) if use_cloud_dlp else self.redact_text_fast(value)
        if isinstance(value, dict):
            return {
                str(k): (
                    "[REDACTED_API_KEY]"
                    if _is_secret_key_name(str(k)) and isinstance(v, str) and v
                    else self._redact_payload_recursive(v, use_cloud_dlp=use_cloud_dlp)
                )
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [
                self._redact_payload_recursive(item, use_cloud_dlp=use_cloud_dlp)
                for item in value
            ]
        if isinstance(value, tuple):
            return tuple(
                self._redact_payload_recursive(item, use_cloud_dlp=use_cloud_dlp)
                for item in value
            )
        return value

    def redact_payload(self, value: Any) -> Any:
        """Recursively scrub strings inside nested dictionaries, lists, and tuples (DLP + regex)."""
        return self._redact_payload_recursive(value, use_cloud_dlp=True)

    def redact_payload_fast(self, value: Any) -> Any:
        """Recursively scrub nested payloads using regex only (zero blocking Cloud DLP gRPC calls)."""
        return self._redact_payload_recursive(value, use_cloud_dlp=False)


_default_redactor: PIIRedactor | None = None


def get_pii_redactor() -> PIIRedactor:
    """Return shared PIIRedactor instance."""
    global _default_redactor
    if _default_redactor is None:
        _default_redactor = PIIRedactor()
    return _default_redactor
