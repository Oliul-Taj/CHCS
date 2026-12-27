import React, { useEffect, useState } from "react";
import { ShieldCheck, Database, Activity, CheckCircle2 } from "lucide-react";
import { apiFetch, getErrorMessage } from "../lib/api";
import { BangladeshMap } from "../components/BangladeshMap";
import {
  AuditEventRecord,
  AuditVerifyResponse,
  FhirCapabilityStatement,
  OutbreakRecord,
} from "../types/api";

export const RegulatorPortal: React.FC = () => {
  const [outbreaks, setOutbreaks] = useState<OutbreakRecord[]>([]);
  const [events, setEvents] = useState<AuditEventRecord[]>([]);
  const [chain, setChain] = useState<AuditVerifyResponse | null>(null);
  const [fhirMeta, setFhirMeta] = useState<FhirCapabilityStatement | null>(null);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const [ob, ev, fh] = await Promise.all([
        apiFetch<{ outbreaks: OutbreakRecord[] }>("/analytics/outbreaks"),
        apiFetch<{ events: AuditEventRecord[] }>("/audit/events?limit=25").catch(() => ({ events: [] })),
        apiFetch<FhirCapabilityStatement>("/fhir/r4/metadata"),
      ]);
      setOutbreaks(ob.outbreaks || []);
      setEvents(ev.events || []);
      setFhirMeta(fh);
    } catch (e: unknown) {
      setError(getErrorMessage(e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const verify = async () => {
    setError("");
    try {
      const res = await apiFetch<AuditVerifyResponse>("/audit/verify");
      setChain(res);
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Sign in as Regulator/Admin to verify the audit chain."));
    }
  };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <BangladeshMap outbreaks={outbreaks} />

        <div className="space-y-6">
          <div className="glass-panel rounded-2xl p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-300" />
                <h3 className="font-display font-semibold text-white">Immutable SHA-256 Audit Ledger</h3>
              </div>
              <button
                onClick={verify}
                className="rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold px-3 py-1.5 text-xs"
              >
                Verify Hash Chain
              </button>
            </div>
            {error && (
              <div className="rounded-xl bg-rose-500/15 border border-rose-500/30 px-3 py-2 text-xs text-rose-200">
                {error}
              </div>
            )}
            {chain && (
              <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/30 px-3 py-2 text-xs text-emerald-200 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4" />
                {chain.valid
                  ? "Chain VALID across " + chain.checked_events + " blocks (Head: " + (chain.head_hash || "").slice(0, 14) + "...)"
                  : "TAMPER DETECTED at seq #" + chain.broken_at_seq}
              </div>
            )}
            <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
              {events.map((ev) => (
                <div key={ev.seq} className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 text-[11px] flex items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-cyan-300">#{ev.seq}</span>{" "}
                    <strong className="text-white">{ev.action}</strong>{" "}
                    <span className="text-slate-400">by {ev.actor_role || "system"}</span>
                  </div>
                  <span className="font-mono text-slate-500">{ev.event_hash}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="glass-panel rounded-2xl p-5 space-y-2">
            <div className="flex items-center gap-2">
              <Database className="w-5 h-5 text-cyan-300" />
              <h3 className="font-display font-semibold text-white">HL7 FHIR R4 Interoperability Facade</h3>
            </div>
            <p className="text-xs text-slate-400">
              FHIR v{fhirMeta?.fhirVersion || "4.0.1"} read endpoints for DGHS SeHR / OpenMRS+ integration.
            </p>
            <div className="flex flex-wrap gap-2 pt-1">
              {(fhirMeta?.rest?.[0]?.resource || []).map((r) => (
                <span key={r.type} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-cyan-500/15 border border-cyan-400/30 text-xs text-cyan-200 font-mono">
                  <Activity className="w-3 h-3" /> {r.type}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
