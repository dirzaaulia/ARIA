"""Cryptographic Cloudflare Access JWT verification via cached JWKS ($0)."""

from functools import lru_cache

import jwt


@lru_cache(maxsize=4)
def _jwk_client(certs_url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(certs_url, cache_keys=True, lifespan=3600)


def normalize_cf_team_url(team_domain: str) -> str:
    raw = team_domain.strip().rstrip("/")
    if not raw:
        return ""
    if raw.startswith("https://"):
        return raw
    if "." in raw:
        return f"https://{raw}"
    return f"https://{raw}.cloudflareaccess.com"


def verify_cf_access_jwt(
    token: str,
    team_domain: str,
    aud: str,
    allowed_emails: set[str],
) -> str | None:
    """Verify Cloudflare Access RS256 assertion and match email against owner allowlist."""
    issuer = normalize_cf_team_url(team_domain)
    if not token or not issuer or not aud or not allowed_emails:
        return None
    try:
        client = _jwk_client(f"{issuer}/cdn-cgi/access/certs")
        signing_key = client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=aud,
            issuer=issuer,
        )
        email = str(claims.get("email", "")).strip().lower()
        return email if email and email in allowed_emails else None
    except Exception:
        return None
