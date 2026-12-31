"""FastAPI application factory, middleware, health check, and error handling."""

from contextlib import asynccontextmanager
import logging
import time
from typing import AsyncIterator
import uuid

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import (
    admin,
    admin_facilities,
    admin_rules,
    admin_schemes,
    admin_staff,
    asha,
    auth,
    clinician,
    consents,
    facilities,
    pathway,
    schemes,
    triage,
)
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, create_session_factory, get_db
from app.core.logging import configure_logging, request_id_ctx
from app.core.retention import purge_expired_triage_pii
from app.core.security_middleware import SecurityGuardMiddleware, SlidingWindowRateLimiter
from app.facilities.index import FacilityIndex
from app.llm.base import LLMProvider
from app.llm.factory import create_llm_provider
from app.models.auth import User
from app.models.facility import Facility
from app.models.triage import Rule
from app.pathway.reminders import ReminderScheduler, create_notification_provider
from app.triage.loader import load_rules

logger = logging.getLogger("arogyapath.api")
_UNSET = object()


def create_app(
    settings: Settings | None = None,
    *,
    llm_provider: LLMProvider | None | object = _UNSET,
) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    engine = create_db_engine(resolved_settings.database_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        scheduler: ReminderScheduler | None = None
        try:
            with app_instance.state.session_factory() as session:
                try:
                    insp = inspect(app_instance.state.engine)
                    if insp.has_table("facilities"):
                        cols = {c["name"] for c in insp.get_columns("facilities")}
                        if "is_major" not in cols:
                            session.execute(
                                text("ALTER TABLE facilities ADD COLUMN is_major BOOLEAN NOT NULL DEFAULT 0")
                            )
                            session.commit()
                    app_instance.state.facility_index.refresh_from_db(session)
                    if resolved_settings.retention_purge_enabled:
                        purge_expired_triage_pii(
                            session, retention_days=resolved_settings.triage_retention_days
                        )
                except SQLAlchemyError:
                    pass
            if resolved_settings.reminder_scheduler_enabled:
                provider = create_notification_provider(resolved_settings)
                scheduler = ReminderScheduler(
                    session_factory=app_instance.state.session_factory,
                    provider=provider,
                    interval_seconds=resolved_settings.reminder_poll_seconds,
                )
                scheduler.start()
            app_instance.state.reminder_scheduler = scheduler
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown()
            app_instance.state.engine.dispose()

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.facility_index = FacilityIndex()
    app.state.rate_limiter = SlidingWindowRateLimiter()
    app.state.llm_provider = (
        create_llm_provider(resolved_settings, session_factory=session_factory)
        if llm_provider is _UNSET
        else llm_provider
    )

    app.add_middleware(
        SecurityGuardMiddleware,
        limiter=app.state.rate_limiter,
        rate_limit_enabled=resolved_settings.rate_limit_enabled,
        general_rpm=resolved_settings.rate_limit_requests_per_minute,
        auth_rpm=resolved_settings.rate_limit_auth_per_minute,
        max_request_bytes=resolved_settings.max_request_bytes,
        max_upload_bytes=resolved_settings.max_upload_bytes,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_and_logging_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_ctx.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(
                "http_request",
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or request_id_ctx.get()
        logger.exception(
            "unhandled_exception",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "request_id": request_id,
                }
            },
        )
        headers = {"X-Request-ID": request_id} if request_id else {}
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "Internal server error",
                "request_id": request_id,
            },
            headers=headers,
        )

    @app.get("/health", tags=["system"])
    def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
        """Verify application and database liveness."""
        db.execute(text("SELECT 1"))
        return {"status": "ok", "service": "arogyapath-backend"}

    @app.get("/version", tags=["system"])
    def version_info(request: Request) -> dict[str, str | bool]:
        """Expose non-secret runtime version and safety mode metadata."""
        settings_obj: Settings = request.app.state.settings
        return {
            "service": "arogyapath-backend",
            "version": settings_obj.app_version,
            "environment": settings_obj.environment,
            "llm_provider": settings_obj.llm_provider,
            "allow_draft_rules": settings_obj.allow_draft_rules,
        }

    @app.get("/trust-summary", tags=["system"])
    def trust_summary(db: Session = Depends(get_db)) -> dict[str, object]:
        """Return truthful clinician review status and facility data update timestamp."""
        approved_rules = db.execute(
            select(Rule).where(Rule.status == "approved")
        ).scalars().all()
        reviewer_ids = [r.approved_by_user_id for r in approved_rules if r.approved_by_user_id]
        reviewers: list[dict[str, str]] = []
        if reviewer_ids:
            users = db.execute(
                select(User).where(
                    User.id.in_(set(reviewer_ids)),
                    User.registration_number.is_not(None),
                )
            ).scalars().all()
            seen_keys: set[tuple[str, str]] = set()
            for usr in users:
                reg = (usr.registration_number or "").strip()
                if not reg:
                    continue
                name = (usr.display_label or usr.username).strip()
                key = (name, reg)
                if key not in seen_keys:
                    seen_keys.add(key)
                    reviewers.append({"name": name, "registration_number": reg})
        latest_fac_dt = db.execute(select(func.max(Facility.last_verified))).scalar_one_or_none()
        all_db_codes = db.execute(
            select(Rule.rule_code).where(Rule.status != "retired").distinct()
        ).scalars().all()
        total_rules = len(all_db_codes) if all_db_codes else len(load_rules())
        return {
            "approved_rule_count": len(approved_rules),
            "total_rule_count": total_rules,
            "reviewers": reviewers,
            "data_updated_at": latest_fac_dt.isoformat() if latest_fac_dt is not None else None,
        }

    app.include_router(auth.router)
    app.include_router(consents.router)
    app.include_router(admin.router)
    app.include_router(admin_staff.router)
    app.include_router(admin_rules.router)
    app.include_router(admin_facilities.router)
    app.include_router(admin_schemes.router)
    app.include_router(clinician.router)
    app.include_router(triage.router)
    app.include_router(facilities.router)
    app.include_router(schemes.router)
    app.include_router(pathway.router)
    app.include_router(asha.router)

    return app


app = create_app()
