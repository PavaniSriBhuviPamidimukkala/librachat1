from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_SECRET

ALGORITHM = "HS256"
_ALLOWED_ROLES = {"student", "admin"}


class JWTConfigurationError(RuntimeError):
    pass


class InvalidAccessTokenError(ValueError):
    pass


def _get_secret() -> str:
    if len(JWT_SECRET.encode("utf-8")) < 32:
        raise JWTConfigurationError(
            "JWT_SECRET must be configured with at least 32 bytes."
        )
    if ACCESS_TOKEN_EXPIRE_MINUTES <= 0:
        raise JWTConfigurationError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")
    return JWT_SECRET


def validate_jwt_configuration() -> None:
    _get_secret()


def create_access_token(
    subject: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    if role not in _ALLOWED_ROLES:
        raise ValueError("Unsupported user role.")

    now = datetime.now(timezone.utc)
    expires_at = now + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    claims = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": expires_at,
    }
    return jwt.encode(claims, _get_secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            _get_secret(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "role", "iat", "exp"]},
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidAccessTokenError("Invalid or expired access token.") from exc

    if (
        not isinstance(claims.get("sub"), str)
        or claims.get("role") not in _ALLOWED_ROLES
    ):
        raise InvalidAccessTokenError("Invalid access token claims.")

    return claims
