"""Admin-protected endpoints for role verification and filtered audit inspection."""

from datetime import datetime, timezone
import os
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.llm.router import LLMRouterProvider, load_providers_config
from app.models.auth import AuditLog
from app.models.llm_usage import LLMDailyUsage
from app.schemas.audit import AuditEntryResponse, AuditVerificationResponse

router = APIRouter(prefix="/admin", tags=["admin"])


def _parse_iso_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/status")
def admin_status(
    principal: Principal = Depends(require_roles(Role.ADMIN)),
) -> dict[str, str]:
    """Return admin portal status for authenticated admin callers."""
    return {
        "status": "ok",
        "actor_id": principal.subject_id,
        "role": principal.role.value,
    }


@router.get("/audit-log", response_model=list[AuditEntryResponse])
def list_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[AuditEntryResponse]:
    """List append-only audit log entries for admin review."""
    entries = AuditRepository(db).list_entries(limit=limit, offset=offset)
    return [AuditEntryResponse.model_validate(entry) for entry in entries]


@router.get("/audit", response_model=list[AuditEntryResponse])
def query_filtered_audit(
    case_id: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[AuditEntryResponse]:
    """Filter append-only audit log entries by case, rule, actor, action, and date range."""
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if actor:
        stmt = stmt.where(AuditLog.actor_id == actor)
    if action:
        stmt = stmt.where(AuditLog.action.contains(action))
    if case_id:
        stmt = stmt.where(AuditLog.payload_json.contains(case_id))
    if rule_id:
        stmt = stmt.where(AuditLog.payload_json.contains(rule_id))
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= _parse_iso_dt(date_from))
    if date_to:
        stmt = stmt.where(AuditLog.created_at <= _parse_iso_dt(date_to))

    rows = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
    return [AuditEntryResponse.model_validate(entry) for entry in rows]


@router.get("/audit/verify", response_model=AuditVerificationResponse)
def verify_audit_chain_portal(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> AuditVerificationResponse:
    """Verify the cryptographic hash chain for the admin/clinician portal."""
    result = AuditRepository(db).verify_chain()
    return AuditVerificationResponse(
        valid=result.valid,
        checked_count=result.checked_count,
        broken_at_id=result.broken_at_id,
        reason=result.reason,
    )


@router.get("/audit-log/verify", response_model=AuditVerificationResponse)
def verify_audit_log(
    _principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> AuditVerificationResponse:
    """Verify the cryptographic hash chain across the entire audit_log table (admin only)."""
    result = AuditRepository(db).verify_chain()
    return AuditVerificationResponse(
        valid=result.valid,
        checked_count=result.checked_count,
        broken_at_id=result.broken_at_id,
        reason=result.reason,
    )


@router.get("/coverage-report")
def get_admin_coverage_report(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return exact counts and never-rounded-up percentages of approved/verified items."""
    from math import floor
    from app.models.facility import Facility
    from app.models.triage import Rule
    from app.schemes.eligibility import load_scheme_rules
    from app.triage.loader import load_rules

    def _pct_floor(num: int, den: int) -> float:
        if den <= 0:
            return 0.0
        return floor((num / den) * 1000.0) / 10.0

    db_codes = db.execute(select(Rule.rule_code).where(Rule.status != "retired").distinct()).scalars().all()
    total_rules = len(db_codes) if db_codes else len(load_rules())
    approved_rules = len(
        db.execute(select(Rule.rule_code).where(Rule.status == "approved").distinct()).scalars().all()
    )

    load_scheme_rules.cache_clear()
    scheme_rules = [r for r in load_scheme_rules() if r.status != "retired"]
    total_schemes = len(scheme_rules)
    verified_schemes = sum(1 for r in scheme_rules if r.status == "approved")

    all_facs = db.execute(select(Facility)).scalars().all()
    total_facs = len(all_facs)
    verified_facs = sum(1 for f in all_facs if f.confidence_tier == "verified")
    major_facs = [f for f in all_facs if f.is_major]
    total_major = len(major_facs)
    verified_major = sum(1 for f in major_facs if f.confidence_tier == "verified")

    return {
        "triage_rules": {
            "approved": approved_rules,
            "total": total_rules,
            "percent": _pct_floor(approved_rules, total_rules),
        },
        "scheme_rules": {
            "verified": verified_schemes,
            "total": total_schemes,
            "percent": _pct_floor(verified_schemes, total_schemes),
        },
        "major_hospitals": {
            "verified": verified_major,
            "total": total_major,
            "percent": _pct_floor(verified_major, total_major),
        },
        "all_facilities": {
            "verified": verified_facs,
            "total": total_facs,
            "percent": _pct_floor(verified_facs, total_facs),
        },
    }


@router.get("/llm-providers")
def list_llm_provider_health(
    request: Request,
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return per-provider health, daily usage, and failure counts (never exposes API keys)."""
    active = getattr(request.app.state, "llm_provider", None)
    if isinstance(active, LLMRouterProvider):
        return active.get_health_snapshot()

    settings = get_settings()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    configs = load_providers_config(settings.llm_providers_config or None)
    out: list[dict[str, Any]] = []
    for cfg in configs:
        rows = db.execute(
            select(LLMDailyUsage).where(
                LLMDailyUsage.provider == cfg.name,
                LLMDailyUsage.usage_date == today,
            )
        ).scalars().all()
        used_total = sum(int(r.request_count) for r in rows)
        fail_total = sum(int(r.failure_count) for r in rows)
        env_attr = cfg.api_key_env.lower()
        has_key = bool(
            (getattr(settings, env_attr, "") if cfg.api_key_env and hasattr(settings, env_attr) else "")
            or (os.environ.get(cfg.api_key_env, "") if cfg.api_key_env else "")
        )
        out.append(
            {
                "name": cfg.name,
                "model": cfg.model,
                "priority": cfg.priority,
                "enabled": cfg.enabled,
                "external_synthetic_only": cfg.external_synthetic_only,
                "has_api_key": has_key,
                "tasks": list(cfg.tasks),
                "rpm_limit": cfg.rpm,
                "rpd_limit": cfg.rpd,
                "requests_used_today": used_total,
                "recent_failures": fail_total,
                "circuit_open": False,
                "cooldown_remaining_seconds": 0.0,
                "keys": [
                    {
                        "alias": r.key_alias,
                        "status": r.status,
                        "cooldown_until": r.cooldown_until.isoformat() if r.cooldown_until else None,
                        "requests_used_today": int(r.request_count),
                        "recent_failures": int(r.failure_count),
                    }
                    for r in rows
                ],
            }
        )
    return out
