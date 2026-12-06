"""Authentication, password hashing, HS256 JWT helpers, and RBAC dependencies."""

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import hashlib
import hmac
import json
import secrets
from typing import Any, Callable
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.models.auth import User

PBKDF2_ITERATIONS = 200_000
PBKDF2_PREFIX = "pbkdf2_sha256"

bearer_scheme = HTTPBearer(auto_error=False)


class Role(StrEnum):
    """Supported authorization roles in ArogyaPath."""

    PATIENT = "patient"
    ASHA = "asha"
    CLINICIAN = "clinician"
    ADMIN = "admin"


class SecurityConfigError(RuntimeError):
    """Raised when required security configuration (such as JWT_SECRET) is missing."""


class TokenError(ValueError):
    """Raised when a JWT token is malformed, expired, or fails verification."""


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated caller identity extracted from a verified JWT."""

    subject_id: str
    subject_type: str
    role: Role
    username: str | None = None


def _b64url_encode(data: bytes) -> str:
    """Encode bytes using unpadded URL-safe base64."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    """Decode an unpadded URL-safe base64 string."""
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(segment + padding)
    except Exception as exc:
        raise TokenError("Invalid base64url segment") from exc


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    if not password:
        raise ValueError("Password must not be empty")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"{PBKDF2_PREFIX}${PBKDF2_ITERATIONS}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
        return False
    try:
        iterations = int(parts[1])
        salt = _b64url_decode(parts[2])
        expected_digest = _b64url_decode(parts[3])
    except (ValueError, TokenError):
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def _require_jwt_secret(secret: str) -> str:
    """Ensure JWT signing secret is configured."""
    if not secret:
        raise SecurityConfigError("JWT_SECRET must be configured")
    return secret


def create_access_token(
    *,
    subject_id: str,
    role: Role,
    subject_type: str,
    secret: str,
    expires_minutes: int,
    username: str | None = None,
    algorithm: str = "HS256",
) -> str:
    """Create a signed HS256 JWT bound to a subject ID and role."""
    if algorithm != "HS256":
        raise SecurityConfigError(f"Unsupported JWT algorithm: {algorithm}")
    signing_key = _require_jwt_secret(secret)
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes)

    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": subject_id,
        "role": role.value,
        "subject_type": subject_type,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    if username is not None:
        payload["username"] = username

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(signing_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str, *, secret: str, algorithm: str = "HS256") -> Principal:
    """Verify and decode an HS256 JWT into a Principal."""
    if algorithm != "HS256":
        raise SecurityConfigError(f"Unsupported JWT algorithm: {algorithm}")
    signing_key = _require_jwt_secret(secret)

    segments = token.split(".")
    if len(segments) != 3:
        raise TokenError("Malformed JWT")

    header_b64, payload_b64, sig_b64 = segments
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TokenError) as exc:
        raise TokenError("Invalid JWT header") from exc

    if header.get("alg") != "HS256":
        raise TokenError("Unexpected JWT algorithm")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(signing_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(sig_b64)
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise TokenError("Invalid JWT signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TokenError) as exc:
        raise TokenError("Invalid JWT payload") from exc

    exp = payload.get("exp")
    if not isinstance(exp, int) or datetime.now(timezone.utc).timestamp() >= exp:
        raise TokenError("JWT has expired")

    subject_id = payload.get("sub")
    role_raw = payload.get("role")
    subject_type = payload.get("subject_type")
    if not isinstance(subject_id, str) or not subject_id:
        raise TokenError("Missing subject claim")
    if subject_type not in {"anon", "user"}:
        raise TokenError("Invalid subject_type claim")
    try:
        role = Role(role_raw)
    except ValueError as exc:
        raise TokenError("Invalid role claim") from exc

    username = payload.get("username")
    if username is not None and not isinstance(username, str):
        raise TokenError("Invalid username claim")

    return Principal(
        subject_id=subject_id,
        subject_type=subject_type,
        role=role,
        username=username,
    )


def create_anonymous_token(settings: Settings) -> tuple[str, str, int]:
    """Generate a random anon_id and short-lived patient token."""
    anon_id = f"anon_{uuid.uuid4().hex}"
    token = create_access_token(
        subject_id=anon_id,
        role=Role.PATIENT,
        subject_type="anon",
        secret=settings.jwt_secret,
        expires_minutes=settings.anon_token_expire_minutes,
        algorithm=settings.jwt_algorithm,
    )
    return anon_id, token, settings.anon_token_expire_minutes * 60


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    """Authenticate the current request using a Bearer JWT."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
        )

    settings: Settings = request.app.state.settings
    try:
        principal = decode_access_token(
            credentials.credentials,
            secret=settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    if principal.subject_type == "user":
        user = db.get(User, principal.subject_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is inactive or missing",
            )

    return principal


def require_roles(*allowed_roles: Role) -> Callable[..., Principal]:
    """Return a FastAPI dependency that enforces role membership."""
    allowed = frozenset(allowed_roles)

    def _role_guard(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions",
            )
        return principal

    return _role_guard
