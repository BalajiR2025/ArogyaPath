import { useCallback, useEffect, useState } from "react";
import {
  addAdminStaff,
  approveRuleVersion,
  deleteAdminStaff,
  getAdminCoverageReport,
  getApprovedRulesCsvUrl,
  getRuleVersionsDiff,
  getRuntimeHealth,
  getRuntimeVersion,
  issueHospitalLink,
  listAdminFacilities,
  listAdminLLMProviders,
  listAdminRefusedSchemeQuestions,
  listAdminRules,
  listAdminSchemeDocs,
  listAdminSchemeRules,
  listAdminStaff,
  loginStaffUser,
  queryAdminAudit,
  retireRuleVersion,
  saveRuleDraft,
  submitRuleForReview,
  testRuleCandidate,
  updateAdminFacility,
  updateAdminStaff,
  uploadAdminSchemeDoc,
  verifyAdminAuditChain,
  verifyAdminFacility,
  verifyAdminSchemeRule,
} from "../services/api";
import type {
  AdminFacilityResponse,
  AuditEntryResponse,
  AuditVerificationResponse,
  CoverageReportResponse,
  LLMProviderHealthItem,
  RefusedSchemeQuestionItem,
  RuleTestResponse,
  RuleVersionResponse,
  RuleVersionsDiffResponse,
  RuntimeHealthResponse,
  RuntimeVersionResponse,
  SchemeDocSummaryResponse,
  SchemeRuleAdminItem,
  StaffMemberResponse,
  StaffRole,
} from "../types/api";

type AdminTab = "staff" | "rules" | "facilities" | "schemes" | "coverage" | "audit" | "providers";

const ADMIN_AUTH_KEY = "arogyapath_admin_auth";

interface StoredStaffAuth {
  token: string;
  username: string;
  role: string;
}

const CAPABILITY_OPTIONS = [
  "emergency",
  "trauma",
  "maternity",
  "cemonc",
  "paediatric",
  "icu",
  "dialysis",
  "blood_bank",
  "ambulance",
  "cardiology",
  "neurology",
  "respiratory",
  "toxicology",
  "surgery",
  "general_medicine",
  "opd_clinic",
];

