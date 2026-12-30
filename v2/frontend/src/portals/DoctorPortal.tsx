import React, { useEffect, useState } from "react";
import { Stethoscope, Search, AlertTriangle, Plus, Trash2, CheckCircle2, KeyRound, Copy } from "lucide-react";
import { apiFetch, getErrorMessage } from "../lib/api";
import {
  ConsentRecord,
  DrugCatalogItem,
  EncounterCreateResponse,
  ICD10Item,
  PatientSummary,
  RxDraftItem,
  SafetyWarning,
} from "../types/api";

export const DoctorPortal: React.FC = () => {
  const [query, setQuery] = useState("BD-UHID-000101");
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [selected, setSelected] = useState<PatientSummary | null>(null);
  const [consentOtp, setConsentOtp] = useState("");
  const [drugs, setDrugs] = useState<DrugCatalogItem[]>([]);
  const [icdCodes, setIcdCodes] = useState<ICD10Item[]>([]);

  const [chiefComplaint, setChiefComplaint] = useState("Follow-up for fever and cough");
  const [icd10, setIcd10] = useState("J06.9");
  const [bp, setBp] = useState("126/82");
  const [hr, setHr] = useState("76");
  const [soapSubj, setSoapSubj] = useState("Mild fever for 2 days, dry cough.");
  const [soapPlan, setSoapPlan] = useState("Adequate hydration, rest, symptomatic relief.");

  const [rxItems, setRxItems] = useState<RxDraftItem[]>([
    {
      generic_name: "Paracetamol",
      brand_name: "Napa",
      strength: "500mg",
      dosage_instruction: "1+1+1 after meal",
      duration_days: 5,
      quantity_prescribed: 15,
      unit_price_bdt: 1.2,
    },
  ]);
  const [warnings, setWarnings] = useState<SafetyWarning[]>([]);
  const [statusMsg, setStatusMsg] = useState("");
  const [lastQrToken, setLastQrToken] = useState("");
  const [override, setOverride] = useState(false);

  useEffect(() => {
    Promise.all([
      apiFetch<{ drugs: DrugCatalogItem[] }>("/clinical/drugs"),
      apiFetch<{ codes: ICD10Item[] }>("/clinical/icd10"),
    ])
      .then(([d, i]) => {
        setDrugs(d.drugs || []);
        setIcdCodes(i.codes || []);
      })
      .catch(() => {});
    searchPatient("BD-UHID-000101");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once on mount
  }, []);

  const searchPatient = async (qStr?: string) => {
    try {
      const res = await apiFetch<{ patients: PatientSummary[] }>(
        "/patients/search?q=" + encodeURIComponent(qStr ?? query)
      );
      const list = res.patients || [];
      setPatients(list);
      if (list.length) setSelected(list[0]);
    } catch (e: unknown) {
      setStatusMsg(getErrorMessage(e));
    }
  };

  const redeemConsentOtp = async () => {
    if (!selected || !consentOtp.trim()) return;
    setStatusMsg("");
    try {
      await apiFetch<ConsentRecord>("/consents/redeem", {
        method: "POST",
        body: JSON.stringify({ patient_id: selected.id, otp_code: consentOtp.trim() }),
      });
      setConsentOtp("");
      setStatusMsg("Patient consent activated. Clinical record access unlocked.");
      searchPatient(selected.uhid);
    } catch (e: unknown) {
      setStatusMsg(getErrorMessage(e));
    }
  };

  const runSafetyCheck = async (items = rxItems) => {
    if (!selected || !selected.has_active_consent) return;
    try {
      const res = await apiFetch<{ warnings: SafetyWarning[] }>("/clinical/safety-check", {
        method: "POST",
        body: JSON.stringify({
          patient_id: selected.id,
          items: items.map((it) => ({ generic_name: it.generic_name })),
        }),
      });
      setWarnings(res.warnings || []);
    } catch {
      // ignore if consent not yet active
    }
  };

  const addDrugFromCatalog = (drug: DrugCatalogItem) => {
    const next: RxDraftItem[] = [
      ...rxItems,
      {
        dgda_code: drug.dgda_code,
        generic_name: drug.generic_name,
        brand_name: drug.brand_name,
        strength: drug.strength,
        dosage_instruction: "1+0+1 after meal",
        duration_days: 7,
        quantity_prescribed: 14,
        unit_price_bdt: drug.unit_price_bdt,
      },
    ];
    setRxItems(next);
    runSafetyCheck(next);
  };

  const submitEncounter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setStatusMsg("");
    setLastQrToken("");
    try {
      const res = await apiFetch<EncounterCreateResponse>("/clinical/encounters", {
        method: "POST",
        body: JSON.stringify({
          patient_id: selected.id,
          chief_complaint: chiefComplaint,
          soap_subjective: soapSubj,
          soap_plan: soapPlan,
          icd10_code: icd10,
          diagnosis_summary: icdCodes.find((c) => c.code === icd10)?.description || chiefComplaint,
          vitals: { bp, heart_rate: Number(hr) },
          prescriptions: rxItems,
          override_safety_warnings: override,
        }),
      });
      setWarnings(res.safety_warnings || []);
      if (res.prescription) {
        setLastQrToken(res.prescription.qr_signature);
        setStatusMsg("Signed QR e-Prescription issued: " + res.prescription.rx_number);
      } else {
        setStatusMsg("Encounter saved.");
      }
      setOverride(false);
    } catch (err: unknown) {
      setStatusMsg(getErrorMessage(err));
      runSafetyCheck();
    }
  };

  return (
    <div className="space-y-6">
      <div className="glass-panel rounded-2xl p-5 flex flex-col md:flex-row gap-3 items-stretch md:items-center">
        <div className="flex items-center gap-2 text-cyan-300 font-display font-semibold">
          <Stethoscope className="w-5 h-5" />
          Patient Lookup (NID / BC / Passport / UHID)
        </div>
        <div className="flex-1 flex gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3.5 py-2 text-xs text-white font-mono"
            placeholder="e.g. BD-UHID-000101 or 1988102938475"
          />
          <button
            type="button"
            onClick={() => searchPatient()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold px-4 py-2 text-xs"
          >
            <Search className="w-3.5 h-3.5" /> Resolve
          </button>
        </div>
      </div>

      {patients.length > 1 && (
        <div className="flex flex-wrap gap-2">
          {patients.map((pt) => (
            <button
              key={pt.id}
              type="button"
              onClick={() => setSelected(pt)}
              className={
                "px-3 py-1.5 rounded-xl text-xs border transition " +
                (selected?.id === pt.id
                  ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                  : "bg-slate-900/70 border-slate-800 text-slate-300")
              }
            >
              {pt.full_name} ({pt.uhid})
            </button>
          ))}
        </div>
      )}

      {selected && (
        <div className="glass-card-3d rounded-2xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <p className="text-sm font-bold text-white">
              {selected.full_name}{" "}
              <span className="font-mono text-xs text-cyan-300">({selected.uhid})</span>
            </p>
            <p className="text-xs text-slate-400">
              Blood: {selected.blood_group} • {selected.district} •{" "}
              {selected.has_active_consent ? (
                <span className="text-emerald-300 font-semibold">Consent Active</span>
              ) : (
                <span className="text-amber-300 font-semibold">Consent Required (Redeem OTP)</span>
              )}
            </p>
          </div>
          {selected.has_active_consent ? (
            <div className="flex flex-wrap gap-1.5">
              {(selected.allergies || []).map((a) => (
                <span key={a} className="px-2.5 py-1 rounded-full text-[11px] bg-rose-500/20 text-rose-300 border border-rose-500/40">
                  Allergy: {a}
                </span>
              ))}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-amber-300 shrink-0" />
              <input
                value={consentOtp}
                onChange={(e) => setConsentOtp(e.target.value)}
                placeholder="6-digit patient OTP"
                maxLength={6}
                className="w-36 rounded-xl bg-slate-900 border border-amber-400/40 px-3 py-1.5 text-xs text-white font-mono"
              />
              <button
                type="button"
                onClick={redeemConsentOtp}
                className="rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold px-3 py-1.5 text-xs"
              >
                Redeem OTP
              </button>
            </div>
          )}
        </div>
      )}

      {statusMsg && (
        <div className="rounded-xl bg-cyan-500/15 border border-cyan-400/30 px-4 py-3 text-xs text-cyan-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{statusMsg}</span>
          </div>
          {lastQrToken && (
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(lastQrToken)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 text-cyan-100 text-[11px] shrink-0"
            >
              <Copy className="w-3 h-3" /> Copy Signed QR Token
            </button>
          )}
        </div>
      )}

      {warnings.length > 0 && (
        <div className="rounded-2xl bg-rose-500/15 border border-rose-500/40 p-4 space-y-2">
          <div className="flex items-center gap-2 text-rose-300 font-semibold text-xs">
            <AlertTriangle className="w-4 h-4" /> Clinical Safety Guardrails Triggered ({warnings.length})
          </div>
          {warnings.map((w, idx) => (
            <div key={idx} className="text-xs text-rose-200">
              <strong className="uppercase">[{w.severity} {w.type}]</strong> {w.message}
            </div>
          ))}
          <label className="inline-flex items-center gap-2 text-xs text-rose-200 pt-1">
            <input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />
            Clinician override: acknowledge risk and document in audit log
          </label>
        </div>
      )}

      <form onSubmit={submitEncounter} className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <h3 className="font-display font-semibold text-white text-sm">Structured SOAP & ICD-10 Coding</h3>
          <input
            value={chiefComplaint}
            onChange={(e) => setChiefComplaint(e.target.value)}
            placeholder="Chief complaint"
            className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            required
          />
          <div className="grid grid-cols-3 gap-2">
            <select
              value={icd10}
              onChange={(e) => setIcd10(e.target.value)}
              className="col-span-3 sm:col-span-1 rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            >
              {icdCodes.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} — {c.description.slice(0, 26)}
                </option>
              ))}
            </select>
            <input
              value={bp}
              onChange={(e) => setBp(e.target.value)}
              placeholder="BP (mmHg)"
              className="rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            />
            <input
              value={hr}
              onChange={(e) => setHr(e.target.value)}
              placeholder="HR (bpm)"
              className="rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            />
          </div>
          <textarea
            value={soapSubj}
            onChange={(e) => setSoapSubj(e.target.value)}
            rows={2}
            placeholder="Subjective (AES-256-GCM encrypted)"
            className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
          />
          <textarea
            value={soapPlan}
            onChange={(e) => setSoapPlan(e.target.value)}
            rows={2}
            placeholder="Assessment & Plan"
            className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={!selected || !selected.has_active_consent}
            className="w-full rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-500 text-slate-950 font-bold py-2.5 text-xs disabled:opacity-40"
          >
            Sign Encounter & Issue HMAC QR e-Prescription
          </button>
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <h3 className="font-display font-semibold text-white text-sm">DGDA Formulary & Live DDI Check</h3>
          <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
            {drugs.slice(0, 12).map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => addDrugFromCatalog(d)}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 hover:bg-cyan-500/20 border border-slate-700 hover:border-cyan-400/40 px-2.5 py-1 text-[11px] text-slate-200"
              >
                <Plus className="w-3 h-3 text-cyan-400" /> {d.brand_name} ({d.generic_name})
              </button>
            ))}
          </div>
          <div className="space-y-2 pt-2 border-t border-slate-800">
            {rxItems.map((it, idx) => (
              <div key={idx} className="rounded-xl bg-slate-900/75 border border-slate-800 p-2.5 flex items-center justify-between gap-2 text-xs">
                <div>
                  <p className="font-semibold text-white">{it.generic_name} {it.strength} ({it.brand_name})</p>
                  <p className="text-[11px] text-slate-400">{it.dosage_instruction} • Qty {it.quantity_prescribed}</p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const next = rxItems.filter((_, i) => i !== idx);
                    setRxItems(next);
                    runSafetyCheck(next);
                  }}
                  className="text-rose-400 hover:text-rose-300"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </form>
    </div>
  );
};
