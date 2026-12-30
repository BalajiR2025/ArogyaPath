import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const TA_JSON_PATH = path.resolve(__dirname, "../src/i18n/ta.json");
const EN_JSON_PATH = path.resolve(__dirname, "../src/i18n/en.json");

async function mockBackendRoutes(context: BrowserContext) {
  await context.route("**/trust-summary", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        approved_rule_count: 1,
        reviewers: [{ name: "Dr. Meenakshi Sundaram", registration_number: "TNMC-84512" }],
        data_updated_at: "2026-12-06T00:00:00Z",
      }),
    })
  );

  await context.route("**/facilities/directory**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        total: 2,
        facilities: [
          {
            id: "fac_dir_1",
            code: "chn_gh_1",
            name: "Royapettah Government Hospital",
            facility_type: "district",
            facility_class: "general_hospital",
            confidence_tier: "listed",
            district: "Chennai",
            address: "West Cott Rd, Royapettah, Chennai",
            pincode: "600014",
            phone: "+91-44-28483051",
            lat: 13.0545,
            lon: 80.2646,
            is_24x7: true,
            accepts_108: true,
            capabilities: ["emergency", "trauma", "cardiology"],
            schemes_accepted: ["CMCHIS", "PMJAY"],
            sources: [
              {
                name: "OpenStreetMap (ODbL)",
                url: "https://www.openstreetmap.org/node/1001",
                retrieved_at: "2026-12-06T00:00:00Z",
              },
            ],
            source_url: "https://www.openstreetmap.org/node/1001",
            verified_by: null,
            verified_at: null,
            last_verified: "2026-12-06T00:00:00Z",
            is_stale: false,
          },
          {
            id: "fac_dir_2",
            code: "ran_clinic_2",
            name: "Ranipet Care Clinic",
            facility_type: "private",
            facility_class: "clinic",
            confidence_tier: "mapped",
            district: "Ranipet",
            address: "Arcot Main Rd, Ranipet",
            pincode: "632401",
            phone: null,
            lat: 12.9275,
            lon: 79.333,
            is_24x7: false,
            accepts_108: false,
            capabilities: ["opd_clinic"],
            schemes_accepted: [],
            sources: [
              {
                name: "OpenStreetMap (ODbL)",
                url: "https://www.openstreetmap.org/node/1002",
                retrieved_at: "2026-12-06T00:00:00Z",
              },
            ],
            source_url: "https://www.openstreetmap.org/node/1002",
            verified_by: null,
            verified_at: null,
            last_verified: "2026-12-06T00:00:00Z",
            is_stale: false,
          },
        ],
      }),
    })
  );

  await context.route("**/auth/anonymous", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: "test-token",
        token_type: "bearer",
        anon_id: "anon_test_1",
        role: "patient",
        expires_in: 7200,
      }),
    })
  );

  await context.route("**/consents", (route) =>
    route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        id: "consent_1",
        subject_id: "anon_test_1",
        subject_type: "anon",
        purpose: "triage_navigation",
        text_version: "2026.1",
        granted: true,
        created_at: "2026-12-05T10:00:00Z",
      }),
    })
  );

  await context.route("**/emergency/nearest**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        level: "RED",
        need: "general",
        fallback_used: false,
        fallback_message: null,
        elapsed_ms: 2.1,
        recommendations: [
          {
            id: "fac_1",
            code: "synth_alpha",
            name: "SYNTHETIC District Hospital Alpha",
            facility_type: "district",
            district: "Tiruchirappalli",
            phone: "+91-0000000001",
            lat: 11.1271,
            lon: 78.6569,
            is_24x7: true,
            distance_km: 3.2,
            estimated_minutes: 6,
            capabilities: ["emergency", "trauma", "maternity"],
            schemes_accepted: ["CMCHIS"],
            scheme_matched: true,
            source_url: "https://example.invalid/fac",
            last_verified: "2026-11-15T00:00:00Z",
            is_stale: false,
            capability_matched: true,
            reason: "Matched emergency; open 24x7; 3.2 km",
          },
        ],
      }),
    })
  );

  await context.route("**/facilities/recommend**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        level: "AMBER",
        need: "general",
        required_capabilities: ["emergency"],
        fallback_used: false,
        fallback_message: null,
        recommendations: [
          {
            id: "fac_1",
            code: "synth_alpha",
            name: "SYNTHETIC District Hospital Alpha",
            facility_type: "district",
            district: "Tiruchirappalli",
            phone: "+91-0000000001",
            lat: 11.1271,
            lon: 78.6569,
            is_24x7: true,
            distance_km: 3.2,
            estimated_minutes: 6,
            capabilities: ["emergency"],
            schemes_accepted: ["CMCHIS"],
            scheme_matched: true,
            source_url: "https://example.invalid/fac",
            last_verified: "2026-11-15T00:00:00Z",
            is_stale: false,
            capability_matched: true,
            reason: "Matched emergency; 3.2 km",
          },
        ],
      }),
    })
  );

  await context.route("**/triage/start", (route) =>
    route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "sess_1",
        case_id: "case_1",
        level: "AMBER",
        reasons: ["[OTHER_004 v1] High fever should be checked within hours."],
        rule_hits: [{ rule_id: "OTHER_004", version: 1, level: "AMBER", escalated_for_high_risk: false }],
        open_questions: [
          {
            id: "q_chest_pain",
            ontology_id: "chest_pain",
            question_en: "Do they have chest pain?",
            question_ta: "நெஞ்சு வலி உள்ளதா?",
            max_potential_level: "RED",
          },
        ],
        llm_used: true,
        llm_status: "ok",
        latency_ms: { total_ms: 12.4 },
        created_at: "2026-12-05T10:00:00Z",
      }),
    })
  );

  await context.route("**/triage/*/answer", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "sess_1",
        case_id: "case_1",
        level: "AMBER",
        reasons: ["[OTHER_004 v1] High fever should be checked within hours."],
        rule_hits: [{ rule_id: "OTHER_004", version: 1, level: "AMBER", escalated_for_high_risk: false }],
        open_questions: [],
        llm_used: true,
        llm_status: "ok",
        latency_ms: { total_ms: 8.2 },
        created_at: "2026-12-05T10:00:00Z",
      }),
    })
  );

  await context.route("**/schemes/eligibility", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results: [
          {
            scheme_id: "cmchis",
            scheme_name: "CMCHIS",
            scheme_name_ta: "முதலமைச்சரின் விரிவான மருத்துவக் காப்பீட்டுத் திட்டம்",
            level: "state",
            status: "eligible",
            missing_fields: [],
            unverified_criteria: [],
            reasons: [],
            documents_required: ["Ration Card", "Aadhaar"],
            how_to_apply: "District kiosk",
            source_url: "https://example.invalid/cmchis",
            last_verified: "2026-11-15",
            rule_status: "draft",
          },
        ],
      }),
    })
  );

  await context.route("**/schemes/ask", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer: "CMCHIS covers inpatient care up to 5 lakh rupees.",
        language: "en",
        refused: false,
        helpline: "104",
        best_similarity: 0.85,
        citations: [
          {
            chunk_id: "c1",
            doc_title: "CMCHIS FAQ",
            page: 1,
            source_url: "https://example.invalid/cmchis",
            last_verified: "2026-11-15",
          },
        ],
        used_chunk_ids: ["c1"],
      }),
    })
  );

  await context.route("**/schemes/*/checklist", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        scheme_id: "cmchis",
        scheme_name: "CMCHIS",
        scheme_name_ta: "முதலமைச்சரின் காப்பீடு",
        level: "state",
        documents_required: ["Ration Card", "Aadhaar"],
        how_to_apply: "District kiosk",
        source_url: "https://example.invalid/cmchis",
        last_verified: "2026-11-15",
        status: "draft",
      }),
    })
  );

  await context.route("**/auth/config", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ password_login_enabled: true, google_client_id: null }),
    })
  );

  await context.route("**/auth/login", (route) => {
    const reqBody = (route.request().postDataJSON() || {}) as { username?: string };
    const uname = reqBody.username || "asha1";
    const role = uname === "clinician1" ? "clinician" : uname === "admin1" || uname === "admin" ? "admin" : "asha";
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: `${role}-token-1`,
        token_type: "bearer",
        user_id: `${role}_user_1`,
        username: uname,
        role,
        verified_by_admin: role === "clinician",
        expires_in: 28800,
      }),
    });
  });

  await context.route("**/asha/dashboard", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        households: [],
        reminders_due_today: [],
        case_summary: { total_cases: 0, red_cases: 0, amber_cases: 0, green_cases: 0, open_cases: 0 },
      }),
    })
  );

  let staffList: Array<Record<string, unknown>> = [
    {
      id: "st_1",
      email: "clinician1@arogyapath.local",
      role: "clinician",
      full_name: "Dr. Meenakshi Sundaram",
      council: "TNMC",
      registration_number: "TNMC-DEMO-001",
      is_verified: true,
      is_active: true,
      added_by: "admin",
      verified_by: "admin",
      verified_at: "2026-12-29T00:00:00Z",
      linked_user_id: "clinician_user_1",
      created_at: "2026-12-29T00:00:00Z",
      updated_at: "2026-12-29T00:00:00Z",
    },
  ];
  await context.route("**/admin/staff", (route) => {
    if (route.request().method() === "POST") {
      const b = (route.request().postDataJSON() || {}) as Record<string, unknown>;
      const row = {
        id: `st_${staffList.length + 1}`,
        email: String(b.email || ""),
        role: String(b.role || "asha"),
        full_name: b.full_name || null,
        council: b.council || null,
        registration_number: b.registration_number || null,
        is_verified: Boolean(b.is_verified),
        is_active: true,
        added_by: "admin",
        verified_by: b.is_verified ? "admin" : null,
        verified_at: b.is_verified ? "2026-12-29T00:00:00Z" : null,
        linked_user_id: null,
        created_at: "2026-12-29T00:00:00Z",
        updated_at: "2026-12-29T00:00:00Z",
      };
      staffList = [...staffList, row];
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(row) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(staffList) });
  });

  await context.route("**/clinician/cases", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          session_id: "sess_anon_1",
          session_ref: "ANON-SESSANON",
          language: "en",
          raw_input: "chest pain with sweating",
          extracted_symptoms: { chest_pain: "present" },
          rules_fired: [{ rule_code: "CHEST_001", rule_version: 1, severity: "RED" }],
          final_level: "RED",
          created_at: "2026-12-29T00:00:00Z",
          my_feedback: null,
        },
      ]),
    })
  );

  let vigLabelled = 0;
  await context.route("**/clinician/vignettes/*/label", (route) => {
    vigLabelled = 1;
    const b = (route.request().postDataJSON() || {}) as { chosen_level?: string; comment?: string };
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        vignette_id: "VIG_TEST_001",
        chosen_level: b.chosen_level || "RED",
        comment: b.comment || null,
        labelled_count: vigLabelled,
        total_count: 1,
        updated_at: "2026-12-29T00:00:00Z",
      }),
    });
  });

  await context.route("**/clinician/vignettes", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        total_count: 1,
        labelled_count: vigLabelled,
        items: [
          {
            id: "VIG_TEST_001",
            language: "en",
            text: "Severe crushing chest pain radiating to arm",
            age_group: "adult",
            sex: "m",
            pregnant: false,
            my_label: vigLabelled ? "RED" : null,
            my_comment: null,
          },
        ],
      }),
    })
  );

  await context.route("**/households", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([]),
    })
  );

  await context.route("**/sync/batch", (route) => {
    const body = route.request().postDataJSON() as {
      households?: Array<{ client_id: string }>;
      members?: Array<{ client_id: string }>;
      triage_cases?: Array<{ client_id: string }>;
    };
    const results = [
      ...(body.households || []).map((h) => ({
        client_id: h.client_id,
        entity_type: "household",
        status: "created",
      })),
      ...(body.members || []).map((m) => ({
        client_id: m.client_id,
        entity_type: "member",
        status: "created",
      })),
      ...(body.triage_cases || []).map((t) => ({
        client_id: t.client_id,
        entity_type: "triage_case",
        status: "created",
      })),
    ];
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results,
        created_count: results.length,
        already_synced_count: 0,
        conflict_count: 0,
      }),
    });
  });

  let ruleStatus = "in_review";
  const sampleRuleYaml =
    "id: BREATH_001\ncategory: breathing\nlevel: RED\nmessage_en: Not breathing\n";
  await context.route("**/admin/rules", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: "rule_v2_id",
          rule_code: "BREATH_001",
          version: 2,
          status: ruleStatus,
          severity: "RED",
          title: "Not breathing or gasping",
          yaml_body: sampleRuleYaml,
          approved_by_user_id: ruleStatus === "approved" ? "clinician_user_1" : null,
          reviewer_username: ruleStatus === "approved" ? "clinician1" : null,
          approved_at: ruleStatus === "approved" ? "2026-12-05T11:00:00Z" : null,
          created_at: "2026-12-05T10:00:00Z",
        },
      ]),
    })
  );

  await context.route("**/admin/rules/*/versions", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        rule_code: "BREATH_001",
        versions: [
          {
            id: "rule_v2_id",
            rule_code: "BREATH_001",
            version: 2,
            status: ruleStatus,
            severity: "RED",
            title: "Not breathing or gasping",
            yaml_body: sampleRuleYaml,
            approved_by_user_id: null,
            reviewer_username: null,
            approved_at: null,
            created_at: "2026-12-05T10:00:00Z",
          },
          {
            id: "rule_v1_id",
            rule_code: "BREATH_001",
            version: 1,
            status: "draft",
            severity: "AMBER",
            title: "Not breathing or gasping",
            yaml_body: "id: BREATH_001\ncategory: breathing\nlevel: AMBER\n",
            approved_by_user_id: null,
            reviewer_username: null,
            approved_at: null,
            created_at: "2026-12-04T10:00:00Z",
          },
        ],
        diff_from_version: 1,
        diff_to_version: 2,
        unified_diff: "--- v1\n+++ v2\n-level: AMBER\n+level: RED\n",
      }),
    })
  );

  await context.route("**/admin/rules/test", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        valid: true,
        rule_id: "BREATH_001",
        fired: true,
        level: "RED",
        matched_symptoms: ["not_breathing"],
        error: null,
      }),
    })
  );

  await context.route("**/admin/rules/*/approve", (route) => {
    ruleStatus = "approved";
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "rule_v2_id",
        rule_code: "BREATH_001",
        version: 2,
        status: "approved",
        severity: "RED",
        title: "Not breathing or gasping",
        yaml_body: sampleRuleYaml,
        approved_by_user_id: "clinician_user_1",
        reviewer_username: "clinician1",
        approved_at: "2026-12-05T11:00:00Z",
        created_at: "2026-12-05T10:00:00Z",
      }),
    });
  });

  await context.route("**/admin/facilities/*/verify", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "fac_1",
        code: "SYNTH-DH-1",
        name: "SYNTHETIC District Hospital Alpha",
        facility_type: "district",
        facility_class: "general_hospital",
        confidence_tier: "verified",
        district: "Madurai",
        phone: "0452-2000001",
        is_24x7: true,
        capabilities: ["emergency", "icu"],
        source_url: "https://example.invalid/fac",
        verified_by: "clinician1",
        verified_at: "2026-12-06T03:00:00Z",
        last_verified: "2026-12-06T03:00:00Z",
        freshness_color: "green",
        hospital_note: "6 ICU beds open",
        hospital_reported_at: "2026-12-05T09:00:00Z",
      }),
    })
  );

  await context.route("**/admin/facilities", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: "fac_1",
          code: "SYNTH-DH-1",
          name: "SYNTHETIC District Hospital Alpha",
          facility_type: "district",
          district: "Madurai",
          phone: "0452-2000001",
          is_24x7: true,
          capabilities: ["emergency", "icu"],
          source_url: "https://example.invalid/fac",
          last_verified: "2026-12-01T00:00:00Z",
          freshness_color: "green",
          hospital_note: "6 ICU beds open",
          hospital_reported_at: "2026-12-05T09:00:00Z",
        },
      ]),
    })
  );

  await context.route("**/admin/schemes/docs", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          scheme_code: "CMCHIS",
          doc_title: "CMCHIS Guide",
          source_url: "https://cmchis.example.invalid/guide.pdf",
          last_verified: "2026-12-01T00:00:00Z",
          chunk_count: 4,
        },
      ]),
    })
  );

  await context.route("**/admin/audit?*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: 1,
          actor_id: "clinician_user_1",
          actor_role: "clinician",
          action: "clinician.rule_approved",
          payload_json: '{"rule_code":"BREATH_001","version":2}',
          prev_hash: "0000",
          entry_hash: "abcd",
          created_at: "2026-12-05T11:00:00Z",
        },
      ]),
    })
  );

  await context.route("**/admin/audit/verify", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        valid: true,
        checked_count: 1,
        broken_at_id: null,
        reason: null,
      }),
    })
  );

  await context.route("**/facilities/hospital-update/*", (route) => {
    if (route.request().method() === "POST") {
      const payload = route.request().postDataJSON() as {
        is_24x7: boolean;
        bed_availability_note: string;
      };
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          facility_id: "fac_1",
          name: "SYNTHETIC District Hospital Alpha",
          district: "Madurai",
          is_24x7: payload.is_24x7,
          hospital_note: payload.bed_availability_note,
          hospital_reported_at: "2026-12-05T12:30:00Z",
        }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        facility_id: "fac_1",
        name: "SYNTHETIC District Hospital Alpha",
        district: "Madurai",
        is_24x7: true,
        hospital_note: "Previous desk note",
        hospital_reported_at: "2026-12-05T09:00:00Z",
      }),
    });
  });
}

