"""Passkey (WebAuthn) public login/status & owner-protected registration routers."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from aria.presentation.auth import session_auth_store, verify_api_token
from aria.presentation.passkey_service import (
    begin_login,
    begin_registration,
    finish_login,
    finish_registration,
)
from aria.presentation.routers.auth_routes import set_session_cookie

public_router = APIRouter(prefix="/api/auth", tags=["Auth Passkeys"])
protected_router = APIRouter(
    prefix="/api/auth",
    tags=["Auth Passkeys"],
    dependencies=[Depends(verify_api_token)],
)


class PasskeyVerifyRequest(BaseModel):
    challenge_id: str
    credential: dict[str, Any]
    label: str = "Owner Device"


@public_router.get("/status")
async def auth_status(request: Request) -> dict[str, Any]:
    c = request.app.state.container
    repo = getattr(c, "webauthn_repo", None)
    passkey_count = await repo.count() if repo is not None else 0
    is_authed = False
    try:
        await verify_api_token(request)
        is_authed = True
    except HTTPException:
        is_authed = False
    return {
        "authenticated": is_authed,
        "passkey_enabled": passkey_count > 0,
        "passkey_count": passkey_count,
    }


@public_router.post("/passkeys/login/options")
async def passkey_login_options(request: Request) -> dict[str, Any]:
    c = request.app.state.container
    ch_id, options = await begin_login(c.webauthn_repo, request, c.settings)
    return {"challenge_id": ch_id, "options": options}


@public_router.post("/passkeys/login/verify")
async def passkey_login_verify(
    body: PasskeyVerifyRequest, request: Request, response: Response
) -> dict[str, Any]:
    c = request.app.state.container
    try:
        cred_id = await finish_login(c.webauthn_repo, body.challenge_id, body.credential)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Passkey verification failed"
        ) from exc

    sid = await session_auth_store.create_session_async()
    set_session_cookie(request, response, sid, max_age_s=max(1, c.settings.session_ttl_days) * 86400)
    return {"authenticated": True, "credential_id": cred_id}


@protected_router.get("/passkeys")
async def list_owner_passkeys(request: Request) -> list[dict[str, Any]]:
    c = request.app.state.container
    rows = await c.webauthn_repo.list_all()
    return [
        {
            "id": r.id,
            "label": r.label,
            "created_at": r.created_at.isoformat(),
            "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None,
        }
        for r in rows
    ]


@protected_router.post("/passkeys/register/options")
async def passkey_register_options(request: Request) -> dict[str, Any]:
    c = request.app.state.container
    ch_id, options = await begin_registration(c.webauthn_repo, request, c.settings)
    return {"challenge_id": ch_id, "options": options}


@protected_router.post("/passkeys/register/verify")
async def passkey_register_verify(body: PasskeyVerifyRequest, request: Request) -> dict[str, Any]:
    c = request.app.state.container
    try:
        return await finish_registration(c.webauthn_repo, body.challenge_id, body.label, body.credential)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Registration failed: {exc}"
        ) from exc


@protected_router.delete("/passkeys/{cred_id}")
async def delete_owner_passkey(cred_id: str, request: Request) -> dict[str, bool]:
    c = request.app.state.container
    ok = await c.webauthn_repo.delete(cred_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passkey not found")
    return {"deleted": True}
