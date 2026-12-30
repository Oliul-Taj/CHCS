import React, { useEffect, useState } from "react";
import {
  ShieldCheck,
  Globe,
  UserCircle2,
  Stethoscope,
  Building2,
  Pill,
  Activity,
  LogOut,
  LogIn,
  Sparkles,
  Lock,
  Cpu,
  Layers,
  Siren,
} from "lucide-react";
import { dict, Lang } from "./i18n/translations";
import { apiFetch, AuthUser, clearSession, getSavedUser, SESSION_EXPIRED_EVENT } from "./lib/api";
import { OverviewStats } from "./types/api";
import { Scene3D } from "./components/Scene3D";
import { AuthModal } from "./components/AuthModal";
import { PatientPortal } from "./portals/PatientPortal";
import { DoctorPortal } from "./portals/DoctorPortal";
import { HospitalPortal } from "./portals/HospitalPortal";
import { PharmacyPortal } from "./portals/PharmacyPortal";
import { RegulatorPortal } from "./portals/RegulatorPortal";
import { AmbulancePortal } from "./portals/AmbulancePortal";

type ViewKey = "landing" | "patient" | "doctor" | "hospital_admin" | "pharmacy" | "regulator" | "ambulance";

export default function App() {
  const [lang, setLang] = useState<Lang>("en");
  const [view, setView] = useState<ViewKey>("landing");
  const [user, setUser] = useState<AuthUser | null>(getSavedUser());
  const [authOpen, setAuthOpen] = useState(false);
  const [stats, setStats] = useState<OverviewStats | null>(null);

  const t = dict[lang];

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      setView("landing");
      setAuthOpen(true);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, []);

  useEffect(() => {
    apiFetch<OverviewStats>("/analytics/overview")
      .then((d) => setStats(d))
      .catch(() => {});
  }, [view]);

  const handleOpenPortal = (target: ViewKey) => {
    if (target === "landing" || target === "ambulance") {
      setView(target);
      return;
    }
    if (!user) {
      setAuthOpen(true);
      return;
    }
    setView(target);
  };

  const handleLogout = () => {
    clearSession();
    setUser(null);
    setView("landing");
  };

  const navItems: { key: ViewKey; label: string; icon: React.ReactNode }[] = [
    { key: "landing", label: t.overview, icon: <Sparkles className="w-4 h-4" /> },
    { key: "patient", label: t.patientPortal, icon: <UserCircle2 className="w-4 h-4" /> },
    { key: "doctor", label: t.doctorPortal, icon: <Stethoscope className="w-4 h-4" /> },
    { key: "hospital_admin", label: t.hospitalPortal, icon: <Building2 className="w-4 h-4" /> },
    { key: "pharmacy", label: t.pharmacyPortal, icon: <Pill className="w-4 h-4" /> },
    { key: "regulator", label: t.regulatorPortal, icon: <Activity className="w-4 h-4" /> },
    { key: "ambulance", label: lang === "bn" ? "অ্যাম্বুলেন্স ও SOS" : "Ambulance & SOS", icon: <Siren className="w-4 h-4 text-rose-400" /> },
  ];

  return (
    <div className="min-h-screen bg-[#040812] text-slate-100 neon-grid-bg relative overflow-x-hidden">
      {/* Ambient radial lighting */}
      <div className="fixed inset-0 pointer-events-none bg-[radial-gradient(ellipse_at_top_right,rgba(34,211,238,0.14),transparent_55%),radial-gradient(ellipse_at_bottom_left,rgba(16,185,129,0.10),transparent_55%)]" />

      {/* Top Glass Header */}
      <header className="sticky top-0 z-40 border-b border-cyan-500/15 bg-[#040812]/75 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <button onClick={() => setView("landing")} className="flex items-center gap-3 text-left">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-cyan-400 to-emerald-400 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.35)]">
              <ShieldCheck className="w-5 h-5 text-slate-950" />
            </div>
            <div>
              <div className="font-display font-bold text-white leading-none">{t.brand}</div>
              <div className="text-[10px] text-cyan-300/90 mt-0.5 hidden sm:block">{t.subtitle}</div>
            </div>
          </button>

          <nav className="hidden lg:flex items-center gap-1">
            {navItems.map((item) => (
              <button
                key={item.key}
                onClick={() => handleOpenPortal(item.key)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition ${
                  view === item.key
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/35"
                    : "text-slate-300 hover:text-white hover:bg-slate-800/60"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setLang(lang === "en" ? "bn" : "en")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900/90 border border-slate-700 hover:border-cyan-400/50 px-3 py-1.5 text-xs font-medium text-slate-200"
            >
              <Globe className="w-3.5 h-3.5 text-cyan-300" />
              {lang === "en" ? "বাংলা" : "English"}
            </button>

            {user ? (
              <button
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 hover:bg-rose-500/20 border border-slate-700 hover:border-rose-500/40 px-3 py-1.5 text-xs text-slate-200"
                title={`Signed in as ${user.full_name} (${user.role})`}
              >
                <span className="hidden sm:inline font-mono text-[10px] text-emerald-300">{user.role}</span>
                <LogOut className="w-3.5 h-3.5" />
              </button>
            ) : (
              <button
                onClick={() => setAuthOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-500 text-slate-950 font-semibold px-3.5 py-1.5 text-xs"
              >
                <LogIn className="w-3.5 h-3.5" />
                {t.signIn}
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="relative z-10 max-w-7xl mx-auto px-4 sm:px-6 py-8">
        {view === "landing" && (
          <div className="space-y-12">
            {/* 3D Spatial Hero */}
            <section className="relative min-h-[460px] flex items-center rounded-3xl overflow-hidden border border-cyan-500/20 bg-gradient-to-br from-[#061024]/90 to-[#040812]/95 p-8 sm:p-12">
              <Scene3D className="absolute inset-0 w-full h-full opacity-90" />
              <div className="relative z-10 max-w-2xl space-y-5">
                <div className="inline-flex items-center gap-2 rounded-full bg-cyan-500/15 border border-cyan-400/35 px-3.5 py-1 text-[11px] font-semibold text-cyan-200">
                  <Lock className="w-3.5 h-3.5" />
                  {t.heroBadge}
                </div>
                <h1 className="font-display text-4xl sm:text-5xl font-bold tracking-tight text-white leading-[1.08]">
                  {t.heroTitle}
                </h1>
                <p className="text-sm sm:text-base text-slate-300 leading-relaxed">{t.heroDesc}</p>
                <div className="flex flex-wrap gap-3 pt-2">
                  <button
                    onClick={() => (user ? setView(user.role as ViewKey) : setAuthOpen(true))}
                    className="rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 hover:from-cyan-300 hover:to-emerald-300 text-slate-950 font-bold px-6 py-3 text-sm shadow-[0_0_28px_rgba(34,211,238,0.35)] transition"
                  >
                    {t.launchPortal}
                  </button>
                  <button
                    onClick={() => setView("regulator")}
                    className="rounded-xl glass-panel hover:border-cyan-400/50 text-cyan-100 font-semibold px-6 py-3 text-sm transition"
                  >
                    {t.regulatorPortal}
                  </button>
                </div>
              </div>
            </section>

            {/* Live Network Telemetry KPI Cards */}
            {stats && (
              <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
                {[
                  { label: t.patients, value: stats.patients, accent: "text-cyan-300" },
                  { label: t.doctors, value: stats.doctors, accent: "text-emerald-300" },
                  { label: t.facilities, value: stats.facilities, accent: "text-sky-300" },
                  { label: t.prescriptions, value: stats.prescriptions, accent: "text-indigo-300" },
                  { label: t.auditEvents, value: stats.audit_events, accent: "text-emerald-300" },
                  { label: t.outbreaks, value: stats.outbreak_clusters, accent: "text-rose-300" },
                ].map((k) => (
                  <div key={k.label} className="glass-card-3d rounded-2xl p-4">
                    <p className="text-[11px] uppercase tracking-wider text-slate-400">{k.label}</p>
                    <p className={`font-display text-3xl font-bold mt-1 ${k.accent}`}>{k.value}</p>
                  </div>
                ))}
              </section>
            )}

            {/* 5-Portal Architecture Cards with 3D Hover Depth */}
            <section className="grid grid-cols-1 md:grid-cols-3 gap-5">
              {[
                {
                  icon: <Lock className="w-5 h-5 text-cyan-300" />,
                  title: "PDPA 2026 Consent & Encryption",
                  desc: "AES-256-GCM field-level encryption at rest, time-bound patient OTP/QR consent tokens, and SHA-256 hash-chained immutable audit logs.",
                  target: "patient" as ViewKey,
                },
                {
                  icon: <Cpu className="w-5 h-5 text-emerald-300" />,
                  title: "Clinical Safety & DDI Guardrails",
                  desc: "Structured SOAP notes, ICD-10 diagnoses, DGDA formulary, real-time allergy/interaction alerts, and HMAC-signed QR prescriptions.",
                  target: "doctor" as ViewKey,
                },
                {
                  icon: <Layers className="w-5 h-5 text-sky-300" />,
                  title: "Zero-Knowledge Pharmacy & FHIR R4",
                  desc: "Pharmacies receive dispensing instructions without seeing diagnoses or SOAP notes. Native HL7 FHIR R4 facade for DGHS SeHR sync.",
                  target: "pharmacy" as ViewKey,
                },
              ].map((card) => (
                <button
                  key={card.title}
                  onClick={() => handleOpenPortal(card.target)}
                  className="text-left glass-card-3d rounded-2xl p-6 space-y-3"
                >
                  <div className="w-10 h-10 rounded-xl bg-slate-900/90 border border-cyan-500/25 flex items-center justify-center">
                    {card.icon}
                  </div>
                  <h3 className="font-display text-lg font-bold text-white">{card.title}</h3>
                  <p className="text-xs text-slate-400 leading-relaxed">{card.desc}</p>
                </button>
              ))}
            </section>
          </div>
        )}

        {view === "patient" && user && <PatientPortal user={user} />}
        {view === "doctor" && user && <DoctorPortal />}
        {view === "hospital_admin" && user && <HospitalPortal />}
        {view === "pharmacy" && user && <PharmacyPortal />}
        {view === "regulator" && <RegulatorPortal />}
        {view === "ambulance" && <AmbulancePortal lang={lang} />}
      </main>

      <AuthModal
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthenticated={(u) => {
          setUser(u);
          setView(u.role as ViewKey);
        }}
      />
    </div>
  );
}
