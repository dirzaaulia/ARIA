"""Tests for owner-only Passkeys (WebAuthn), CF Access JWT zero-click, and `aria open`."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from aria import cli, cli_env
from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app


def _make_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def test_passkey_registration_strictly_owner_only_and_login_rate_limited(tmp_path: Path) -> None:
    db_file = tmp_path / "pk.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        api_token="owner-secret-tok",
        public_url="https://aria.dirzaaulia.com",
        auto_qualify_enabled=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        # 1. Strangers CANNOT register, list, or delete passkeys
        assert client.post("/api/auth/passkeys/register/options").status_code == 401
        assert (
            client.post(
                "/api/auth/passkeys/register/verify",
                json={"challenge_id": "x", "credential": {}},
            ).status_code
            == 401
        )
        assert client.get("/api/auth/passkeys").status_code == 401
        assert client.delete("/api/auth/passkeys/cred-1").status_code == 401

        st0 = client.get("/api/auth/status").json()
        assert st0 == {"authenticated": False, "passkey_enabled": False, "passkey_count": 0}

        # 2. Owner authenticates and registers a passkey
        hdrs = {"Authorization": "Bearer owner-secret-tok", "Origin": "https://aria.dirzaaulia.com"}
        opt_res = client.post("/api/auth/passkeys/register/options", headers=hdrs)
        assert opt_res.status_code == 200
        ch_id = opt_res.json()["challenge_id"]

        fake_reg = SimpleNamespace(
            credential_id=b"cred-bytes-123",
            credential_public_key=b"pubkey-bytes-123",
            sign_count=1,
        )
        with patch("aria.presentation.passkey_service.verify_registration_response", return_value=fake_reg):
            ver_res = client.post(
                "/api/auth/passkeys/register/verify",
                headers=hdrs,
                json={"challenge_id": ch_id, "label": "Owner MacBook", "credential": {"response": {}}},
            )
        assert ver_res.status_code == 200
        cred_id = ver_res.json()["id"]
        assert ver_res.json()["label"] == "Owner MacBook"

        # 3. Public status now reflects passkey_enabled=True
        st1 = client.get("/api/auth/status").json()
        assert st1["passkey_enabled"] is True and st1["authenticated"] is False

        # 4. Passkey login flow issues 30-day HttpOnly cookie
        lopt = client.post(
            "/api/auth/passkeys/login/options", headers={"Origin": "https://aria.dirzaaulia.com"}
        )
        assert lopt.status_code == 200
        lch_id = lopt.json()["challenge_id"]
        fake_auth = SimpleNamespace(new_sign_count=2)
        with patch(
            "aria.presentation.passkey_service.verify_authentication_response", return_value=fake_auth
        ):
            lver = client.post(
                "/api/auth/passkeys/login/verify",
                headers={"Origin": "https://aria.dirzaaulia.com"},
                json={"challenge_id": lch_id, "credential": {"id": cred_id}},
            )
        assert lver.status_code == 200
        assert "aria_session" in lver.cookies
        assert client.get("/api/auth/passkeys").status_code == 200

        # 5. Rate-limit protects passkey login options/verify against brute-force
        client.cookies.clear()
        codes = [
            client.post(
                "/api/auth/passkeys/login/options",
                headers={"Origin": "https://aria.dirzaaulia.com", "X-Forwarded-For": "203.0.113.55"},
            ).status_code
            for _ in range(11)
        ]
        assert codes[:10] == [200] * 10
        assert codes[10] == 429


def test_cf_access_jwt_strict_owner_only(tmp_path: Path) -> None:
    priv = _make_rsa_key()
    db_file = tmp_path / "cf.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        api_token="owner-secret",
        trusted_proxy_emails="owner@example.com",
        cf_access_team_domain="myteam",
        cf_access_aud="aud-tag-123",
        auto_qualify_enabled=False,
    )
    app = create_app(cfg)
    now = datetime.now(UTC)
    owner_jwt = jwt.encode(
        {
            "email": "owner@example.com",
            "aud": ["aud-tag-123"],
            "iss": "https://myteam.cloudflareaccess.com",
            "exp": now + timedelta(minutes=5),
        },
        priv,
        algorithm="RS256",
        headers={"kid": "test-kid-1"},
    )
    stranger_jwt = jwt.encode(
        {
            "email": "stranger@evil.com",
            "aud": ["aud-tag-123"],
            "iss": "https://myteam.cloudflareaccess.com",
            "exp": now + timedelta(minutes=5),
        },
        priv,
        algorithm="RS256",
        headers={"kid": "test-kid-1"},
    )

    fake_key = SimpleNamespace(key=priv.public_key())
    with (
        TestClient(app) as client,
        patch("aria.presentation.cf_access._jwk_client") as mock_client,
    ):
        mock_client.return_value.get_signing_key_from_jwt.return_value = fake_key
        # Plain header without JWT is rejected
        assert (
            client.get(
                "/api/agents/fleet",
                headers={"Cf-Access-Authenticated-User-Email": "owner@example.com"},
            ).status_code
            == 401
        )
        # Valid JWT for stranger email is rejected
        assert (
            client.get("/api/agents/fleet", headers={"Cf-Access-Jwt-Assertion": stranger_jwt}).status_code
            == 401
        )
        # Valid JWT for owner email is accepted (zero-click)
        assert (
            client.get("/api/agents/fleet", headers={"Cf-Access-Jwt-Assertion": owner_jwt}).status_code == 200
        )


def test_cli_aria_open_uses_fragment_and_local_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fake_home() -> Path:
        return tmp_path

    opened: list[str] = []

    def _fake_open(url: str) -> bool:
        opened.append(url)
        return True

    def _probe_false(_host: str, _port: int) -> bool:
        return False

    def _probe_true(_host: str, _port: int) -> bool:
        return True

    monkeypatch.setattr(cli_env.Path, "home", _fake_home)
    monkeypatch.delenv("ARIA_API_TOKEN", raising=False)

    monkeypatch.setattr(cli_env.webbrowser, "open", _fake_open)
    monkeypatch.setattr(cli_env, "probe_tcp", _probe_false)
    assert cli.main(["open"]) == 1

    monkeypatch.setattr(cli_env, "probe_tcp", _probe_true)
    assert cli.main(["open"]) == 0
    assert len(opened) == 1
    assert opened[0].startswith("https://aria.dirzaaulia.com/#local=http://127.0.0.1:8765&token=")
    out_text = capsys.readouterr().out
    assert "[REDACTED]" in out_text
    assert opened[0].split("token=", 1)[1] not in out_text
