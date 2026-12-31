export type AppLanguage = "ta" | "en";
export type TriageLevel = "RED" | "AMBER" | "GREEN";
export type FacilityNeed =
  | "trauma"
  | "maternity"
  | "child"
  | "cardiac"
  | "neurology"
  | "respiratory"
  | "toxicology"
  | "surgery"
  | "opd"
  | "general";
export type FacilityConfidenceTier = "verified" | "listed" | "mapped";
export type FacilityClass =
  | "medical_college"
  | "multispeciality_hospital"
  | "general_hospital"
  | "nursing_home"
  | "chc"
  | "phc"
  | "clinic";

export interface FacilitySourceRecord {
  name: string;
  url: string;
  retrieved_at: string;
}

export interface TrustReviewerSummary {
  name: string;
  registration_number: string;
}

export interface TrustSummaryResponse {
  approved_rule_count: number;
  total_rule_count?: number;
  reviewers: TrustReviewerSummary[];
  data_updated_at: string | null;
}

export interface CoverageReportResponse {
  triage_rules: { approved: number; total: number; percent: number };
  scheme_rules: { verified: number; total: number; percent: number };
  major_hospitals: { verified: number; total: number; percent: number };
  all_facilities: { verified: number; total: number; percent: number };
}

export interface SchemeRuleAdminItem {
  scheme_id: string;
  name: string;
  level: string;
  source_url: string;
  last_verified: string;
  proposed_source_url?: string | null;
  proposed_quote?: string | null;
  proposed_on?: string | null;
  rule_status: string;
  verified_by: string | null;
  verified_at: string | null;
}

export interface RuleHitSummary {
  rule_id: string;
  version: number;
  level: TriageLevel;
  escalated_for_high_risk: boolean;
}

export interface OpenQuestionSummary {
  id: string;
  ontology_id: string;
  question_en: string;
  question_ta: string;
  max_potential_level: TriageLevel;
  complaint_area?: string;
  answer_type?: "yes_no" | "choice" | "duration" | "free_text";
  informs_rules?: string[];
  is_red_flag?: boolean;
  rephrased_text?: string | null;
  clarification_retry?: boolean;
}

export interface StructuredAdviceSummary {
  complaint_area: string;
  review: "needed" | "approved";
  what_i_understood: string;
  level_and_why: string;
  what_to_do_now: string;
  warning_signs: string;
  when_to_go_to_hospital: string;
  facility_type: string;
  home_care?: string | null;
}

export interface TriageResultResponse {
  session_id: string;
  case_id: string;
  level: TriageLevel;
  reasons: string[];
  rule_hits: RuleHitSummary[];
  open_questions: OpenQuestionSummary[];
  understood_summary?: Record<string, string>;
  advice?: StructuredAdviceSummary | null;
  questions_asked_count?: number;
  max_questions?: number;
  can_undo?: boolean;
  detected_areas?: string[];
  llm_used: boolean;
  llm_status: string;
  latency_ms: Record<string, number>;
  created_at: string;
}

export interface TriageRouteResponse {
  intent: "symptom" | "scheme_question" | "hospital_search" | "general_health_info" | "other";
  target_route: string | null;
  neutral_reply_en: string | null;
  neutral_reply_ta: string | null;
  matched_cues: string[];
}

export interface TriageStartRequest {
  text: string;
  language: "en" | "ta" | "tg";
  age_years?: number | null;
  sex?: "f" | "m" | "other" | "unknown";
  pregnant?: boolean | null;
  duration_hours?: number | null;
  severity?: "mild" | "moderate" | "severe" | "unknown";
  member_id?: string | null;
}

export interface AshaAuthState {
  token: string;
  user_id: string;
  username: string;
  role: string;
}

export interface MemberResponse {
  id: string;
  household_id: string;
  pseudonym: string;
  age_years: number | null;
  sex: string | null;
  pregnancy_status: string | null;
  chronic_flags: string[];
  latest_case_id: string | null;
  latest_triage_level: TriageLevel | null;
  pending?: boolean;
}

export interface HouseholdResponse {
  id: string;
  household_code: string;
  asha_user_id: string | null;
  district: string;
  block: string | null;
  village_or_ward: string | null;
  income_band: string | null;
  ration_card_type: string | null;
  members: MemberResponse[];
  pending?: boolean;
}

