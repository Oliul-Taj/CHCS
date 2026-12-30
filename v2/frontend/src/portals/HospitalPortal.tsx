import React, { useEffect, useState } from "react";
import { Building2, Award, CheckCircle2 } from "lucide-react";
import { apiFetch, getErrorMessage } from "../lib/api";
import { AuditSubmitResponse, FacilityRecord } from "../types/api";

export const HospitalPortal: React.FC = () => {
  const [facilities, setFacilities] = useState<FacilityRecord[]>([]);
  const [tenantId, setTenantId] = useState("");
  const [wait, setWait] = useState(24);
  const [infection, setInfection] = useState(90);
  const [rxComp, setRxComp] = useState(94);
  const [pdpa, setPdpa] = useState(92);
  const [msg, setMsg] = useState("");

  const load = async () => {
    try {
      const res = await apiFetch<{ facilities: FacilityRecord[] }>("/analytics/facilities");
      const list = res.facilities || [];
      setFacilities(list);
      if (!tenantId && list.length) setTenantId(list[0].id);
    } catch (err: unknown) {
      setMsg(getErrorMessage(err));
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once on mount
  }, []);

  const submitAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      const res = await apiFetch<AuditSubmitResponse>("/analytics/hospital-audits", {
        method: "POST",
        body: JSON.stringify({
          tenant_id: tenantId,
          avg_wait_minutes: Number(wait),
          infection_control_score: Number(infection),
          prescription_completeness_pct: Number(rxComp),
          pdpa_consent_coverage_pct: Number(pdpa),
          license_valid: true,
          notes: "Submitted via CHCS v2 Quality Grading Console",
        }),
      });
      setMsg("Audit recorded! " + res.facility + " scored " + res.composite_score + "/100 (Grade " + res.grade + ")");
      load();
    } catch (err: unknown) {
      setMsg(getErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      {msg && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/30 px-4 py-3 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4" />
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 glass-panel rounded-2xl p-5">
          <div className="flex items-center gap-2 mb-4">
            <Building2 className="w-5 h-5 text-cyan-300" />
            <h3 className="font-display font-semibold text-white">Multi-Tenant Facility Network & Verifiable Grades</h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {facilities.map((f) => (
              <div key={f.id} className="glass-card-3d rounded-xl p-4 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-bold text-white">{f.name}</h4>
                    <p className="text-[11px] text-slate-400">{f.division} • {f.license_number}</p>
                  </div>
                  {f.latest_audit && (
                    <span className="px-2.5 py-1 rounded-lg bg-cyan-500/20 border border-cyan-400/30 font-display font-bold text-sm text-cyan-300">
                      {f.latest_audit.grade}
                    </span>
                  )}
                </div>
                {f.latest_audit ? (
                  <div className="grid grid-cols-2 gap-1.5 text-[11px] text-slate-300 pt-1 border-t border-slate-800/80">
                    <span>Score: <strong className="text-emerald-300">{f.latest_audit.composite_score}</strong></span>
                    <span>Wait: <strong>{f.latest_audit.avg_wait_minutes}m</strong></span>
                    <span>Infection Ctrl: <strong>{f.latest_audit.infection_control_score}%</strong></span>
                    <span>PDPA Consent: <strong>{f.latest_audit.pdpa_consent_coverage_pct}%</strong></span>
                  </div>
                ) : (
                  <p className="text-[11px] text-slate-500">Tier: {f.plan_tier}</p>
                )}
              </div>
            ))}
          </div>
        </div>

        <form onSubmit={submitAudit} className="glass-panel rounded-2xl p-5 space-y-3 h-fit">
          <div className="flex items-center gap-2 mb-1">
            <Award className="w-5 h-5 text-emerald-300" />
            <h3 className="font-display font-semibold text-white text-sm">Submit Verifiable Audit</h3>
          </div>
          <p className="text-[11px] text-slate-400">
            Weighted objective formula: Infection Control (30%), Rx Completeness (25%), PDPA Consent (20%), Wait SLA (15%), Active License (10%).
          </p>
          <select value={tenantId} onChange={(e) => setTenantId(e.target.value)} className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white">
            {facilities.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
          <label className="block text-[11px] text-slate-300">Avg Wait Time (mins): {wait}</label>
          <input type="range" min={5} max={90} value={wait} onChange={(e) => setWait(Number(e.target.value))} className="w-full accent-cyan-400" />
          <label className="block text-[11px] text-slate-300">Infection Control (%): {infection}</label>
          <input type="range" min={40} max={100} value={infection} onChange={(e) => setInfection(Number(e.target.value))} className="w-full accent-emerald-400" />
          <label className="block text-[11px] text-slate-300">Rx Completeness (%): {rxComp}</label>
          <input type="range" min={40} max={100} value={rxComp} onChange={(e) => setRxComp(Number(e.target.value))} className="w-full accent-cyan-400" />
          <label className="block text-[11px] text-slate-300">PDPA Consent Coverage (%): {pdpa}</label>
          <input type="range" min={40} max={100} value={pdpa} onChange={(e) => setPdpa(Number(e.target.value))} className="w-full accent-emerald-400" />
          <button type="submit" className="w-full rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-500 text-slate-950 font-bold py-2.5 text-xs">
            Calculate & Record Audit Grade
          </button>
        </form>
      </div>
    </div>
  );
};
