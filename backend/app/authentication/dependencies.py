from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.authentication.jwt import (
    InvalidAccessTokenError,
    JWTConfigurationError,
    decode_access_token,
)
from app.database.database import get_db
from app.models.user import User
from app.schemas.user import UserRole

_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None:
        raise _unauthorized()

    try:
        claims = decode_access_token(credentials.credentials)
        user_id = UUID(claims["sub"])
    except (InvalidAccessTokenError, ValueError):
        raise _unauthorized() from None
    except JWTConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        ) from exc

    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


def require_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    if not allowed_roles:
        raise ValueError("At least one role must be specified.")

    def role_dependency(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions.",
            )
        return current_user

    return role_dependency


require_chat_access = require_roles("student")
require_book_access = require_roles("student", "admin")
require_resource_access = require_roles("student", "admin")
require_book_management = require_roles("admin")
require_resource_management = require_roles("admin")
