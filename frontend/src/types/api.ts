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
  reviewers: TrustReviewerSummary[];
  data_updated_at: string | null;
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
}

export interface TriageResultResponse {
  session_id: string;
  case_id: string;
  level: TriageLevel;
  reasons: string[];
  rule_hits: RuleHitSummary[];
  open_questions: OpenQuestionSummary[];
  llm_used: boolean;
  llm_status: string;
  latency_ms: Record<string, number>;
  created_at: string;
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
  status: "eligible" | "not_eligible" | "cannot_tell";
  missing_fields: string[];
  unverified_criteria: string[];
  reasons: string[];
  documents_required: string[];
  how_to_apply: string;
  source_url: string;
  last_verified: string;
  rule_status: string;
}

export interface SchemeCitation {
  chunk_id: string;
  doc_title: string;
  page: number;
  source_url: string;
  last_verified: string;
}

export interface SchemeAskResponse {
  answer: string;
  language: "en" | "ta";
  refused: boolean;
  helpline: string;
  best_similarity: number;
  citations: SchemeCitation[];
  used_chunk_ids: string[];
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