async function expectNoAxeViolations(page: Page, pageName: string) {
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations, `Axe violations on ${pageName}`).toEqual([]);
}

test("i18n ta.json and en.json have identical keys and every Tamil string is marked review: needed", () => {
  const ta = JSON.parse(fs.readFileSync(TA_JSON_PATH, "utf-8")) as Record<string, unknown>;
  const en = JSON.parse(fs.readFileSync(EN_JSON_PATH, "utf-8")) as Record<string, unknown>;

  function verifyPair(taNode: Record<string, unknown>, enNode: Record<string, unknown>, prefix = "") {
    expect(Object.keys(taNode).sort()).toEqual(Object.keys(enNode).sort());
    for (const key of Object.keys(enNode)) {
      const fullKey = prefix ? `${prefix}.${key}` : key;
      const enVal = enNode[key];
      const taVal = taNode[key];
      if (typeof enVal === "string") {
        expect(taVal, `Missing review marker at ${fullKey}`).toEqual(
          expect.objectContaining({ value: expect.any(String), review: "needed" })
        );
      } else {
        verifyPair(taVal as Record<string, unknown>, enVal as Record<string, unknown>, fullKey);
      }
    }
  }
  verifyPair(ta, en);
});

test("cold start Call 108 visible in 1 tap, SOS >= 30% viewport, and Tamil/English toggle works", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");

  // Default language is Tamil
  await expect(page.locator("html")).toHaveAttribute("lang", "ta");
  const sosBtn = page.getByTestId("home-sos-btn");
  await expect(sosBtn).toBeVisible();
  await expect(sosBtn).toContainText("108");

  const viewport = page.viewportSize()!;
  const sosBox = await sosBtn.boundingBox();
  expect(sosBox!.height).toBeGreaterThanOrEqual(viewport.height * 0.3);

  // Toggle to English and back
  await page.getByTestId("lang-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(sosBtn).toContainText("Emergency SOS");

  await expect(page.getByTestId("trust-section")).toContainText("Dr. Meenakshi Sundaram, TNMC-84512");
  await expectNoAxeViolations(page, "Home");

  // One tap -> Call 108 button immediately visible
  await sosBtn.click();
  const call108 = page.getByTestId("call-108-btn");
  await expect(call108).toBeVisible();
  await expect(call108).toHaveAttribute("href", "tel:108");

  await expectNoAxeViolations(page, "Emergency");
});

