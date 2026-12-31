"""End-to-end triage orchestration service enforcing safety invariants I1-I4."""

from datetime import datetime, timezone
import time
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
import yaml

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.security import Principal
from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMError, LLMInvalidJSONError, LLMProvider, LLMTimeoutError
from app.llm.conversation import parse_free_text_answer, select_or_rephrase_question
from app.llm.escalate import run_escalate_only_check
from app.llm.extraction import extract_symptoms
from app.llm.redaction import redact_pii
from app.models.pathway import PathwayStep
from app.models.triage import Case, Rule, RuleHit, TriageSession
from app.pathway.state_machine import encode_step_metadata
from app.schemas.triage import (
    OpenQuestionSummary,
    RuleHitSummary,
    StructuredAdviceSummary,
    TriageAnswerRequest,
    TriageResultResponse,
    TriageStartRequest,
)
from app.triage.advice import build_structured_advice
from app.triage.engine import evaluate_rules
from app.triage.keywords import apply_keyword_matches, match_keywords
from app.triage.loader import load_rules
from app.triage.normalise import normalise_input
from app.triage.questions import (
    DEFAULT_ADAPTIVE_MAX_QUESTIONS,
    QUESTION_BANK,
    enforce_green_invariant,
    load_question_library,
    select_adaptive_questions,
)
from app.triage.schemas import (
    ClarifyingQuestion,
    Features,
    PresenceState,
    RuleHitResult,
    RuleSpec,
    TriageLevel,
    max_level,
)


def resolve_allow_draft_rules(settings: Settings) -> bool:
    """Allow draft rules only when ALLOW_DRAFT_RULES=true and never in production."""
    return settings.allow_draft_rules and settings.environment.lower() != "production"


def load_effective_rules(
    db: Session | None,
    *,
    allow_drafts: bool,
) -> tuple[list[RuleSpec], bool]:
    """Load effective rules from DB + YAML, enforcing approved-only when allow_drafts=False."""
    by_code: dict[str, RuleSpec] = {}
    for y_rule in load_rules():
        by_code[y_rule.id] = y_rule

    if db is not None:
        db_rows = db.execute(
            select(Rule).order_by(Rule.rule_code.asc(), Rule.version.asc())
        ).scalars().all()
        db_by_code: dict[str, list[Rule]] = {}
        for row in db_rows:
            db_by_code.setdefault(row.rule_code, []).append(row)

        for code, versions in db_by_code.items():
            chosen: Rule | None = None
            if allow_drafts:
                non_retired = [r for r in versions if r.status != "retired"]
                chosen = non_retired[-1] if non_retired else None
            else:
                approved = [r for r in versions if r.status == "approved"]
                chosen = approved[-1] if approved else None

            if chosen is not None:
                parsed = yaml.safe_load(chosen.yaml_body)
                spec = RuleSpec.model_validate(parsed)
                spec = spec.model_copy(
                    update={"status": chosen.status, "version": chosen.version}
                )
                by_code[code] = spec
            elif not allow_drafts:
                # Explicitly retired/unapproved in DB overrides YAML draft
                by_code.pop(code, None)

    if allow_drafts:
        effective = [r for r in by_code.values() if r.status != "retired"]
    else:
        effective = [r for r in by_code.values() if r.status == "approved"]

    drafts_used = any(r.status != "approved" for r in effective)
    return effective, drafts_used

QUESTION_BY_ID = {entry.id: entry for entry in QUESTION_BANK}


def _classify_llm_exception(exc: Exception) -> str:
    """Map an LLM exception to a concise status label."""
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMInvalidJSONError):
        return "invalid_json"
    return "error"