export function AdminPage() {
  const [auth, setAuth] = useState<StoredStaffAuth | null>(() => {
    try {
      const raw = window.localStorage.getItem(ADMIN_AUTH_KEY);
      return raw ? (JSON.parse(raw) as StoredStaffAuth) : null;
    } catch {
      return null;
    }
  });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [tab, setTab] = useState<AdminTab>("rules");

  // Rules state
  const [rules, setRules] = useState<RuleVersionResponse[]>([]);
  const [selectedRule, setSelectedRule] = useState<RuleVersionResponse | null>(null);
  const [yamlDraft, setYamlDraft] = useState("");
  const [ruleVersions, setRuleVersions] = useState<RuleVersionsDiffResponse | null>(null);
  const [ruleMessage, setRuleMessage] = useState<string | null>(null);
  const [testText, setTestText] = useState("");
  const [testResult, setTestResult] = useState<RuleTestResponse | null>(null);

  // Facilities state
  const [facilities, setFacilities] = useState<AdminFacilityResponse[]>([]);
  const [editingFac, setEditingFac] = useState<AdminFacilityResponse | null>(null);
  const [editPhone, setEditPhone] = useState("");
  const [edit24x7, setEdit24x7] = useState(true);
  const [editCaps, setEditCaps] = useState<string[]>([]);
  const [hospitalLink, setHospitalLink] = useState<string | null>(null);

  // Scheme docs state
  const [schemeDocs, setSchemeDocs] = useState<SchemeDocSummaryResponse[]>([]);
  const [refusedQuestions, setRefusedQuestions] = useState<RefusedSchemeQuestionItem[]>([]);
  const [docFile, setDocFile] = useState<File | null>(null);
  const [docSchemeCode, setDocSchemeCode] = useState("cmchis");
  const [docTitle, setDocTitle] = useState("");
  const [docSourceUrl, setDocSourceUrl] = useState("");
  const [docStatus, setDocStatus] = useState<string | null>(null);

  // Audit state
  const [auditRows, setAuditRows] = useState<AuditEntryResponse[]>([]);
  const [auditVerify, setAuditVerify] = useState<AuditVerificationResponse | null>(null);
  const [filterCase, setFilterCase] = useState("");
  const [filterRule, setFilterRule] = useState("");
  const [filterActor, setFilterActor] = useState("");
  const [filterFrom, setFilterFrom] = useState("");
  const [filterTo, setFilterTo] = useState("");

  // Staff allowlist state (admin only)
  const [staffRows, setStaffRows] = useState<StaffMemberResponse[]>([]);
  const [staffEmail, setStaffEmail] = useState("");
  const [staffRole, setStaffRole] = useState<StaffRole>("clinician");
  const [staffName, setStaffName] = useState("");
  const [staffCouncil, setStaffCouncil] = useState("");
  const [staffRegNo, setStaffRegNo] = useState("");
  const [staffVerified, setStaffVerified] = useState(false);
  const [staffStatus, setStaffStatus] = useState<string | null>(null);
  const [llmProviders, setLlmProviders] = useState<LLMProviderHealthItem[]>([]);
  const [coverage, setCoverage] = useState<CoverageReportResponse | null>(null);
  const [schemeRules, setSchemeRules] = useState<SchemeRuleAdminItem[]>([]);
  const [schemeRuleStatus, setSchemeRuleStatus] = useState<string | null>(null);
  const [runtimeVersion, setRuntimeVersion] = useState<RuntimeVersionResponse | null>(null);
  const [runtimeHealth, setRuntimeHealth] = useState<RuntimeHealthResponse | null>(null);

  const loadCoverage = useCallback(async (tok: string) => {
    setCoverage(await getAdminCoverageReport(tok));
  }, []);

  const loadProviders = useCallback(async (tok: string) => {
    const [providers, health] = await Promise.all([
      listAdminLLMProviders(tok),
      getRuntimeHealth().catch(() => null),
    ]);
    setLlmProviders(providers);
    setRuntimeHealth(health);
  }, []);

  const loadStaff = useCallback(async (tok: string) => {
    try {
      setStaffRows(await listAdminStaff(tok));
    } catch {
      setStaffStatus("Could not load staff allowlist.");
    }
  }, []);

  const loadRules = useCallback(async (tok: string) => {
    const list = await listAdminRules(tok);
    setRules(list);
  }, []);

  const loadFacilities = useCallback(async (tok: string) => {
    setFacilities(await listAdminFacilities(tok));
  }, []);

  const loadDocs = useCallback(async (tok: string) => {
    const [docs, refused, sRules] = await Promise.all([
      listAdminSchemeDocs(tok),
      listAdminRefusedSchemeQuestions(tok),
      listAdminSchemeRules(tok),
    ]);
    setSchemeDocs(docs);
    setRefusedQuestions(refused);
    setSchemeRules(sRules);
  }, []);

  const loadAudit = useCallback(async (tok: string) => {
    setAuditRows(
      await queryAdminAudit(tok, {
        case_id: filterCase,
        rule_id: filterRule,
        actor: filterActor,
        date_from: filterFrom,
        date_to: filterTo,
      })
    );
  }, [filterCase, filterRule, filterActor, filterFrom, filterTo]);

  useEffect(() => {
    if (!auth) return;
    void getRuntimeVersion().then(setRuntimeVersion).catch(() => setRuntimeVersion(null));
    if (tab === "staff" && auth.role === "admin") void loadStaff(auth.token);
    if (tab === "rules") void loadRules(auth.token);
    if (tab === "facilities") void loadFacilities(auth.token);
    if (tab === "schemes") void loadDocs(auth.token);
    if (tab === "coverage") void loadCoverage(auth.token);
    if (tab === "audit") void loadAudit(auth.token);
    if (tab === "providers") void loadProviders(auth.token);
  }, [auth, tab, loadStaff, loadRules, loadFacilities, loadDocs, loadCoverage, loadAudit, loadProviders]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    try {
      const res = await loginStaffUser(username.trim(), password);
      if (res.role !== "admin" && res.role !== "clinician") {
        setLoginError("Admin or Clinician role required.");
        return;
      }
      const next: StoredStaffAuth = { token: res.access_token, username: res.username, role: res.role };
      window.localStorage.setItem(ADMIN_AUTH_KEY, JSON.stringify(next));
      setAuth(next);
    } catch {
      setLoginError("Invalid staff credentials.");
    }
  }

  async function handleSelectRule(rule: RuleVersionResponse) {
    if (!auth) return;
    setSelectedRule(rule);
    setYamlDraft(rule.yaml_body);
    setRuleMessage(null);
    setTestResult(null);
    const versions = await getRuleVersionsDiff(auth.token, rule.rule_code);
    setRuleVersions(versions);
  }

  async function handleSaveNewVersion() {
    if (!auth || !selectedRule) return;
    setRuleMessage(null);
    try {
      const created = await saveRuleDraft(auth.token, yamlDraft, selectedRule.rule_code);
      setRuleMessage(`Created draft v${created.version}`);
      await loadRules(auth.token);
      await handleSelectRule(created);
    } catch {
      setRuleMessage("Failed to validate or save YAML draft.");
    }
  }

  async function handleExportCsv() {
    if (!auth) return;
    const resp = await fetch(getApprovedRulesCsvUrl(), {
      headers: { Authorization: `Bearer ${auth.token}` },
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "approved_rules.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleUploadDoc(e: React.FormEvent) {
    e.preventDefault();
    if (!auth || !docFile || !docTitle.trim() || !docSourceUrl.trim()) return;
    setDocStatus("Uploading & rebuilding FAISS index...");
    const fd = new FormData();
    fd.append("file", docFile);
    fd.append("scheme_code", docSchemeCode);
    fd.append("doc_title", docTitle.trim());
    fd.append("source_url", docSourceUrl.trim());
    try {
      const res = await uploadAdminSchemeDoc(auth.token, fd);
      setDocStatus(`Indexed ${res.chunk_count} chunks for ${res.doc_title}`);
      await loadDocs(auth.token);
    } catch {
      setDocStatus("Upload failed.");
    }
  }

  if (!auth) {
    return (
      <section data-testid="admin-login-page" className="max-w-md mx-auto bg-white rounded-2xl border-2 border-slate-300 p-6 space-y-4">
        <h1 className="text-2xl font-black text-slate-900">Admin & Clinician Portal Login</h1>
        {loginError ? (
          <div role="alert" className="p-3 rounded-xl bg-red-100 border border-red-400 text-red-950 font-bold">
            {loginError}
          </div>
        ) : null}
        <form onSubmit={handleLogin} className="space-y-4">
          <input
            aria-label="Staff username"
            type="text"
            placeholder="Username (admin or clinician1)"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className="w-full min-h-[48px] px-3 rounded-xl border-2 border-slate-400"
            required
          />
          <input
            aria-label="Staff password"
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full min-h-[48px] px-3 rounded-xl border-2 border-slate-400"
            required
          />
          <button
            type="submit"
            className="w-full min-h-[48px] px-4 rounded-xl bg-emerald-800 text-white font-extrabold"
          >
            Sign In to Portal
          </button>
        </form>
      </section>
    );
  }

  return (
    <div data-testid="admin-portal" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 ap-card p-5">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900">ArogyaPath Admin Portal</h1>
          <p className="text-sm font-semibold text-slate-600">
            Signed in as <strong>{auth.username}</strong> ({auth.role.toUpperCase()})
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            window.localStorage.removeItem(ADMIN_AUTH_KEY);
            setAuth(null);
          }}
          className="min-h-[44px] px-4 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-300 font-bold text-sm text-slate-900 ap-motion"
        >
          Sign Out
        </button>
      </div>

      {runtimeVersion && (runtimeVersion.degraded || runtimeVersion.rules_loaded === 0) ? (
        <div
          role="alert"
          data-testid="admin-degraded-banner"
          className="p-4 rounded-2xl border-2 border-red-500 bg-red-50 text-red-950 text-sm font-bold"
        >
          Degraded Triage Mode: {runtimeVersion.rules_loaded} active triage rules loaded
          (environment: {runtimeVersion.environment}, allow_draft_rules:{" "}
          {String(runtimeVersion.allow_draft_rules)}). Triage enforces AMBER minimum until approved
          rules are active.
        </div>
      ) : null}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3" data-testid="admin-kpi-cards">
        <div className="ap-card p-4">
          <div className="text-xs font-bold uppercase text-slate-500">Staff Accounts</div>
          <div className="text-2xl font-extrabold text-slate-900 mt-1">{staffRows.length}</div>
        </div>
        <div className="ap-card p-4">
          <div className="text-xs font-bold uppercase text-slate-500">Triage Rules</div>
          <div className="text-2xl font-extrabold text-slate-900 mt-1">{rules.length}</div>
        </div>
        <div className="ap-card p-4">
          <div className="text-xs font-bold uppercase text-slate-500">Facilities</div>
          <div className="text-2xl font-extrabold text-[#0B5D6B] mt-1">{facilities.length}</div>
        </div>
        <div className="ap-card p-4">
          <div className="text-xs font-bold uppercase text-slate-500">Refused Queries</div>
          <div className="text-2xl font-extrabold text-amber-800 mt-1">{refusedQuestions.length}</div>
        </div>
      </div>

      <nav
        className="flex flex-wrap gap-2 p-1.5 rounded-2xl bg-slate-100 border border-slate-200"
        aria-label="Admin sections"
      >
        {(
          [
            ...(auth.role === "admin" ? ([["staff", "Staff"]] as const) : []),
            ["rules", "Rules Lifecycle"],
            ["facilities", "Facilities"],
            ["schemes", "Scheme Docs"],
            ["coverage", "Coverage Report"],
            ["audit", "Audit Viewer"],
            ["providers", "LLM Providers"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`min-h-[44px] px-4 rounded-xl font-bold text-sm ${
              tab === key
                ? "bg-[#084752] text-white shadow-sm"
                : "text-slate-700 hover:bg-white/80 hover:text-slate-900"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      {tab === "rules" ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5 bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-black">Rules ({rules.length})</h2>
              <button
                type="button"
                onClick={handleExportCsv}
                className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-bold"
              >
                Export Approved CSV
              </button>
            </div>
            <ul className="space-y-2 max-h-[540px] overflow-y-auto">
              {rules.map((r) => {
                const chipColor =
                  r.status === "approved"
                    ? "bg-emerald-100 text-emerald-950 border-emerald-500"
                    : r.status === "in_review"
                      ? "bg-amber-100 text-amber-950 border-amber-500"
                      : r.status === "retired"
                        ? "bg-slate-200 text-slate-700 border-slate-400"
                        : "bg-blue-100 text-blue-950 border-blue-400";
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => handleSelectRule(r)}
                      className={`w-full text-left p-3 rounded-xl border-2 ${
                        selectedRule?.id === r.id ? "border-emerald-700 bg-emerald-50" : "border-slate-200"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-black text-sm">
                          {r.rule_code} (v{r.version})
                        </span>
                        <span className={`px-2 py-0.5 rounded-full border text-xs font-bold ${chipColor}`}>
                          {r.status}
                        </span>
                      </div>
                      <p className="text-xs text-slate-700 truncate mt-1">{r.title}</p>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          <div className="lg:col-span-7 bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-4">
            {selectedRule ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-lg font-black">
                    {selectedRule.rule_code} v{selectedRule.version} ({selectedRule.status})
                  </h2>
                  <div className="flex flex-wrap gap-2">
                    {selectedRule.status === "draft" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          const upd = await submitRuleForReview(auth.token, selectedRule.id);
                          await loadRules(auth.token);
                          await handleSelectRule(upd);
                        }}
                        className="px-3 py-1.5 rounded-lg bg-amber-600 text-white text-sm font-bold"
                      >
                        Submit for Review
                      </button>
                    ) : null}

                    {auth.role === "clinician" && selectedRule.status === "in_review" ? (
                      <button
                        type="button"
                        data-testid="approve-rule-btn"
                        onClick={async () => {
                          const upd = await approveRuleVersion(auth.token, selectedRule.id);
                          await loadRules(auth.token);
                          await handleSelectRule(upd);
                        }}
                        className="px-3 py-1.5 rounded-lg bg-emerald-800 text-white text-sm font-bold"
                      >
                        Approve (Clinician)
                      </button>
                    ) : null}

                    {selectedRule.status !== "retired" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          const upd = await retireRuleVersion(auth.token, selectedRule.id);
                          await loadRules(auth.token);
                          await handleSelectRule(upd);
                        }}
                        className="px-3 py-1.5 rounded-lg bg-slate-700 text-white text-sm font-bold"
                      >
                        Retire
                      </button>
                    ) : null}
                  </div>
                </div>

                {ruleMessage ? (
                  <p className="p-2 rounded-lg bg-slate-100 text-sm font-bold">{ruleMessage}</p>
                ) : null}

                <div>
                  <label htmlFor="rule-yaml-editor" className="block text-sm font-bold mb-1">
                    YAML Editor
                  </label>
                  <textarea
                    id="rule-yaml-editor"
                    rows={11}
                    value={yamlDraft}
                    onChange={(e) => setYamlDraft(e.target.value)}
                    className="w-full p-3 rounded-xl border-2 border-slate-400 font-mono text-xs"
                  />
                  {auth.role === "admin" ? (
                    <button
                      type="button"
                      onClick={handleSaveNewVersion}
                      className="mt-2 px-4 py-2 rounded-xl bg-slate-900 text-white font-bold text-sm"
                    >
                      Save New Draft Version
                    </button>
                  ) : null}
                </div>

                <div className="p-3 rounded-xl bg-slate-50 border border-slate-300 space-y-2">
                  <h3 className="font-extrabold text-sm">Test This Rule</h3>
                  <div className="flex gap-2">
                    <input
                      aria-label="Sample symptom text"
                      type="text"
                      value={testText}
                      onChange={(e) => setTestText(e.target.value)}
                      placeholder="Enter sample symptom text..."
                      className="flex-1 px-3 py-2 rounded-lg border border-slate-400 text-sm"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        setTestResult(
                          await testRuleCandidate(auth.token, { yaml_body: yamlDraft, text: testText })
                        );
                      }}
                      className="px-4 py-2 rounded-lg bg-emerald-800 text-white text-sm font-bold"
                    >
                      Run Test
                    </button>
                  </div>
                  {testResult ? (
                    <p className="text-xs font-bold">
                      {testResult.valid
                        ? `Valid YAML • Fired: ${String(testResult.fired)} • Level: ${testResult.level} • Symptoms: ${testResult.matched_symptoms.join(", ") || "none"}`
                        : `Invalid: ${testResult.error}`}
                    </p>
                  ) : null}
                </div>

                {ruleVersions ? (
                  <div className="space-y-2">
                    <h3 className="font-extrabold text-sm">
                      Version History ({ruleVersions.versions.length}) & Diff
                    </h3>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <pre className="p-2 rounded-lg bg-slate-100 text-xs overflow-x-auto max-h-40">
                        {ruleVersions.versions[1]?.yaml_body || "No previous version"}
                      </pre>
                      <pre className="p-2 rounded-lg bg-emerald-50 text-xs overflow-x-auto max-h-40">
                        {ruleVersions.versions[0]?.yaml_body}
                      </pre>
                    </div>
                    {ruleVersions.unified_diff ? (
                      <pre className="p-2 rounded-lg bg-slate-900 text-slate-100 text-xs overflow-x-auto">
                        {ruleVersions.unified_diff}
                      </pre>
                    ) : null}
                  </div>
                ) : null}
              </>
            ) : (
              <p className="text-slate-600 font-semibold">Select a rule from the left list to inspect or edit.</p>
            )}
          </div>
        </div>
      ) : null}

      {tab === "facilities" ? (
        <div className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-4">
          <h2 className="text-xl font-black">Facilities Verification Table</h2>
          {hospitalLink ? (
            <div className="p-3 rounded-xl bg-blue-50 border border-blue-400 text-xs font-mono break-all">
              Hospital Self-Report Link: {hospitalLink}
            </div>
          ) : null}
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left border-collapse">
              <thead>
                <tr className="border-b-2 border-slate-300">
                  <th className="py-2 pr-3">Name</th>
                  <th className="py-2 pr-3">Tier</th>
                  <th className="py-2 pr-3">Phone</th>
                  <th className="py-2 pr-3">24x7</th>
                  <th className="py-2 pr-3">Capabilities</th>
                  <th className="py-2 pr-3">Last Verified</th>
                  <th className="py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {facilities.map((fac) => {
                  const colorBadge =
                    fac.freshness_color === "green"
                      ? "bg-emerald-100 text-emerald-950 border-emerald-500"
                      : fac.freshness_color === "amber"
                        ? "bg-amber-100 text-amber-950 border-amber-500"
                        : "bg-red-100 text-red-950 border-red-500";
                  return (
                    <tr key={fac.id} className="border-b border-slate-200">
                      <td className="py-2 pr-3 font-bold">
                        {fac.name}
                        {fac.hospital_note ? (
                          <div className="text-xs text-blue-800">
                            Hospital: {fac.hospital_note} ({fac.hospital_reported_at?.slice(0, 10)})
                          </div>
                        ) : null}
                      </td>
                      <td className="py-2 pr-3">
                        <span className="px-2 py-0.5 rounded-full border text-xs font-bold bg-[#E6F3F5] text-[#084752] border-[#99CDD6]">
                          {(fac.confidence_tier ?? "mapped").toUpperCase()}
                        </span>
                      </td>
                      <td className="py-2 pr-3">{fac.phone || "-"}</td>
                      <td className="py-2 pr-3">{fac.is_24x7 ? "Yes" : "No"}</td>
                      <td className="py-2 pr-3">{fac.capabilities.join(", ")}</td>
                      <td className="py-2 pr-3">
                        <span className={`px-2 py-0.5 rounded-full border text-xs font-bold ${colorBadge}`}>
                          {fac.freshness_color.toUpperCase()} ({fac.last_verified.slice(0, 10)})
                        </span>
                      </td>
                      <td className="py-2 flex flex-wrap gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingFac(fac);
                            setEditPhone(fac.phone || "");
                            setEdit24x7(fac.is_24x7);
                            setEditCaps(fac.capabilities);
                          }}
                          className="px-2.5 py-1 rounded-lg bg-slate-900 text-white text-xs font-bold"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            const res = await issueHospitalLink(auth.token, fac.id);
                            setHospitalLink(res.public_url);
                          }}
                          className="px-2.5 py-1 rounded-lg bg-[#0B5D6B] text-white text-xs font-bold"
                        >
                          Hospital Link
                        </button>
                        <button
                          type="button"
                          data-testid={`verify-facility-btn-${fac.id}`}
                          onClick={async () => {
                            const updated = await verifyAdminFacility(auth.token, fac.id);
                            setFacilities((prev) =>
                              prev.map((item) => (item.id === updated.id ? updated : item))
                            );
                          }}
                          className="px-2.5 py-1 rounded-lg bg-emerald-800 hover:bg-emerald-900 text-white text-xs font-bold"
                        >
                          Mark Verified
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {editingFac ? (
            <div className="p-4 rounded-xl bg-slate-100 border border-slate-300 space-y-3">
              <h3 className="font-extrabold">Edit {editingFac.name}</h3>
              <div className="flex flex-wrap gap-3">
                <input
                  type="text"
                  value={editPhone}
                  onChange={(e) => setEditPhone(e.target.value)}
                  placeholder="Phone"
                  className="px-3 py-2 rounded-lg border border-slate-400 bg-white"
                />
                <label className="flex items-center gap-2 font-bold">
                  <input
                    type="checkbox"
                    checked={edit24x7}
                    onChange={(e) => setEdit24x7(e.target.checked)}
                  />
                  24x7 Open
                </label>
              </div>
              <div className="flex flex-wrap gap-2">
                {CAPABILITY_OPTIONS.map((cap) => (
                  <label key={cap} className="flex items-center gap-1 text-xs font-semibold bg-white px-2 py-1 rounded border">
                    <input
                      type="checkbox"
                      checked={editCaps.includes(cap)}
                      onChange={(e) =>
                        setEditCaps((prev) =>
                          e.target.checked ? [...prev, cap] : prev.filter((c) => c !== cap)
                        )
                      }
                    />
                    {cap}
                  </label>
                ))}
              </div>
              <button
                type="button"
                onClick={async () => {
                  await updateAdminFacility(auth.token, editingFac.id, {
                    phone: editPhone || null,
                    is_24x7: edit24x7,
                    capabilities: editCaps,
                  });
                  setEditingFac(null);
                  await loadFacilities(auth.token);
                }}
                className="px-4 py-2 rounded-xl bg-emerald-800 text-white font-bold text-sm"
              >
                Save & Verify Now
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {tab === "schemes" ? (
        <div className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-4">
          <h2 className="text-xl font-black">Scheme Documents & Index Rebuild</h2>
          <form onSubmit={handleUploadDoc} className="grid gap-3 sm:grid-cols-2 p-3 bg-slate-50 rounded-xl border">
            <input
              type="text"
              value={docSchemeCode}
              onChange={(e) => setDocSchemeCode(e.target.value)}
              placeholder="Scheme code (e.g. cmchis)"
              className="px-3 py-2 rounded-lg border border-slate-400 bg-white"
              required
            />
            <input
              type="text"
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
              placeholder="Document title"
              className="px-3 py-2 rounded-lg border border-slate-400 bg-white"
              required
            />
            <input
              type="text"
              value={docSourceUrl}
              onChange={(e) => setDocSourceUrl(e.target.value)}
              placeholder="Official source URL"
              className="px-3 py-2 rounded-lg border border-slate-400 bg-white"
              required
            />
            <input
              type="file"
              accept=".pdf,.txt,.md"
              onChange={(e) => setDocFile(e.target.files?.[0] ?? null)}
              className="px-2 py-1"
              required
            />
            <button
              type="submit"
              className="sm:col-span-2 px-4 py-2 rounded-xl bg-emerald-800 text-white font-bold"
            >
              Upload & Rebuild Index
            </button>
            {docStatus ? <p className="sm:col-span-2 text-sm font-bold">{docStatus}</p> : null}
          </form>

          <ul className="space-y-2">
            {schemeDocs.map((d) => (
              <li key={`${d.scheme_code}-${d.doc_title}`} className="p-3 rounded-xl border border-slate-300 text-sm">
                <strong>[{d.scheme_code}] {d.doc_title}</strong> ({d.chunk_count} chunks) • {d.source_url} •{" "}
                {d.last_verified.slice(0, 10)}
              </li>
            ))}
          </ul>

          <div className="pt-4 border-t border-slate-200 space-y-2" data-testid="admin-scheme-rules-verify">
            <h3 className="text-lg font-black text-slate-900">
              Scheme Eligibility Rules Verification ({schemeRules.length})
            </h3>
            {schemeRuleStatus ? (
              <p className="text-sm font-bold text-[#084752]">{schemeRuleStatus}</p>
            ) : null}
            <ul className="space-y-2">
              {schemeRules.map((sr) => (
                <li
                  key={sr.scheme_id}
                  className="p-3 rounded-xl border border-slate-300 flex flex-wrap items-center justify-between gap-2 text-sm"
                >
                  <div>
                    <div className="font-extrabold text-slate-900">
                      {sr.name} ({sr.scheme_id})
                    </div>
                    <div className="text-xs text-slate-600">
                      Status: <span className="font-bold">{sr.rule_status}</span>
                      {sr.verified_by ? ` · Verified by ${sr.verified_by}` : ""}
                      {sr.source_url ? ` · ${sr.source_url}` : ""}
                      {sr.proposed_source_url ? ` · Proposed: ${sr.proposed_source_url}` : ""}
                    </div>
                    {sr.proposed_quote ? (
                      <div className="text-[11px] text-slate-700 mt-1 italic">
                        Proposed quote: “{sr.proposed_quote}”
                      </div>
                    ) : null}
                  </div>
                  {sr.rule_status !== "approved" && sr.rule_status !== "verified" ? (
                    <button
                      type="button"
                      onClick={async () => {
                        setSchemeRuleStatus(null);
                        try {
                          const res = await verifyAdminSchemeRule(
                            auth.token,
                            sr.scheme_id,
                            sr.proposed_source_url || undefined
                          );
                          setSchemeRuleStatus(`Marked ${res.scheme_id} verified.`);
                          await loadDocs(auth.token);
                        } catch (err) {
                          setSchemeRuleStatus(err instanceof Error ? err.message : "Verify failed");
                        }
                      }}
                      className="min-h-[38px] px-3 rounded-xl bg-emerald-700 text-white font-bold text-xs"
                    >
                      Mark Verified
                    </button>
                  ) : (
                    <span className="px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-bold">
                      Verified
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>

          <div className="pt-4 border-t border-slate-200 space-y-2" data-testid="admin-refused-questions">
            <h3 className="text-lg font-black text-slate-900">
              Refused Scheme Questions (No Personal Data)
            </h3>
            {refusedQuestions.length === 0 ? (
              <p className="text-sm text-slate-600">No refused questions logged yet.</p>
            ) : (
              <ul className="space-y-2">
                {refusedQuestions.map((rq) => (
                  <li key={rq.id} className="p-3 rounded-xl border border-amber-300 bg-amber-50 text-sm">
                    <span className="font-bold">[{rq.language}]</span> {rq.question}{" "}
                    <span className="text-xs text-slate-600">
                      (sim {rq.best_similarity.toFixed(2)} • {rq.timestamp.slice(0, 16)})
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}

      {tab === "coverage" ? (
        <div className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-4" data-testid="admin-coverage-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-black text-slate-900">Verification Coverage Report</h2>
            <button
              type="button"
              onClick={() => void loadCoverage(auth.token)}
              className="min-h-[40px] px-4 rounded-xl bg-slate-900 text-white font-bold text-xs"
            >
              Refresh
            </button>
          </div>
          {!coverage ? (
            <p className="text-sm text-slate-600">Loading coverage report...</p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50">
                <div className="text-xs font-bold uppercase text-slate-600">Triage Rules Approved</div>
                <div className="text-2xl font-extrabold text-[#084752] mt-1">
                  {coverage.triage_rules.percent}%
                </div>
                <div className="text-xs text-slate-700 mt-1">
                  {coverage.triage_rules.approved} of {coverage.triage_rules.total} rules
                </div>
              </div>
              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50">
                <div className="text-xs font-bold uppercase text-slate-600">Scheme Rules Verified</div>
                <div className="text-2xl font-extrabold text-[#084752] mt-1">
                  {coverage.scheme_rules.percent}%
                </div>
                <div className="text-xs text-slate-700 mt-1">
                  {coverage.scheme_rules.verified} of {coverage.scheme_rules.total} schemes
                </div>
              </div>
              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50">
                <div className="text-xs font-bold uppercase text-slate-600">Major Hospitals Verified</div>
                <div className="text-2xl font-extrabold text-[#084752] mt-1">
                  {coverage.major_hospitals.percent}%
                </div>
                <div className="text-xs text-slate-700 mt-1">
                  {coverage.major_hospitals.verified} of {coverage.major_hospitals.total} major hospitals
                </div>
              </div>
              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50">
                <div className="text-xs font-bold uppercase text-slate-600">All Facilities Verified</div>
                <div className="text-2xl font-extrabold text-[#084752] mt-1">
                  {coverage.all_facilities.percent}%
                </div>
                <div className="text-xs text-slate-700 mt-1">
                  {coverage.all_facilities.verified} of {coverage.all_facilities.total} facilities
                </div>
              </div>
            </div>
          )}
        </div>
      ) : null}

      {tab === "audit" ? (
        <div className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-black">Audit Log Viewer</h2>
            <button
              type="button"
              onClick={async () => setAuditVerify(await verifyAdminAuditChain(auth.token))}
              data-testid="verify-chain-btn"
              className="px-4 py-2 rounded-xl bg-emerald-800 text-white font-bold text-sm"
            >
              Verify Hash Chain
            </button>
          </div>

          {auditVerify ? (
            <div
              className={`p-3 rounded-xl border font-bold text-sm ${
                auditVerify.valid
                  ? "bg-emerald-50 border-emerald-500 text-emerald-950"
                  : "bg-red-50 border-red-500 text-red-950"
              }`}
            >
              Chain Valid: {String(auditVerify.valid)} • Checked Rows: {auditVerify.checked_count}
              {auditVerify.reason ? ` • Broken at ${auditVerify.broken_at_id}: ${auditVerify.reason}` : ""}
            </div>
          ) : null}

          <div className="grid gap-2 sm:grid-cols-6">
            <input
              type="text"
              placeholder="Case ID"
              value={filterCase}
              onChange={(e) => setFilterCase(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-400 text-sm"
            />
            <input
              type="text"
              placeholder="Rule ID"
              value={filterRule}
              onChange={(e) => setFilterRule(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-400 text-sm"
            />
            <input
              type="text"
              placeholder="Actor ID"
              value={filterActor}
              onChange={(e) => setFilterActor(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-400 text-sm"
            />
            <input
              type="date"
              aria-label="Date from"
              value={filterFrom}
              onChange={(e) => setFilterFrom(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-400 text-sm"
            />
            <input
              type="date"
              aria-label="Date to"
              value={filterTo}
              onChange={(e) => setFilterTo(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-400 text-sm"
            />
            <button
              type="button"
              onClick={() => void loadAudit(auth.token)}
              className="px-4 py-2 rounded-lg bg-slate-900 text-white font-bold text-sm"
            >
              Filter
            </button>
          </div>

          <ul className="space-y-2 max-h-[420px] overflow-y-auto">
            {auditRows.map((row) => (
              <li key={row.id} className="p-3 rounded-xl bg-slate-50 border border-slate-300 text-xs font-mono">
                <div className="font-bold">
                  #{row.id} • {row.action} • actor={row.actor_id} ({row.actor_role}) • {row.created_at}
                </div>
                <div className="text-slate-700 break-all mt-1">{row.payload_json}</div>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {tab === "staff" && auth.role === "admin" ? (
        <div className="space-y-4" data-testid="admin-staff-panel">
          {staffStatus ? (
            <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-300 text-sky-950 text-sm font-semibold">
              {staffStatus}
            </div>
          ) : null}

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setStaffStatus(null);
              try {
                await addAdminStaff(auth.token, {
                  email: staffEmail.trim(),
                  role: staffRole,
                  full_name: staffName.trim() || null,
                  council: staffRole === "clinician" ? staffCouncil.trim() || null : null,
                  registration_number:
                    staffRole === "clinician" ? staffRegNo.trim() || null : null,
                  is_verified: staffRole === "clinician" ? staffVerified : false,
                  is_active: true,
                });
                setStaffEmail("");
                setStaffName("");
                setStaffCouncil("");
                setStaffRegNo("");
                setStaffVerified(false);
                setStaffStatus("Added staff member to allowlist.");
                await loadStaff(auth.token);
              } catch (err) {
                setStaffStatus(err instanceof Error ? err.message : "Could not add staff.");
              }
            }}
            className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-3"
          >
            <h2 className="text-lg font-extrabold text-slate-900">Add Staff Allowlist Entry</h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <input
                type="email"
                aria-label="Staff email"
                placeholder="staff@example.org"
                value={staffEmail}
                onChange={(e) => setStaffEmail(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-400 text-sm"
                required
              />
              <select
                aria-label="Staff role"
                value={staffRole}
                onChange={(e) => setStaffRole(e.target.value as StaffRole)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-400 text-sm font-semibold"
              >
                <option value="clinician">Clinician (Doctor)</option>
                <option value="asha">ASHA Worker</option>
                <option value="admin">Administrator</option>
              </select>
              <input
                type="text"
                aria-label="Staff full name"
                placeholder="Full name"
                value={staffName}
                onChange={(e) => setStaffName(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-400 text-sm"
              />
              {staffRole === "clinician" ? (
                <>
                  <input
                    type="text"
                    aria-label="Medical council"
                    placeholder="Medical council (e.g. TNMC)"
                    value={staffCouncil}
                    onChange={(e) => setStaffCouncil(e.target.value)}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-400 text-sm"
                  />
                  <input
                    type="text"
                    aria-label="Registration number"
                    placeholder="Registration number"
                    value={staffRegNo}
                    onChange={(e) => setStaffRegNo(e.target.value)}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-400 text-sm"
                  />
                  <label className="flex items-center gap-2 min-h-[48px] px-3 rounded-xl border border-slate-300 bg-slate-50 text-sm font-bold">
                    <input
                      type="checkbox"
                      checked={staffVerified}
                      onChange={(e) => setStaffVerified(e.target.checked)}
                    />
                    <span>Admin verified clinician</span>
                  </label>
                </>
              ) : null}
            </div>
            <button
              type="submit"
              data-testid="add-staff-btn"
              className="min-h-[48px] px-5 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm"
            >
              Add Staff Member
            </button>
          </form>

          <ul className="space-y-2">
            {staffRows.map((row) => (
              <li
                key={row.id}
                className="bg-white rounded-2xl border border-slate-300 p-4 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="space-y-0.5 text-sm">
                  <div className="font-extrabold text-slate-900">
                    {row.email}{" "}
                    <span className="ml-1 px-2 py-0.5 rounded-full text-xs bg-[#E6F3F5] text-[#084752] uppercase">
                      {row.role}
                    </span>
                    {!row.is_active ? (
                      <span className="ml-1 px-2 py-0.5 rounded-full text-xs bg-red-100 text-red-900">
                        DISABLED
                      </span>
                    ) : null}
                    {row.role === "clinician" ? (
                      <span
                        className={`ml-1 px-2 py-0.5 rounded-full text-xs ${
                          row.is_verified
                            ? "bg-emerald-100 text-emerald-900"
                            : "bg-amber-100 text-amber-950"
                        }`}
                      >
                        {row.is_verified ? "VERIFIED" : "UNVERIFIED"}
                      </span>
                    ) : null}
                  </div>
                  <div className="text-xs text-slate-600">
                    {row.full_name || "No name"}
                    {row.council ? ` · ${row.council}` : ""}
                    {row.registration_number ? ` · Reg: ${row.registration_number}` : ""}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  {row.role === "clinician" ? (
                    <button
                      type="button"
                      data-testid={`toggle-verify-staff-${row.id}`}
                      onClick={async () => {
                        await updateAdminStaff(auth.token, row.id, { is_verified: !row.is_verified });
                        setStaffStatus(
                          `${row.email} marked ${!row.is_verified ? "verified" : "unverified"}.`
                        );
                        await loadStaff(auth.token);
                      }}
                      className="min-h-[40px] px-3 rounded-lg bg-emerald-700 text-white text-xs font-bold"
                    >
                      {row.is_verified ? "Unverify" : "Verify Clinician"}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    data-testid={`toggle-active-staff-${row.id}`}
                    onClick={async () => {
                      await updateAdminStaff(auth.token, row.id, { is_active: !row.is_active });
                      setStaffStatus(`${row.email} ${row.is_active ? "disabled" : "re-enabled"}.`);
                      await loadStaff(auth.token);
                    }}
                    className="min-h-[40px] px-3 rounded-lg bg-amber-100 border border-amber-500 text-amber-950 text-xs font-bold"
                  >
                    {row.is_active ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    data-testid={`delete-staff-${row.id}`}
                    onClick={async () => {
                      try {
                        await deleteAdminStaff(auth.token, row.id);
                        setStaffStatus(`Removed ${row.email}.`);
                        await loadStaff(auth.token);
                      } catch (err) {
                        setStaffStatus(err instanceof Error ? err.message : "Could not remove.");
                      }
                    }}
                    className="min-h-[40px] px-3 rounded-lg bg-red-100 border border-red-400 text-red-950 text-xs font-bold"
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {tab === "providers" ? (
        <div className="ap-card p-5 space-y-4" data-testid="admin-providers-health">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold text-slate-900">LLM Provider Health</h2>
              <p className="text-xs text-slate-600">
                Priority order, daily quota usage, and circuit-breaker status. API keys are never displayed.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadProviders(auth.token)}
              className="min-h-[40px] px-3 rounded-lg bg-slate-100 hover:bg-slate-200 border border-slate-300 text-xs font-bold"
            >
              Refresh
            </button>
          </div>
          {runtimeHealth ? (
            <div className="grid gap-3 sm:grid-cols-2" data-testid="retrieval-health-cards">
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-extrabold text-slate-900">Scheme Semantic Search</span>
                  <span
                    className={`px-2 py-0.5 rounded-full font-bold ${
                      runtimeHealth.semantic_search_available
                        ? "bg-emerald-100 text-emerald-900"
                        : "bg-red-100 text-red-900"
                    }`}
                  >
                    {runtimeHealth.semantic_search_available
                      ? "Available"
                      : "Unavailable (BM25-only)"}
                  </span>
                </div>
                {runtimeHealth.semantic_search_error ? (
                  <p className="text-red-800">{runtimeHealth.semantic_search_error}</p>
                ) : null}
              </div>
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-extrabold text-slate-900">Cross-Encoder Reranker</span>
                  <span
                    className={`px-2 py-0.5 rounded-full font-bold ${
                      runtimeHealth.reranker_available
                        ? "bg-emerald-100 text-emerald-900"
                        : "bg-amber-100 text-amber-950"
                    }`}
                  >
                    {runtimeHealth.reranker_available ? "Available" : "Unavailable"}
                  </span>
                </div>
                {runtimeHealth.reranker_error ? (
                  <p className="text-amber-900">{runtimeHealth.reranker_error}</p>
                ) : null}
              </div>
            </div>
          ) : null}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {llmProviders.map((p) => {
              const allKeysExhausted = Boolean(
                p.enabled &&
                  p.keys &&
                  p.keys.length > 0 &&
                  p.keys.every((k) => k.status !== "healthy")
              );
              return (
              <div
                key={p.name}
                data-testid={`provider-card-${p.name}`}
                className="p-4 rounded-xl border border-slate-200 bg-slate-50 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-extrabold text-slate-900 capitalize">
                    #{p.priority} {p.name}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-xs font-bold ${
                      !p.enabled
                        ? "bg-slate-200 text-slate-700"
                        : allKeysExhausted || p.circuit_open
                          ? "bg-red-100 text-red-900"
                          : "bg-emerald-100 text-emerald-900"
                    }`}
                  >
                    {!p.enabled
                      ? "Disabled"
                      : allKeysExhausted
                        ? "Degraded — all keys exhausted"
                        : p.circuit_open
                          ? "Circuit Open"
                          : "Enabled"}
                  </span>
                </div>
                {allKeysExhausted ? (
                  <p
                    data-testid={`provider-degraded-${p.name}`}
                    className="text-xs font-bold text-red-800 bg-red-50 border border-red-300 rounded-lg px-2.5 py-1.5"
                  >
                    All keys for {p.name} are cooling down or invalid; requests are failing over.
                  </p>
                ) : null}
                <div className="text-xs text-slate-700 font-mono break-all">{p.model}</div>
                <div className="flex flex-wrap gap-1.5 text-[11px] font-semibold">
                  <span className="px-2 py-0.5 rounded bg-white border border-slate-200">
                    Key: {p.has_api_key ? "Configured" : "Not set"}
                  </span>
                  {p.external_synthetic_only ? (
                    <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-950">
                      Synthetic-only
                    </span>
                  ) : null}
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs pt-1">
                  <div>
                    <span className="text-slate-500">Used today:</span>{" "}
                    <strong>
                      {p.requests_used_today} / {p.rpd_limit}
                    </strong>
                  </div>
                  <div>
                    <span className="text-slate-500">Failures:</span>{" "}
                    <strong className={p.recent_failures > 0 ? "text-red-700" : ""}>
                      {p.recent_failures}
                    </strong>
                  </div>
                </div>
                {p.keys && p.keys.length > 0 ? (
                  <div className="pt-2 border-t border-slate-200 space-y-1.5">
                    <div className="text-[11px] font-bold uppercase text-slate-500">Key Pool</div>
                    {p.keys.map((k) => (
                      <div
                        key={k.alias}
                        data-testid={`provider-key-${k.alias}`}
                        className="flex items-center justify-between gap-2 text-xs bg-white px-2.5 py-1.5 rounded-lg border border-slate-200"
                      >
                        <span className="font-mono font-bold text-slate-800">{k.alias}</span>
                        <span className="text-slate-600">{k.requests_used_today} today</span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            k.status === "healthy"
                              ? "bg-emerald-100 text-emerald-900"
                              : k.status === "cooling_down"
                                ? "bg-amber-100 text-amber-950"
                                : "bg-red-100 text-red-900"
                          }`}
                        >
                          {k.status === "cooling_down" && k.cooldown_until
                            ? `cooling until ${k.cooldown_until.slice(11, 16)}Z`
                            : k.status}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
