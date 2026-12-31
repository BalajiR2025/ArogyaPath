import { useCallback, useEffect, useState } from "react";
import {
  approveRuleVersion,
  downloadBlindVignettesCsv,
  getAllRulesCsvUrl,
  getRuleReviewPacketUrl,
  getRuleVersionsDiff,
  labelBlindVignette,
  listAdminRules,
  listBlindVignettes,
  listClinicianCases,
  retireRuleVersion,
  submitBulkRuleDecision,
  submitClinicianCaseFeedback,
  submitRuleForReview,
  testRuleCandidate,
} from "../services/api";
import { Badge, Card, Tabs } from "../components/ui";
import type { StaffStoredAuth } from "../services/offlineCache";
import type {
  BlindVignetteItem,
  ClinicianCaseItem,
  RuleTestResponse,
  RuleVersionResponse,
  RuleVersionsDiffResponse,
  TriageLevel,
} from "../types/api";

type ClinicianTab = "rules" | "bulk" | "cases" | "vignettes";

interface ClinicianPageProps {
  auth: StaffStoredAuth;
  onSignOut: () => void;
}

export function ClinicianPage({ auth, onSignOut }: ClinicianPageProps) {
  const [tab, setTab] = useState<ClinicianTab>("rules");

  // (a) Rules review queue
  const [rules, setRules] = useState<RuleVersionResponse[]>([]);
  const [selectedRule, setSelectedRule] = useState<RuleVersionResponse | null>(null);
  const [yamlBody, setYamlBody] = useState("");
  const [versions, setVersions] = useState<RuleVersionsDiffResponse | null>(null);
  const [ruleMessage, setRuleMessage] = useState<string | null>(null);
  const [testText, setTestText] = useState("");
  const [testResult, setTestResult] = useState<RuleTestResponse | null>(null);

  // (a2) Bulk review mode
  const [bulkIdx, setBulkIdx] = useState(0);
  const [bulkComment, setBulkComment] = useState("");
  const [bulkSource, setBulkSource] = useState("");
  const [bulkStatus, setBulkStatus] = useState<string | null>(null);
  const [packetCategory, setPacketCategory] = useState("all");

  // (b) Anonymised case review
  const [cases, setCases] = useState<ClinicianCaseItem[]>([]);
  const [caseComments, setCaseComments] = useState<Record<string, string>>({});
  const [caseStatus, setCaseStatus] = useState<string | null>(null);

  // (c) Blind vignette labelling
  const [vignettes, setVignettes] = useState<BlindVignetteItem[]>([]);
  const [labelledCount, setLabelledCount] = useState(0);
  const [totalCount, setTotalCount] = useState(0);
  const [activeVignetteIdx, setActiveVignetteIdx] = useState(0);
  const [vigComment, setVigComment] = useState("");
  const [vigStatus, setVigStatus] = useState<string | null>(null);

  const loadRules = useCallback(async () => {
    try {
      setRules(await listAdminRules(auth.token));
    } catch {
      setRuleMessage("Could not load rules queue.");
    }
  }, [auth.token]);

  const loadCases = useCallback(async () => {
    try {
      const rows = await listClinicianCases(auth.token);
      setCases(rows);
      const initialComments: Record<string, string> = {};
      for (const r of rows) {
        if (r.my_feedback?.comment) initialComments[r.session_id] = r.my_feedback.comment;
      }
      setCaseComments(initialComments);
    } catch {
      setCaseStatus("Could not load anonymised cases.");
    }
  }, [auth.token]);

  const loadVignettes = useCallback(async () => {
    try {
      const res = await listBlindVignettes(auth.token);
      setVignettes(res.items);
      setLabelledCount(res.labelled_count);
      setTotalCount(res.total_count);
      const firstUnlabelled = res.items.findIndex((i) => !i.my_label);
      const nextIdx = firstUnlabelled >= 0 ? firstUnlabelled : 0;
      setActiveVignetteIdx(nextIdx);
      setVigComment(res.items[nextIdx]?.my_comment || "");
    } catch {
      setVigStatus("Could not load test vignettes.");
    }
  }, [auth.token]);

  useEffect(() => {
    if (tab === "rules" || tab === "bulk") void loadRules();
    if (tab === "cases") void loadCases();
    if (tab === "vignettes") void loadVignettes();
  }, [tab, loadRules, loadCases, loadVignettes]);

  async function selectRule(r: RuleVersionResponse) {
    setSelectedRule(r);
    setYamlBody(r.yaml_body);
    setRuleMessage(null);
    setTestResult(null);
    try {
      setVersions(await getRuleVersionsDiff(auth.token, r.rule_code));
    } catch {
      setVersions(null);
    }
  }

  async function handleRunTest() {
    if (!yamlBody.trim() || !testText.trim()) return;
    setRuleMessage(null);
    try {
      setTestResult(await testRuleCandidate(auth.token, { yaml_body: yamlBody, text: testText }));
    } catch (err) {
      setRuleMessage(err instanceof Error ? err.message : "Test failed");
    }
  }

  async function handleRuleAction(action: "submit" | "approve" | "retire") {
    if (!selectedRule) return;
    setRuleMessage(null);
    try {
      const updated =
        action === "submit"
          ? await submitRuleForReview(auth.token, selectedRule.id)
          : action === "approve"
            ? await approveRuleVersion(auth.token, selectedRule.id)
            : await retireRuleVersion(auth.token, selectedRule.id);
      setSelectedRule(updated);
      setRuleMessage(`Rule ${updated.rule_code} v${updated.version} is now ${updated.status}.`);
      await loadRules();
      setVersions(await getRuleVersionsDiff(auth.token, updated.rule_code));
    } catch (err) {
      setRuleMessage(err instanceof Error ? err.message : "Action failed");
    }
  }

  async function handleCaseFeedback(
    sessionId: string,
    judgment: "agree" | "should_be_higher" | "should_be_lower"
  ) {
    setCaseStatus(null);
    try {
      const saved = await submitClinicianCaseFeedback(auth.token, sessionId, {
        judgment,
        comment: caseComments[sessionId] || "",
      });
      setCases((prev) =>
        prev.map((c) => (c.session_id === sessionId ? { ...c, my_feedback: saved } : c))
      );
      setCaseStatus(`Saved feedback (${judgment.replace(/_/g, " ")}) for session.`);
    } catch (err) {
      setCaseStatus(err instanceof Error ? err.message : "Failed to save feedback");
    }
  }

  async function handleVignetteLabel(level: TriageLevel) {
    const item = vignettes[activeVignetteIdx];
    if (!item) return;
    setVigStatus(null);
    try {
      const saved = await labelBlindVignette(auth.token, item.id, {
        chosen_level: level,
        comment: vigComment,
      });
      setVignettes((prev) =>
        prev.map((v) =>
          v.id === item.id ? { ...v, my_label: saved.chosen_level, my_comment: saved.comment } : v
        )
      );
      setLabelledCount(saved.labelled_count);
      setTotalCount(saved.total_count);
      setVigStatus(`Saved ${saved.chosen_level} for ${item.id}.`);
      if (activeVignetteIdx + 1 < vignettes.length) {
        const nextItem = vignettes[activeVignetteIdx + 1];
        setActiveVignetteIdx(activeVignetteIdx + 1);
        setVigComment(nextItem.my_comment || "");
      }
    } catch (err) {
      setVigStatus(err instanceof Error ? err.message : "Failed to save label");
    }
  }

  async function handleExportCsv() {
    try {
      const blob = await downloadBlindVignettesCsv(auth.token);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "vignettes_labelled.csv";
      a.click();
      URL.revokeObjectURL(url);
      setVigStatus("Exported vignettes_labelled.csv.");
    } catch (err) {
      setVigStatus(err instanceof Error ? err.message : "Export failed");
    }
  }

  function extractSourceFromYaml(yamlStr: string): string {
    const match = yamlStr.match(/^source:\s*(.+)$/m);
    if (!match) return "";
    return match[1].trim().replace(/^["']|["']$/g, "");
  }

  async function handleDownloadPacket(kind: "pdf" | "csv") {
    const url = kind === "pdf" ? getRuleReviewPacketUrl(packetCategory) : getAllRulesCsvUrl();
    try {
      const res = await fetch(url, { headers: { Authorization: `Bearer ${auth.token}` } });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = kind === "pdf" ? `rule_review_packet_${packetCategory}.pdf` : "all_rules.csv";
      a.click();
      URL.revokeObjectURL(objUrl);
    } catch (err) {
      setBulkStatus(err instanceof Error ? err.message : "Download failed");
    }
  }

  async function handleBulkDecision(decision: "approve" | "change" | "reject") {
    const rule = rules[bulkIdx];
    if (!rule) return;
    setBulkStatus(null);
    try {
      const updated = await submitBulkRuleDecision(auth.token, rule.id, {
        decision,
        comment: bulkComment.trim() || undefined,
        source: bulkSource.trim() || undefined,
      });
      setBulkStatus(`Saved ${decision} for ${updated.rule_code} (v${updated.version}, ${updated.status}).`);
      setBulkComment("");
      setBulkSource("");
      await loadRules();
      if (bulkIdx + 1 < rules.length) {
        setBulkIdx(bulkIdx + 1);
      }
    } catch (err) {
      setBulkStatus(err instanceof Error ? err.message : "Decision failed");
    }
  }

  const activeVig = vignettes[activeVignetteIdx] || null;
  const isVerified = Boolean(auth.verifiedByAdmin);

  return (
    <div className="space-y-6" data-testid="clinician-dashboard">
      <div className="ap-card p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900">Doctor Dashboard</h1>
          <p className="text-sm text-slate-600">
            {auth.displayLabel || auth.username}
            {auth.council ? ` · ${auth.council}` : ""}
            {auth.registrationNumber ? ` · Reg: ${auth.registrationNumber}` : ""}
            {" · "}
            <Badge tone={isVerified ? "success" : "warning"}>
              <span data-testid="clinician-verified-badge">
                {isVerified ? "Admin Verified" : "Pending Admin Verification"}
              </span>
            </Badge>
          </p>
        </div>
        <button
          type="button"
          onClick={onSignOut}
          className="min-h-[48px] px-4 rounded-xl bg-slate-200 hover:bg-slate-300 text-slate-900 font-bold text-sm"
        >
          Sign out
        </button>
      </div>

      {!isVerified ? (
        <div
          role="status"
          className="p-4 rounded-xl bg-amber-50 border border-amber-400 text-amber-950 text-sm font-semibold"
        >
          Your clinician profile is pending admin verification. You can review rules, cases, and
          label vignettes, but approving rules requires admin verification.
        </div>
      ) : null}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3" data-testid="clinician-kpi-cards">
        <Card className="p-4">
          <div className="text-xs font-bold uppercase tracking-wide text-slate-500">Rules in Queue</div>
          <div className="text-2xl font-extrabold text-slate-900 mt-1">{rules.length}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-bold uppercase tracking-wide text-slate-500">Cases Loaded</div>
          <div className="text-2xl font-extrabold text-slate-900 mt-1">{cases.length}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-bold uppercase tracking-wide text-slate-500">Vignettes Labelled</div>
          <div className="text-2xl font-extrabold text-[#0B5D6B] mt-1">
            {labelledCount} / {totalCount}
          </div>
        </Card>
      </div>

      <Tabs
        ariaLabel="Doctor dashboard sections"
        active={tab}
        onChange={setTab}
        items={[
          { id: "rules", label: "Rule Review Queue", testId: "clinician-tab-rules" },
          { id: "bulk", label: "Bulk Review Mode", testId: "clinician-tab-bulk" },
          { id: "cases", label: "Case Review", testId: "clinician-tab-cases" },
          { id: "vignettes", label: "Vignette Labelling", testId: "clinician-tab-vignettes" },
        ]}
      />

      <div className="ap-card p-4 flex flex-wrap items-center justify-between gap-3" data-testid="review-packet-bar">
        <div className="text-sm font-bold text-slate-800">
          Rule Review Packet &amp; Export
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Complaint area for PDF packet"
            value={packetCategory}
            onChange={(e) => setPacketCategory(e.target.value)}
            className="min-h-[40px] px-3 rounded-xl border border-slate-300 text-xs font-semibold bg-white"
          >
            <option value="all">All complaint areas</option>
            <option value="chest">Chest</option>
            <option value="breathing">Breathing</option>
            <option value="abdomen">Abdomen</option>
            <option value="neuro">Head &amp; Nerves</option>
            <option value="fever">Fever &amp; Infection</option>
            <option value="trauma">Injury &amp; Bleeding</option>
            <option value="maternal">Pregnancy</option>
            <option value="pediatric">Child under 5</option>
          </select>
          <button
            type="button"
            data-testid="download-review-packet-pdf"
            onClick={() => void handleDownloadPacket("pdf")}
            className="min-h-[40px] px-3 rounded-xl bg-[#0B5D6B] text-white font-bold text-xs"
          >
            Download Review Packet (PDF)
          </button>
          <button
            type="button"
            data-testid="download-all-rules-csv"
            onClick={() => void handleDownloadPacket("csv")}
            className="min-h-[40px] px-3 rounded-xl bg-slate-800 text-white font-bold text-xs"
          >
            Export All Rules (CSV)
          </button>
        </div>
      </div>

      {tab === "rules" ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="ap-card p-4 space-y-2 max-h-[560px] overflow-y-auto">
            <h2 className="text-base font-extrabold text-slate-900">Rules ({rules.length})</h2>
            {rules.map((r) => (
              <button
                key={r.id}
                type="button"
                onClick={() => void selectRule(r)}
                className={`w-full text-left p-3 rounded-xl border text-sm ${
                  selectedRule?.id === r.id
                    ? "bg-[#E6F3F5] border-[#0B5D6B]"
                    : "bg-white border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div className="font-bold text-slate-900">
                  {r.rule_code} (v{r.version})
                </div>
                <div className="text-xs text-slate-600">
                  {r.severity} · {r.status}
                </div>
              </button>
            ))}
          </div>

          <div className="ap-card p-5 lg:col-span-2 space-y-4">
            {ruleMessage ? (
              <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-300 text-sky-950 text-sm font-semibold">
                {ruleMessage}
              </div>
            ) : null}

            {!selectedRule ? (
              <p className="text-sm text-slate-600">Select a rule from the queue to inspect, test, diff, or review.</p>
            ) : (
              <>
                <div>
                  <h2 className="text-lg font-extrabold text-slate-900">
                    {selectedRule.rule_code} v{selectedRule.version} ({selectedRule.status})
                  </h2>
                  <p className="text-sm text-slate-600">{selectedRule.title}</p>
                </div>

                <textarea
                  aria-label="Rule YAML"
                  rows={8}
                  value={yamlBody}
                  onChange={(e) => setYamlBody(e.target.value)}
                  className="w-full p-3 rounded-xl border border-slate-300 font-mono text-xs bg-slate-50"
                />

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    data-testid="clinician-submit-rule-btn"
                    onClick={() => void handleRuleAction("submit")}
                    className="min-h-[48px] px-4 rounded-xl bg-amber-100 border border-amber-500 text-amber-950 font-bold text-sm"
                  >
                    Submit for Review
                  </button>
                  <button
                    type="button"
                    data-testid="clinician-approve-rule-btn"
                    disabled={!isVerified}
                    onClick={() => void handleRuleAction("approve")}
                    className="min-h-[48px] px-4 rounded-xl bg-emerald-700 disabled:bg-slate-300 text-white disabled:text-slate-600 font-bold text-sm"
                  >
                    Approve Rule
                  </button>
                  <button
                    type="button"
                    data-testid="clinician-retire-rule-btn"
                    onClick={() => void handleRuleAction("retire")}
                    className="min-h-[48px] px-4 rounded-xl bg-slate-200 border border-slate-400 text-slate-900 font-bold text-sm"
                  >
                    Retire
                  </button>
                </div>

                <div className="pt-3 border-t border-slate-200 space-y-2">
                  <label htmlFor="clinician-rule-test-input" className="block text-sm font-bold text-slate-800">
                    Test Box (dry-run sample symptom text)
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <input
                      id="clinician-rule-test-input"
                      type="text"
                      value={testText}
                      onChange={(e) => setTestText(e.target.value)}
                      placeholder="e.g. chest pain with sweating"
                      className="flex-1 min-w-[220px] min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                    />
                    <button
                      type="button"
                      onClick={() => void handleRunTest()}
                      className="min-h-[48px] px-4 rounded-xl bg-[#0B5D6B] text-white font-bold text-sm"
                    >
                      Run Test
                    </button>
                  </div>
                  {testResult ? (
                    <p className="text-sm font-semibold text-slate-800">
                      Valid: {String(testResult.valid)} · Fired: {String(testResult.fired)} · Level:{" "}
                      {testResult.level || "n/a"}
                    </p>
                  ) : null}
                </div>

                {versions?.unified_diff ? (
                  <div className="pt-3 border-t border-slate-200 space-y-1">
                    <h3 className="text-sm font-bold text-slate-800">
                      Version Diff (v{versions.diff_from_version} → v{versions.diff_to_version})
                    </h3>
                    <pre className="p-3 rounded-xl bg-slate-900 text-slate-100 text-xs overflow-x-auto">
                      {versions.unified_diff}
                    </pre>
                  </div>
                ) : null}
              </>
            )}
          </div>
        </div>
      ) : null}

      {tab === "bulk" ? (
        <div className="ap-card p-5 space-y-4" data-testid="clinician-bulk-panel">
          {bulkStatus ? (
            <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-300 text-sky-950 text-sm font-semibold">
              {bulkStatus}
            </div>
          ) : null}

          {rules.length === 0 ? (
            <p className="text-sm text-slate-600">No rules in queue.</p>
          ) : (() => {
            const rule = rules[Math.min(bulkIdx, rules.length - 1)];
            const detectedSource = extractSourceFromYaml(rule.yaml_body);
            const isToVerify = !detectedSource || detectedSource.toUpperCase().includes("TO VERIFY");
            return (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-xs font-extrabold uppercase tracking-wide text-[#0B5D6B]">
                      Rule {Math.min(bulkIdx, rules.length - 1) + 1} of {rules.length}
                    </span>
                    <h2 className="text-xl font-extrabold text-slate-900">
                      {rule.rule_code} (v{rule.version}) · {rule.severity} · {rule.status}
                    </h2>
                    <p className="text-sm text-slate-700">{rule.title}</p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={bulkIdx <= 0}
                      onClick={() => {
                        setBulkIdx((i) => Math.max(0, i - 1));
                        setBulkSource("");
                        setBulkComment("");
                      }}
                      className="min-h-[40px] px-3 rounded-xl border border-slate-300 text-xs font-bold disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={bulkIdx + 1 >= rules.length}
                      onClick={() => {
                        setBulkIdx((i) => Math.min(rules.length - 1, i + 1));
                        setBulkSource("");
                        setBulkComment("");
                      }}
                      className="min-h-[40px] px-3 rounded-xl border border-slate-300 text-xs font-bold disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                </div>

                <pre className="p-3 rounded-xl bg-slate-50 border border-slate-200 font-mono text-xs overflow-x-auto max-h-[260px]">
                  {rule.yaml_body}
                </pre>

                {isToVerify ? (
                  <div className="p-3 rounded-xl bg-amber-50 border border-amber-400 space-y-2">
                    <p className="text-xs font-bold text-amber-950">
                      Source is currently {detectedSource || "missing"} — enter a verified clinical source before approving.
                    </p>
                    <input
                      type="text"
                      aria-label="Clinical source"
                      placeholder="e.g. WHO IMAI / MoHFW STG 2024"
                      value={bulkSource}
                      onChange={(e) => setBulkSource(e.target.value)}
                      className="w-full min-h-[44px] px-3 rounded-xl border border-amber-400 bg-white text-sm"
                    />
                  </div>
                ) : (
                  <p className="text-xs font-semibold text-slate-600">
                    Source: {detectedSource}
                  </p>
                )}

                <div>
                  <label htmlFor="bulk-review-comment" className="block text-sm font-bold text-slate-800 mb-1">
                    Review comment (required for Change or Reject)
                  </label>
                  <textarea
                    id="bulk-review-comment"
                    rows={2}
                    value={bulkComment}
                    onChange={(e) => setBulkComment(e.target.value)}
                    placeholder="Enter clinical rationale or requested change..."
                    className="w-full p-3 rounded-xl border border-slate-300 text-sm"
                  />
                </div>

                <div className="flex flex-wrap gap-3">
                  <button
                    type="button"
                    data-testid="bulk-approve-btn"
                    disabled={!isVerified}
                    onClick={() => void handleBulkDecision("approve")}
                    className="min-h-[48px] px-5 rounded-xl bg-emerald-700 disabled:bg-slate-300 text-white disabled:text-slate-600 font-bold text-sm"
                  >
                    Approve &amp; Next
                  </button>
                  <button
                    type="button"
                    data-testid="bulk-change-btn"
                    onClick={() => void handleBulkDecision("change")}
                    className="min-h-[48px] px-5 rounded-xl bg-amber-600 text-white font-bold text-sm"
                  >
                    Request Change (New Version)
                  </button>
                  <button
                    type="button"
                    data-testid="bulk-reject-btn"
                    onClick={() => void handleBulkDecision("reject")}
                    className="min-h-[48px] px-5 rounded-xl bg-rose-700 text-white font-bold text-sm"
                  >
                    Reject
                  </button>
                </div>
              </>
            );
          })()}
        </div>
      ) : null}

      {tab === "cases" ? (
        <div className="space-y-4" data-testid="clinician-cases-panel">
          {caseStatus ? (
            <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-300 text-sky-950 text-sm font-semibold">
              {caseStatus}
            </div>
          ) : null}
          {cases.length === 0 ? (
            <div className="ap-card p-6 text-sm text-slate-600">No anonymised triage sessions available yet.</div>
          ) : (
            cases.map((c) => (
              <div key={c.session_id} className="ap-card p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-extrabold text-slate-900">
                    {c.session_ref} · <span className="uppercase text-xs text-slate-600">{c.language}</span>
                  </div>
                  <span className="px-3 py-1 rounded-full text-xs font-extrabold bg-slate-100 text-slate-900">
                    Final Level: {c.final_level}
                  </span>
                </div>
                <p className="text-sm text-slate-900 bg-slate-50 border border-slate-200 p-3 rounded-xl">
                  {c.raw_input}
                </p>
                <div className="text-xs text-slate-700 space-y-1">
                  <div>
                    <strong>Extracted symptoms:</strong>{" "}
                    {Object.keys(c.extracted_symptoms).length > 0
                      ? JSON.stringify(c.extracted_symptoms)
                      : "None"}
                  </div>
                  <div>
                    <strong>Rules fired:</strong>{" "}
                    {c.rules_fired.length > 0
                      ? c.rules_fired.map((h) => `${h.rule_code} v${h.rule_version} (${h.severity})`).join(", ")
                      : "None"}
                  </div>
                </div>
                <input
                  type="text"
                  aria-label={`Comment for ${c.session_ref}`}
                  placeholder="Optional clinician comment"
                  value={caseComments[c.session_id] || ""}
                  onChange={(e) =>
                    setCaseComments((prev) => ({ ...prev, [c.session_id]: e.target.value }))
                  }
                  className="w-full min-h-[44px] px-3 rounded-xl border border-slate-300 text-sm"
                />
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => void handleCaseFeedback(c.session_id, "agree")}
                    className={`min-h-[44px] px-3.5 rounded-xl font-bold text-sm border ${
                      c.my_feedback?.judgment === "agree"
                        ? "bg-emerald-700 text-white border-emerald-700"
                        : "bg-white text-emerald-900 border-emerald-400"
                    }`}
                  >
                    Agree
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleCaseFeedback(c.session_id, "should_be_higher")}
                    className={`min-h-[44px] px-3.5 rounded-xl font-bold text-sm border ${
                      c.my_feedback?.judgment === "should_be_higher"
                        ? "bg-red-700 text-white border-red-700"
                        : "bg-white text-red-900 border-red-400"
                    }`}
                  >
                    Should be higher
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleCaseFeedback(c.session_id, "should_be_lower")}
                    className={`min-h-[44px] px-3.5 rounded-xl font-bold text-sm border ${
                      c.my_feedback?.judgment === "should_be_lower"
                        ? "bg-amber-700 text-white border-amber-700"
                        : "bg-white text-amber-900 border-amber-400"
                    }`}
                  >
                    Should be lower
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      ) : null}

      {tab === "vignettes" ? (
        <div className="ap-card p-6 space-y-4" data-testid="clinician-vignettes-panel">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold text-slate-900">Blind Vignette Labelling</h2>
              <p className="text-sm text-slate-600" data-testid="vignette-progress">
                Progress: {labelledCount} / {totalCount} labelled (system output hidden)
              </p>
            </div>
            <button
              type="button"
              data-testid="export-vignettes-csv-btn"
              onClick={() => void handleExportCsv()}
              className="min-h-[48px] px-4 rounded-xl bg-slate-900 text-white font-bold text-sm"
            >
              Export CSV
            </button>
          </div>

          {vigStatus ? (
            <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-300 text-sky-950 text-sm font-semibold">
              {vigStatus}
            </div>
          ) : null}

          {!activeVig ? (
            <p className="text-sm text-slate-600">No test vignettes found.</p>
          ) : (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
                <div className="text-xs font-bold text-slate-600 uppercase">
                  {activeVig.id} · {activeVig.language} · {activeVig.age_group} · {activeVig.sex}
                  {activeVig.pregnant === true ? " · pregnant" : ""}
                </div>
                <p className="text-lg font-bold text-slate-900">{activeVig.text}</p>
                {activeVig.my_label ? (
                  <p className="text-xs font-bold text-[#0B5D6B]">
                    Current saved label: {activeVig.my_label}
                  </p>
                ) : null}
              </div>

              <label htmlFor="vignette-comment" className="block text-sm font-bold text-slate-800">
                Optional comment
              </label>
              <input
                id="vignette-comment"
                type="text"
                value={vigComment}
                onChange={(e) => setVigComment(e.target.value)}
                className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                placeholder="Clinical rationale (optional)"
              />

              <div className="grid gap-3 sm:grid-cols-3">
                <button
                  type="button"
                  data-testid="label-red-btn"
                  onClick={() => void handleVignetteLabel("RED")}
                  className="min-h-[56px] rounded-xl bg-[#B91C1C] hover:bg-[#991B1B] text-white font-extrabold text-base"
                >
                  RED (108 Now)
                </button>
                <button
                  type="button"
                  data-testid="label-amber-btn"
                  onClick={() => void handleVignetteLabel("AMBER")}
                  className="min-h-[56px] rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-extrabold text-base"
                >
                  AMBER (Same Day)
                </button>
                <button
                  type="button"
                  data-testid="label-green-btn"
                  onClick={() => void handleVignetteLabel("GREEN")}
                  className="min-h-[56px] rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-base"
                >
                  GREEN (Home Care)
                </button>
              </div>

              <div className="flex items-center justify-between pt-2">
                <button
                  type="button"
                  disabled={activeVignetteIdx <= 0}
                  onClick={() => {
                    const prev = Math.max(0, activeVignetteIdx - 1);
                    setActiveVignetteIdx(prev);
                    setVigComment(vignettes[prev]?.my_comment || "");
                  }}
                  className="min-h-[44px] px-4 rounded-xl border border-slate-300 bg-white disabled:opacity-50 font-bold text-sm"
                >
                  Previous
                </button>
                <span className="text-xs font-semibold text-slate-600">
                  Item {activeVignetteIdx + 1} of {vignettes.length}
                </span>
                <button
                  type="button"
                  disabled={activeVignetteIdx + 1 >= vignettes.length}
                  onClick={() => {
                    const next = Math.min(vignettes.length - 1, activeVignetteIdx + 1);
                    setActiveVignetteIdx(next);
                    setVigComment(vignettes[next]?.my_comment || "");
                  }}
                  className="min-h-[44px] px-4 rounded-xl border border-slate-300 bg-white disabled:opacity-50 font-bold text-sm"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