test("offline mode renders SOS screen with cached facilities and stale banner", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");

  // Wait for service worker to register and control page
  await page.evaluate(async () => {
    if ("serviceWorker" in navigator) {
      await navigator.serviceWorker.ready;
    }
  });

  // Fetch once online so facilities are cached
  await page.getByTestId("home-sos-btn").click();
  await expect(page.getByText("SYNTHETIC District Hospital Alpha")).toBeVisible();

  // Return to /app, go offline, reload, and tap SOS
  await page.getByTestId("brand-home-btn").click();
  await context.setOffline(true);
  await page.reload();
  await page.getByTestId("home-sos-btn").click();

  await expect(page.getByTestId("call-108-btn")).toBeVisible();
  await expect(page.getByTestId("offline-cache-banner")).toBeVisible();
  await expect(page.getByText("SYNTHETIC District Hospital Alpha")).toBeVisible();
});

test("voice fallback to typing when SpeechRecognition unavailable + full consent/triage/result/schemes + axe", async ({
  page,
  context,
}) => {
  await page.addInitScript(() => {
    delete (window as unknown as Record<string, unknown>).SpeechRecognition;
    delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
  });
  await mockBackendRoutes(context);
  await page.goto("/app");

  // Switch to English to check English strings cleanly
  await page.getByTestId("lang-toggle").click();

  // Consent screen on first use
  await page.getByTestId("home-triage-btn").click();
  await expect(page.getByTestId("consent-page")).toBeVisible();
  await expectNoAxeViolations(page, "Consent");

  await page.getByTestId("consent-accept-btn").click();

  // Triage wizard: Age -> Pregnant -> Symptoms
  await expect(page.getByTestId("step-age")).toBeVisible();
  await expectNoAxeViolations(page, "Triage Age");
  await page.getByRole("button", { name: /^Adult \(18 to 59\)$/i }).click();

  await expect(page.getByTestId("step-pregnant")).toBeVisible();
  await page.getByRole("button", { name: /^No$/i }).click();

  await expect(page.getByTestId("step-symptoms")).toBeVisible();
  await expect(page.getByTestId("voice-fallback-notice")).toBeVisible();
  await page.locator("#symptom-input").fill("high fever since morning");
  await page.getByTestId("submit-symptoms-btn").click();

  // Single clarifying question at a time
  await expect(page.getByTestId("step-clarify")).toBeVisible();
  await expectNoAxeViolations(page, "Triage Clarify");
  await page.getByTestId("clarify-no-btn").click();

  // Result page
  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByText(/AMBER/)).toBeVisible();
  await expectNoAxeViolations(page, "Result");

  // Navigate home -> Schemes
  await page.getByRole("button", { name: "Home" }).click();
  await page.getByTestId("home-schemes-btn").click();
  await expect(page.getByTestId("schemes-page")).toBeVisible();

  await page.getByTestId("check-eligibility-btn").click();
  await expect(page.getByTestId("eligibility-results")).toBeVisible();

  await page.locator("#scheme-ask-input").fill("What does CMCHIS cover?");
  await page.getByTestId("scheme-ask-btn").click();
  await expect(page.getByTestId("scheme-ask-result")).toBeVisible();

  await expectNoAxeViolations(page, "Schemes");
});

