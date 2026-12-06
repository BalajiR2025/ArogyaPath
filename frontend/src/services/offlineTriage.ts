import type { TriageLevel, TriageResultResponse } from "../types/api";

interface OfflineRule {
  rule_id: string;
  level: TriageLevel;
  pattern: RegExp;
  reason_en: string;
  reason_ta: string;
}

const NEGATION_RE = /\b(?:no|not|without|denies|illai|illa|kidayathu)\b|இல்லை|கிடையாது/i;

const OFFLINE_RULES: OfflineRule[] = [
  {
    rule_id: "CHEST_004",
    level: "RED",
    pattern: /chest pain|நெஞ்சு வலி|மார்பு வலி|nenju vali|maarbu vali/i,
    reason_en: "Chest pain emergency detected offline (rules+keywords). Call 108 now.",
    reason_ta: "நெஞ்சு வலி அவசர அறிகுறி (இணையமில்லா விதிகள்). உடனே 108 அழைக்கவும்.",
  },
  {
    rule_id: "BREATH_006",
    level: "RED",
    pattern: /not breathing|shortness of breath|difficulty breathing|மூச்சு|moochu/i,
    reason_en: "Breathing emergency detected offline (rules+keywords). Call 108 now.",
    reason_ta: "மூச்சுத்திணறல் அவசர அறிகுறி. உடனே 108 அழைக்கவும்.",
  },
  {
    rule_id: "BLEED_001",
    level: "RED",
    pattern: /severe bleeding|heavy bleeding|ரத்தப்போக்கு|rathapokku/i,
    reason_en: "Severe bleeding detected offline (rules+keywords). Call 108 now.",
    reason_ta: "அதிக ரத்தப்போக்கு அவசர அறிகுறி. உடனே 108 அழைக்கவும்.",
  },
  {
    rule_id: "BRAIN_002",
    level: "RED",
    pattern: /\bfits\b|seizure|unconscious|வலிப்பு|சுயநினைவு இல்லை|valippu/i,
    reason_en: "Neurological red flag detected offline (rules+keywords). Call 108 now.",
    reason_ta: "வலிப்பு / சுயநினைவின்மை அவசர அறிகுறி. உடனே 108 அழைக்கவும்.",
  },
  {
    rule_id: "TOX_001",
    level: "RED",
    pattern: /snake ?bite|poison|பாம்பு கடி|விஷம்|paambu kadi|visham/i,
    reason_en: "Snake bite or poisoning emergency detected offline. Call 108 now.",
    reason_ta: "பாம்பு கடி / விஷம் அவசர நிலை. உடனே 108 அழைக்கவும்.",
  },
  {
    rule_id: "OTHER_004",
    level: "AMBER",
    pattern: /high fever|dog bite|காய்ச்சல்|நாய் கடி|kaichal|naai kadi/i,
    reason_en: "Fever or bite detected offline (rules+keywords). Visit a facility within hours.",
    reason_ta: "அதிக காய்ச்சல் / கடி. சில மணி நேரத்திற்குள் மருத்துவமனைக்குச் செல்லவும்.",
  },
];

/** Evaluate cached rules + keywords deterministically when offline (Invariant I2/I3: AMBER min). */
export function evaluateOfflineTriage(params: {
  clientId: string;
  text: string;
  language: "ta" | "en";
  ageYears: number | null;
  pregnant: boolean | null;
}): TriageResultResponse {
  const hits: Array<{ rule_id: string; version: number; level: TriageLevel; escalated_for_high_risk: boolean }> = [];
  const reasons: string[] = [];
  let level: TriageLevel = "AMBER"; // Invariant I2/I3: AMBER minimum when offline / incomplete

  const clauses = params.text.split(/[,;.\n!?]+|\bbut\b|ஆனால்|aanaal/i);
  for (const clause of clauses) {
    if (!clause.trim() || NEGATION_RE.test(clause)) continue;
    for (const rule of OFFLINE_RULES) {
      if (rule.pattern.test(clause)) {
        let effective = rule.level;
        const highRisk =
          params.pregnant === true || (params.ageYears !== null && (params.ageYears < 5 || params.ageYears >= 60));
        let escalated = false;
        if (effective === "AMBER" && highRisk && rule.rule_id === "OTHER_004") {
          effective = "RED";
          escalated = true;
        }
        hits.push({ rule_id: rule.rule_id, version: 1, level: effective, escalated_for_high_risk: escalated });
        reasons.push(params.language === "ta" ? rule.reason_ta : rule.reason_en);
        if (effective === "RED") level = "RED";
      }
    }
  }

  if (reasons.length === 0) {
    reasons.push(
      params.language === "ta"
        ? "இணையம் இல்லாததால் சேமிக்கப்பட்ட விதிகள் மூலம் AMBER வழங்கப்பட்டது."
        : "Offline rules-and-keywords fallback applied (AMBER minimum)."
    );
  }

  return {
    session_id: params.clientId,
    case_id: params.clientId,
    level,
    reasons,
    rule_hits: hits,
    open_questions: [],
    llm_used: false,
    llm_status: "offline_rules_keywords",
    latency_ms: { total_ms: 1.0 },
    created_at: new Date().toISOString(),
  };
}
