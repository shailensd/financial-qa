"""Sign Clerk-like session tokens locally, so auth tests never touch the network."""

import base64
import time
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth
from app.config import settings

FRONTEND_API = "example-app.clerk.accounts.dev"
PUBLISHABLE_KEY = "pk_test_" + base64.b64encode(f"{FRONTEND_API}$".encode()).decode().rstrip("=")
ISSUER = f"https://{FRONTEND_API}"
ORIGIN = "http://localhost:5173"

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make_token(sub="user_a", *, key=PRIVATE_KEY, iss=ISSUER, azp=ORIGIN, expires_in=60, **extra):
    now = int(time.time())
    claims = {"sub": sub, "iss": iss, "iat": now - 5, "nbf": now - 5, "exp": now + expires_in, "sid": "sess_1", **extra}
    if azp is not None:
        claims["azp"] = azp
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-kid"})


def bearer(sub="user_a", **kw):
    return {"Authorization": f"Bearer {make_token(sub, **kw)}"}


@contextmanager
def clerk_enabled(signing_key=None):
    """Turn sign-in on with a fake Clerk instance whose public key is ours."""
    key = signing_key or AsyncMock(return_value=PRIVATE_KEY.public_key())
    with patch.object(settings, "clerk_publishable_key", PUBLISHABLE_KEY), \
         patch.object(settings, "clerk_authorized_parties", None), \
         patch.object(settings, "cors_origins", ORIGIN), \
         patch.object(auth, "_signing_key", key):
        yield key