test("ASHA offline-to-online flow queues household, member, and rules-only triage with Pending badge and syncs", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();

  // Open ASHA Mode via Sign In and log in while online
  await page.getByTestId("header-signin-btn").click();
  await page.getByTestId("signin-asha-btn").click();
  await expect(page.getByTestId("asha-login-page")).toBeVisible();
  await page.locator("#asha-user").fill("asha1");
  await page.locator("#asha-pass").fill("test-pass");
  await page.getByTestId("asha-login-btn").click();
  await expect(page.getByTestId("asha-page")).toBeVisible();

  // Go offline and create a household + member + triage
  await context.setOffline(true);
  await page.locator("#hh-code").fill("HH-OFFLINE-E2E");
  await page.getByTestId("add-household-btn").click();
  await expect(page.getByTestId("pending-badge")).toBeVisible();

  await page.getByRole("button", { name: "Add Member" }).first().click();
  await page.getByPlaceholder("Member Pseudonym (e.g. Member-A)").fill("Member-E2E");
  await page.getByPlaceholder("Age (years)").fill("4");
  await page.getByTestId("save-member-btn").click();

  await page.getByRole("button", { name: "Triage this person" }).first().click();
  await expect(page.getByTestId("step-symptoms")).toBeVisible();
  await page.locator("#symptom-input").fill("severe bleeding from leg");
  await page.getByTestId("submit-symptoms-btn").click();

  // Offline triage result uses cached rules+keywords only and displays explicit banner
  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByTestId("offline-triage-banner")).toBeVisible();
  await expect(page.getByTestId("result-call-108-btn")).toBeVisible();

  // Return to ASHA Mode and go back online -> auto/manual sync clears Pending items
  await page.getByTestId("asha-mode-btn").click();
  await expect(page.getByTestId("asha-pending-count")).toContainText("3");

  const syncPromise = page.waitForResponse("**/sync/batch");
  await context.setOffline(false);
  await syncPromise;

  await expect(page.getByTestId("asha-pending-count")).toContainText("0");
});

