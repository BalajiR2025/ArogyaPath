import { useState } from "react";

const SUS_ITEMS: readonly string[] = [
  "1. I think that I would like to use this system frequently.",
  "2. I found the system unnecessarily complex.",
  "3. I thought the system was easy to use.",
  "4. I think that I would need the support of a technical person to be able to use this system.",
  "5. I found the various functions in this system were well integrated.",
  "6. I thought there was too much inconsistency in this system.",
  "7. I would imagine that most people would learn to use this system very quickly.",
  "8. I found the system very cumbersome to use.",
  "9. I felt very confident using the system.",
  "10. I needed to learn a lot of things before I could get going with this system.",
];

type StudyStage = "setup" | "running" | "sus";
type StudyCondition = "A_baseline" | "B_arogyapath";
type ActionReached = "call_108" | "select_facility";

export interface StudySessionRecord {
  session_seq: number;
  condition: StudyCondition;
  task_code: string;
  language: "ta" | "en";
  action_reached: ActionReached;
  duration_sec: number;
  sus_answers: number[];
  sus_score: number;
  completed_at: string;
}

function computeSusScore(answers: number[]): number {
  let oddSum = 0;
  let evenSum = 0;
  for (let i = 0; i < 10; i += 1) {
    if (i % 2 === 0) {
      oddSum += answers[i] - 1;
    } else {
      evenSum += 5 - answers[i];
    }
  }
  return Number(((oddSum + evenSum) * 2.5).toFixed(2));
}

