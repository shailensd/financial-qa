"""
Sign-in with Clerk.

The frontend signs users in with Clerk and sends the session token as
`Authorization: Bearer <jwt>`. Here we verify it against the Clerk instance's
public keys (JWKS) and use the token's `sub` (the Clerk user id) as the owner of
everything the user creates.

Auth is on when `CLERK_PUBLISHABLE_KEY` is set. Without it the API runs in
single-user mode: no sign-in, and all data has no owner (`owner_id` NULL), as
before Clerk was added.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional

import jwt
from fastapi import HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool

from app.config import frontend_api_from_publishable_key, settings  # noqa: F401  (re-exported)

logger = logging.getLogger(__name__)

# Allowed clock difference between Clerk and this server, in seconds.
LEEWAY_SECONDS = 10


@dataclass(frozen=True)
class CurrentUser:
    """The caller. `id` is the Clerk user id, or None in single-user mode."""

    id: Optional[str]

    def session(self, session_id: str) -> str:
        """Namespace a client-chosen session id so users can never share or read each other's sessions."""
        return f"{self.id}:{session_id}" if self.id else session_id


SINGLE_USER = CurrentUser(id=None)


def auth_enabled() -> bool:
    return bool(settings.clerk_publishable_key)


def issuer() -> str:
    return f"https://{frontend_api_from_publishable_key(settings.clerk_publishable_key)}"


def authorized_parties() -> List[str]:
    """Origins allowed to use a token (its `azp` claim). Defaults to the CORS origins."""
    raw = settings.clerk_authorized_parties or settings.cors_origins
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    # Keys are cached in-process; Clerk rotates them rarely.
    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600, timeout=10)


async def _signing_key(token: str):
    """Public key that signed `token`, from the Clerk instance's JWKS (network on first use)."""
    client = _jwks_client(f"{issuer()}/.well-known/jwks.json")
    return (await run_in_threadpool(client.get_signing_key_from_jwt, token)).key


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"},
    )


async def verify_token(token: str) -> str:
    """Return the Clerk user id for a valid session token, or raise 401."""
    try:
        key = await _signing_key(token)
    except jwt.PyJWKClientConnectionError as e:
        logger.error(f"Could not fetch Clerk signing keys: {e}")
        raise HTTPException(status_code=503, detail="Sign-in is temporarily unavailable. Try again shortly.")
    except jwt.PyJWTError:
        raise _unauthorized("Invalid session token. Sign in again.")
    try:
        claims = jwt.decode(
            token, key, algorithms=["RS256"], issuer=issuer(), leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "sub", "iss"], "verify_aud": False},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Your session expired. Sign in again.")
    except jwt.PyJWTError:
        raise _unauthorized("Invalid session token. Sign in again.")

    azp = claims.get("azp")
    if azp and azp.rstrip("/") not in authorized_parties():
        raise _unauthorized("This session token was issued for another site.")
    if claims.get("sts") == "pending":
        raise _unauthorized("Finish signing in first.")
    return claims["sub"]


async def get_current_user(request: Request) -> CurrentUser:
    """FastAPI dependency: the signed-in user, or SINGLE_USER when auth is off."""
    if not auth_enabled():
        return SINGLE_USER
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("Sign in to continue.")
    return CurrentUser(id=await verify_token(token.strip()))