test("Admin / Clinician portal rules lifecycle, facilities table, audit verify, and axe accessibility", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/admin");

  await expect(page.getByTestId("admin-login-page")).toBeVisible();
  await expectNoAxeViolations(page, "Admin Login");

  await page.getByLabel("Staff username").fill("clinician1");
  await page.getByLabel("Staff password").fill("clinician-pass-1");
  await page.getByRole("button", { name: "Sign In to Portal" }).click();

  await expect(page.getByTestId("admin-portal")).toBeVisible();
  await expect(page.getByText("BREATH_001 (v2)")).toBeVisible();

  await page.getByRole("button", { name: /BREATH_001/i }).click();
  await page.getByLabel("Sample symptom text").fill("not breathing");
  await page.getByRole("button", { name: "Run Test" }).click();
  await expect(page.getByText(/Fired: true/i)).toBeVisible();

  await page.getByTestId("approve-rule-btn").click();
  await expect(page.getByRole("heading", { name: /BREATH_001 v2 \(approved\)/i })).toBeVisible();

  await page.getByRole("button", { name: "Facilities" }).click();
  await expect(page.getByText("SYNTHETIC District Hospital Alpha")).toBeVisible();
  await expect(page.getByText(/GREEN \(/)).toBeVisible();
  await page.getByTestId("verify-facility-btn-fac_1").click();
  await expect(page.getByText("VERIFIED", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Audit Viewer" }).click();
  await page.getByTestId("verify-chain-btn").click();
  await expect(page.getByText(/Chain Valid: true/i)).toBeVisible();
  await expectNoAxeViolations(page, "Admin Portal");
});

test("Public hospital self-report page updates 24x7 and bed note with zero axe violations", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/hospital-update?token=synth-signed-tok");

  await expect(page.getByText("SYNTHETIC District Hospital Alpha (Madurai)")).toBeVisible();
  await page.locator("#bed-note").fill("Emergency desk active, 5 ICU beds free");
  await page.getByRole("button", { name: "Update Hospital Status" }).click();
  await expect(page.getByText(/Updated at 2026-12-05T12:30:00Z/i)).toBeVisible();
  await expectNoAxeViolations(page, "Hospital Self-Update");
});

test("Usability /study page times task, computes SUS score without PII, and passes axe", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/study");

  await expect(page.getByTestId("study-page")).toBeVisible();
  await expectNoAxeViolations(page, "Study Setup");

  await page.getByTestId("study-start-btn").click();
  await expect(page.getByTestId("study-active-task")).toBeVisible();
  await page.getByTestId("study-action-108").click();

  await expect(page.getByTestId("study-sus-form")).toBeVisible();
  await expectNoAxeViolations(page, "Study SUS Form");
  await page.getByTestId("study-save-sus-btn").click();

  await expect(page.getByTestId("study-records-list")).toContainText("B_arogyapath");
  await expect(page.getByTestId("study-records-list")).toContainText("SUS 50.0");
  await expect(page.getByTestId("study-export-csv-btn")).toBeEnabled();
});

test("Find Hospitals directory filters, OSM attribution, Sign In, and My Cases empty state pass axe", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();

  // Open Find Hospitals from Home service card
  await page.getByTestId("home-hospitals-btn").click();
  await expect(page.getByTestId("find-hospitals-page")).toBeVisible();
  await expect(page.getByText("Royapettah Government Hospital")).toBeVisible();
  await expect(page.getByText("Official Listed")).toBeVisible();
  await expect(page.getByText("Mapped — Call to confirm")).toBeVisible();
  await expect(page.getByTestId("disclaimer-footer")).toContainText("OpenStreetMap contributors");
  await expectNoAxeViolations(page, "Find Hospitals");

  // Sign In page
  await page.getByTestId("header-signin-btn").click();
  await expect(page.getByTestId("signin-page")).toBeVisible();
  await expectNoAxeViolations(page, "Sign In");

  // My Cases empty state
  await page.goto("/my-cases");
  await expect(page.getByTestId("timeline-page")).toBeVisible();
  await expectNoAxeViolations(page, "My Cases Empty");
});

test("Fresh browser sessions submit Tamil, Tanglish, and English symptoms and reach Result screen", async ({
  browser,
}) => {
  const cases = [
    {
      label: "Tamil",
      useEnglish: false,
      symptom: "நெஞ்சு வலி மற்றும் வியர்வை",
      level: "RED" as const,
      expectedBadge: /சிவப்பு \(RED\)/,
    },
    {
      label: "Tanglish",
      useEnglish: true,
      symptom: "nenju vali romba irukku",
      level: "RED" as const,
      expectedBadge: /RED/,
    },
    {
      label: "English",
      useEnglish: true,
      symptom: "high fever since morning",
      level: "AMBER" as const,
      expectedBadge: /AMBER/,
    },
  ];

  for (const item of cases) {
    const context = await browser.newContext();
    await mockBackendRoutes(context);
    await context.unroute("**/triage/start");
    await context.route("**/triage/start", (route) =>
      route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: `sess_${item.label}`,
          case_id: `case_${item.label}`,
          level: item.level,
          reasons: [`[${item.label}] Evaluated symptom input safely.`],
          rule_hits: [
            { rule_id: "CHEST_004", version: 1, level: item.level, escalated_for_high_risk: false },
          ],
          open_questions: [],
          llm_used: false,
          llm_status: "short_circuited",
          latency_ms: { total_ms: 4.5 },
          created_at: "2026-12-06T08:00:00Z",
        }),
      })
    );

    const page = await context.newPage();
    await page.goto("/app");
    if (item.useEnglish) {
      await page.getByTestId("lang-toggle").click();
    }
    await page.getByTestId("home-triage-btn").click();
    await page.getByTestId("consent-accept-btn").click();
    await page.getByTestId("step-age").locator("button").nth(2).click();
    await page.getByTestId("step-pregnant").locator("button").nth(1).click();
    await page.locator("#symptom-input").fill(item.symptom);
    await page.getByTestId("submit-symptoms-btn").click();

    await expect(page.getByTestId("result-page")).toBeVisible();
    await expect(page.getByText(item.expectedBadge)).toBeVisible();
    await context.close();
  }
});

