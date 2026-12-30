import { expect, test, type BrowserContext, type Page } from "@playwright/test";

async function setupScenarioRoutes(
  context: BrowserContext,
  options: { llmDown?: boolean; dbSlowFail?: boolean } = {}
) {
  await context.route("**/trust-summary", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        approved_rule_count: 0,
        reviewers: [],
        data_updated_at: "2026-12-06T00:00:00Z",
      }),
    })
  );

  await context.route("**/auth/anonymous", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: "e2e-token",
        token_type: "bearer",
        anon_id: "anon_demo_1",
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
        id: "c_demo_1",
        subject_id: "anon_demo_1",
        subject_type: "anon",
        purpose: "triage_navigation",
        text_version: "v1",
        granted: true,
        created_at: "2026-12-05T10:00:00Z",
      }),
    })
  );

  await context.route("**/triage/start", (route) => {
    if (options.dbSlowFail) {
      return route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Database temporarily unavailable" }),
      });
    }
    if (options.llmDown) {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: "sess_llm_down",
          case_id: "case_llm_down",
          level: "AMBER",
          reasons: ["Safety fallback (Invariant I2): rules + keywords, AMBER minimum."],
          rule_hits: [],
          open_questions: [],
          llm_used: true,
          llm_status: "timeout",
          draft_rules_used: true,
          latency_ms: { total_ms: 4.0 },
          created_at: "2026-12-05T10:00:00Z",
        }),
      });
    }

    const req = (route.request().postDataJSON() || {}) as { text?: string };
    const text = req.text || "";
    if (text.includes("நெஞ்சு")) {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: "sess_a",
          case_id: "case_a",
          level: "RED",
          reasons: ["[CHEST_001 v1] நெஞ்சு வலி + வியர்வை — உடனே 108 அழைக்கவும்."],
          rule_hits: [{ rule_id: "CHEST_001", version: 1, level: "RED", escalated_for_high_risk: false }],
          open_questions: [],
          llm_used: false,
          llm_status: "short_circuited",
          draft_rules_used: true,
          latency_ms: { total_ms: 2.1 },
          created_at: "2026-12-05T10:00:00Z",
        }),
      });
    }
    if (text.includes("kuzhanthaikku")) {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: "sess_b",
          case_id: "case_b",
          level: "RED",
          reasons: ["[PED_001 v1] Child fits / seizure emergency."],
          rule_hits: [{ rule_id: "PED_001", version: 1, level: "RED", escalated_for_high_risk: false }],
          open_questions: [],
          llm_used: false,
          llm_status: "short_circuited",
          draft_rules_used: true,
          latency_ms: { total_ms: 2.0 },
          created_at: "2026-12-05T10:00:00Z",
        }),
      });
    }
    return route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        session_id: "sess_c",
        case_id: "case_c",
        level: "RED",
        reasons: ["[PREG_001 v1] Pregnancy heavy bleeding emergency."],
        rule_hits: [{ rule_id: "PREG_001", version: 1, level: "RED", escalated_for_high_risk: false }],
        open_questions: [],
        llm_used: false,
        llm_status: "short_circuited",
        draft_rules_used: true,
        latency_ms: { total_ms: 2.0 },
        created_at: "2026-12-05T10:00:00Z",
      }),
    });
  });

  await context.route("**/facilities/recommend**", (route) => {
    if (options.dbSlowFail) {
      return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "DB slow" }) });
    }
    const url = new URL(route.request().url());
    const need = url.searchParams.get("need") || "general";
    const capsByNeed: Record<string, string[]> = {
      cardiac: ["emergency", "cardiac", "icu"],
      child: ["emergency", "paediatric"],
      maternity: ["emergency", "maternity", "cemonc"],
      general: ["emergency"],
    };
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        level: "RED",
        need,
        required_capabilities: capsByNeed[need] || ["emergency"],
        fallback_used: false,
        fallback_message: null,
        recommendations: [
          {
            id: `fac_${need}`,
            code: `synth_${need}`,
            name: `SYNTHETIC ${need.toUpperCase()} Centre`,
            facility_type: "district",
            district: "Tiruchirappalli",
            phone: "+91-0000000001",
            lat: 11.1271,
            lon: 78.6569,
            is_24x7: true,
            distance_km: 3.2,
            estimated_minutes: 6,
            capabilities: capsByNeed[need] || ["emergency"],
            schemes_accepted: ["CMCHIS"],
            scheme_matched: true,
            source_url: "https://example.invalid/fac",
            last_verified: "2026-11-15T00:00:00Z",
            is_stale: false,
            capability_matched: true,
            reason: `Matched ${need}`,
          },
        ],
      }),
    });
  });

  await context.route("**/emergency/nearest**", (route) => {
    if (options.dbSlowFail) {
      return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "DB slow" }) });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        level: "RED",
        need: "general",
        fallback_used: false,
        fallback_message: null,
        elapsed_ms: 1.5,
        recommendations: [
          {
            id: "fac_cached_1",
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
            capabilities: ["emergency", "cardiac", "paediatric", "maternity"],
            schemes_accepted: ["CMCHIS"],
            scheme_matched: true,
            source_url: "https://example.invalid/fac",
            last_verified: "2026-11-15T00:00:00Z",
            is_stale: false,
            capability_matched: true,
            reason: "Matched emergency; open 24x7",
          },
        ],
      }),
    });
  });

  await context.route("**/schemes/eligibility", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results: [
          {
            scheme_id: "cmchis",
            scheme_name: "CMCHIS",
            scheme_name_ta: "CMCHIS",
            level: "state",
            status: "eligible",
            missing_fields: [],
            unverified_criteria: [],
            reasons: ["Income within limit"],
            documents_required: ["Ration Card", "Income Certificate", "Aadhaar"],
            how_to_apply: "District CMCHIS kiosk",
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
        answer: "CMCHIS covers cashless inpatient surgical and emergency cardiac care up to 5 lakh.",
        language: "en",
        refused: false,
        helpline: "104",
        best_similarity: 0.88,
        citations: [
          {
            chunk_id: "chunk_cmchis_1",
            doc_title: "CMCHIS Guide",
            page: 1,
            source_url: "https://example.invalid/cmchis-guide",
            last_verified: "2026-11-15",
          },
        ],
        used_chunk_ids: ["chunk_cmchis_1"],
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
        scheme_name_ta: "CMCHIS",
        level: "state",
        documents_required: ["Ration Card", "Income Certificate", "Aadhaar"],
        how_to_apply: "District CMCHIS kiosk",
        source_url: "https://example.invalid/cmchis",
        last_verified: "2026-11-15",
        status: "draft",
      }),
    })
  );
}

