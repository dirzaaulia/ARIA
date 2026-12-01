"""Public session login/logout router issuing HttpOnly cookies from magic-code or API token."""

import hmac
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from aria.presentation.auth import SESSION_COOKIE_NAME, session_auth_store

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class SessionLoginRequest(BaseModel):
    token: str = ""
    magic_code: str = ""


@router.post("/session")
async def create_session(
    body: SessionLoginRequest, request: Request, response: Response
) -> dict[str, Any]:
    settings = request.app.state.container.settings
    ok = bool(
        (body.magic_code and session_auth_store.consume_magic_code(body.magic_code.strip()))
        or (
            body.token
            and settings.api_token
            and hmac.compare_digest(body.token.strip().encode(), settings.api_token.encode())
        )
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid magic code or API token",
        )

    sid = await session_auth_store.create_session_async()
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sid,
        httponly=True,
        secure=is_https,
        samesite="lax",
        max_age=604800,
        path="/",
    )
    return {"authenticated": True}


@router.delete("/session")
async def delete_session(request: Request, response: Response) -> dict[str, bool]:
    if sid := request.cookies.get(SESSION_COOKIE_NAME):
        await session_auth_store.revoke_session_async(sid)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False}