test("Triage UI distinguishes 401, 403, 422, 500 HTTP errors and network failures while preserving Call 108", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();
  await page.getByTestId("home-triage-btn").click();
  await page.getByTestId("consent-accept-btn").click();
  await page.getByTestId("step-age").locator("button").nth(2).click();
  await page.getByTestId("step-pregnant").locator("button").nth(1).click();

  const scenarios: Array<{
    name: string;
    handler: Parameters<typeof context.route>[1];
    expectedEn: RegExp;
    expectedTa: RegExp;
  }> = [
    {
      name: "401",
      handler: (route) =>
        route.fulfill({
          status: 401,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Token expired" }),
        }),
      expectedEn: /session has expired/i,
      expectedTa: /அமர்வு காலாவதியானது/,
    },
    {
      name: "403",
      handler: (route) =>
        route.fulfill({
          status: 403,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Consent required" }),
        }),
      expectedEn: /Consent is required/i,
      expectedTa: /சம்மதம் தேவை/,
    },
    {
      name: "422",
      handler: (route) =>
        route.fulfill({
          status: 422,
          contentType: "application/json",
          body: JSON.stringify({ detail: [{ msg: "Field required" }] }),
        }),
      expectedEn: /invalid input/i,
      expectedTa: /உள்ளீட்டுத் தகவலைச் சரிபார்க்க முடியவில்லை/,
    },
    {
      name: "500",
      handler: (route) =>
        route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Internal server error" }),
        }),
      expectedEn: /internal error/i,
      expectedTa: /சேவையகத்தில் பிழை/,
    },
    {
      name: "network",
      handler: (route) => route.abort("failed"),
      expectedEn: /Could not reach triage service/i,
      expectedTa: /சேவையை தொடர்பு கொள்ள முடியவில்லை/,
    },
  ];

  await page.locator("#symptom-input").fill("fever");
  for (const sc of scenarios) {
    await page.evaluate(() => {
      window.localStorage.setItem(
        "arogyapath_auth_state",
        JSON.stringify({ token: "test-token", anonId: "anon_test_1", consented: true })
      );
    });
    await context.unroute("**/triage/start");
    await context.route("**/triage/start", sc.handler);
    await page.getByTestId("submit-symptoms-btn").click();
    const alertBox = page.locator('[role="alert"]');
    await expect(alertBox, `Expected English message for ${sc.name}`).toContainText(sc.expectedEn);
    await expect(page.getByTestId("triage-error-call-108")).toHaveAttribute("href", "tel:108");

    await page.getByTestId("lang-toggle").click();
    await page.getByTestId("submit-symptoms-btn").click();
    await expect(alertBox, `Expected Tamil message for ${sc.name}`).toContainText(sc.expectedTa);
    await expect(page.getByTestId("triage-error-call-108")).toHaveAttribute("href", "tel:108");
    await page.getByTestId("lang-toggle").click();
  }
});

test("Role-scoped nav, Admin Staff tab, Doctor blind vignette labelling, and unauthorized card", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/app");

  // Unauthenticated visitors never see staff dashboard links
  await expect(page.getByTestId("admin-dashboard-link")).toHaveCount(0);
  await expect(page.getByTestId("clinician-dashboard-link")).toHaveCount(0);
  await expect(page.getByTestId("asha-mode-btn")).toHaveCount(0);

  // Admin signs in via /signin -> sees Admin Dashboard and Staff tab
  await page.getByTestId("header-signin-btn").click();
  await page.getByLabel("Staff username or email").fill("admin");
  await page.getByLabel("Staff password").fill("admin-pass");
  await page.getByTestId("signin-password-btn").click();
  await expect(page.getByTestId("admin-portal")).toBeVisible();
  await expect(page.getByTestId("admin-dashboard-link")).toBeVisible();

  await page.getByRole("button", { name: "Staff" }).click();
  await expect(page.getByTestId("admin-staff-panel")).toBeVisible();
  await page.getByLabel("Staff email").fill("newasha@arogyapath.local");
  await page.getByLabel("Staff role").selectOption("asha");
  await page.getByTestId("add-staff-btn").click();
  await expect(page.getByText("newasha@arogyapath.local")).toBeVisible();

  // Sign out and sign in as clinician -> lands on /clinician with blind vignette queue
  await page.getByRole("button", { name: "Sign Out" }).click();
  await page.goto("/signin");
  await page.getByLabel("Staff username or email").fill("clinician1");
  await page.getByLabel("Staff password").fill("clinician-pass");
  await page.getByTestId("signin-password-btn").click();
  await expect(page.getByTestId("clinician-dashboard")).toBeVisible();
  await expect(page.getByTestId("clinician-dashboard-link")).toBeVisible();

  await page.getByTestId("clinician-tab-vignettes").click();
  await expect(page.getByTestId("vignette-progress")).toContainText("0 / 1 labelled");
  await expect(page.getByTestId("clinician-vignettes-panel")).not.toContainText("gold_level");
  await page.getByTestId("label-red-btn").click();
  await expect(page.getByTestId("vignette-progress")).toContainText("1 / 1 labelled");

  // Unauthorized access for ASHA opening /clinician
  await page.evaluate(() => {
    window.localStorage.setItem(
      "arogyapath_admin_auth",
      JSON.stringify({ token: "asha-token-1", username: "asha1", role: "asha" })
    );
  });
  await page.goto("/clinician");
  await expect(page.getByTestId("unauthorized-banner")).toContainText(
    "Ask your administrator to add your email"
  );
});

