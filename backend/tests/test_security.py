"""Tests for authentication, JWT verification, password hashing, and RBAC."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    Role,
    SecurityConfigError,
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.models.auth import User


def _create_user(db: Session, *, username: str, role: Role, password: str, active: bool = True) -> User:
    user = User(
        username=username,
        role=role.value,
        password_hash=hash_password(password),
        is_active=active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_password_hashing_and_verification() -> None:
    hashed = hash_password("correct-horse-battery")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("correct-horse-battery", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("anything", "malformed-hash") is False

    with pytest.raises(ValueError):
        hash_password("")


def test_jwt_create_decode_and_tamper_detection() -> None:
    secret = "test-only-ephemeral-signing-key"
    token = create_access_token(
        subject_id="anon_123",
        role=Role.PATIENT,
        subject_type="anon",
        secret=secret,
        expires_minutes=10,
    )
    principal = decode_access_token(token, secret=secret)
    assert principal.subject_id == "anon_123"
    assert principal.role == Role.PATIENT
    assert principal.subject_type == "anon"

    # Tampered signature must fail
    header, payload, sig = token.split(".")
    bad_sig = ("A" if sig[0] != "A" else "B") + sig[1:]
    with pytest.raises(TokenError):
        decode_access_token(f"{header}.{payload}.{bad_sig}", secret=secret)

    # Expired token must fail
    expired = create_access_token(
        subject_id="anon_123",
        role=Role.PATIENT,
        subject_type="anon",
        secret=secret,
        expires_minutes=-1,
    )
    with pytest.raises(TokenError):
        decode_access_token(expired, secret=secret)

    # Empty secret must fail
    with pytest.raises(SecurityConfigError):
        create_access_token(
            subject_id="u1",
            role=Role.ADMIN,
            subject_type="user",
            secret="",
            expires_minutes=5,
        )


def test_anonymous_auth_issues_distinct_short_lived_tokens(
    client: TestClient, test_settings: Settings
) -> None:
    r1 = client.post("/auth/anonymous")
    r2 = client.post("/auth/anonymous")
    assert r1.status_code == 200
    assert r2.status_code == 200

    b1 = r1.json()
    b2 = r2.json()
    assert b1["role"] == "patient"
    assert b1["anon_id"].startswith("anon_")
    assert b1["anon_id"] != b2["anon_id"]
    assert b1["expires_in"] == test_settings.anon_token_expire_minutes * 60

    principal = decode_access_token(b1["access_token"], secret=test_settings.jwt_secret)
    assert principal.subject_id == b1["anon_id"]
    assert principal.subject_type == "anon"
    assert principal.role == Role.PATIENT


def test_staff_login_and_admin_route_role_checks(
    client: TestClient, db_session: Session
) -> None:
    _create_user(db_session, username="asha_u", role=Role.ASHA, password="asha-pw-test")
    _create_user(db_session, username="clinician_u", role=Role.CLINICIAN, password="clin-pw-test")
    _create_user(db_session, username="admin_u", role=Role.ADMIN, password="admin-pw-test")
    _create_user(
        db_session,
        username="disabled_u",
        role=Role.ADMIN,
        password="disabled-pw",
        active=False,
    )

    # Unauthenticated request rejected
    assert client.get("/admin/status").status_code == 401

    # Wrong password and disabled user rejected
    assert (
        client.post("/auth/login", json={"username": "admin_u", "password": "wrong"}).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login", json={"username": "disabled_u", "password": "disabled-pw"}
        ).status_code
        == 401
    )

    # Anonymous patient forbidden from admin routes
    anon_token = client.post("/auth/anonymous").json()["access_token"]
    assert (
        client.get("/admin/status", headers={"Authorization": f"Bearer {anon_token}"}).status_code
        == 403
    )

    # ASHA and clinician forbidden from admin routes
    for uname, pwd in [("asha_u", "asha-pw-test"), ("clinician_u", "clin-pw-test")]:
        tok = client.post("/auth/login", json={"username": uname, "password": pwd}).json()[
            "access_token"
        ]
        assert (
            client.get("/admin/status", headers={"Authorization": f"Bearer {tok}"}).status_code
            == 403
        )
        assert (
            client.get(
                "/admin/audit-log/verify", headers={"Authorization": f"Bearer {tok}"}
            ).status_code
            == 403
        )

    # Admin allowed
    admin_tok = client.post(
        "/auth/login", json={"username": "admin_u", "password": "admin-pw-test"}
    ).json()["access_token"]
    resp = client.get("/admin/status", headers={"Authorization": f"Bearer {admin_tok}"})
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"
