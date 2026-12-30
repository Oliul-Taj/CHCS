import React, { useEffect, useState } from "react";
import { Shield, KeyRound, FileText, Upload, CheckCircle2, XCircle, Pill, FlaskConical, Copy } from "lucide-react";
import { apiFetch, AuthUser, getErrorMessage } from "../lib/api";
import {
  ConsentRecord,
  PatientSummary,
  PatientTimelineResponse,
} from "../types/api";

interface Props {
  user: AuthUser;
}

export const PatientPortal: React.FC<Props> = ({ user }) => {
  const [timeline, setTimeline] = useState<PatientTimelineResponse | null>(null);
  const [consents, setConsents] = useState<ConsentRecord[]>([]);
  const [purpose, setPurpose] = useState("Cardiology follow-up consultation");
  const [hours, setHours] = useState(24);
  const [recordTypes, setRecordTypes] = useState<string[]>(["demographics", "allergies", "encounters", "prescriptions", "lab_results"]);
  const [lastSms, setLastSms] = useState("");
  const [msg, setMsg] = useState("");
  const toggleRecordType = (rt: string) =>
    setRecordTypes((prev) => (prev.includes(rt) ? prev.filter((x) => x !== rt) : [...prev, rt]));

  const load = async () => {
    try {
      const me = await apiFetch<PatientSummary>("/patients/me");
      const [tl, cs] = await Promise.all([
        apiFetch<PatientTimelineResponse>("/patients/" + me.id + "/timeline"),
        apiFetch<{ consents: ConsentRecord[] }>("/consents"),
      ]);
      setTimeline(tl);
      setConsents(cs.consents || []);
    } catch (e: unknown) {
      setMsg(getErrorMessage(e));
    }
  };

  useEffect(() => {
    load();
  }, [user.id]);

  const grantConsent = async () => {
    setMsg("");
    try {
      const res = await apiFetch<ConsentRecord>("/consents", {
        method: "POST",
        body: JSON.stringify({ granted_to_role: "doctor", purpose, expires_in_minutes: hours * 60, record_types: recordTypes, sms_fallback_enabled: true }),
      });
      setMsg("ABDM Granular Consent created (OTP stored hashed). Share OTP: " + (res.otp_code || ""));
      setLastSms(res.sms_fallback_text || "");
      load();
    } catch (e: unknown) {
      setMsg(getErrorMessage(e));
    }
  };

  const revokeConsent = async (id: string) => {
    try {
      await apiFetch("/consents/" + id + "/revoke", { method: "POST" });
      setMsg("Consent token revoked immediately.");
      load();
    } catch (e: unknown) {
      setMsg(getErrorMessage(e));
    }
  };

  const uploadOcr = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !timeline?.patient?.id) return;
    const fd = new FormData();
    fd.append("patient_id", timeline.patient.id);
    fd.append("document_type", "prescription");
    fd.append("file", file);
    try {
      await apiFetch("/ocr/upload", { method: "POST", body: fd });
      setMsg("Document uploaded for OCR — pending your review.");
      load();
    } catch (err: unknown) {
      setMsg(getErrorMessage(err));
    }
  };

  const reviewOcr = async (id: string, decision: "confirmed" | "rejected") => {
    try {
      await apiFetch("/ocr/" + id + "/review", {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      setMsg("OCR document " + decision + ".");
      load();
    } catch (err: unknown) {
      setMsg(getErrorMessage(err));
    }
  };

  const copyText = (val: string, label: string) => {
    navigator.clipboard?.writeText(val).then(
      () => setMsg(label + " copied to clipboard."),
      () => setMsg("Copy failed; select text manually.")
    );
  };

  const p = timeline?.patient;

  return (
    <div className="space-y-6">
      {msg && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/30 px-4 py-3 text-xs text-emerald-200">
          {msg}
        </div>
      )}

      {p && (
        <div className="glass-card-3d rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-400/30">
                AES-256-GCM Encrypted
              </span>
              <span className="font-mono text-xs text-emerald-300">{p.uhid}</span>
            </div>
            <h2 className="font-display text-2xl font-bold text-white">{p.full_name}</h2>
            <p className="text-xs text-slate-400 mt-1">
              DOB: {p.date_of_birth} • Blood Group: <strong className="text-rose-300">{p.blood_group}</strong> • {p.district}, {p.division}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {(p.allergies || []).map((a) => (
              <span key={a} className="px-3 py-1 rounded-full text-xs bg-rose-500/15 text-rose-300 border border-rose-500/30">
                Allergy: {a}
              </span>
            ))}
            {(p.chronic_conditions || []).map((c) => (
              <span key={c} className="px-3 py-1 rounded-full text-xs bg-amber-500/15 text-amber-200 border border-amber-500/30">
                {c}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <KeyRound className="w-5 h-5 text-cyan-300" />
            <h3 className="font-display font-semibold text-white">PDPA 2026 Time-Bound Consent Tokens</h3>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              value={purpose}
              onChange={(e) => setPurpose(e.target.value)}
              className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
              placeholder="Purpose of access"
            />
            <select
              value={hours}
              onChange={(e) => setHours(Number(e.target.value))}
              className="rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            >
              <option value={6}>6 hrs</option>
              <option value={24}>24 hrs</option>
              <option value={48}>48 hrs</option>
              <option value={168}>7 days</option>
            </select>
            
            <button
              onClick={grantConsent}
              className="rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold px-4 py-2 text-xs whitespace-nowrap"
            >
              Grant OTP/QR
            </button>
          </div>
            <div className="space-y-1.5">
              <div className="text-[11px] font-medium text-cyan-300">ABDM Record-Type Consent Scope (select what to share):</div>
              <div className="flex flex-wrap gap-2">
                {["demographics", "allergies", "encounters", "prescriptions", "lab_results", "ocr_documents"].map((rt) => (
                  <label key={rt} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-200 cursor-pointer">
                    <input type="checkbox" checked={recordTypes.includes(rt)} onChange={() => toggleRecordType(rt)} className="accent-cyan-400" />
                    {rt}
                  </label>
                ))}
              </div>
              {lastSms && (
                <div className="mt-2 p-2.5 rounded-lg bg-emerald-950/50 border border-emerald-500/30 text-[11px] text-emerald-200 font-mono">
                  SMS Fallback Preview: {lastSms}
                </div>
              )}
            </div>

          <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
            {consents.map((c) => (
              <div key={c.id} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 flex items-center justify-between gap-3">
                <div>
                  <div className="text-xs font-semibold text-white flex items-center gap-2">
                    <span>{c.purpose}</span>
                    <span
                      className={
                        "px-2 py-0.5 rounded-full text-[10px] uppercase " +
                        (c.status === "active"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : c.status === "pending"
                            ? "bg-amber-500/20 text-amber-200"
                            : "bg-slate-700 text-slate-300")
                      }
                    >
                      {c.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono mt-0.5">
                    OTP: <strong className="text-cyan-300">{c.otp_code}</strong> • Role: {c.granted_to_role}
                  </div>
                </div>
                {(c.status === "active" || c.status === "pending") && (
                  <button
                    onClick={() => revokeConsent(c.id)}
                    className="text-[11px] px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 border border-rose-500/30"
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <FileText className="w-5 h-5 text-emerald-300" />
              <h3 className="font-display font-semibold text-white">Paper Record OCR (Human-in-the-Loop)</h3>
            </div>
            <label className="cursor-pointer inline-flex items-center gap-1.5 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-400/30 px-3 py-1.5 text-xs text-emerald-200">
              <Upload className="w-3.5 h-3.5" />
              Upload Scan
              <input type="file" accept=".jpg,.jpeg,.png,.pdf" className="hidden" onChange={uploadOcr} />
            </label>
          </div>
          <div className="space-y-2.5 max-h-60 overflow-y-auto pr-1">
            {(timeline?.ocr_documents || []).map((d) => {
              const fields = d.extracted?.extracted_fields as { chief_complaint?: string } | undefined;
              return (
                <div key={d.id} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-white truncate">{d.filename}</span>
                    <div className="flex items-center gap-1.5">
                      {d.extracted?.simulated && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-200 border border-amber-400/30">
                          Simulated
                        </span>
                      )}
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300">
                        {Math.round((d.confidence_score || 0.87) * 100)}% • {d.status}
                      </span>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-400 mt-1">
                    {fields?.chief_complaint || "Structured lab values extracted (review required)."}
                  </p>
                  {d.status === "pending_review" && (
                    <div className="flex gap-2 mt-2">
                      <button
                        onClick={() => reviewOcr(d.id, "confirmed")}
                        className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30"
                      >
                        <CheckCircle2 className="w-3 h-3" /> Confirm & Commit
                      </button>
                      <button
                        onClick={() => reviewOcr(d.id, "rejected")}
                        className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg bg-rose-500/15 text-rose-300 hover:bg-rose-500/30"
                      >
                        <XCircle className="w-3 h-3" /> Reject
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Pill className="w-5 h-5 text-cyan-300" />
            <h3 className="font-display font-semibold text-white">Verified QR e-Prescriptions</h3>
          </div>
          {(timeline?.prescriptions || []).map((rx) => (
            <div key={rx.id} className="rounded-xl bg-slate-900/75 border border-slate-800 p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-bold text-cyan-300">{rx.rx_number}</span>
                <span className="text-[10px] uppercase px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300">{rx.status}</span>
              </div>
              <p className="text-[11px] text-slate-400">{rx.doctor}</p>
              <ul className="space-y-1 text-xs text-slate-200">
                {rx.items.map((it) => (
                  <li key={it.id} className="flex justify-between">
                    <span>{it.generic_name} {it.strength} ({it.brand_name})</span>
                    <span className="text-slate-400">{it.dosage_instruction}</span>
                  </li>
                ))}
              </ul>
              <div className="flex items-center justify-between gap-2 pt-1">
                <div className="text-[10px] font-mono text-slate-500 truncate">
                  HMAC QR: {rx.qr_signature}
                </div>
                <button
                  type="button"
                  onClick={() => copyText(rx.qr_signature, "Signed QR token")}
                  className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/30 text-cyan-200 shrink-0"
                >
                  <Copy className="w-3 h-3" /> Copy QR
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2">
            <FlaskConical className="w-5 h-5 text-emerald-300" />
            <h3 className="font-display font-semibold text-white">Lab Reports & Diagnostic Results</h3>
          </div>
          {(timeline?.lab_orders || []).map((l) => (
            <div key={l.id} className="rounded-xl bg-slate-900/75 border border-slate-800 p-3.5 flex items-center justify-between">
              <div>
                <p className="text-xs font-semibold text-white">{l.test_name}</p>
                <p className="text-[11px] text-slate-400 font-mono">LOINC: {l.loinc_code || "N/A"}</p>
              </div>
              <div className="text-right">
                <p className="text-xs font-bold text-emerald-300">
                  {l.result_value ? l.result_value + " " + l.result_unit : "Ordered"}
                </p>
                {l.reference_range && <p className="text-[10px] text-slate-400">Ref: {l.reference_range}</p>}
              </div>
            </div>
          ))}
          <div className="flex items-center gap-2 text-[11px] text-slate-400 pt-2">
            <Shield className="w-3.5 h-3.5 text-cyan-400" />
            All encounters and sensitive identifiers are protected by AES-256-GCM at rest.
          </div>
        </div>
      </div>
    </div>
  );
};