test("Conversational 10-turn triage flow with Why-asked, free-text, and Undo", async ({
  page,
  context,
}) => {
  await mockBackendRoutes(context);

  await context.route("**/triage/route", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        intent: "symptom",
        target_route: null,
        neutral_reply_en: null,
        neutral_reply_ta: null,
        matched_cues: ["fever"],
      }),
    })
  );

  let turn = 0;
  const questionPool = [
    { id: "q1", ontology_id: "non_blanching_rash", question_en: "Any non-blanching rash?", question_ta: "தடிப்பு?", max_potential_level: "RED", complaint_area: "fever_and_infection", answer_type: "yes_no", informs_rules: ["PED_004"], is_red_flag: true },
    { id: "q2", ontology_id: "neck_stiffness", question_en: "Any stiff neck?", question_ta: "கழுத்து இறுக்கம்?", max_potential_level: "RED", complaint_area: "fever_and_infection", answer_type: "yes_no", informs_rules: ["BRAIN_005"], is_red_flag: true },
    { id: "q3", ontology_id: "high_fever", question_en: "High fever now?", question_ta: "அதிக காய்ச்சல்?", max_potential_level: "AMBER", complaint_area: "fever_and_infection", answer_type: "yes_no", informs_rules: ["OTHER_004"], is_red_flag: false },
    { id: "q4", ontology_id: "duration_hours", question_en: "How long has it lasted?", question_ta: "எத்தனை மணி நேரம்?", max_potential_level: "AMBER", complaint_area: "fever_and_infection", answer_type: "duration", informs_rules: ["OTHER_004"], is_red_flag: false },
    { id: "q5", ontology_id: "mild_cough_cold", question_en: "Mild cough or cold?", question_ta: "லேசான சளி?", max_potential_level: "GREEN", complaint_area: "fever_and_infection", answer_type: "choice", informs_rules: ["OTHER_006"], is_red_flag: false },
    { id: "q6", ontology_id: "mild_body_ache", question_en: "Mild body ache?", question_ta: "உடல் வலி?", max_potential_level: "GREEN", complaint_area: "fever_and_infection", answer_type: "yes_no", informs_rules: ["OTHER_006"], is_red_flag: false },
  ];

  await context.unroute("**/triage/start");
  await context.route("**/triage/start", (route) => {
    turn = 0;
    return route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "conv_sess_10",
        case_id: "case_conv_10",
        level: "AMBER",
        reasons: ["[OTHER_004 v1] Fever check"],
        rule_hits: [],
        open_questions: [questionPool[0]],
        understood_summary: {},
        questions_asked_count: 0,
        max_questions: 8,
        can_undo: false,
        detected_areas: ["fever_and_infection"],
        llm_used: false,
        llm_status: "disabled",
        latency_ms: { total_ms: 5.1 },
        created_at: "2026-12-29T00:00:00Z",
      }),
    });
  });

  await context.unroute("**/triage/*/answer");
  await context.route("**/triage/*/answer", (route) => {
    turn += 1;
    const remaining = turn < questionPool.length ? [questionPool[turn]] : [];
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "conv_sess_10",
        case_id: "case_conv_10",
        level: remaining.length === 0 ? "GREEN" : "AMBER",
        reasons: ["No red or amber warning signs detected."],
        rule_hits: [],
        open_questions: remaining,
        understood_summary: { non_blanching_rash: "absent", high_fever: "present" },
        questions_asked_count: turn,
        max_questions: 8,
        can_undo: true,
        detected_areas: ["fever_and_infection"],
        llm_used: false,
        llm_status: "disabled",
        latency_ms: { total_ms: 4.0 },
        created_at: "2026-12-29T00:00:00Z",
      }),
    });
  });

  await context.route("**/triage/*/undo", (route) => {
    turn = Math.max(0, turn - 1);
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "conv_sess_10",
        case_id: "case_conv_10",
        level: "AMBER",
        reasons: ["Fever check"],
        rule_hits: [],
        open_questions: [questionPool[turn]],
        understood_summary: {},
        questions_asked_count: turn,
        max_questions: 8,
        can_undo: turn > 0,
        detected_areas: ["fever_and_infection"],
        llm_used: false,
        llm_status: "disabled",
        latency_ms: { total_ms: 3.0 },
        created_at: "2026-12-29T00:00:00Z",
      }),
    });
  });

  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();
  // Turn 1-3: consent -> age -> pregnant -> initial symptom
  await page.getByTestId("home-triage-btn").click();
  await page.getByTestId("consent-accept-btn").click();
  await page.getByRole("button", { name: /18 to 59/i }).click();
  await page.getByRole("button", { name: "No", exact: true }).click();
  await page.locator("#symptom-input").fill("mild fever since yesterday");
  await page.getByTestId("submit-symptoms-btn").click();

  await expect(page.getByTestId("step-clarify")).toBeVisible();
  await page.getByTestId("why-asked-btn").click();
  await expect(page.getByTestId("why-asked-panel")).toContainText("PED_004");

  // Turn 4: answer Q1 then undo it
  await page.getByTestId("clarify-no-btn").click();
  await expect(page.getByTestId("undo-answer-btn")).toBeVisible();
  await page.getByTestId("undo-answer-btn").click();

  // Turns 5-10: complete all 6 adaptive questions (including free-text answer) to reach Result
  await page.getByTestId("clarify-free-text-input").fill("illai");
  await page.getByTestId("clarify-free-text-send").click();
  for (let i = 0; i < 5; i += 1) {
    await page.getByTestId("clarify-no-btn").click();
  }

  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByText("What to do now")).toBeVisible();
  await expect(page.getByText("Recommended facility types")).toBeVisible();
});

