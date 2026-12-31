"""FastAPI application factory, middleware, health check, and error handling."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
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
from app.models.scheme import SchemeChunk
from app.models.triage import Rule
from app.pathway.reminders import ReminderScheduler, create_notification_provider
from app.schemes.eligibility import load_scheme_rules
from app.schemes.embeddings import get_embedding_backend
from app.schemes.indexer import verify_index_compatibility
from app.schemes.reranker import get_reranker_status
from app.triage.loader import load_rules
from app.triage.service import load_effective_rules, resolve_allow_draft_rules

logger = logging.getLogger("arogyapath.api")
_UNSET = object()


def _compute_triage_status(db: Session, settings_obj: Settings) -> dict[str, int | bool]:
    """Compute loaded rule count, draft usage, and degraded flag from DB + YAML."""
    allow_drafts = resolve_allow_draft_rules(settings_obj)
    active_rules, draft_used = load_effective_rules(db, allow_drafts=allow_drafts)
    rules_loaded = len(active_rules)
    return {
        "rules_loaded": rules_loaded,
        "rules_draft_used": draft_used,
        "degraded": rules_loaded == 0,
    }


def _compute_data_readiness(
    db: Session, app_state: object, settings_obj: Settings
) -> dict[str, object]:
    """Return honest data-readiness summary across scheme rules, facilities, and scheme index."""
    scheme_rules = [r for r in load_scheme_rules() if r.status != "retired"]
    sr_verified = sum(1 for r in scheme_rules if r.status == "approved")
    sr_draft = len(scheme_rules) - sr_verified

    tier_rows = db.execute(
        select(Facility.confidence_tier, func.count(Facility.id)).group_by(Facility.confidence_tier)
    ).all()
    by_tier = {"verified": 0, "listed": 0, "mapped": 0}
    total_fac = 0
    for tier, cnt in tier_rows:
        c = int(cnt)
        total_fac += c
        t_key = str(tier or "mapped").lower()
        if t_key in by_tier:
            by_tier[t_key] += c

    empanelment_imported = by_tier["listed"] > 0 or by_tier["verified"] > 0

    index_dir = Path(settings_obj.schemes_index_dir)
    index_present = (index_dir / "schemes.faiss").exists()
    chunks_indexed = int(db.execute(select(func.count(SchemeChunk.id))).scalar_one() or 0)

    return {
        "scheme_rules": {
            "verified": sr_verified,
            "draft": sr_draft,
            "total": len(scheme_rules),
        },
        "facilities_by_tier": {
            **by_tier,
            "total": total_fac,
        },
        "empanelment_imported": empanelment_imported,
        "embedding_index": {
            "semantic_search_available": bool(
                getattr(app_state, "semantic_search_available", False)
            ),
            "index_present": index_present,
            "chunks_indexed": chunks_indexed,
            "reranker_available": bool(getattr(app_state, "reranker_available", False)),
        },
    }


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
                    triage_status = _compute_triage_status(session, resolved_settings)
                    status_counts: dict[str, int] = {}
                    for r in load_rules():
                        status_counts[r.status] = status_counts.get(r.status, 0) + 1
                    if triage_status["degraded"]:
                        logger.error(
                            "triage_rules_degraded: 0 active triage rules loaded "
                            "(environment=%s, allow_draft_rules=%s, yaml_statuses=%s) — AMBER minimum enforced",
                            resolved_settings.environment,
                            resolved_settings.allow_draft_rules,
                            status_counts,
                        )
                    elif triage_status["rules_draft_used"]:
                        logger.warning(
                            "triage_rules_drafts_active: loaded %d active triage rules including drafts "
                            "(environment=%s, yaml_statuses=%s)",
                            triage_status["rules_loaded"],
                            resolved_settings.environment,
                            status_counts,
                        )
                    else:
                        logger.info(
                            "triage_rules_loaded: loaded %d approved triage rules",
                            triage_status["rules_loaded"],
                        )
                except SQLAlchemyError:
                    pass

            # Verify scheme embedding backend + FAISS index canary vectors + reranker availability
            sem_available = True
            sem_error: str | None = None
            loaded_backend = None
            api_keys = [
                k
                for k in (
                    resolved_settings.gemini_api_key,
                    resolved_settings.gemini_api_key_2,
                    resolved_settings.gemini_api_key_3,
                    resolved_settings.gemini_api_key_4,
                    resolved_settings.gemini_api_key_5,
                )
                if k and "replace-with" not in k
            ]
            try:
                loaded_backend = get_embedding_backend(
                    resolved_settings.embedding_backend, api_keys=api_keys
                )
                index_dir = Path(resolved_settings.schemes_index_dir)
                if (index_dir / "schemes.faiss").exists():
                    ok, reason = verify_index_compatibility(index_dir, loaded_backend)
                    if not ok:
                        sem_available = False
                        sem_error = reason
                        loaded_backend = None
                        logger.error("semantic_search_unavailable: %s", reason)
            except Exception as exc:
                sem_available = False
                sem_error = str(exc)
                loaded_backend = None
                logger.error("semantic_search_unavailable: %s", exc)

            app_instance.state.semantic_search_available = sem_available
            app_instance.state.semantic_search_error = sem_error
            app_instance.state.scheme_embedding_backend = loaded_backend

            if resolved_settings.schemes_reranker_enabled:
                reranker_obj, rerank_err = get_reranker_status()
                app_instance.state.reranker_available = reranker_obj is not None
                app_instance.state.reranker_error = rerank_err
                if reranker_obj is None:
                    logger.error("reranker_unavailable: %s", rerank_err)
            else:
                app_instance.state.reranker_available = False
                app_instance.state.reranker_error = "Disabled by configuration"

            with app_instance.state.session_factory() as readiness_session:
                try:
                    readiness = _compute_data_readiness(
                        readiness_session, app_instance.state, resolved_settings
                    )
                    logger.info("data_readiness: %s", readiness)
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
    def health_check(
        request: Request, db: Session = Depends(get_db)
    ) -> dict[str, object]:
        """Verify application and database liveness and report rule/retrieval/data readiness."""
        db.execute(text("SELECT 1"))
        settings_obj: Settings = request.app.state.settings
        triage_status = _compute_triage_status(db, settings_obj)
        data_readiness = _compute_data_readiness(db, request.app.state, settings_obj)
        return {
            "status": "ok",
            "service": "arogyapath-backend",
            "rules_loaded": triage_status["rules_loaded"],
            "rules_draft_used": triage_status["rules_draft_used"],
            "degraded": triage_status["degraded"],
            "semantic_search_available": bool(
                getattr(request.app.state, "semantic_search_available", False)
            ),
            "semantic_search_error": getattr(request.app.state, "semantic_search_error", None),
            "reranker_available": bool(
                getattr(request.app.state, "reranker_available", False)
            ),
            "reranker_error": getattr(request.app.state, "reranker_error", None),
            "data_readiness": data_readiness,
        }

    @app.get("/version", tags=["system"])
    def version_info(
        request: Request, db: Session = Depends(get_db)
    ) -> dict[str, str | int | bool | None]:
        """Expose non-secret runtime version and safety mode metadata."""
        settings_obj: Settings = request.app.state.settings
        triage_status = _compute_triage_status(db, settings_obj)
        return {
            "service": "arogyapath-backend",
            "version": settings_obj.app_version,
            "environment": settings_obj.environment,
            "llm_provider": settings_obj.llm_provider,
            "allow_draft_rules": bool(settings_obj.allow_draft_rules),
            "rules_loaded": triage_status["rules_loaded"],
            "rules_draft_used": triage_status["rules_draft_used"],
            "degraded": triage_status["degraded"],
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
