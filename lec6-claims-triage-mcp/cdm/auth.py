"""Caller authentication (SEC-07) and approver assertions (SEC-05).

Lab issuer: HS256 JWTs signed with keys read from mounted secret files; one key for caller tokens, a separate
one for approver assertions. Expiry is checked against the server clock so tests can inject time.

Implements: T-011, T-024, SEC-05, SEC-07, SEC-21.
"""

from __future__ import annotations

import contextvars
from dataclasses import dataclass
from typing import Any

import jwt
from mcp.server.auth.provider import AccessToken

from cdm.settings import AUDIENCE, CALLERS, ISSUER, Settings

CALLER_MAX_LIFETIME_S = 900
ASSERTION_MAX_LIFETIME_S = 300
APPROVING_ROLES = {"adjuster", "supervisor"}

# Set per HTTP request by the outer middleware; the verifier writes the refusal reason into it.
auth_failure: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar("auth_failure", default=None)


class AssertionInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _decode(token: str, key: bytes, settings: Settings, max_lifetime: int, required: list[str]) -> dict[str, Any]:
    claims = jwt.decode(
        token, key, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
        options={"require": required, "verify_exp": False, "verify_iat": False, "verify_nbf": False},
    )
    now = settings.now().timestamp()
    if not isinstance(claims.get("exp"), int) or not isinstance(claims.get("iat"), int):
        raise jwt.InvalidTokenError("bad_times")
    if claims["exp"] <= now:
        raise jwt.ExpiredSignatureError("expired")
    if claims["exp"] - claims["iat"] > max_lifetime or claims["iat"] > now + 60:
        raise jwt.InvalidTokenError("lifetime")
    return claims


class CallerTokenVerifier:
    """MCP ``TokenVerifier``: a valid token yields an ``AccessToken`` whose ``client_id`` is the caller."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def verify_token(self, token: str) -> AccessToken | None:
        reason = "invalid"
        try:
            claims = _decode(token, self.settings.caller_key, self.settings, CALLER_MAX_LIFETIME_S,
                             ["exp", "iat", "aud", "iss", "client_id"])
            if claims["client_id"] in CALLERS:
                return AccessToken(token=token, client_id=claims["client_id"], scopes=[], expires_at=claims["exp"],
                                   resource=AUDIENCE)
            reason = "unknown_client"
        except jwt.ExpiredSignatureError:
            reason = "expired"
        except jwt.InvalidAudienceError:
            reason = "wrong_audience"
        except jwt.InvalidSignatureError:
            reason = "bad_signature"
        except jwt.PyJWTError as exc:
            reason = "lifetime" if "lifetime" in str(exc) else "invalid"
        holder = auth_failure.get()
        if holder is not None:
            holder["reason"] = reason
        return None


@dataclass(frozen=True)
class Approver:
    sub: str
    roles: tuple[str, ...]


def verify_assertion(token: str | None, settings: Settings) -> Approver:
    if not token:
        raise AssertionInvalid("missing")
    try:
        claims = _decode(token, settings.approver_key, settings, ASSERTION_MAX_LIFETIME_S,
                         ["exp", "iat", "aud", "iss", "sub", "roles", "auth_time"])
    except jwt.ExpiredSignatureError as exc:
        raise AssertionInvalid("expired") from exc
    except jwt.PyJWTError as exc:
        raise AssertionInvalid("invalid") from exc
    roles = claims.get("roles")
    if not isinstance(roles, list) or not APPROVING_ROLES.intersection(roles):
        raise AssertionInvalid("no_approving_role")
    if not isinstance(claims.get("auth_time"), int) or not isinstance(claims["sub"], str) or len(claims["sub"]) > 128:
        raise AssertionInvalid("invalid")
    return Approver(sub=claims["sub"], roles=tuple(str(r) for r in roles))


# -- lab issuer (used by scripts/mint_token.py and tests) -------------------------------------------------


def mint_caller_token(key: bytes, client_id: str, *, now: int, lifetime: int = 600, audience: str = AUDIENCE) -> str:
    return jwt.encode({"iss": ISSUER, "aud": audience, "client_id": client_id, "sub": client_id,
                       "iat": now, "exp": now + lifetime}, key, algorithm="HS256")


def mint_assertion(key: bytes, sub: str, *, now: int, roles: list[str] | None = None, lifetime: int = 240,
                   audience: str = AUDIENCE) -> str:
    return jwt.encode({"iss": ISSUER, "aud": audience, "sub": sub, "roles": roles or ["adjuster"],
                       "auth_time": now - 30, "iat": now, "exp": now + lifetime}, key, algorithm="HS256")