export interface PathwayStepResponse {
  id: string;
  step_type: string;
  status: string;
  who: string;
  actor_role: string;
  facility_id: string | null;
  facility_name: string | null;
  note: string;
  completed_at: string | null;
  created_at: string;
}

export interface ReminderResponse {
  id: string;
  due_at: string;
  channel: string;
  message: string;
  status: string;
  sent_at: string | null;
}

export interface CaseTimelineResponse {
  case_id: string;
  current_state: string;
  allowed_next_states: string[];
  triage_level: TriageLevel | null;
  reasons: string[];
  recommended_facility: {
    id: string;
    name: string;
    phone: string | null;
    district: string | null;
  } | null;
  steps: PathwayStepResponse[];
  reminders: ReminderResponse[];
}

export interface SyncBatchPayload {
  households: Array<{
    client_id: string;
    household_code: string;
    district: string;
  }>;
  members: Array<{
    client_id: string;
    household_id: string;
    pseudonym: string;
    age_years: number | null;
    sex: string | null;
    pregnancy_status: string | null;
  }>;
  triage_cases: Array<{
    client_id: string;
    member_id: string | null;
    language: string;
    raw_input: string;
    final_level: TriageLevel;
    reasons: string[];
    rule_hits: Array<{ rule_id: string; version: number }>;
    created_at: string;
  }>;
}

export interface SyncBatchResponse {
  results: Array<{
    client_id: string;
    entity_type: "household" | "member" | "triage_case";
    status: "created" | "already_synced" | "conflict";
    reason?: string | null;
  }>;
  created_count: number;
  already_synced_count: number;
  conflict_count: number;
}

