"""Pydantic v2 schemas for authentication, caller identity, and staff allowlist CRUD."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.security import Role

StaffRoleLiteral = Literal["admin", "clinician", "asha"]


class AnonymousTokenResponse(BaseModel):
    """Token response issued to anonymous patient sessions."""

    access_token: str
    token_type: str = "bearer"
    anon_id: str
    role: Role = Role.PATIENT
    expires_in: int


class LoginRequest(BaseModel):
    """Credentials payload for staff/registered user login."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class GoogleLoginRequest(BaseModel):
    """Payload containing a Google Identity Services ID token."""

    id_token: str = Field(min_length=1)


class LoginTokenResponse(BaseModel):
    """Token response issued to authenticated registered users."""

    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    email: str | None = None
    role: Role
    display_label: str | None = None
    council: str | None = None
    registration_number: str | None = None
    verified_by_admin: bool = False
    expires_in: int


class AuthMeResponse(BaseModel):
    """Current authenticated caller profile."""

    user_id: str
    subject_type: str
    username: str | None = None
    email: str | None = None
    role: Role
    display_label: str | None = None
    council: str | None = None
    registration_number: str | None = None
    verified_by_admin: bool = False
    is_active: bool = True


class AuthConfigResponse(BaseModel):
    """Non-secret frontend auth configuration."""

    password_login_enabled: bool
    google_client_id: str | None = None


class StaffCreateRequest(BaseModel):
    """Admin request to add a staff member to the role allowlist."""

    email: str = Field(min_length=3, max_length=255)
    role: StaffRoleLiteral
    full_name: str | None = Field(default=None, max_length=120)
    council: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=64)
    is_verified: bool = False
    is_active: bool = True


class StaffUpdateRequest(BaseModel):
    """Admin request to edit, disable/enable, or verify a staff allowlist entry."""

    role: StaffRoleLiteral | None = None
    full_name: str | None = Field(default=None, max_length=120)
    council: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=64)
    is_verified: bool | None = None
    is_active: bool | None = None


class StaffMemberResponse(BaseModel):
    """Staff allowlist entry returned to administrators."""

    id: str
    email: str
    role: StaffRoleLiteral
    full_name: str | None = None
    council: str | None = None
    registration_number: str | None = None
    is_verified: bool
    is_active: bool
    added_by: str | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    linked_user_id: str | None = None
    created_at: datetime
    updated_at: datetime
