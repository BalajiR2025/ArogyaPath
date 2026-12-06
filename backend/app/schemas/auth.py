"""Pydantic v2 schemas for authentication and caller identity."""

from pydantic import BaseModel, Field

from app.core.security import Role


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


class LoginTokenResponse(BaseModel):
    """Token response issued to authenticated registered users."""

    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    role: Role
    expires_in: int