export interface RuleVersionResponse {
  id: string;
  rule_code: string;
  version: number;
  status: string;
  severity: string;
  title: string;
  yaml_body: string;
  approved_by_user_id: string | null;
  reviewer_username: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface RuleVersionsDiffResponse {
  rule_code: string;
  versions: RuleVersionResponse[];
  diff_from_version: number | null;
  diff_to_version: number | null;
  unified_diff: string;
}

export interface RuleTestResponse {
  valid: boolean;
  rule_id: string | null;
  fired: boolean;
  level: TriageLevel;
  matched_symptoms: string[];
  error: string | null;
}

export interface AdminFacilityResponse {
  id: string;
  code: string;
  name: string;
  facility_type: string;
  facility_class?: string;
  confidence_tier?: FacilityConfidenceTier;
  district: string;
  address?: string | null;
  pincode?: string | null;
  phone: string | null;
  is_24x7: boolean;
  capabilities: string[];
  schemes_accepted?: string[];
  sources?: FacilitySourceRecord[];
  source_url: string | null;
  verified_by?: string | null;
  verified_at?: string | null;
  last_verified: string;
  freshness_color: "green" | "amber" | "red";
  hospital_note: string | null;
  hospital_reported_at: string | null;
}

export interface SchemeDocSummaryResponse {
  scheme_code: string;
  doc_title: string;
  source_url: string;
  last_verified: string;
  chunk_count: number;
}

export interface AuditEntryResponse {
  id: number;
  actor_id: string;
  actor_role: string;
  action: string;
  payload_json: string;
  prev_hash: string;
  payload_hash: string;
  created_at: string;
}

export interface AuditVerificationResponse {
  valid: boolean;
  checked_count: number;
  broken_at_id: number | null;
  reason: string | null;
}

export interface HospitalSelfReportResponse {
  facility_id: string;
  name: string;
  district: string;
  is_24x7: boolean;
  hospital_note: string | null;
  hospital_reported_at: string | null;
}

export interface FacilityRecommendation {
  id: string;
  code: string;
  name: string;
  facility_type: string;
  facility_class?: string;
  confidence_tier?: FacilityConfidenceTier;
  district: string;
  address?: string | null;
  pincode?: string | null;
  phone: string | null;
  lat: number;
  lon: number;
  is_24x7: boolean;
  distance_km: number;
  estimated_minutes: number;
  travel_time_estimated?: boolean;
  travel_time_source?: "osrm" | "estimated";
  capabilities: string[];
  schemes_accepted: string[];
  scheme_matched: boolean;
  sources?: FacilitySourceRecord[];
  source_url: string | null;
  verified_by?: string | null;
  verified_at?: string | null;
  last_verified: string;
  is_stale: boolean;
  call_to_confirm?: boolean;
  hospital_reported_note?: string | null;
  hospital_reported_at?: string | null;
  capability_matched: boolean;
  reason: string;
}

export interface FacilityDetailResponse {
  id: string;
  code: string;
  name: string;
  facility_type: string;
  facility_class: string;
  confidence_tier: FacilityConfidenceTier;
  district: string;
  address: string | null;
  pincode: string | null;
  phone: string | null;
  lat: number;
  lon: number;
  is_24x7: boolean;
  is_major?: boolean;
  accepts_108: boolean;
  capabilities: string[];
  schemes_accepted: string[];
  sources: FacilitySourceRecord[];
  source_url: string | null;
  verified_by: string | null;
  verified_at: string | null;
  last_verified: string;
  is_stale: boolean;
}

export interface FacilityDirectoryResponse {
  total: number;
  facilities: FacilityDetailResponse[];
}

export interface EmergencyNearestResponse {
  level: TriageLevel;
  need: FacilityNeed;
  fallback_used: boolean;
  fallback_message: string | null;
  elapsed_ms: number;
  recommendations: FacilityRecommendation[];
  mapped_call_to_confirm?: FacilityRecommendation[];
}

export interface RecommendationResponse {
  level: TriageLevel;
  need: FacilityNeed;
  required_capabilities: string[];
  fallback_used: boolean;
  fallback_message: string | null;
  recommendations: FacilityRecommendation[];
  mapped_call_to_confirm?: FacilityRecommendation[];
}

export interface HouseholdProfile {
  state?: string | null;
  ration_card_type?: string | null;
  income_band?: string | null;
  annual_income_inr?: number | null;
  age_years?: number | null;
  age_group?: string | null;
  pregnant?: boolean | null;
}

export interface EligibilityVerdict {
  scheme_id: string;
  scheme_name: string;
  scheme_name_ta: string | null;
  level: "central" | "state";
  hospital_scheme_name?: string | null;
  status: "eligible" | "not_eligible" | "cannot_tell";
  missing_fields: string[];
  unverified_criteria: string[];
  reasons: string[];
  documents_required: string[];
  how_to_apply: string;
  source_url: string;
  last_verified: string;
  proposed_source_url?: string | null;
  provenance_label: string;
  rule_status: string;
  verified_by?: string | null;
  verified_at?: string | null;
}

export interface SchemeCitation {
  chunk_id: string;
  doc_title: string;
  page: number;
  source_url: string;
  last_verified: string;
}

export type SchemeSector = "government" | "private";
export type SchemeSubType =
  | "central"
  | "state"
  | "private_insurer"
  | "hospital_programme"
  | "trust_programme";
export type SchemeAudience =
  | "low_income"
  | "maternity"
  | "senior"
  | "children"
  | "employees"
  | "anyone";

export interface SchemeCatalogItem {
  id: string;
  name: string;
  name_ta: string | null;
  scheme_sector: SchemeSector;
  scheme_sub_type: SchemeSubType;
  provider: string;
  who_is_it_for: SchemeAudience[];
  what_it_covers: string;
  what_it_covers_ta: string | null;
  cover_range: string;
  eligibility: string;
  waiting_periods: string;
  exclusions: string;
  documents_required: string[];
  brochure_url: string | null;
  source_url: string;
  last_verified: string;
}

export interface SchemeCatalogResponse {
  items: SchemeCatalogItem[];
  info_notice_en: string;
  info_notice_ta: string;
}

export interface SchemeSuggestion {
  id: string;
  name: string;
  scheme_sector: string;
  source_url: string;
}

export interface SchemeAskResponse {
  answer: string;
  language: "en" | "ta";
  refused: boolean;
  extractive?: boolean;
  helpline: string;
  confidence?: number;
  best_similarity: number;
  semantic_score?: number;
  keyword_score?: number;
  retrieval_mode?: string;
  reranker_used?: boolean;
  retrieval_notice?: string | null;
  citations: SchemeCitation[];
  used_chunk_ids: string[];
  closest_schemes?: SchemeSuggestion[];
  suggested_questions?: string[];
}

export interface RefusedSchemeQuestionItem {
  id: string;
  question: string;
  language: string;
  scheme_code: string | null;
  best_similarity: number;
  timestamp: string;
}

export interface SchemeChecklistResponse {
  scheme_id: string;
  scheme_name: string;
  scheme_name_ta: string | null;
  level: "central" | "state";
  documents_required: string[];
  how_to_apply: string;
  source_url: string;
  last_verified: string;
  status: string;
}

export type StaffRole = "admin" | "clinician" | "asha";

export interface AuthConfigResponse {
  password_login_enabled: boolean;
  google_client_id: string | null;
}

export interface AuthProfileResponse {
  user_id: string;
  subject_type?: string;
  username: string | null;
  email: string | null;
  role: "patient" | StaffRole;
  display_label: string | null;
  council: string | null;
  registration_number: string | null;
  verified_by_admin: boolean;
  is_active?: boolean;
}

export interface StaffMemberResponse {
  id: string;
  email: string;
  role: StaffRole;
  full_name: string | null;
  council: string | null;
  registration_number: string | null;
  is_verified: boolean;
  is_active: boolean;
  added_by: string | null;
  verified_by: string | null;
  verified_at: string | null;
  linked_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ClinicianFeedbackResponse {
  id: string;
  triage_session_id: string;
  judgment: "agree" | "should_be_higher" | "should_be_lower";
  comment: string | null;
  updated_at: string;
}

export interface ClinicianCaseItem {
  session_id: string;
  session_ref: string;
  language: string;
  raw_input: string;
  extracted_symptoms: Record<string, unknown>;
  rules_fired: Array<{ rule_code: string; rule_version: number; severity: string }>;
  final_level: string;
  created_at: string;
  my_feedback: ClinicianFeedbackResponse | null;
}

export interface BlindVignetteItem {
  id: string;
  language: string;
  text: string;
  age_group: string;
  sex: string;
  pregnant: boolean | null;
  my_label: TriageLevel | null;
  my_comment: string | null;
}

export interface VignetteQueueResponse {
  total_count: number;
  labelled_count: number;
  items: BlindVignetteItem[];
}

export interface VignetteLabelResponse {
  vignette_id: string;
  chosen_level: TriageLevel;
  comment: string | null;
  labelled_count: number;
  total_count: number;
  updated_at: string;
}

export interface AshaReminderItem {
  id: string;
  case_id: string;
  due_at: string;
  channel: string;
  message: string;
  status: string;
}

export interface AshaCaseSummary {
  total_cases: number;
  red_cases: number;
  amber_cases: number;
  green_cases: number;
  open_cases: number;
}

export interface AshaDashboardResponse {
  households: HouseholdResponse[];
  reminders_due_today: AshaReminderItem[];
  case_summary: AshaCaseSummary;
}

export interface RuntimeHealthResponse {
  status: string;
  service: string;
  rules_loaded: number;
  rules_draft_used: boolean;
  degraded: boolean;
  semantic_search_available: boolean;
  semantic_search_error: string | null;
  reranker_available: boolean;
  reranker_error: string | null;
}

export interface RuntimeVersionResponse {
  service: string;
  version: string;
  environment: string;
  llm_provider: string;
  allow_draft_rules: boolean;
  rules_loaded: number;
  rules_draft_used: boolean;
  degraded: boolean;
}

export interface LLMKeyStatusItem {
  alias: string;
  status: "healthy" | "cooling_down" | "invalid";
  cooldown_until: string | null;
  requests_used_today: number;
  recent_failures: number;
}

export interface LLMProviderHealthItem {
  name: string;
  model: string;
  priority: number;
  enabled: boolean;
  external_synthetic_only: boolean;
  has_api_key: boolean;
  tasks?: string[];
  rpm_limit: number;
  rpd_limit: number;
  requests_used_today: number;
  recent_failures: number;
  circuit_open: boolean;
  cooldown_remaining_seconds: number;
  keys?: LLMKeyStatusItem[];
}
