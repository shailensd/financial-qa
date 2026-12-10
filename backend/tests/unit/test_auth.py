from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import auth
from tests.auth_helpers import (
    FRONTEND_API, ISSUER, OTHER_KEY, PUBLISHABLE_KEY, bearer, clerk_enabled, make_token,
)


def _request(headers=None):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw})


def test_frontend_api_from_publishable_key():
    assert auth.frontend_api_from_publishable_key(PUBLISHABLE_KEY) == FRONTEND_API
    assert auth.frontend_api_from_publishable_key(PUBLISHABLE_KEY.replace("pk_test_", "pk_live_")) == FRONTEND_API


@pytest.mark.parametrize("bad", ["", "sk_test_abc", "pk_test_!!!", "pk_prod_ZXhhbXBsZS5jb20k", "pk_test_bm9kb2xsYXI="])
def test_rejects_malformed_publishable_keys(bad):
    with pytest.raises(ValueError):
        auth.frontend_api_from_publishable_key(bad)


def test_settings_reject_a_malformed_key():
    from app.config import Settings
    with pytest.raises(ValueError):
        Settings(CLERK_PUBLISHABLE_KEY="sk_test_secret", _env_file=None)
    assert Settings(CLERK_PUBLISHABLE_KEY="  ", _env_file=None).clerk_publishable_key is None


def test_settings_accept_the_vite_name_for_the_key(monkeypatch):
    from app.config import Settings
    monkeypatch.delenv("CLERK_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("VITE_CLERK_PUBLISHABLE_KEY", PUBLISHABLE_KEY)
    assert Settings(_env_file=None).clerk_publishable_key == PUBLISHABLE_KEY
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", PUBLISHABLE_KEY.replace("pk_test_", "pk_live_"))
    assert Settings(_env_file=None).clerk_publishable_key.startswith("pk_live_")   # the backend name wins


def test_settings_load_at_import_with_a_key_set(tmp_path):
    """Regression: validating the key once imported app.auth, a circular import that silently left settings None."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "CLERK_PUBLISHABLE_KEY": PUBLISHABLE_KEY}
    code = "import app.config as c; assert c.settings is not None; print(c.settings.clerk_publishable_key[:8])"
    backend = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env={**env, "PYTHONPATH": backend},
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "pk_test_"


def test_session_ids_are_namespaced_per_user():
    assert auth.CurrentUser("user_a").session("abc") == "user_a:abc"
    assert auth.SINGLE_USER.session("abc") == "abc"


@pytest.mark.asyncio
async def test_single_user_mode_needs_no_token():
    assert await auth.get_current_user(_request()) is auth.SINGLE_USER


@pytest.mark.asyncio
async def test_valid_token_gives_the_clerk_user():
    with clerk_enabled():
        user = await auth.get_current_user(_request(bearer("user_123")))
    assert user.id == "user_123"


@pytest.mark.asyncio
@pytest.mark.parametrize("headers, message", [
    ({}, "Sign in to continue."),
    ({"Authorization": "Basic abc"}, "Sign in to continue."),
    ({"Authorization": "Bearer "}, "Sign in to continue."),
    ({"Authorization": "Bearer not-a-jwt"}, "Invalid session token"),
])
async def test_missing_or_garbled_tokens_are_401(headers, message):
    with clerk_enabled(AsyncMock(side_effect=jwt.DecodeError("bad"))):
        with pytest.raises(HTTPException) as e:
            await auth.get_current_user(_request(headers))
    assert e.value.status_code == 401 and message in e.value.detail
    assert e.value.headers == {"WWW-Authenticate": "Bearer"}


@pytest.mark.asyncio
@pytest.mark.parametrize("token_kwargs, message", [
    ({"expires_in": -60}, "expired"),
    ({"key": OTHER_KEY}, "Invalid session token"),
    ({"iss": "https://evil.clerk.accounts.dev"}, "Invalid session token"),
    ({"azp": "https://evil.example"}, "another site"),
    ({"sts": "pending"}, "Finish signing in"),
])
async def test_bad_tokens_are_401(token_kwargs, message):
    with clerk_enabled():
        with pytest.raises(HTTPException) as e:
            await auth.verify_token(make_token(**token_kwargs))
    assert e.value.status_code == 401 and message in e.value.detail


@pytest.mark.asyncio
async def test_token_without_azp_is_accepted():
    with clerk_enabled():
        assert await auth.verify_token(make_token("user_x", azp=None)) == "user_x"


@pytest.mark.asyncio
async def test_unreachable_clerk_is_503_not_401():
    with clerk_enabled(AsyncMock(side_effect=jwt.PyJWKClientConnectionError("down"))):
        with pytest.raises(HTTPException) as e:
            await auth.verify_token(make_token())
    assert e.value.status_code == 503


def test_issuer_and_authorized_parties():
    with clerk_enabled():
        assert auth.issuer() == ISSUER
        assert auth.authorized_parties() == ["http://localhost:5173"]