async function runSymptomInput(page: Page, symptomText: string, ageYears: string, pregnantChoice: "yes" | "no") {
  await page.goto("/app");
  await expect(page.getByTestId("disclaimer-footer")).toContainText("108");
  const toggleBtn = page.getByTestId("lang-toggle");
  if ((await toggleBtn.textContent())?.includes("English")) {
    await toggleBtn.click();
  }
  await page.getByTestId("home-triage-btn").click();
  const consentBtn = page.getByTestId("consent-accept-btn");
  if (await consentBtn.isVisible().catch(() => false)) {
    await consentBtn.click();
  }
  await page.getByRole("button", { name: ageYears }).click();
  const pregNo = page.getByRole("button", { name: pregnantChoice === "yes" ? /^Yes/i : /^No/i }).first();
  if (await pregNo.isVisible().catch(() => false)) {
    await pregNo.click();
  }
  await page.locator("#symptom-input").fill(symptomText);
  await page.getByTestId("submit-symptoms-btn").click();
}

test("Demo Scenario (a): Tamil chest pain with sweating -> RED and cardiac facility", async ({
  page,
  context,
}) => {
  await setupScenarioRoutes(context);
  await runSymptomInput(page, "நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது", "Adult (18 to 59)", "no");

  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByTestId("result-call-108-btn")).toBeVisible();
  await expect(page.getByText("SYNTHETIC CARDIAC Centre")).toBeVisible();
});

