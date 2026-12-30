import React, { useEffect, useState } from "react";
import { Radio, Siren, Navigation, Droplets, RefreshCw, Hospital, ShieldAlert } from "lucide-react";
import { apiFetch, getToken } from "../lib/api";
import { BangladeshMap, AmbulanceMarker, SOSMarker } from "../components/BangladeshMap";
import { Lang } from "../i18n/translations";

interface SosDispatchResult {
  dispatched_ambulance?: { call_sign: string; vehicle_type: string } | null;
  destination_hospital?: { name: string } | null;
  eta_minutes: number;
  distance_km: number;
  routing_method: string;
}

interface BloodDonorMatch {
  compatible_donor_groups?: string[];
  total_opted_in_donors: number;
  privacy_notice?: string;
}

interface AmbulanceListResponse {
  ambulances?: AmbulanceMarker[];
  summary?: { available: number; en_route: number; busy: number };
}

interface ActiveSosResponse {
  sos_events?: SOSMarker[];
}

interface Props {
  lang: Lang;
}

export const AmbulancePortal: React.FC<Props> = ({ lang }) => {
  const isBn = lang === "bn";
  const [ambulances, setAmbulances] = useState<AmbulanceMarker[]>([]);
  const [summary, setSummary] = useState({ available: 0, en_route: 0, busy: 0 });
  const [sosEvents, setSosEvents] = useState<SOSMarker[]>([]);
  const [wsStatus, setWsStatus] = useState<"connecting" | "live" | "offline">("connecting");

  // SOS Dispatch form state
  const [lat, setLat] = useState("23.7515");
  const [lon, setLon] = useState("90.3885");
  const [emergencyType, setEmergencyType] = useState("cardiac_emergency");
  const [vehicleType, setVehicleType] = useState("ALS");
  const [sosResult, setSosResult] = useState<SosDispatchResult | null>(null);
  const [sosErr, setSosErr] = useState("");

  // Blood Donor Matcher state
  const [bloodGroup, setBloodGroup] = useState("O-");
  const [bloodDistrict, setBloodDistrict] = useState("Dhaka");
  const [donorResult, setDonorResult] = useState<BloodDonorMatch | null>(null);

  const loadData = async () => {
    try {
      const [ambRes, sosRes] = await Promise.all([
        apiFetch<AmbulanceListResponse>("/ambulances"),
        apiFetch<ActiveSosResponse>("/ambulances/sos/active"),
      ]);
      setAmbulances(ambRes.ambulances || []);
      setSummary(ambRes.summary || { available: 0, en_route: 0, busy: 0 });
      setSosEvents(sosRes.sos_events || []);
    } catch {
      // ignore if offline
    }
  };

  useEffect(() => {
    loadData();
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/api/v1/ambulances/ws`);
    ws.onopen = () => setWsStatus("live");
    ws.onclose = () => setWsStatus("offline");
    ws.onerror = () => setWsStatus("offline");
    ws.onmessage = () => {
      loadData();
    };
    return () => ws.close();
  }, []);

  const handleSOS = async (e: React.FormEvent) => {
    e.preventDefault();
    setSosErr("");
    if (!getToken()) {
      setSosErr(isBn ? "SOS পাঠাতে অনুগ্রহ করে লগইন করুন।" : "Please sign in first to trigger an authenticated SOS dispatch.");
      return;
    }
    try {
      const res = await apiFetch<SosDispatchResult>("/ambulances/sos", {
        method: "POST",
        body: JSON.stringify({
          lat: parseFloat(lat),
          lon: parseFloat(lon),
          emergency_type: emergencyType,
          severity: "critical",
          preferred_vehicle_type: vehicleType,
        }),
      });
      setSosResult(res);
      loadData();
    } catch (err: unknown) {
      setSosErr(err instanceof Error ? err.message : "SOS dispatch failed");
    }
  };

  const handleTick = async () => {
    await apiFetch("/ambulances/simulate-tick", { method: "POST" }).catch(() => {});
    loadData();
  };

  const handleBloodMatch = async () => {
    try {
      const res = await apiFetch<BloodDonorMatch>(
        `/emergency/blood-donors?blood_group=${encodeURIComponent(bloodGroup)}&district=${encodeURIComponent(bloodDistrict)}`
      );
      setDonorResult(res);
    } catch {
      setDonorResult(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="rounded-2xl border border-rose-500/30 bg-gradient-to-r from-rose-950/60 via-slate-900/80 to-cyan-950/50 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-rose-400 text-xs font-semibold uppercase tracking-wider">
            <Siren className="w-4 h-4" />
            {isBn ? "জরুরি অ্যাম্বুলেন্স ট্র্যাকিং ও SOS ডিসপ্যাচ" : "Live Ambulance Tracking & Emergency SOS Dispatch"}
          </div>
          <h2 className="text-2xl font-bold text-white mt-1">
            {isBn ? "রিয়েল-টাইম GPS অ্যাম্বুলেন্স ম্যাপ (PostGIS)" : "Real-Time GPS Ambulance Network (PostGIS)"}
          </h2>
          <p className="text-xs text-slate-300 mt-1">
            {isBn
              ? "নিকটতম অ্যাম্বুলেন্স স্বয়ংক্রিয়ভাবে নির্ণয় এবং হাসপাতালে রুট করে"
              : "Live WebSocket GPS telemetry, nearest-unit dispatch by ETA, and ABO/Rh blood donor matching"}
          </p>
        </div>

        <div className="flex items-center gap-3">
          <span className={`px-3 py-1 rounded-full text-xs font-medium flex items-center gap-1.5 border ${
            wsStatus === "live"
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
              : "bg-slate-800 border-slate-600 text-slate-300"
          }`}>
            <Radio className="w-3.5 h-3.5" />
            WebSocket: {wsStatus.toUpperCase()}
          </span>
          <button
            onClick={handleTick}
            className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-medium flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            {isBn ? "GPS আপডেট সিমুলেট" : "Simulate GPS Tick"}
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-3 gap-4">
        <div className="rounded-xl bg-slate-900/70 border border-emerald-500/30 p-4">
          <div className="text-xs text-emerald-300">{isBn ? "প্রস্তুত (Available)" : "Available Units"}</div>
          <div className="text-2xl font-bold text-white mt-1">{summary.available}</div>
        </div>
        <div className="rounded-xl bg-slate-900/70 border border-amber-500/30 p-4">
          <div className="text-xs text-amber-300">{isBn ? "পথে আছে (En Route)" : "En Route (SOS)"}</div>
          <div className="text-2xl font-bold text-white mt-1">{summary.en_route}</div>
        </div>
        <div className="rounded-xl bg-slate-900/70 border border-rose-500/30 p-4">
          <div className="text-xs text-rose-300">{isBn ? "ব্যস্ত (Busy)" : "Busy / On Scene"}</div>
          <div className="text-2xl font-bold text-white mt-1">{summary.busy}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Live Map */}
        <div className="lg:col-span-6 rounded-2xl bg-slate-900/70 border border-cyan-500/20 p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-cyan-300 flex items-center gap-2 text-sm">
              <Navigation className="w-4 h-4" />
              {isBn ? "বাংলাদেশ লাইভ অ্যাম্বুলেন্স ম্যাপ" : "Bangladesh Live Fleet Map"}
            </h3>
            <div className="flex gap-3 text-[11px] text-slate-300">
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-emerald-400 inline-block" /> Available</span>
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-amber-400 inline-block" /> En Route</span>
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-rose-500 inline-block" /> Busy/SOS</span>
            </div>
          </div>
          <BangladeshMap mode="ambulance" ambulances={ambulances} sosEvents={sosEvents} />
        </div>

        {/* Right Column: Emergency SOS + Blood Donor Matcher + Fleet Table */}
        <div className="lg:col-span-6 space-y-5">
          {/* Emergency SOS Dispatch */}
          <form onSubmit={handleSOS} className="rounded-2xl bg-slate-900/80 border border-rose-500/30 p-5 space-y-3">
            <h3 className="font-semibold text-rose-300 flex items-center gap-2 text-sm">
              <ShieldAlert className="w-4 h-4" />
              {isBn ? "জরুরি SOS অ্যাম্বুলেন্স ডিসপ্যাচ" : "Trigger Emergency SOS Dispatch"}
            </h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="text-slate-400">Latitude</label>
                <input value={lat} onChange={(e) => setLat(e.target.value)} className="w-full mt-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white" />
              </div>
              <div>
                <label className="text-slate-400">Longitude</label>
                <input value={lon} onChange={(e) => setLon(e.target.value)} className="w-full mt-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white" />
              </div>
              <div>
                <label className="text-slate-400">Emergency Type</label>
                <select value={emergencyType} onChange={(e) => setEmergencyType(e.target.value)} className="w-full mt-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white">
                  <option value="cardiac_emergency">Cardiac Emergency</option>
                  <option value="road_trauma">Road Traffic Trauma</option>
                  <option value="obstetric_emergency">Obstetric Emergency</option>
                  <option value="stroke_alert">Acute Stroke</option>
                </select>
              </div>
              <div>
                <label className="text-slate-400">Preferred Unit</label>
                <select value={vehicleType} onChange={(e) => setVehicleType(e.target.value)} className="w-full mt-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white">
                  <option value="ICU">ICU Ambulance</option>
                  <option value="ALS">ALS (Advanced Life Support)</option>
                  <option value="BLS">BLS (Basic Life Support)</option>
                </select>
              </div>
            </div>
            <button type="submit" className="w-full py-2.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-semibold text-xs">
              {isBn ? "নিকটতম অ্যাম্বুলেন্স পাঠান (SOS)" : "Dispatch Nearest Ambulance (SOS)"}
            </button>
            {sosErr && <div className="text-xs text-rose-400">{sosErr}</div>}
            {sosResult && (
              <div className="rounded-xl bg-emerald-950/50 border border-emerald-500/40 p-3 text-xs space-y-1">
                <div className="font-semibold text-emerald-300">
                  Dispatched: {sosResult.dispatched_ambulance?.call_sign} ({sosResult.dispatched_ambulance?.vehicle_type})
                </div>
                <div className="text-slate-200">
                  ETA: <strong>{sosResult.eta_minutes} min</strong> • Distance: <strong>{sosResult.distance_km} km</strong> ({sosResult.routing_method})
                </div>
                {sosResult.destination_hospital && (
                  <div className="text-cyan-300 flex items-center gap-1">
                    <Hospital className="w-3.5 h-3.5" /> Destination: {sosResult.destination_hospital.name}
                  </div>
                )}
              </div>
            )}
          </form>

          {/* Privacy-Preserving Blood Donor Matcher */}
          <div className="rounded-2xl bg-slate-900/80 border border-cyan-500/20 p-5 space-y-3">
            <h3 className="font-semibold text-cyan-300 flex items-center gap-2 text-sm">
              <Droplets className="w-4 h-4 text-rose-400" />
              {isBn ? "রক্তদাতা ম্যাচিং (গোপনীয়তা সুরক্ষিত)" : "Blood Donor Compatibility Matcher (Privacy-Preserving)"}
            </h3>
            <div className="flex gap-2 text-xs">
              <select value={bloodGroup} onChange={(e) => setBloodGroup(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white">
                {["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"].map((g) => <option key={g} value={g}>{g}</option>)}
              </select>
              <input value={bloodDistrict} onChange={(e) => setBloodDistrict(e.target.value)} placeholder="District" className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white" />
              <button onClick={handleBloodMatch} className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-medium">
                Match
              </button>
            </div>
            {donorResult && (
              <div className="text-xs text-slate-300 bg-slate-950/70 rounded-lg p-3 border border-slate-800">
                <div>Compatible groups: <strong className="text-cyan-300">{donorResult.compatible_donor_groups?.join(", ")}</strong></div>
                <div>Opted-in donors in {bloodDistrict}: <strong className="text-emerald-300">{donorResult.total_opted_in_donors}</strong></div>
                <div className="text-[11px] text-slate-400 mt-1">{donorResult.privacy_notice}</div>
              </div>
            )}
          </div>

          {/* Live Fleet List */}
          <div className="rounded-2xl bg-slate-900/80 border border-slate-800 p-4">
            <h3 className="text-xs font-semibold text-slate-300 mb-2 uppercase tracking-wider">Active Fleet ({ambulances.length})</h3>
            <div className="max-h-52 overflow-y-auto divide-y divide-slate-800 text-xs">
              {ambulances.map((a) => (
                <div key={a.id} className="py-2 flex items-center justify-between">
                  <div>
                    <span className="font-semibold text-white">{a.call_sign}</span>
                    <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-800 text-cyan-300 text-[10px]">{a.vehicle_type}</span>
                    <div className="text-[11px] text-slate-400">{a.district}{a.upazila ? `, ${a.upazila}` : ""} • {a.assigned_hospital_name || "Regional Hub"}</div>
                  </div>
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                    a.status === "available" ? "bg-emerald-500/20 text-emerald-300" :
                    a.status === "en_route" ? "bg-amber-500/20 text-amber-300" : "bg-rose-500/20 text-rose-300"
                  }`}>
                    {a.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
