import { useEffect, useState } from "react";
import { getHospitalSelfReport, submitHospitalSelfReport } from "../services/api";
import type { HospitalSelfReportResponse } from "../types/api";

interface HospitalUpdatePageProps {
  token: string;
}

export function HospitalUpdatePage({ token }: HospitalUpdatePageProps) {
  const [info, setInfo] = useState<HospitalSelfReportResponse | null>(null);
  const [is24x7, setIs24x7] = useState(true);
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getHospitalSelfReport(token)
      .then((res) => {
        setInfo(res);
        setIs24x7(res.is_24x7);
        setNote(res.hospital_note || "");
      })
      .catch(() => setError("Invalid or expired hospital update link."));
  }, [token]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaved(false);
    setError(null);
    try {
      const updated = await submitHospitalSelfReport(token, {
        is_24x7: is24x7,
        bed_availability_note: note,
      });
      setInfo(updated);
      setSaved(true);
    } catch {
      setError("Failed to submit update.");
    }
  }

  return (
    <section className="max-w-lg mx-auto bg-white rounded-2xl border-2 border-slate-300 p-6 space-y-4">
      <h1 className="text-2xl font-black text-slate-900">Hospital Status Self-Update</h1>
      {error ? (
        <div role="alert" className="p-3 rounded-xl bg-red-100 border border-red-400 text-red-950 font-bold">
          {error}
        </div>
      ) : null}
      {info ? (
        <form onSubmit={handleSubmit} className="space-y-4">
          <p className="font-bold text-slate-800">
            {info.name} ({info.district})
          </p>
          <label className="flex items-center gap-3 p-3 rounded-xl border-2 border-slate-300 font-bold">
            <input
              type="checkbox"
              checked={is24x7}
              onChange={(e) => setIs24x7(e.target.checked)}
              className="w-5 h-5"
            />
            <span>Emergency Desk Open 24x7</span>
          </label>
          <div>
            <label htmlFor="bed-note" className="block text-sm font-bold mb-1">
              Bed Availability / Desk Note
            </label>
            <textarea
              id="bed-note"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Emergency ward active, 4 maternity beds available"
              className="w-full p-3 rounded-xl border-2 border-slate-400"
            />
          </div>
          <button
            type="submit"
            className="w-full min-h-[48px] px-4 rounded-xl bg-emerald-800 text-white font-extrabold"
          >
            Update Hospital Status
          </button>
          {saved ? (
            <p className="p-3 rounded-xl bg-emerald-100 border border-emerald-500 text-emerald-950 font-bold text-sm">
              Updated at {info.hospital_reported_at}
            </p>
          ) : null}
        </form>
      ) : null}
    </section>
  );
}
