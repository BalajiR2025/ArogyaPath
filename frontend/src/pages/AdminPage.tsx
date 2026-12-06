import { useCallback, useEffect, useState } from "react";
import {
  approveRuleVersion,
  getApprovedRulesCsvUrl,
  getRuleVersionsDiff,
  issueHospitalLink,
  listAdminFacilities,
  listAdminRules,
  listAdminSchemeDocs,
  loginStaffUser,
  queryAdminAudit,
  retireRuleVersion,
  saveRuleDraft,
  submitRuleForReview,
  testRuleCandidate,
  updateAdminFacility,
  uploadAdminSchemeDoc,
  verifyAdminAuditChain,
  verifyAdminFacility,
} from "../services/api";
import type {
  AdminFacilityResponse,
  AuditEntryResponse,
  AuditVerificationResponse,
  RuleTestResponse,
  RuleVersionResponse,
  RuleVersionsDiffResponse,
  SchemeDocSummaryResponse,
} from "../types/api";

type AdminTab = "rules" | "facilities" | "schemes" | "audit";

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

  const loadRules = useCallback(async (tok: string) => {
    const list = await listAdminRules(tok);
    setRules(list);
  }, []);

  const loadFacilities = useCallback(async (tok: string) => {
    setFacilities(await listAdminFacilities(tok));
  }, []);

  const loadDocs = useCallback(async (tok: string) => {
    setSchemeDocs(await listAdminSchemeDocs(tok));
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
    if (tab === "rules") void loadRules(auth.token);
    if (tab === "facilities") void loadFacilities(auth.token);
    if (tab === "schemes") void loadDocs(auth.token);
    if (tab === "audit") void loadAudit(auth.token);
  }, [auth, tab, loadRules, loadFacilities, loadDocs, loadAudit]);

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
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-4 rounded-2xl border-2 border-slate-300">
        <div>
          <h1 className="text-2xl font-black text-slate-900">ArogyaPath Admin & Clinician Portal</h1>
          <p className="text-sm font-semibold text-slate-700">
            Signed in as <strong>{auth.username}</strong> ({auth.role.toUpperCase()})
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            window.localStorage.removeItem(ADMIN_AUTH_KEY);
            setAuth(null);
          }}
          className="px-4 py-2 rounded-xl bg-slate-200 font-bold text-slate-900"
        >
          Sign Out
        </button>
      </div>

      <nav className="flex flex-wrap gap-2" aria-label="Admin sections">
        {(
          [
            ["rules", "Rules Lifecycle"],
            ["facilities", "Facilities"],
            ["schemes", "Scheme Docs"],
            ["audit", "Audit Viewer"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`px-4 py-2.5 rounded-xl font-extrabold border-2 ${
              tab === key
                ? "bg-emerald-800 text-white border-emerald-950"
                : "bg-white text-slate-900 border-slate-300"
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
    </div>
  );
}
