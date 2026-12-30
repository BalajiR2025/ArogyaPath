"""Authentication endpoints: anonymous sessions, dev password login, Google OAuth, and /auth/me."""

from datetime import datetime, timezone
import re
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import (
    Principal,
    Role,
    create_access_token,
    create_anonymous_token,
    get_current_principal,
    verify_password,
)
from app.models.auth import RoleAllowlist, User
from app.schemas.auth import (
    AnonymousTokenResponse,
    AuthConfigResponse,
    AuthMeResponse,
    GoogleLoginRequest,
    LoginRequest,
    LoginTokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

VALID_GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
DISABLED_PASSWORD_HASH = "google_oauth_only_disabled"


def _normalize_email(raw: str) -> str:
    return raw.strip().lower()


def _username_from_email(email: str) -> str:
    local = email.split("@", 1)[0]
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", local)[:48] or "user"
    return cleaned


def _unique_username(db: Session, base: str) -> str:
    candidate = base[:64]
    if db.execute(select(User.id).where(User.username == candidate)).scalar_one_or_none() is None:
        return candidate
    suffix = uuid.uuid4().hex[:6]
    return f"{base[:57]}_{suffix}"


def verify_google_id_token(token: str, client_id: str) -> dict[str, Any]:
    """Verify a Google ID token signature, audience, issuer, expiry, and email_verified claim."""
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured",
        )
    try:
        claims = google_id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=client_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Google ID token",
        ) from exc

    issuer = str(claims.get("iss") or "")
    if issuer not in VALID_GOOGLE_ISSUERS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token issuer",
        )
    if claims.get("email_verified") is not True:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google email must be verified",
        )
    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "").strip()
    if not email or not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token missing email or subject",
        )
    return dict(claims)


def is_password_login_allowed(settings: Settings) -> bool:
    """Allow password login only when explicitly enabled outside production."""
    return bool(settings.allow_password_login) and settings.environment.strip().lower() != "production"


@router.get("/config", response_model=AuthConfigResponse, status_code=status.HTTP_200_OK)
def get_auth_config(request: Request) -> AuthConfigResponse:
    """Expose non-secret auth mode configuration for the frontend."""
    settings: Settings = request.app.state.settings
    return AuthConfigResponse(
        password_login_enabled=is_password_login_allowed(settings),
        google_client_id=settings.google_client_id.strip() or None,
    )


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
    """Authenticate a staff or registered user with username/email and password (dev only)."""
    settings: Settings = request.app.state.settings
    audit = AuditRepository(db)

    if not is_password_login_allowed(settings):
        audit.log(
            actor=body.username,
            actor_role="anonymous",
            action="auth.password_login_blocked",
            payload={"environment": settings.environment},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password login is disabled in this environment",
        )

    identifier = body.username.strip()
    user = db.execute(select(User).where(User.username == identifier)).scalar_one_or_none()
    if user is None and "@" in identifier:
        user = db.execute(
            select(User).where(User.email == _normalize_email(identifier))
        ).scalar_one_or_none()

    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        audit.log(
            actor=identifier,
            actor_role="anonymous",
            action="auth.login_failed",
            payload={"username": identifier},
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
        payload={"username": user.username, "method": "password"},
        commit=True,
    )
    return LoginTokenResponse(
        access_token=token,
        user_id=user.id,
        username=user.username,
        email=user.email,
        role=role,
        display_label=user.display_label,
        council=user.council,
        registration_number=user.registration_number,
        verified_by_admin=user.verified_by_admin,
        expires_in=settings.user_token_expire_minutes * 60,
    )


