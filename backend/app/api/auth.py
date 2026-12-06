"""Authentication endpoints (anonymous patient sessions and staff login)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import (
    Role,
    create_access_token,
    create_anonymous_token,
    verify_password,
)
from app.models.auth import User
from app.schemas.auth import AnonymousTokenResponse, LoginRequest, LoginTokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/anonymous", response_model=AnonymousTokenResponse, status_code=status.HTTP_200_OK)
def issue_anonymous_token(
    request: Request,
    db: Session = Depends(get_db),
) -> AnonymousTokenResponse:
    """Issue a short-lived patient token bound to a random pseudonymous anon_id."""
    settings: Settings = request.app.state.settings
    anon_id, token, expires_in = create_anonymous_token(settings)
    AuditRepository(db).log(
        actor=anon_id,
        actor_role=Role.PATIENT.value,
        action="auth.anonymous_issued",
        payload={"subject_type": "anon"},
        commit=True,
    )
    return AnonymousTokenResponse(
        access_token=token,
        anon_id=anon_id,
        role=Role.PATIENT,
        expires_in=expires_in,
    )


@router.post("/login", response_model=LoginTokenResponse, status_code=status.HTTP_200_OK)
def login_user(
    body: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> LoginTokenResponse:
    """Authenticate a staff or registered user with username and password."""
    settings: Settings = request.app.state.settings
    user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
    audit = AuditRepository(db)

    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        audit.log(
            actor=body.username,
            actor_role="anonymous",
            action="auth.login_failed",
            payload={"username": body.username},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    role = Role(user.role)
    token = create_access_token(
        subject_id=user.id,
        role=role,
        subject_type="user",
        username=user.username,
        secret=settings.jwt_secret,
        expires_minutes=settings.user_token_expire_minutes,
        algorithm=settings.jwt_algorithm,
    )
    audit.log(
        actor=user.id,
        actor_role=role.value,
        action="auth.login_succeeded",
        payload={"username": user.username},
        commit=True,
    )
    return LoginTokenResponse(
        access_token=token,
        user_id=user.id,
        username=user.username,
        role=role,
        expires_in=settings.user_token_expire_minutes * 60,
    )
