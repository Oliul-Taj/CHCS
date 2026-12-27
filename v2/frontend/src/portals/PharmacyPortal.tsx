import React, { useEffect, useState } from "react";
import { ShieldOff, QrCode, PackageCheck, ReceiptText } from "lucide-react";
import { apiFetch, getErrorMessage } from "../lib/api";
import { DispenseReceipt, InventoryItem, SiloedPrescription } from "../types/api";

export const PharmacyPortal: React.FC = () => {
  const [qrToken, setQrToken] = useState("");
  const [lookup, setLookup] = useState<SiloedPrescription | null>(null);
  const [dispensedHistory, setDispensedHistory] = useState<SiloedPrescription[]>([]);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [receipt, setReceipt] = useState<DispenseReceipt | null>(null);
  const [error, setError] = useState("");

  const loadPharmacyData = async () => {
    try {
      const [invRes, histRes] = await Promise.all([
        apiFetch<{ items: InventoryItem[] }>("/pharmacy/inventory"),
        apiFetch<{ prescriptions: SiloedPrescription[] }>("/pharmacy/prescriptions"),
      ]);
      setInventory(invRes.items || []);
      setDispensedHistory(histRes.prescriptions || []);
    } catch {
      // ignore initial load errors
    }
  };

  useEffect(() => {
    loadPharmacyData();
  }, []);

  const doLookup = async (token = qrToken) => {
    const clean = token.trim();
    if (!clean) {
      setError("Paste or scan a signed CHCS2.* prescription QR token.");
      return;
    }
    setError("");
    setReceipt(null);
    try {
      const res = await apiFetch<SiloedPrescription>(
        "/pharmacy/lookup?qr_token=" + encodeURIComponent(clean)
      );
      setLookup(res);
    } catch (e: unknown) {
      setLookup(null);
      setError(getErrorMessage(e));
    }
  };

  const dispenseItem = async (itemId: string, remainingQty: number) => {
    if (!qrToken.trim()) return;
    setError("");
    try {
      const res = await apiFetch<DispenseReceipt>("/pharmacy/dispense", {
        method: "POST",
        body: JSON.stringify({
          qr_token: qrToken.trim(),
          items: [{ prescription_item_id: itemId, quantity: Math.max(1, Math.min(remainingQty, 5)) }],
        }),
      });
      setReceipt(res);
      doLookup(qrToken);
      loadPharmacyData();
    } catch (e: unknown) {
      setError(getErrorMessage(e));
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-2xl bg-emerald-500/10 border border-emerald-400/30 p-4 flex items-center gap-3">
        <ShieldOff className="w-6 h-6 text-emerald-300 shrink-0" />
        <div>
          <p className="text-sm font-semibold text-emerald-200">Zero-Knowledge RBAC Privacy Silo Active</p>
          <p className="text-xs text-slate-300">
            Requires a signed HMAC QR token (CHCS2.*). Receives medication, strength, dosage, and remaining quantity only — diagnoses, ICD-10 codes, and SOAP notes are never exposed.
          </p>
        </div>
      </div>

      <div className="glass-panel rounded-2xl p-5 flex flex-col sm:flex-row gap-3">
        <input
          value={qrToken}
          onChange={(e) => setQrToken(e.target.value)}
          placeholder="Paste signed CHCS2.* prescription QR token from Patient/Doctor portal..."
          className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3.5 py-2 text-sm text-white font-mono"
        />
        <button
          onClick={() => doLookup()}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold px-5 py-2 text-xs"
        >
          <QrCode className="w-4 h-4" /> Verify Signed QR
        </button>
      </div>

      {error && <p className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-xl p-3">{error}</p>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <h3 className="font-display font-semibold text-white">Siloed Prescription Items</h3>
          {lookup ? (
            <>
              <div className="flex justify-between text-xs text-slate-400 pb-2 border-b border-slate-800">
                <span className="font-mono text-cyan-300">{lookup.rx_number}</span>
                <span>Patient: {lookup.patient_uhid} • <strong className="uppercase text-emerald-300">{lookup.status}</strong></span>
              </div>
              <div className="space-y-2.5">
                {lookup.items.map((it) => {
                  const rem = it.remaining_qty ?? Math.max(0, it.quantity_prescribed - it.quantity_dispensed);
                  return (
                    <div key={it.id} className="rounded-xl bg-slate-900/75 border border-slate-800 p-3 flex items-center justify-between gap-3">
                      <div>
                        <p className="text-xs font-bold text-white">{it.generic_name} {it.strength} ({it.brand_name})</p>
                        <p className="text-[11px] text-slate-400">{it.dosage_instruction} • Remaining: {rem}/{it.quantity_prescribed}</p>
                      </div>
                      <button
                        disabled={rem <= 0}
                        onClick={() => dispenseItem(it.id, rem)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-35 text-slate-950 font-semibold px-3 py-1.5 text-[11px]"
                      >
                        <PackageCheck className="w-3.5 h-3.5" /> Dispense
                      </button>
                    </div>
                  );
                })}
              </div>
            </>
          ) : (
            <p className="text-xs text-slate-400">Scan or paste a signed QR token above to view dispensable items.</p>
          )}

          {receipt && (
            <div className="rounded-xl bg-cyan-500/10 border border-cyan-400/30 p-3.5 space-y-1 text-xs mt-3">
              <div className="flex items-center gap-1.5 font-semibold text-cyan-200">
                <ReceiptText className="w-4 h-4" /> POS Receipt {receipt.receipt_number}
              </div>
              <p className="text-slate-300">{receipt.pharmacy} ({receipt.dgda_license})</p>
              <p className="text-slate-400">
                Subtotal: BDT {receipt.subtotal_bdt} • VAT (5%): BDT {receipt.vat_5pct_bdt} •{" "}
                <strong className="text-white">Total: BDT {receipt.total_bdt}</strong>
              </p>
            </div>
          )}

          {dispensedHistory.length > 0 && (
            <div className="pt-3 border-t border-slate-800 space-y-2">
              <h4 className="text-xs font-semibold text-slate-300">Previously Dispensed by This Pharmacy</h4>
              {dispensedHistory.map((rx) => (
                <div key={rx.prescription_id} className="rounded-lg bg-slate-900/60 border border-slate-800 px-3 py-2 flex justify-between text-[11px]">
                  <span className="font-mono text-cyan-300">{rx.rx_number}</span>
                  <span className="text-slate-400">{rx.patient_uhid} • {rx.status}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <h3 className="font-display font-semibold text-white">Live Pharmacy Inventory</h3>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {inventory.map((it) => (
              <div key={it.id} className="rounded-xl bg-slate-900/70 border border-slate-800 px-3.5 py-2.5 flex items-center justify-between text-xs">
                <div>
                  <p className="font-semibold text-white">{it.generic_name} {it.strength}</p>
                  <p className="text-[11px] text-slate-400">BDT {it.unit_price_bdt} / unit</p>
                </div>
                <span
                  className={
                    "px-2.5 py-1 rounded-full text-[11px] font-mono " +
                    (it.low_stock ? "bg-rose-500/20 text-rose-300 border border-rose-500/30" : "bg-emerald-500/15 text-emerald-300")
                  }
                >
                  Stock: {it.stock_qty}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
