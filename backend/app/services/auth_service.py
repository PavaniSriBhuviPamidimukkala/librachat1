from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.authentication.jwt import create_access_token, validate_jwt_configuration
from app.authentication.password import hash_password, verify_password
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


def register_user(db: Session, request: RegisterRequest) -> User:
    validate_jwt_configuration()
    user = User(
        name=request.name,
        email=str(request.email).lower(),
        password_hash=hash_password(request.password.get_secret_value()),
        role="student",
        department=request.department,
    )
    db.add(user)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyRegisteredError from exc

    db.refresh(user)
    return user


def authenticate_user(db: Session, request: LoginRequest) -> str:
    email = str(request.email).lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))

    if user is None or not verify_password(
        request.password.get_secret_value(), user.password_hash
    ):
        raise InvalidCredentialsError

    return create_access_token(str(user.id), user.role)