test("Demo Scenario (b): Tanglish child having fits -> RED and paediatric need", async ({
  page,
  context,
}) => {
  await setupScenarioRoutes(context);
  await runSymptomInput(page, "kuzhanthaikku valippu varuthu", "Child under 5 years", "no");

  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByTestId("result-call-108-btn")).toBeVisible();
  await expect(page.getByText("SYNTHETIC CHILD Centre")).toBeVisible();
});

test("Demo Scenario (c): Bleeding in pregnancy -> RED and maternity capability", async ({
  page,
  context,
}) => {
  await setupScenarioRoutes(context);
  await runSymptomInput(page, "pregnant lady ku heavy bleeding", "Adult (18 to 59)", "yes");

  await expect(page.getByTestId("result-page")).toBeVisible();
  await expect(page.getByTestId("result-call-108-btn")).toBeVisible();
  await expect(page.getByText("SYNTHETIC MATERNITY Centre")).toBeVisible();
});

test("Demo Scenario (d): Household asks about scheme -> eligibility, citations, checklist", async ({
  page,
  context,
}) => {
  await setupScenarioRoutes(context);
  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();
  await page.getByTestId("home-schemes-btn").click();
  await page.getByTestId("consent-accept-btn").click();

  await page.getByTestId("check-eligibility-btn").click();
  await expect(page.getByTestId("eligibility-results")).toContainText("CMCHIS");
  await page.getByRole("button", { name: "View Checklist" }).first().click();
  await expect(page.getByText("Income Certificate")).toBeVisible();

  await page.locator("#scheme-ask-input").fill("What does CMCHIS cover?");
  await page.getByTestId("scheme-ask-btn").click();
  await expect(page.getByTestId("scheme-ask-result")).toContainText("CMCHIS Guide");
});

test("Demo Scenario (e): Offline emergency screen after network cut shows cached SOS + stale banner", async ({
  page,
  context,
}) => {
  await setupScenarioRoutes(context);
  await page.goto("/app");
  await page.getByTestId("lang-toggle").click();
  await page.getByTestId("home-sos-btn").click();
  await expect(page.getByTestId("emergency-page")).toBeVisible();
  await expect(page.getByText("SYNTHETIC District Hospital Alpha")).toBeVisible();

  await page.getByTestId("brand-home-btn").click();
  await context.setOffline(true);
  await page.reload();
  await page.getByTestId("home-sos-btn").click();
  await expect(page.getByTestId("call-108-btn")).toHaveAttribute("href", "tel:108");
  await expect(page.getByTestId("offline-cache-banner")).toBeVisible();
  await expect(page.getByText("SYNTHETIC District Hospital Alpha")).toBeVisible();
});

test("Failure Drills: LLM down, DB slow, no location permission, voice unavailable all reach Call 108", async ({
  page,
  context,
}) => {
  // 1) Voice unavailable + LLM down -> AMBER fallback -> Emergency Call 108
  await page.addInitScript(() => {
    delete (window as unknown as Record<string, unknown>).SpeechRecognition;
    delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    // Block geolocation permission cleanly
    Object.defineProperty(navigator, "geolocation", {
      value: {
        getCurrentPosition: (_ok: unknown, err: (e: { code: number }) => void) =>
          err({ code: 1 }),
      },
      configurable: true,
    });
  });

  await setupScenarioRoutes(context, { llmDown: true });
  await runSymptomInput(page, "feeling unwell since morning", "Adult (18 to 59)", "no");
  await expect(page.getByTestId("result-page")).toBeVisible();
  await page.getByRole("button", { name: /Open Emergency SOS/i }).click();
  await expect(page.getByTestId("call-108-btn")).toHaveAttribute("href", "tel:108");

  // 2) DB slow / 503 during symptom submission -> direct tel:108 button inside error banner
  await context.unroute("**/triage/start");
  await context.unroute("**/facilities/recommend**");
  await context.unroute("**/emergency/nearest**");
  await setupScenarioRoutes(context, { dbSlowFail: true });
  await runSymptomInput(page, "chest pain", "Adult (18 to 59)", "no");
  await expect(page.getByTestId("triage-error-call-108")).toHaveAttribute("href", "tel:108");
});