def _localize_reasons(
    *,
    language: str,
    rule_hits: list[RuleHitResult],
    keyword_reasons: list[str],
    llm_failed: bool,
    i3_upgraded: bool,
) -> list[str]:
    """Build user-facing triage explanations in the requested language."""
    reasons: list[str] = []
    if language == "ta":
        for hit in rule_hits:
            reasons.append(f"[{hit.rule_id} v{hit.version}] {hit.message_ta}")
        if not rule_hits and keyword_reasons:
            reasons.append("அவசர அறிகுறி சொற்கள் கண்டறியப்பட்டன.")
        if llm_failed:
            reasons.append("கூடுதல் AI சரிபார்ப்பு கிடைக்கவில்லை; பாதுகாப்பு விதிகள் அடிப்படையில் AMBER குறைந்தபட்சம் வழங்கப்பட்டது.")
        elif i3_upgraded:
            reasons.append("கூடுதல் கேள்விகள் நிலுவையில் உள்ளதால் பாதுகாப்புக்காக AMBER வழங்கப்பட்டது.")
        if not reasons:
            reasons.append("அபாய அறிகுறிகள் எதுவும் கண்டறியப்படவில்லை.")
        return reasons

    for hit in rule_hits:
        suffix = " (escalated for high-risk profile)" if hit.escalated_for_high_risk else ""
        reasons.append(f"[{hit.rule_id} v{hit.version}]{suffix} {hit.message_en}")
    for kw_reason in keyword_reasons:
        if not rule_hits:
            reasons.append(kw_reason)
    if llm_failed:
        reasons.append(
            "Safety fallback (Invariant I2): LLM extraction/check unavailable; using deterministic rules + keywords with AMBER minimum."
        )
    elif i3_upgraded:
        reasons.append(
            "Safety guard (Invariant I3): AMBER returned until clarifying questions and extraction are complete."
        )
    if not reasons:
        reasons.append("No red or amber warning signs detected.")
    return reasons


def _merge_rule_hits(
    primary: list[RuleHitResult], extra: list[RuleHitResult]
) -> list[RuleHitResult]:
    """Merge rule hits without duplicating rule_id."""
    merged = list(primary)
    seen = {h.rule_id for h in primary}
    for hit in extra:
        if hit.rule_id not in seen:
            merged.append(hit)
            seen.add(hit.rule_id)
    return merged