test("Schemes page supports Government/Private filter, score-free comparison, and Ask box chips", async ({
  page,
}) => {
  await page.route("**/auth/anonymous", (route) =>
    route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({ access_token: "anon-tok", token_type: "bearer", user_id: "u1" }),
    })
  );
  await page.route("**/consents", (route) =>
    route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({ id: "c1", purpose: "triage_navigation", granted: true }),
    })
  );
  await page.route("**/schemes/catalog**", (route) => {
    const url = new URL(route.request().url());
    const sector = url.searchParams.get("sector") || "all";
    const items = [
      {
        id: "cmchis",
        name: "CMCHIS",
        name_ta: "CMCHIS",
        scheme_sector: "government",
        scheme_sub_type: "state",
        provider: "Government of Tamil Nadu",
        who_is_it_for: ["low_income", "maternity"],
        what_it_covers: "Cashless inpatient treatment up to Rs 5 lakh.",
        what_it_covers_ta: null,
        cover_range: "Rs 5,00,000",
        eligibility: "TN ration card",
        waiting_periods: "None",
        exclusions: "Per guidelines",
        documents_required: ["Ration card", "Aadhaar"],
        brochure_url: "https://www.cmchistn.com/",
        source_url: "https://www.cmchistn.com/",
        last_verified: "2026-12-29",
      },
      {
        id: "arogya_sanjeevani",
        name: "Arogya Sanjeevani Standard Health Insurance Policy",
        name_ta: "ஆரோக்கிய சஞ்சீவனி",
        scheme_sector: "private",
        scheme_sub_type: "private_insurer",
        provider: "IRDAI-regulated insurers",
        who_is_it_for: ["anyone", "senior"],
        what_it_covers: "Standardised inpatient cover with 5% co-payment.",
        what_it_covers_ta: null,
        cover_range: "Rs 50,000 to Rs 10,00,000",
        eligibility: "18 to 65 years",
        waiting_periods: "30 days initial, 36 months PED",
        exclusions: "Cosmetic surgery",
        documents_required: ["KYC", "Age proof"],
        brochure_url: "https://policyholder.gov.in/health-insurance",
        source_url: "https://irdai.gov.in/health-insurance",
        last_verified: "2026-12-29",
      },
    ].filter((it) => sector === "all" || it.scheme_sector === sector);
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items,
        info_notice_en: "Factual scheme information only. This is not financial or insurance advice.",
        info_notice_ta: "தகவல் மட்டுமே.",
      }),
    });
  });

  await page.route("**/schemes/ask", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer: "From official scheme documents:\nCMCHIS covers up to Rs 5,00,000 per family per year.",
        language: "en",
        refused: false,
        extractive: true,
        helpline: "104",
        best_similarity: 0.72,
        citations: [
          {
            chunk_id: "c1",
            doc_title: "CMCHIS Official Summary",
            page: 1,
            source_url: "https://www.cmchistn.com/",
            last_verified: "2026-12-29T00:00:00+00:00",
          },
        ],
        used_chunk_ids: ["c1"],
      }),
    })
  );

  await page.route("**/schemes/ask/feedback", (route) =>
    route.fulfill({ status: 204, body: "" })
  );

  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();
  await page.getByTestId("home-schemes-btn").click();
  await page.getByTestId("consent-accept-btn").click();
  await expect(page.getByTestId("schemes-page")).toBeVisible();

  await page.getByTestId("sector-filter-private").click();
  await expect(page.getByTestId("catalog-card-arogya_sanjeevani")).toBeVisible();
  await expect(page.getByTestId("schemes-info-notice")).toContainText(/not financial/i);

  await page.getByTestId("toggle-compare-btn").click();
  const table = page.getByTestId("schemes-comparison-table");
  await expect(table).toBeVisible();
  await expect(table.locator("thead")).not.toContainText(/score|rank/i);

  await page.getByTestId("scheme-suggestion-chips").locator("button").first().click();
  const result = page.getByTestId("scheme-ask-result");
  await expect(result).toBeVisible();
  await expect(result).toContainText(/5,00,000/);
  await page.getByTestId("scheme-helpful-yes").click();
  await expectNoAxeViolations(page, "Schemes Catalog & Ask");
});

test("New Pulse Path brand assets exist, old logo files are removed, and header renders new logo", async ({
  page,
}) => {
  const brandFiles = [
    "logo-icon.svg",
    "logo-horizontal.svg",
    "logo-mono.svg",
    "logo-reversed.svg",
    "favicon.ico",
    "icon-192.png",
    "icon-512.png",
    "icon-512-maskable.png",
    "og-image.png",
  ];
  for (const f of brandFiles) {
    const p = path.resolve(process.cwd(), "public", "brand", f);
    expect(fs.existsSync(p), `Missing brand asset: ${f}`).toBe(true);
  }
  expect(fs.existsSync(path.resolve(process.cwd(), "public", "favicon.svg"))).toBe(false);
  expect(fs.existsSync(path.resolve(process.cwd(), "public", "pwa-icon.svg"))).toBe(false);

  const indexHtml = fs.readFileSync(path.resolve(process.cwd(), "index.html"), "utf-8");
  const viteCfg = fs.readFileSync(path.resolve(process.cwd(), "vite.config.ts"), "utf-8");
  expect(indexHtml).not.toContain("/favicon.svg");
  expect(viteCfg).not.toContain("pwa-icon.svg");
  expect(viteCfg).toContain("brand/icon-192.png");
  expect(viteCfg).toContain("brand/icon-512-maskable.png");

  await page.goto("/app");
  await expect(page.getByTestId("brand-home-btn").getByTestId("brand-mark-svg")).toBeVisible();
  await page.getByTestId("header-signin-btn").click();
  await expect(page.getByTestId("signin-page").getByTestId("brand-mark-svg")).toBeVisible();
});

test("Landing page (/) loads first, 1-tap SOS works, all 5 cards navigate, old URLs redirect, offline SOS works, and axe passes", async ({
  context,
  page,
}) => {
  await mockBackendRoutes(context);
  await page.goto("/");
  await expect(page.getByTestId("landing-page")).toBeVisible();
  await expect(page.getByTestId("landing-emergency-bar")).toBeVisible();
  await expectNoAxeViolations(page, "Landing Page (/)");

  // 1-tap Get emergency help now -> Call 108
  await page.getByTestId("landing-emergency-btn").click();
  await expect(page).toHaveURL(/\/app\/emergency$/);
  await expect(page.getByTestId("call-108-btn")).toBeVisible();

  // Start -> /app
  await page.goto("/");
  await page.getByTestId("landing-start-btn").click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByTestId("home-page")).toBeVisible();

  // 5 choice cards reach matching pages
  await page.goto("/");
  await page.getByTestId("landing-card-hospitals").click();
  await expect(page).toHaveURL(/\/app\/hospitals$/);
  await expect(page.getByTestId("find-hospitals-page")).toBeVisible();

  await page.goto("/");
  await page.getByTestId("landing-card-triage").click();
  await expect(page).toHaveURL(/\/app\/triage$/);

  await page.goto("/");
  await page.getByTestId("landing-card-schemes").click();
  await expect(page).toHaveURL(/\/app\/schemes$/);

  await page.goto("/");
  await page.getByTestId("landing-card-staff").click();
  await expect(page).toHaveURL(/\/app\/signin$/);
  await expect(page.getByTestId("signin-page")).toBeVisible();

  // Old URLs redirect to /app/*
  await page.goto("/hospitals");
  await expect(page).toHaveURL(/\/app\/hospitals$/);
  await expect(page.getByTestId("find-hospitals-page")).toBeVisible();

  await page.goto("/emergency");
  await expect(page).toHaveURL(/\/app\/emergency$/);
  await expect(page.getByTestId("call-108-btn")).toBeVisible();

  // Offline emergency from landing works
  await page.goto("/");
  await context.setOffline(true);
  await page.getByTestId("landing-emergency-btn").click();
  await expect(page.getByTestId("emergency-page")).toBeVisible();
  await expect(page.getByTestId("call-108-btn")).toBeVisible();
});
