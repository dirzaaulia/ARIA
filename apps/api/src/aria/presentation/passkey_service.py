"""Owner-only WebAuthn Passkey registration & login service ($0, zero external IdP)."""

import json
import secrets
import time
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.webauthn_repo import WebAuthnRepo


class ChallengeStore:
    """In-memory single-use WebAuthn challenge store (TTL=120s)."""

    def __init__(self, ttl_s: float = 120.0) -> None:
        self._ttl = ttl_s
        self._items: dict[str, tuple[bytes, str, str, float]] = {}

    def issue(self, rp_id: str, origin: str) -> tuple[str, bytes]:
        now = time.monotonic()
        self._items = {k: v for k, v in self._items.items() if v[3] > now}
        raw = secrets.token_bytes(32)
        b64 = bytes_to_base64url(raw)
        self._items[b64] = (raw, rp_id, origin, now + self._ttl)
        return b64, raw

    def consume(self, challenge_b64: str) -> tuple[bytes, str, str] | None:
        entry = self._items.pop(challenge_b64, None)
        if entry is None or entry[3] <= time.monotonic():
            return None
        return entry[0], entry[1], entry[2]


challenge_store = ChallengeStore(ttl_s=120.0)


def _allowed_origins(request: Request, settings: Settings) -> set[str]:
    origins = {o.strip().rstrip("/") for o in settings.cors_origins.split(",") if o.strip()}
    if settings.public_url.strip():
        origins.add(settings.public_url.strip().rstrip("/"))
    if req_host := (request.headers.get("host") or request.url.netloc):
        scheme = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
        origins.add(f"{scheme}://{req_host}".rstrip("/"))
    return origins


def resolve_rp_and_origin(request: Request, settings: Settings) -> tuple[str, str]:
    allowed = _allowed_origins(request, settings)
    raw_origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not raw_origin:
        scheme = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
        host = request.headers.get("host") or request.url.netloc or "localhost"
        raw_origin = f"{scheme}://{host}".rstrip("/")
    if raw_origin not in allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Untrusted WebAuthn origin")
    rp_id = urlparse(raw_origin).hostname or "localhost"
    return rp_id, raw_origin


async def begin_registration(
    repo: WebAuthnRepo, request: Request, settings: Settings
) -> tuple[str, dict[str, Any]]:
    if await repo.count() >= max(1, settings.passkey_max_credentials):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Max owner passkeys reached")
    rp_id, origin = resolve_rp_and_origin(request, settings)
    existing = await repo.list_all()
    exclude = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(r.id)) for r in existing]
    ch_b64, ch_bytes = challenge_store.issue(rp_id, origin)
    opts = generate_registration_options(
        rp_id=rp_id,
        rp_name=settings.passkey_rp_name,
        user_id=b"aria-owner",
        user_name="owner",
        user_display_name="A.R.I.A. Owner",
        challenge=ch_bytes,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=exclude,
    )
    return ch_b64, json.loads(options_to_json(opts))


async def finish_registration(
    repo: WebAuthnRepo, challenge_b64: str, label: str, credential: dict[str, Any]
) -> dict[str, Any]:
    entry = challenge_store.consume(challenge_b64)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expired or invalid challenge")
    ch_bytes, rp_id, origin = entry
    verified = verify_registration_response(
        credential=credential,
        expected_challenge=ch_bytes,
        expected_rp_id=rp_id,
        expected_origin=origin,
        require_user_verification=True,
    )
    cred_id = bytes_to_base64url(verified.credential_id)
    transports = list(credential.get("response", {}).get("transports") or [])
    row = await repo.save(
        cred_id=cred_id,
        label=label,
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
        transports=transports,
    )
    return {"id": row.id, "label": row.label, "created_at": row.created_at.isoformat()}


async def begin_login(repo: WebAuthnRepo, request: Request, settings: Settings) -> tuple[str, dict[str, Any]]:
    creds = await repo.list_all()
    if not creds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No owner passkeys registered")
    rp_id, origin = resolve_rp_and_origin(request, settings)
    allow = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(r.id)) for r in creds]
    ch_b64, ch_bytes = challenge_store.issue(rp_id, origin)
    opts = generate_authentication_options(
        rp_id=rp_id,
        challenge=ch_bytes,
        allow_credentials=allow,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return ch_b64, json.loads(options_to_json(opts))


async def finish_login(repo: WebAuthnRepo, challenge_b64: str, credential: dict[str, Any]) -> str:
    entry = challenge_store.consume(challenge_b64)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expired or invalid challenge")
    ch_bytes, rp_id, origin = entry
    cred_id = str(credential.get("id") or "")
    row = await repo.get(cred_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown passkey")
    verified = verify_authentication_response(
        credential=credential,
        expected_challenge=ch_bytes,
        expected_rp_id=rp_id,
        expected_origin=origin,
        credential_public_key=row.public_key,
        credential_current_sign_count=row.sign_count,
        require_user_verification=True,
    )
    await repo.update_sign_count(row.id, verified.new_sign_count)
    return row.id