class TriageService:
    """Orchestrates the ArogyaPath triage pipeline and persists audit-logged sessions."""

    def __init__(
        self,
        *,
        llm_provider: LLMProvider | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        rules: list[RuleSpec] | None = None,
        allow_draft_rules: bool = True,
        max_questions: int = DEFAULT_ADAPTIVE_MAX_QUESTIONS,
    ) -> None:
        self.llm_provider = llm_provider
        self.timeout_seconds = timeout_seconds
        self._explicit_rules = rules
        self.allow_draft_rules = allow_draft_rules
        self.max_questions = max(1, max_questions)
        self.rules = rules if rules is not None else load_rules()

    def _resolve_rules(self, db: Session | None) -> tuple[list[RuleSpec], bool]:
        if self._explicit_rules is not None:
            effective = (
                [r for r in self._explicit_rules if r.status != "retired"]
                if self.allow_draft_rules
                else [r for r in self._explicit_rules if r.status == "approved"]
            )
            return effective, any(r.status != "approved" for r in effective)
        return load_effective_rules(db, allow_drafts=self.allow_draft_rules)

    def _run_pipeline(
        self,
        *,
        raw_text: str,
        language: str,
        base_features: Features,
        asked_question_ids: list[str],
        skip_llm_extraction: bool = False,
        db: Session | None = None,
    ) -> dict[str, Any]:
        active_rules, draft_rules_used = self._resolve_rules(db)
        total_start = time.perf_counter()
        latency_ms: dict[str, float] = {
            "keyword_ms": 0.0,
            "normalise_ms": 0.0,
            "extract_ms": 0.0,
            "rules_ms": 0.0,
            "questions_ms": 0.0,
            "escalate_ms": 0.0,
            "total_ms": 0.0,
        }

        # 1. Keyword short-circuit (English / Tamil / Tanglish, negation-aware)
        t0 = time.perf_counter()
        kw_res = match_keywords(raw_text)
        keywords_level = kw_res.level
        kw_symptoms = apply_keyword_matches(base_features.symptoms, kw_res)
        kw_features = base_features.model_copy(update={"symptoms": kw_symptoms})
        latency_ms["keyword_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

        llm_used = False
        llm_failed = False
        llm_status = "disabled" if self.llm_provider is None else "ok"
        normalised_text = raw_text
        unmapped_terms: list[str] = []
        used_llm_normalisation = False

        # Short-circuit LLM calls if keyword layer already triggered RED
        if keywords_level == TriageLevel.RED:
            if self.llm_provider is not None:
                llm_status = "short_circuited"
            t_r = time.perf_counter()
            rules_level, rule_hits, _ = evaluate_rules(
                kw_features, rules=active_rules, allow_drafts=self.allow_draft_rules
            )
            latency_ms["rules_ms"] = round((time.perf_counter() - t_r) * 1000.0, 2)
            final_level = TriageLevel.RED
            reasons = _localize_reasons(
                language=language,
                rule_hits=rule_hits,
                keyword_reasons=kw_res.reasons,
                llm_failed=False,
                i3_upgraded=False,
            )
            latency_ms["total_ms"] = round((time.perf_counter() - total_start) * 1000.0, 2)
            return {
                "final_level": final_level,
                "keywords_level": keywords_level,
                "rules_level": rules_level,
                "escalation_level": None,
                "rule_hits": rule_hits,
                "open_questions": [],
                "reasons": reasons,
                "features": kw_features,
                "normalised_text": normalised_text,
                "unmapped_terms": unmapped_terms,
                "used_llm_normalisation": False,
                "llm_used": False,
                "llm_status": llm_status,
                "llm_failed": False,
                "draft_rules_used": draft_rules_used,
                "detected_areas": [],
                "latency_ms": latency_ms,
            }

        # 2. Normalisation (lexicon first, LLM fallback only for unknown tokens)
        if not skip_llm_extraction:
            norm_res = normalise_input(
                raw_text,
                llm_provider=self.llm_provider,
                timeout=self.timeout_seconds,
            )
            normalised_text = norm_res.normalised_text
            used_llm_normalisation = norm_res.used_llm_fallback
            latency_ms["normalise_ms"] = norm_res.latency_ms
            if norm_res.used_llm_fallback:
                llm_used = True
            if norm_res.llm_error is not None:
                llm_failed = True
                llm_status = "timeout" if "Timeout" in norm_res.llm_error else "error"

        # 3. LLM Extraction into closed ontology (only if LLM enabled and not failed)
        merged_features = kw_features
        if self.llm_provider is not None and not llm_failed and not skip_llm_extraction:
            t_ex = time.perf_counter()
            try:
                ext_res = extract_symptoms(
                    normalised_text,
                    llm_provider=self.llm_provider,
                    timeout=self.timeout_seconds,
                )
                llm_used = True
                unmapped_terms = ext_res.unmapped

                combined_symptoms = dict(kw_features.symptoms)
                for sid, state in ext_res.symptoms.items():
                    # Keyword PRESENT cannot be downgraded by LLM extraction
                    if combined_symptoms.get(sid) == PresenceState.PRESENT:
                        continue
                    if combined_symptoms.get(sid, PresenceState.UNKNOWN) == PresenceState.UNKNOWN:
                        combined_symptoms[sid] = state

                merged_features = kw_features.model_copy(
                    update={
                        "symptoms": combined_symptoms,
                        "duration_hours": (
                            kw_features.duration_hours
                            if kw_features.duration_hours is not None
                            else ext_res.duration_hours
                        ),
                        "severity": (
                            kw_features.severity
                            if kw_features.severity != "unknown"
                            else ext_res.severity
                        ),
                    }
                )
            except LLMError as exc:
                llm_used = True
                llm_failed = True
                llm_status = _classify_llm_exception(exc)
                merged_features = kw_features
            latency_ms["extract_ms"] = round((time.perf_counter() - t_ex) * 1000.0, 2)

        # 4. Deterministic rules (and baseline rules-only on kw_features for I2 fallback)
        t_r = time.perf_counter()
        kw_rules_level, kw_rule_hits, _ = evaluate_rules(
            kw_features, rules=active_rules, allow_drafts=self.allow_draft_rules
        )
        rules_level, rule_hits, _ = evaluate_rules(
            merged_features, rules=active_rules, allow_drafts=self.allow_draft_rules
        )
        latency_ms["rules_ms"] = round((time.perf_counter() - t_r) * 1000.0, 2)

        det_level = max_level(rules_level, keywords_level)

        # 5. Adaptive conversational clarifying questions (default max 8; RED stops immediately)
        t_q = time.perf_counter()

        def _probe(candidate: Features) -> TriageLevel:
            lvl, _, _ = evaluate_rules(
                candidate, rules=active_rules, allow_drafts=self.allow_draft_rules
            )
            return max_level(lvl, keywords_level)

        open_questions, detected_areas = select_adaptive_questions(
            kw_features if llm_failed else merged_features,
            raw_text=normalised_text,
            current_level=max_level(kw_rules_level, keywords_level) if llm_failed else det_level,
            asked_question_ids=asked_question_ids,
            level_probe=_probe,
            max_questions=self.max_questions,
        )
        if not llm_failed and open_questions and self.llm_provider is not None:
            open_questions, select_failed = select_or_rephrase_question(
                open_questions,
                language=language,
                raw_text=normalised_text,
                llm_provider=self.llm_provider,
                timeout=self.timeout_seconds,
            )
            if select_failed:
                # I2: fall back deterministically to library wording
                llm_used = True
        latency_ms["questions_ms"] = round((time.perf_counter() - t_q) * 1000.0, 2)

        # 6. Escalate-only LLM check (never returns a level; maps ontology IDs via rules)
        escalation_level: TriageLevel | None = None
        if (
            self.llm_provider is not None
            and not llm_failed
            and det_level != TriageLevel.RED
        ):
            t_esc = time.perf_counter()
            try:
                esc_res = run_escalate_only_check(
                    raw_text,
                    features=merged_features,
                    current_level=det_level,
                    current_rule_hits=rule_hits,
                    llm_provider=self.llm_provider,
                    rules=active_rules,
                    timeout=self.timeout_seconds,
                )
                llm_used = True
                escalation_level = esc_res.escalation_level
                rule_hits = _merge_rule_hits(rule_hits, esc_res.escalation_hits)
            except LLMError as exc:
                llm_used = True
                llm_failed = True
                llm_status = _classify_llm_exception(exc)
                escalation_level = None
            latency_ms["escalate_ms"] = round((time.perf_counter() - t_esc) * 1000.0, 2)

        # 7. Enforce safety invariants I1, I2, I3
        i3_upgraded = False
        if llm_failed:
            # I2: LLM error/timeout/invalid JSON -> rules + keywords only, AMBER minimum
            rule_hits = kw_rule_hits
            rules_level = kw_rules_level
            merged_features = kw_features.model_copy(update={"extraction_complete": False})
            final_level = max_level(kw_rules_level, keywords_level, TriageLevel.AMBER)
        else:
            # I1: final = max(rules, keywords, llm_escalation)
            combined_level = max_level(rules_level, keywords_level, escalation_level)
            if combined_level == TriageLevel.RED:
                open_questions = []
            final_level = enforce_green_invariant(
                base_level=combined_level,
                extraction_complete=merged_features.extraction_complete,
                open_questions=open_questions,
            )
            if not active_rules:
                final_level = max_level(final_level, TriageLevel.AMBER)
            i3_upgraded = combined_level == TriageLevel.GREEN and final_level == TriageLevel.AMBER

        reasons = _localize_reasons(
            language=language,
            rule_hits=rule_hits,
            keyword_reasons=kw_res.reasons,
            llm_failed=llm_failed,
            i3_upgraded=i3_upgraded,
        )
        advice = build_structured_advice(
            level=final_level,
            detected_areas=detected_areas,
            features=merged_features,
            reasons=reasons,
            language=language,
            llm_provider=self.llm_provider if not open_questions else None,
            llm_failed=llm_failed,
            timeout=self.timeout_seconds,
        )
        latency_ms["total_ms"] = round((time.perf_counter() - total_start) * 1000.0, 2)

        return {
            "final_level": final_level,
            "keywords_level": keywords_level,
            "rules_level": rules_level,
            "escalation_level": escalation_level,
            "rule_hits": rule_hits,
            "open_questions": open_questions,
            "reasons": reasons,
            "advice": advice.model_dump(mode="json"),
            "features": merged_features,
            "normalised_text": normalised_text,
            "unmapped_terms": unmapped_terms,
            "used_llm_normalisation": used_llm_normalisation,
            "llm_used": llm_used,
            "llm_status": llm_status,
            "llm_failed": llm_failed,
            "draft_rules_used": draft_rules_used,
            "detected_areas": detected_areas,
            "latency_ms": latency_ms,
        }

    def start_session(
        self,
        db: Session,
        *,
        principal: Principal,
        payload: TriageStartRequest,
    ) -> TriageResultResponse:
        """Create a Case and TriageSession, run the pipeline, and write audit_log (I4)."""
        initial_features = Features(
            age_years=payload.age_years,
            sex=payload.sex,
            pregnant=payload.pregnant,
            duration_hours=payload.duration_hours,
            severity=payload.severity,
            extraction_complete=True,
        )
        outcome = self._run_pipeline(
            raw_text=payload.text,
            language=payload.language,
            base_features=initial_features,
            asked_question_ids=[],
            db=db,
        )

        case = Case(
            subject_id=principal.subject_id,
            member_id=payload.member_id,
            created_by_user_id=principal.subject_id if principal.subject_type == "user" else None,
            language=payload.language,
            current_triage_level=outcome["final_level"].value,
            status="triaged",
        )
        db.add(case)
        db.flush()

        db.add(
            PathwayStep(
                case_id=case.id,
                step_type="triaged",
                status="completed",
                notes=encode_step_metadata(
                    actor_id=principal.subject_id,
                    actor_role=principal.role.value,
                    note=f"Initial triage level {outcome['final_level'].value}",
                ),
                completed_at=datetime.now(timezone.utc),
            )
        )

        serialized_features = outcome["features"].model_dump(mode="json")
        serialized_features["_meta"] = {
            "llm_used": outcome["llm_used"],
            "draft_rules_used": outcome["draft_rules_used"],
            "used_llm_normalisation": outcome["used_llm_normalisation"],
            "unmapped_terms": outcome["unmapped_terms"],
            "latency_ms": outcome["latency_ms"],
            "asked_question_ids": [],
            "retried_question_ids": [],
            "history_snapshots": [],
            "max_questions": self.max_questions,
            "detected_areas": outcome.get("detected_areas", []),
            "open_questions": [q.model_dump(mode="json") for q in outcome["open_questions"]],
            "advice": outcome.get("advice"),
        }

        session = TriageSession(
            case_id=case.id,
            subject_id=principal.subject_id,
            raw_input=payload.text,
            normalized_input=outcome["normalised_text"],
            language=payload.language,
            extracted_symptoms_json=serialized_features,
            questions_asked_json=[],
            keyword_level=outcome["keywords_level"].value,
            rules_level=outcome["rules_level"].value,
            llm_level=(
                outcome["escalation_level"].value
                if outcome["escalation_level"] is not None
                else None
            ),
            final_level=outcome["final_level"].value,
            llm_status=outcome["llm_status"],
            extraction_complete=outcome["features"].extraction_complete,
            open_question_count=len(outcome["open_questions"]),
            reasons_json=outcome["reasons"],
        )
        db.add(session)
        db.flush()

        self._persist_rule_hits(db, session=session, rule_hits=outcome["rule_hits"])
        self._write_audit_entry(
            db,
            principal=principal,
            action="triage.started",
            session=session,
            outcome=outcome,
            inputs={
                "language": payload.language,
                "age_years": payload.age_years,
                "sex": payload.sex,
                "pregnant": payload.pregnant,
                "duration_hours": payload.duration_hours,
                "severity": payload.severity,
                "redacted_text": redact_pii(payload.text),
            },
        )
        db.commit()
        db.refresh(session)
        return self._to_response(session)

    def answer_questions(
        self,
        db: Session,
        *,
        session: TriageSession,
        principal: Principal,
        payload: TriageAnswerRequest,
    ) -> TriageResultResponse:
        """Apply chip or free-text answers, retry unclear once, re-evaluate, and log I4 audit."""
        stored = dict(session.extracted_symptoms_json or {})
        meta = dict(stored.pop("_meta", {}))
        features = Features.model_validate(stored)
        asked_ids = list(meta.get("asked_question_ids", []))
        retried_ids = list(meta.get("retried_question_ids", []))
        snapshots = list(meta.get("history_snapshots", []))
        qa_history = list(session.questions_asked_json or [])

        # Snapshot pre-answer state so Undo can restore cleanly.
        snapshots.append(
            {
                "features": features.model_dump(mode="json"),
                "asked_question_ids": list(asked_ids),
                "retried_question_ids": list(retried_ids),
                "qa_history": list(qa_history),
            }
        )

        lib_by_id = {q.id: q for q in load_question_library()}
        open_by_id = {q["id"]: q for q in meta.get("open_questions", []) if isinstance(q, dict) and "id" in q}

        symptoms = dict(features.symptoms)
        duration_hours = features.duration_hours
        retry_question: ClarifyingQuestion | None = None

        for item in payload.answers:
            legacy_entry = QUESTION_BY_ID.get(item.question_id)
            lib_entry = lib_by_id.get(item.question_id)
            if legacy_entry is not None:
                feature_id = legacy_entry.ontology_id
                q_obj = ClarifyingQuestion(
                    id=legacy_entry.id,
                    ontology_id=legacy_entry.ontology_id,
                    question_en=legacy_entry.question_en,
                    question_ta={"text": legacy_entry.question_ta, "review": "needed"},
                    max_potential_level=TriageLevel.AMBER,
                )
            elif lib_entry is not None:
                feature_id = lib_entry.ontology_feature
                q_obj = ClarifyingQuestion(
                    id=lib_entry.id,
                    ontology_id=lib_entry.ontology_feature,
                    question_en=lib_entry.text_en,
                    question_ta={"text": lib_entry.text_ta, "review": lib_entry.review},
                    max_potential_level=TriageLevel.RED if lib_entry.is_red_flag else TriageLevel.AMBER,
                    complaint_area=lib_entry.complaint_area,
                    answer_type=lib_entry.answer_type,
                    informs_rules=list(lib_entry.informs_rules),
                    is_red_flag=lib_entry.is_red_flag,
                )
            else:
                continue

            if item.answer is not None:
                if feature_id not in {"duration_hours", "severity"}:
                    symptoms[feature_id] = (
                        PresenceState.PRESENT if item.answer else PresenceState.ABSENT
                    )
                if item.question_id not in asked_ids:
                    asked_ids.append(item.question_id)
                qa_history.append(
                    {"question_id": item.question_id, "ontology_id": feature_id, "answer": item.answer}
                )
            elif item.duration_hours is not None:
                duration_hours = item.duration_hours
                if item.question_id not in asked_ids:
                    asked_ids.append(item.question_id)
                qa_history.append(
                    {
                        "question_id": item.question_id,
                        "ontology_id": feature_id,
                        "duration_hours": item.duration_hours,
                    }
                )
            elif item.free_text:
                state, parsed_dur, extra_sym, _ = parse_free_text_answer(
                    item.free_text,
                    question=q_obj,
                    llm_provider=self.llm_provider,
                    timeout=self.timeout_seconds,
                )
                for sid, st_val in extra_sym.items():
                    if symptoms.get(sid, PresenceState.UNKNOWN) == PresenceState.UNKNOWN:
                        symptoms[sid] = st_val
                if parsed_dur is not None:
                    duration_hours = parsed_dur
                if feature_id not in {"duration_hours", "severity"} and state != PresenceState.UNKNOWN:
                    symptoms[feature_id] = state

                is_unclear = (state == PresenceState.UNKNOWN) and (parsed_dur is None) and not extra_sym
                if is_unclear and item.question_id not in retried_ids:
                    retried_ids.append(item.question_id)
                    raw_open = open_by_id.get(item.question_id)
                    retry_question = (
                        ClarifyingQuestion.model_validate(raw_open).model_copy(update={"clarification_retry": True})
                        if raw_open
                        else q_obj.model_copy(update={"clarification_retry": True})
                    )
                else:
                    if item.question_id not in asked_ids:
                        asked_ids.append(item.question_id)
                    qa_history.append(
                        {
                            "question_id": item.question_id,
                            "ontology_id": feature_id,
                            "free_text": redact_pii(item.free_text),
                            "parsed_state": state.value,
                        }
                    )

        updated_features = features.model_copy(
            update={
                "symptoms": symptoms,
                "duration_hours": duration_hours,
                "extraction_complete": True,
            }
        )
        outcome = self._run_pipeline(
            raw_text=session.raw_input,
            language=session.language,
            base_features=updated_features,
            asked_question_ids=asked_ids,
            skip_llm_extraction=True,
            db=db,
        )
        if retry_question is not None and outcome["final_level"] != TriageLevel.RED:
            rest = [q for q in outcome["open_questions"] if q.id != retry_question.id]
            outcome["open_questions"] = [retry_question, *rest]

        new_stored = outcome["features"].model_dump(mode="json")
        new_stored["_meta"] = {
            "llm_used": bool(meta.get("llm_used")) or outcome["llm_used"],
            "draft_rules_used": outcome["draft_rules_used"],
            "used_llm_normalisation": bool(meta.get("used_llm_normalisation")),
            "unmapped_terms": list(meta.get("unmapped_terms", [])),
            "latency_ms": outcome["latency_ms"],
            "asked_question_ids": asked_ids,
            "retried_question_ids": retried_ids,
            "history_snapshots": snapshots,
            "max_questions": self.max_questions,
            "detected_areas": outcome.get("detected_areas", list(meta.get("detected_areas", []))),
            "open_questions": [q.model_dump(mode="json") for q in outcome["open_questions"]],
            "advice": outcome.get("advice"),
        }

        session.extracted_symptoms_json = new_stored
        session.questions_asked_json = qa_history
        session.keyword_level = outcome["keywords_level"].value
        session.rules_level = outcome["rules_level"].value
        session.llm_level = (
            outcome["escalation_level"].value
            if outcome["escalation_level"] is not None
            else None
        )
        session.final_level = outcome["final_level"].value
        session.llm_status = outcome["llm_status"]
        session.extraction_complete = outcome["features"].extraction_complete
        session.open_question_count = len(outcome["open_questions"])
        session.reasons_json = outcome["reasons"]

        case = db.get(Case, session.case_id)
        if case is not None:
            case.current_triage_level = outcome["final_level"].value

        db.execute(delete(RuleHit).where(RuleHit.triage_session_id == session.id))
        self._persist_rule_hits(db, session=session, rule_hits=outcome["rule_hits"])
        self._write_audit_entry(
            db,
            principal=principal,
            action="triage.answered",
            session=session,
            outcome=outcome,
            inputs={
                "answers": [a.model_dump(mode="json") for a in payload.answers],
                "asked_question_ids": asked_ids,
            },
        )
        db.commit()
        db.refresh(session)
        return self._to_response(session)

    def undo_last_answer(
        self,
        db: Session,
        *,
        session: TriageSession,
        principal: Principal,
    ) -> TriageResultResponse:
        """Revert the most recent answer snapshot and recompute triage result (audit-logged)."""
        stored = dict(session.extracted_symptoms_json or {})
        meta = dict(stored.pop("_meta", {}))
        snapshots = list(meta.get("history_snapshots", []))
        if not snapshots:
            return self._to_response(session, db=db)

        prev = snapshots.pop()
        restored_features = Features.model_validate(prev["features"])
        asked_ids = list(prev.get("asked_question_ids", []))
        retried_ids = list(prev.get("retried_question_ids", []))
        qa_history = list(prev.get("qa_history", []))

        outcome = self._run_pipeline(
            raw_text=session.raw_input,
            language=session.language,
            base_features=restored_features,
            asked_question_ids=asked_ids,
            skip_llm_extraction=True,
            db=db,
        )
        new_stored = outcome["features"].model_dump(mode="json")
        new_stored["_meta"] = {
            "llm_used": bool(meta.get("llm_used")) or outcome["llm_used"],
            "draft_rules_used": outcome["draft_rules_used"],
            "used_llm_normalisation": bool(meta.get("used_llm_normalisation")),
            "unmapped_terms": list(meta.get("unmapped_terms", [])),
            "latency_ms": outcome["latency_ms"],
            "asked_question_ids": asked_ids,
            "retried_question_ids": retried_ids,
            "history_snapshots": snapshots,
            "max_questions": self.max_questions,
            "detected_areas": outcome.get("detected_areas", list(meta.get("detected_areas", []))),
            "open_questions": [q.model_dump(mode="json") for q in outcome["open_questions"]],
            "advice": outcome.get("advice"),
        }

        session.extracted_symptoms_json = new_stored
        session.questions_asked_json = qa_history
        session.keyword_level = outcome["keywords_level"].value
        session.rules_level = outcome["rules_level"].value
        session.llm_level = (
            outcome["escalation_level"].value
            if outcome["escalation_level"] is not None
            else None
        )
        session.final_level = outcome["final_level"].value
        session.llm_status = outcome["llm_status"]
        session.extraction_complete = outcome["features"].extraction_complete
        session.open_question_count = len(outcome["open_questions"])
        session.reasons_json = outcome["reasons"]

        case = db.get(Case, session.case_id)
        if case is not None:
            case.current_triage_level = outcome["final_level"].value

        db.execute(delete(RuleHit).where(RuleHit.triage_session_id == session.id))
        self._persist_rule_hits(db, session=session, rule_hits=outcome["rule_hits"])
        self._write_audit_entry(
            db,
            principal=principal,
            action="triage.undone",
            session=session,
            outcome=outcome,
            inputs={"asked_question_ids": asked_ids},
        )
        db.commit()
        db.refresh(session)
        return self._to_response(session)

    def get_result(self, db: Session, *, session: TriageSession) -> TriageResultResponse:
        """Load persisted triage result and rule hits for GET /triage/{id}/result."""
        return self._to_response(session, db=db)

    @staticmethod
    def _persist_rule_hits(
        db: Session, *, session: TriageSession, rule_hits: list[RuleHitResult]
    ) -> None:
        for hit in rule_hits:
            db.add(
                RuleHit(
                    triage_session_id=session.id,
                    case_id=session.case_id,
                    rule_id=None,
                    rule_code=hit.rule_id,
                    rule_version=hit.version,
                    severity=hit.effective_level.value,
                    matched_facts_json={"escalated_for_high_risk": hit.escalated_for_high_risk},
                )
            )
        db.flush()

    @staticmethod
    def _write_audit_entry(
        db: Session,
        *,
        principal: Principal,
        action: str,
        session: TriageSession,
        outcome: dict[str, Any],
        inputs: dict[str, Any],
    ) -> None:
        rule_hits: list[RuleHitResult] = outcome["rule_hits"]
        AuditRepository(db).log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action=action,
            payload={
                "session_id": session.id,
                "case_id": session.case_id,
                "level": outcome["final_level"].value,
                "rule_ids": [h.rule_id for h in rule_hits],
                "rule_versions": [h.version for h in rule_hits],
                "inputs": inputs,
                "llm_used": outcome["llm_used"],
                "llm_status": outcome["llm_status"],
                "draft_rules_used": outcome["draft_rules_used"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )

    @staticmethod
    def _to_response(
        session: TriageSession, *, db: Session | None = None
    ) -> TriageResultResponse:
        stored = dict(session.extracted_symptoms_json or {})
        meta = dict(stored.get("_meta", {}))
        open_q_raw = meta.get("open_questions", [])
        open_questions = [
            OpenQuestionSummary(
                id=q["id"],
                ontology_id=q["ontology_id"],
                question_en=q["question_en"],
                question_ta=q["question_ta"]["text"]
                if isinstance(q.get("question_ta"), dict)
                else str(q.get("question_ta", "")),
                max_potential_level=TriageLevel(q["max_potential_level"]),
                complaint_area=str(q.get("complaint_area", "general")),
                answer_type=q.get("answer_type", "yes_no"),
                informs_rules=list(q.get("informs_rules", [])),
                is_red_flag=bool(q.get("is_red_flag", False)),
                rephrased_text=q.get("rephrased_text"),
                clarification_retry=bool(q.get("clarification_retry", False)),
            )
            for q in open_q_raw
        ]
        raw_symptoms = stored.get("symptoms") or {}
        understood = {
            str(k): str(v)
            for k, v in raw_symptoms.items()
            if str(v) in {"present", "absent"}
        }
        asked_ids = list(meta.get("asked_question_ids", []))
        snapshots = list(meta.get("history_snapshots", []))

        rule_hits: list[RuleHitSummary] = []
        if db is not None:
            rows = db.execute(
                select(RuleHit).where(RuleHit.triage_session_id == session.id)
            ).scalars().all()
            rule_hits = [
                RuleHitSummary(
                    rule_id=row.rule_code,
                    version=row.rule_version,
                    level=TriageLevel(row.severity),
                    escalated_for_high_risk=bool(
                        (row.matched_facts_json or {}).get("escalated_for_high_risk", False)
                    ),
                )
                for row in rows
            ]
        else:
            # Query via session object's active session when available
            active_session = session._sa_instance_state.session  # type: ignore[attr-defined]
            if active_session is not None:
                rows = active_session.execute(
                    select(RuleHit).where(RuleHit.triage_session_id == session.id)
                ).scalars().all()
                rule_hits = [
                    RuleHitSummary(
                        rule_id=row.rule_code,
                        version=row.rule_version,
                        level=TriageLevel(row.severity),
                        escalated_for_high_risk=bool(
                            (row.matched_facts_json or {}).get("escalated_for_high_risk", False)
                        ),
                    )
                    for row in rows
                ]

        raw_advice = meta.get("advice")
        if isinstance(raw_advice, dict):
            advice_summary = StructuredAdviceSummary.model_validate(raw_advice)
        else:
            stored_clean = dict(stored)
            stored_clean.pop("_meta", None)
            advice_obj = build_structured_advice(
                level=TriageLevel(session.final_level),
                detected_areas=list(meta.get("detected_areas", [])),
                features=Features.model_validate(stored_clean),
                reasons=list(session.reasons_json or []),
                language=session.language,
                llm_provider=None,
                llm_failed=False,
            )
            advice_summary = StructuredAdviceSummary.model_validate(advice_obj.model_dump(mode="json"))

        return TriageResultResponse(
            session_id=session.id,
            case_id=session.case_id,
            level=TriageLevel(session.final_level),
            reasons=list(session.reasons_json or []),
            rule_hits=rule_hits,
            open_questions=open_questions,
            understood_summary=understood,
            advice=advice_summary,
            questions_asked_count=len(asked_ids),
            max_questions=int(meta.get("max_questions", DEFAULT_ADAPTIVE_MAX_QUESTIONS)),
            can_undo=len(snapshots) > 0,
            detected_areas=list(meta.get("detected_areas", [])),
            llm_used=bool(meta.get("llm_used", False)),
            llm_status=session.llm_status,
            draft_rules_used=bool(meta.get("draft_rules_used", False)),
            latency_ms=dict(meta.get("latency_ms", {})),
            created_at=session.created_at,
        )
