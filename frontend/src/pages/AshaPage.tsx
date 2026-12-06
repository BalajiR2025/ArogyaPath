import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  addHouseholdMember,
  createHousehold,
  listHouseholds,
  loginAshaUser,
} from "../services/api";
import { getAshaAuth, saveAshaAuth } from "../services/offlineCache";
import {
  enqueueHousehold,
  enqueueMember,
  flushOfflineQueue,
  getPendingQueue,
  newClientUuid,
} from "../services/offlineQueue";
import type { HouseholdResponse, MemberResponse } from "../types/api";

interface AshaPageProps {
  isOffline: boolean;
  onTriageMember: (prefill: {
    memberId: string;
    ageYears: number | null;
    pregnant: boolean | null;
  }) => void;
  onOpenTimeline: (caseId: string) => void;
}

export function AshaPage({ isOffline, onTriageMember, onOpenTimeline }: AshaPageProps) {
  const { t } = useTranslation();
  const [auth, setAuth] = useState(() => getAshaAuth());
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);

  const [households, setHouseholds] = useState<HouseholdResponse[]>([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [hhCode, setHhCode] = useState("");
  const [district, setDistrict] = useState("Tiruchirappalli");

  const [activeHouseholdId, setActiveHouseholdId] = useState<string | null>(null);
  const [memberPseudo, setMemberPseudo] = useState("");
  const [memberAge, setMemberAge] = useState("");
  const [memberSex, setMemberSex] = useState("f");
  const [memberPregnant, setMemberPregnant] = useState(false);

  const loadCombinedHouseholds = useCallback(async () => {
    const queue = await getPendingQueue();
    setPendingCount(queue.totalCount);

    let serverList: HouseholdResponse[] = [];
    if (navigator.onLine && getAshaAuth()?.token) {
      try {
        serverList = await listHouseholds();
      } catch {
        serverList = [];
      }
    }

    const pendingMembersByHh = new Map<string, MemberResponse[]>();
    for (const pm of queue.members) {
      const list = pendingMembersByHh.get(pm.household_id) || [];
      list.push({
        id: pm.client_id,
        household_id: pm.household_id,
        pseudonym: pm.pseudonym,
        age_years: pm.age_years,
        sex: pm.sex,
        pregnancy_status: pm.pregnancy_status,
        chronic_flags: [],
        latest_case_id: null,
        latest_triage_level: null,
        pending: true,
      });
      pendingMembersByHh.set(pm.household_id, list);
    }

    const merged = serverList.map((hh) => ({
      ...hh,
      members: [...hh.members, ...(pendingMembersByHh.get(hh.id) || [])],
    }));

    for (const ph of queue.households) {
      merged.unshift({
        id: ph.client_id,
        household_code: ph.household_code,
        asha_user_id: getAshaAuth()?.userId || null,
        district: ph.district,
        block: null,
        village_or_ward: null,
        income_band: null,
        ration_card_type: null,
        members: pendingMembersByHh.get(ph.client_id) || [],
        pending: true,
      });
    }

    setHouseholds(merged);
  }, []);

  const handleSyncNow = useCallback(async () => {
    if (!navigator.onLine || !getAshaAuth()?.token) return;
    try {
      await flushOfflineQueue();
    } catch {
      // Keep items in queue for next attempt
    }
    await loadCombinedHouseholds();
  }, [loadCombinedHouseholds]);

  useEffect(() => {
    if (auth) {
      void loadCombinedHouseholds();
    }
  }, [auth, loadCombinedHouseholds]);

  useEffect(() => {
    if (!isOffline && auth) {
      void handleSyncNow();
    }
  }, [isOffline, auth, handleSyncNow]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    try {
      await loginAshaUser(username.trim(), password);
      setAuth(getAshaAuth());
    } catch {
      setLoginError(t("asha.loginError"));
    }
  }

  async function handleAddHousehold(e: React.FormEvent) {
    e.preventDefault();
    if (!hhCode.trim() || !district.trim()) return;
    const clientId = newClientUuid();

    if (navigator.onLine) {
      try {
        await createHousehold({
          id: clientId,
          household_code: hhCode.trim(),
          district: district.trim(),
        });
        setHhCode("");
        await loadCombinedHouseholds();
        return;
      } catch {
        // Fall back to offline queue if request fails
      }
    }

    await enqueueHousehold({
      client_id: clientId,
      household_code: hhCode.trim(),
      district: district.trim(),
    });
    setHhCode("");
    await loadCombinedHouseholds();
  }

  async function handleAddMember(e: React.FormEvent, householdId: string) {
    e.preventDefault();
    if (!memberPseudo.trim()) return;
    const clientId = newClientUuid();
    const ageVal = memberAge.trim() ? Number(memberAge) : null;
    const pregStatus = memberPregnant ? "pregnant" : "not_pregnant";

    if (navigator.onLine) {
      try {
        await addHouseholdMember(householdId, {
          id: clientId,
          pseudonym: memberPseudo.trim(),
          age_years: ageVal,
          sex: memberSex,
          pregnancy_status: pregStatus,
        });
        setMemberPseudo("");
        setMemberAge("");
        setMemberPregnant(false);
        setActiveHouseholdId(null);
        await loadCombinedHouseholds();
        return;
      } catch {
        // Fall through to IndexedDB queue
      }
    }

    await enqueueMember({
      client_id: clientId,
      household_id: householdId,
      pseudonym: memberPseudo.trim(),
      age_years: ageVal,
      sex: memberSex,
      pregnancy_status: pregStatus,
    });
    setMemberPseudo("");
    setMemberAge("");
    setMemberPregnant(false);
    setActiveHouseholdId(null);
    await loadCombinedHouseholds();
  }

  if (!auth) {
    return (
      <section
        aria-labelledby="asha-login-heading"
        data-testid="asha-login-page"
        className="bg-white rounded-2xl border-2 border-slate-300 p-6 space-y-4 shadow-sm"
      >
        <h1 id="asha-login-heading" className="text-2xl font-black text-slate-900">
          {t("asha.loginTitle")}
        </h1>
        {loginError ? (
          <div role="alert" className="p-3 rounded-xl bg-red-100 border border-red-400 text-red-950 font-bold">
            {loginError}
          </div>
        ) : null}
        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label htmlFor="asha-user" className="block text-sm font-bold text-slate-800 mb-1">
              {t("asha.username")}
            </label>
            <input
              id="asha-user"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 font-medium"
              required
            />
          </div>
          <div>
            <label htmlFor="asha-pass" className="block text-sm font-bold text-slate-800 mb-1">
              {t("asha.password")}
            </label>
            <input
              id="asha-pass"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 font-medium"
              required
            />
          </div>
          <button
            type="submit"
            data-testid="asha-login-btn"
            className="w-full min-h-[56px] px-5 rounded-xl bg-emerald-800 hover:bg-emerald-900 text-white font-extrabold text-lg"
          >
            {t("asha.loginBtn")}
          </button>
        </form>
      </section>
    );
  }

  return (
    <div className="space-y-6" data-testid="asha-page">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-black text-slate-900">
          {t("asha.heading")} ({auth.username})
        </h1>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleSyncNow}
            data-testid="asha-sync-btn"
            className="min-h-[56px] px-4 rounded-xl bg-amber-100 border-2 border-amber-600 text-amber-950 font-extrabold"
          >
            {t("asha.syncNow")} ({pendingCount})
          </button>
          <button
            type="button"
            onClick={() => {
              saveAshaAuth(null);
              setAuth(null);
            }}
            className="min-h-[56px] px-4 rounded-xl bg-slate-200 border border-slate-400 text-slate-900 font-bold"
          >
            {t("asha.logoutBtn")}
          </button>
        </div>
      </div>

      <p data-testid="asha-pending-count" className="text-sm font-bold text-slate-700">
        {t("asha.syncStatus", { count: pendingCount })}
      </p>

      <form
        onSubmit={handleAddHousehold}
        className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-3"
      >
        <h3 className="text-lg font-extrabold text-slate-900">{t("asha.addHouseholdTitle")}</h3>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="hh-code" className="block text-sm font-bold text-slate-800 mb-1">
              {t("asha.householdCode")}
            </label>
            <input
              id="hh-code"
              type="text"
              value={hhCode}
              onChange={(e) => setHhCode(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 font-medium"
              required
            />
          </div>
          <div>
            <label htmlFor="hh-district" className="block text-sm font-bold text-slate-800 mb-1">
              {t("asha.district")}
            </label>
            <input
              id="hh-district"
              type="text"
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              className="w-full min-h-[56px] px-3 rounded-xl border-2 border-slate-400 font-medium"
              required
            />
          </div>
        </div>
        <button
          type="submit"
          data-testid="add-household-btn"
          className="w-full min-h-[56px] px-4 rounded-xl bg-emerald-800 hover:bg-emerald-900 text-white font-extrabold"
        >
          {t("asha.addHouseholdBtn")}
        </button>
      </form>

      <section aria-labelledby="hh-list-heading" className="space-y-3">
        <h3 id="hh-list-heading" className="text-xl font-black text-slate-900">
          {t("asha.householdsTitle")}
        </h3>

        {households.length === 0 ? (
          <p className="p-4 rounded-xl bg-white border-2 border-slate-300 font-semibold">
            {t("asha.noHouseholds")}
          </p>
        ) : (
          <ul className="space-y-4">
            {households.map((hh) => (
              <li
                key={hh.id}
                className="bg-white rounded-2xl border-2 border-slate-300 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-lg font-black text-slate-900">
                      {hh.household_code} — {hh.district}
                    </h4>
                  </div>
                  <div className="flex items-center gap-2">
                    {hh.pending ? (
                      <span
                        data-testid="pending-badge"
                        className="px-3 py-1 rounded-full bg-amber-100 border border-amber-600 text-amber-950 font-black text-xs"
                      >
                        {t("asha.pendingBadge")}
                      </span>
                    ) : null}
                    <button
                      type="button"
                      onClick={() =>
                        setActiveHouseholdId((prev) => (prev === hh.id ? null : hh.id))
                      }
                      className="min-h-[56px] px-4 rounded-xl bg-slate-900 text-white font-bold text-sm"
                    >
                      {t("asha.addMemberTitle")}
                    </button>
                  </div>
                </div>

                {activeHouseholdId === hh.id ? (
                  <form
                    onSubmit={(e) => handleAddMember(e, hh.id)}
                    className="p-3 rounded-xl bg-slate-100 border border-slate-300 space-y-3"
                  >
                    <div className="grid gap-3 sm:grid-cols-3">
                      <input
                        aria-label={t("asha.pseudonym")}
                        type="text"
                        placeholder={t("asha.pseudonym")}
                        value={memberPseudo}
                        onChange={(e) => setMemberPseudo(e.target.value)}
                        className="min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-medium"
                        required
                      />
                      <input
                        aria-label={t("asha.ageYears")}
                        type="number"
                        min={0}
                        max={120}
                        placeholder={t("asha.ageYears")}
                        value={memberAge}
                        onChange={(e) => setMemberAge(e.target.value)}
                        className="min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-medium"
                      />
                      <select
                        aria-label={t("asha.sex")}
                        value={memberSex}
                        onChange={(e) => setMemberSex(e.target.value)}
                        className="min-h-[56px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
                      >
                        <option value="f">F</option>
                        <option value="m">M</option>
                        <option value="other">Other</option>
                      </select>
                    </div>
                    <label className="flex items-center gap-3 min-h-[56px] px-3 rounded-xl bg-white border border-slate-300 font-bold">
                      <input
                        type="checkbox"
                        checked={memberPregnant}
                        onChange={(e) => setMemberPregnant(e.target.checked)}
                        className="w-6 h-6"
                      />
                      <span>{t("asha.pregnant")}</span>
                    </label>
                    <button
                      type="submit"
                      data-testid="save-member-btn"
                      className="w-full min-h-[56px] px-4 rounded-xl bg-emerald-800 text-white font-extrabold"
                    >
                      {t("asha.addMemberBtn")}
                    </button>
                  </form>
                ) : null}

                <ul className="space-y-2">
                  {hh.members.map((m) => (
                    <li
                      key={m.id}
                      className="p-3 rounded-xl bg-slate-50 border border-slate-300 flex flex-wrap items-center justify-between gap-2"
                    >
                      <div>
                        <span className="font-extrabold text-slate-900">{m.pseudonym}</span>
                        <span className="text-sm text-slate-700 ml-2">
                          ({m.age_years ?? "?"}y, {m.sex ?? "?"})
                        </span>
                        {m.pending ? (
                          <span className="ml-2 px-2 py-0.5 rounded-full bg-amber-100 border border-amber-600 text-amber-950 font-black text-xs">
                            {t("asha.pendingBadge")}
                          </span>
                        ) : null}
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            onTriageMember({
                              memberId: m.id,
                              ageYears: m.age_years,
                              pregnant: m.pregnancy_status === "pregnant",
                            })
                          }
                          data-testid={`triage-member-${m.id}`}
                          className="min-h-[56px] px-4 rounded-xl bg-emerald-800 hover:bg-emerald-900 text-white font-bold text-sm"
                        >
                          {t("asha.triageBtn")}
                        </button>
                        {m.latest_case_id ? (
                          <button
                            type="button"
                            onClick={() => onOpenTimeline(m.latest_case_id!)}
                            className="min-h-[56px] px-4 rounded-xl bg-slate-900 text-white font-bold text-sm"
                          >
                            {t("asha.timelineBtn")}
                          </button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
