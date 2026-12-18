"""Bearer-token (JWT) authentication and role checks."""

import time
from dataclasses import dataclass

import jwt
from flask import current_app, g, request

from .errors import ApiError, ErrorCode

ALGORITHM = "HS256"  # fixed, never read from the token, so "alg: none" cannot be used
CUSTOMER, ADMIN = "customer", "admin"
DEFAULT_USER_ID = 1  # who the caller is when authentication is switched off


@dataclass(frozen=True)
class Identity:
    """Who is calling: a user id and a role."""
    user_id: int
    role: str


def issue_token(secret, user_id, role, lifetime_seconds, **claim_overrides):
    """Sign a token for a user. `claim_overrides` lets tests forge a bad one."""
    now = int(time.time())
    claims = {"sub": str(user_id), "role": role, "iat": now, "exp": now + lifetime_seconds}
    claims.update(claim_overrides)
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def _unauthorized(message):
    return ApiError(401, ErrorCode.UNAUTHORIZED, message)


def authenticate():
    """Blueprint hook: decide who is calling, or reject the request.

    With AUTH_ENABLED=true the caller must present a valid, unexpired token. With it off
    nothing is checked: the caller is an administrator acting as the user named in the
    optional X-User-Id header.
    """
    store = current_app.config["STORE"]
    g.identity = (_identity_from_token(store.jwt_secret) if store.auth_enabled
                  else _identity_from_header())


def _identity_from_token(secret):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("A bearer token is required.")
    try:
        claims = jwt.decode(token.strip(), secret, algorithms=[ALGORITHM],
                            options={"require": ["exp", "sub", "role"]})
        identity = Identity(int(claims["sub"]), claims["role"])
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token has expired.") from None
    except (jwt.InvalidTokenError, ValueError):
        raise _unauthorized("Token is invalid.") from None
    if identity.role not in (CUSTOMER, ADMIN):
        raise _unauthorized("Token is invalid.")
    return identity


def _identity_from_header():
    """Open mode: an administrator acting as the user in X-User-Id (default DEFAULT_USER_ID)."""
    value = request.headers.get("X-User-Id", str(DEFAULT_USER_ID))
    if not value.isdecimal() or int(value) < 1:
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, "X-User-Id must be a positive integer.")
    return Identity(int(value), ADMIN)


def require_admin():
    """Blueprint hook, run after authenticate(): the role comes from the token."""
    if g.identity.role != ADMIN:
        raise ApiError(403, ErrorCode.FORBIDDEN, "The admin role is required.")


def current_user_id():
    """The caller's user id, as decided by authenticate()."""
    return g.identity.user_id