@router.post("/google", response_model=LoginTokenResponse, status_code=status.HTTP_200_OK)
def login_with_google(
    body: GoogleLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> LoginTokenResponse:
    """Authenticate with Google ID token; roles come exclusively from role_allowlist."""
    settings: Settings = request.app.state.settings
    verifier = getattr(request.app.state, "google_token_verifier", None) or verify_google_id_token
    claims = verifier(body.id_token, settings.google_client_id.strip())

    email = _normalize_email(str(claims["email"]))
    google_sub = str(claims["sub"]).strip()
    audit = AuditRepository(db)

    allow_entry = db.execute(
        select(RoleAllowlist).where(RoleAllowlist.email == email)
    ).scalar_one_or_none()

    bootstrap_email = _normalize_email(settings.bootstrap_admin_email)
    if allow_entry is None and bootstrap_email and email == bootstrap_email:
        allow_entry = RoleAllowlist(
            email=email,
            role=Role.ADMIN.value,
            full_name=str(claims.get("name") or "").strip()[:120] or "Bootstrap Admin",
            is_verified=True,
            is_active=True,
            added_by="bootstrap_env",
            verified_by="bootstrap_env",
            verified_at=datetime.now(timezone.utc),
        )
        db.add(allow_entry)
        db.flush()
        audit.log(
            actor="system",
            actor_role="system",
            action="allowlist.bootstrap_admin_added",
            payload={"email": email},
        )

    if allow_entry is not None and not allow_entry.is_active:
        audit.log(
            actor=email,
            actor_role="anonymous",
            action="auth.google_login_disabled",
            payload={"email": email},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff account is disabled",
        )

    assigned_role = Role(allow_entry.role) if allow_entry is not None else Role.PATIENT

    user = db.execute(select(User).where(User.google_sub == google_sub)).scalar_one_or_none()
    if user is None:
        user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()

    if user is None:
        user = User(
            username=_unique_username(db, _username_from_email(email)),
            email=email,
            google_sub=google_sub,
            role=assigned_role.value,
            password_hash=DISABLED_PASSWORD_HASH,
            display_label=(
                allow_entry.full_name
                if allow_entry and allow_entry.full_name
                else (str(claims.get("name") or "").strip()[:100] or None)
                if assigned_role != Role.PATIENT
                else None
            ),
            council=allow_entry.council if allow_entry else None,
            registration_number=allow_entry.registration_number if allow_entry else None,
            verified_by_admin=allow_entry.is_verified if allow_entry else False,
            is_active=True,
        )
        db.add(user)
        db.flush()
    else:
        user.google_sub = google_sub
        user.email = email
        user.role = assigned_role.value
        if allow_entry is not None:
            if allow_entry.full_name:
                user.display_label = allow_entry.full_name
            user.council = allow_entry.council
            user.registration_number = allow_entry.registration_number
            user.verified_by_admin = allow_entry.is_verified
            user.is_active = allow_entry.is_active
        else:
            # Non-allowlisted accounts always stay patients regardless of prior state.
            user.verified_by_admin = False
        db.flush()

    token = create_access_token(
        subject_id=user.id,
        role=assigned_role,
        subject_type="user",
        username=user.username,
        secret=settings.jwt_secret,
        expires_minutes=settings.user_token_expire_minutes,
        algorithm=settings.jwt_algorithm,
    )
    audit.log(
        actor=user.id,
        actor_role=assigned_role.value,
        action="auth.google_login",
        payload={"email": email, "role": assigned_role.value},
        commit=True,
    )
    return LoginTokenResponse(
        access_token=token,
        user_id=user.id,
        username=user.username,
        email=user.email,
        role=assigned_role,
        display_label=user.display_label,
        council=user.council,
        registration_number=user.registration_number,
        verified_by_admin=user.verified_by_admin,
        expires_in=settings.user_token_expire_minutes * 60,
    )


@router.get("/me", response_model=AuthMeResponse, status_code=status.HTTP_200_OK)
def get_me(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    """Return the authenticated caller's role and profile details."""
    if principal.subject_type != "user":
        return AuthMeResponse(
            user_id=principal.subject_id,
            subject_type=principal.subject_type,
            role=principal.role,
            is_active=True,
        )
    user = db.get(User, principal.subject_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return AuthMeResponse(
        user_id=user.id,
        subject_type="user",
        username=user.username,
        email=user.email,
        role=Role(user.role),
        display_label=user.display_label,
        council=user.council,
        registration_number=user.registration_number,
        verified_by_admin=user.verified_by_admin,
        is_active=user.is_active,
    )