export function StudyPage() {
  const [stage, setStage] = useState<StudyStage>("setup");
  const [condition, setCondition] = useState<StudyCondition>("B_arogyapath");
  const [taskCode, setTaskCode] = useState("STUDY-T1");
  const [studyLang, setStudyLang] = useState<"ta" | "en">("ta");
  const [startMs, setStartMs] = useState<number>(0);
  const [durationSec, setDurationSec] = useState<number>(0);
  const [actionReached, setActionReached] = useState<ActionReached>("call_108");
  const [susAnswers, setSusAnswers] = useState<number[]>(() => Array(10).fill(3));
  const [records, setRecords] = useState<StudySessionRecord[]>([]);

  function handleStartTask() {
    setStartMs(performance.now());
    setStage("running");
  }

  function handleCompleteAction(action: ActionReached) {
    const elapsedSec = Math.max(0.1, Number(((performance.now() - startMs) / 1000).toFixed(2)));
    setDurationSec(elapsedSec);
    setActionReached(action);
    setSusAnswers(Array(10).fill(3));
    setStage("sus");
  }

  function handleSaveSus(e: React.FormEvent) {
    e.preventDefault();
    const susScore = computeSusScore(susAnswers);
    const nextRow: StudySessionRecord = {
      session_seq: records.length + 1,
      condition,
      task_code: taskCode,
      language: studyLang,
      action_reached: actionReached,
      duration_sec: durationSec,
      sus_answers: [...susAnswers],
      sus_score: susScore,
      completed_at: new Date().toISOString(),
    };
    setRecords((prev) => [...prev, nextRow]);
    setStage("setup");
  }

  function handleExportCsv() {
    const header = [
      "session_seq",
      "condition",
      "task_code",
      "language",
      "action_reached",
      "duration_sec",
      "sus_q1",
      "sus_q2",
      "sus_q3",
      "sus_q4",
      "sus_q5",
      "sus_q6",
      "sus_q7",
      "sus_q8",
      "sus_q9",
      "sus_q10",
      "sus_score",
      "completed_at",
    ].join(",");
    const lines = records.map((r) =>
      [
        r.session_seq,
        r.condition,
        r.task_code,
        r.language,
        r.action_reached,
        r.duration_sec.toFixed(2),
        ...r.sus_answers,
        r.sus_score.toFixed(2),
        r.completed_at,
      ].join(",")
    );
    const blob = new Blob([[header, ...lines].join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "arogyapath_study_sessions.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section data-testid="study-page" className="max-w-2xl mx-auto space-y-6">
      <div className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-2">
        <h1 className="text-2xl font-black text-slate-900">Usability Evaluation Study</h1>
        <p className="text-sm font-semibold text-slate-700">
          Non-PII task-timing and System Usability Scale (SUS) capture. No personal identifiers are recorded or stored.
        </p>
      </div>

      {stage === "setup" ? (
        <div className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-4">
          <h2 className="text-lg font-black text-slate-900">Configure Study Trial</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="study-condition" className="block text-sm font-bold mb-1">
                Condition
              </label>
              <select
                id="study-condition"
                value={condition}
                onChange={(e) => setCondition(e.target.value as StudyCondition)}
                className="w-full min-h-[44px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
              >
                <option value="A_baseline">A: Baseline</option>
                <option value="B_arogyapath">B: ArogyaPath</option>
              </select>
            </div>
            <div>
              <label htmlFor="study-task" className="block text-sm font-bold mb-1">
                Task Code
              </label>
              <select
                id="study-task"
                value={taskCode}
                onChange={(e) => setTaskCode(e.target.value)}
                className="w-full min-h-[44px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
              >
                <option value="STUDY-T1">STUDY-T1 (Emergency 108)</option>
                <option value="STUDY-T2">STUDY-T2 (Facility Routing)</option>
                <option value="STUDY-T3">STUDY-T3 (Tamil Triage)</option>
              </select>
            </div>
            <div>
              <label htmlFor="study-lang" className="block text-sm font-bold mb-1">
                Language
              </label>
              <select
                id="study-lang"
                value={studyLang}
                onChange={(e) => setStudyLang(e.target.value as "ta" | "en")}
                className="w-full min-h-[44px] px-3 rounded-xl border-2 border-slate-400 bg-white font-semibold"
              >
                <option value="ta">Tamil (ta)</option>
                <option value="en">English (en)</option>
              </select>
            </div>
          </div>
          <button
            type="button"
            data-testid="study-start-btn"
            onClick={handleStartTask}
            className="w-full min-h-[48px] px-4 rounded-xl bg-emerald-800 text-white font-extrabold"
          >
            Start Timed Task
          </button>
        </div>
      ) : null}

      {stage === "running" ? (
        <div
          data-testid="study-active-task"
          className="bg-amber-50 rounded-2xl border-2 border-amber-500 p-5 space-y-4"
        >
          <h2 className="text-lg font-black text-slate-900">
            Timer Running ({condition} • {taskCode})
          </h2>
          <p className="text-sm font-semibold text-slate-800">
            Complete the navigation vignette and select the target care action below when reached:
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              data-testid="study-action-108"
              onClick={() => handleCompleteAction("call_108")}
              className="min-h-[52px] px-4 rounded-xl bg-red-700 text-white font-extrabold"
            >
              Reached Action: Call 108
            </button>
            <button
              type="button"
              data-testid="study-action-facility"
              onClick={() => handleCompleteAction("select_facility")}
              className="min-h-[52px] px-4 rounded-xl bg-emerald-800 text-white font-extrabold"
            >
              Reached Action: Select Facility
            </button>
          </div>
        </div>
      ) : null}

      {stage === "sus" ? (
        <form
          onSubmit={handleSaveSus}
          data-testid="study-sus-form"
          className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-black text-slate-900">Post-Task SUS Questionnaire</h2>
            <span className="px-3 py-1 rounded-full bg-emerald-100 text-emerald-950 text-xs font-extrabold">
              Elapsed: {durationSec.toFixed(2)}s ({actionReached})
            </span>
          </div>
          <div className="space-y-3">
            {SUS_ITEMS.map((label, idx) => (
              <div key={label} className="p-3 rounded-xl bg-slate-50 border border-slate-300 space-y-2">
                <p className="text-sm font-bold text-slate-900">{label}</p>
                <div className="flex flex-wrap gap-3">
                  {[1, 2, 3, 4, 5].map((score) => (
                    <label key={score} className="inline-flex items-center gap-1.5 text-sm font-semibold">
                      <input
                        type="radio"
                        name={`sus_q_${idx}`}
                        value={score}
                        checked={susAnswers[idx] === score}
                        onChange={() =>
                          setSusAnswers((prev) => prev.map((v, i) => (i === idx ? score : v)))
                        }
                      />
                      <span>{score}</span>
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <button
            type="submit"
            data-testid="study-save-sus-btn"
            className="w-full min-h-[48px] px-4 rounded-xl bg-slate-900 text-white font-extrabold"
          >
            Save Trial & SUS Score
          </button>
        </form>
      ) : null}

      <div className="bg-white rounded-2xl border-2 border-slate-300 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-black text-slate-900">
            Recorded Sessions ({records.length})
          </h2>
          <button
            type="button"
            data-testid="study-export-csv-btn"
            disabled={records.length === 0}
            onClick={handleExportCsv}
            className="px-4 py-2 rounded-xl bg-emerald-800 disabled:bg-slate-400 text-white font-bold text-sm"
          >
            Export Study CSV
          </button>
        </div>
        {records.length === 0 ? (
          <p className="text-sm text-slate-600 font-semibold">No completed trials yet.</p>
        ) : (
          <ul className="space-y-2" data-testid="study-records-list">
            {records.map((r) => (
              <li
                key={r.session_seq}
                className="p-3 rounded-xl bg-slate-50 border border-slate-300 text-sm font-semibold flex flex-wrap justify-between gap-2"
              >
                <span>
                  #{r.session_seq} • {r.condition} • {r.task_code} ({r.language})
                </span>
                <span>
                  {r.duration_sec.toFixed(2)}s • SUS {r.sus_score.toFixed(1)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
