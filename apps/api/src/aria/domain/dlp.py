"""Pure domain Data Loss Prevention (DLP): sensitive file detection, host dir guards & secret scrubbing."""

import re
from pathlib import PurePath
from typing import Any

SAFE_ENV_TEMPLATES: frozenset[str] = frozenset(
    {".env.example", ".env.sample", ".env.template", "example.env"}
)

_SENSITIVE_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        "local.env",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
        "credentials.json",
        "google-services.json",
        "googleservice-info.plist",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "secrets.yaml",
        "secrets.yml",
        "keystore.properties",
    }
)

_SENSITIVE_EXTS: frozenset[str] = frozenset({".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"})
_SENSITIVE_DIR_SEGMENTS: frozenset[str] = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".aria"})
_BLOCKED_ABS_PREFIXES: tuple[str, ...] = (
    "/etc",
    "/private/etc",
    "/system",
    "/root/.ssh",
    "c:/windows",
    "c:/programdata",
    "c:/program files",
    "c:/program files (x86)",
)

_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{25,}|"
    r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"AKIA[0-9A-Z]{16}|aria_[A-Za-z0-9_-]{16,})\b"
)
_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]{12,}")
_BASIC_URL_RE = re.compile(r"(https?://)([^/\s:@]+):([^/\s@]+)@")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_KV_SECRET_RE = re.compile(
    r"(?i)\b([A-Za-z0-9_]*(?:API_KEY|SECRET|PASSWORD|PASSWD|ACCESS_TOKEN|PRIVATE_KEY|TOKEN))"
    r"\s*([=:])\s*(['\"]?)([^\s'\",}\[\]]{8,})\3"
)
_SENSITIVE_KEY_WORDS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "private_key",
)


def _norm(path: str) -> str:
    return path.strip().strip("\"'`").replace("\\", "/").lower()


def is_sensitive_file_path(path: str) -> bool:
    """Return True if path points to a secrets, private key, or credential file."""
    cleaned = _norm(path)
    if not cleaned:
        return False
    pure = PurePath(cleaned)
    name = pure.name
    if any(part in _SENSITIVE_DIR_SEGMENTS for part in pure.parts):
        return True
    if name in SAFE_ENV_TEMPLATES:
        return False
    if name in _SENSITIVE_NAMES or name.startswith(".env.") or name.endswith(".env"):
        return True
    if name.startswith("service-account") and name.endswith(".json"):
        return True
    return pure.suffix in _SENSITIVE_EXTS


def is_blocked_host_dir(path: str) -> bool:
    """Return True if host directory is an OS system dir or user credential store."""
    cleaned = _norm(path).rstrip("/")
    if not cleaned:
        return False
    parts = PurePath(cleaned).parts
    if any(seg in _SENSITIVE_DIR_SEGMENTS for seg in parts):
        return True
    if "/.config/gcloud" in cleaned or cleaned.endswith("/.config/gcloud"):
        return True
    return any(cleaned == p or cleaned.startswith(f"{p}/") for p in _BLOCKED_ABS_PREFIXES)


def redact_secrets(text: str) -> str:
    """Scrub private keys, API tokens, JWTs, Basic credentials, and secret assignments."""
    if not text:
        return text
    out = _PEM_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    out = _KNOWN_TOKEN_RE.sub("[REDACTED]", out)
    out = _BEARER_RE.sub(r"\1 [REDACTED]", out)
    out = _BASIC_URL_RE.sub(r"\1[REDACTED]@", out)
    out = _JWT_RE.sub("[REDACTED_JWT]", out)
    out = _KV_SECRET_RE.sub(r"\1\2\3[REDACTED]\3", out)
    return out


def redact_payload(obj: Any) -> Any:
    """Recursively redact secrets in nested dicts/lists/tuples/strings."""
    if isinstance(obj, str):
        return redact_secrets(obj)
    if isinstance(obj, dict):
        cleaned: dict[Any, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(w in kl for w in _SENSITIVE_KEY_WORDS) and isinstance(v, str) and v.strip():
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_payload(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_payload(x) for x in obj]
    if isinstance(obj, tuple):
        return tuple(redact_payload(x) for x in obj)
    return obj
