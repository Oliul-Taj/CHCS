#!/usr/bin/env python3
"""Generate Before/After Comparison Charts & System Architecture Diagram for CHCS v2.1 REPORT.md."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]

ASSETS = (REPO_ROOT / "report_assets")
ASSETS.mkdir(parents=True, exist_ok=True)

p1 = json.loads((REPO_ROOT / "benchmarks" / "phase1_baseline_results.json").read_text())
p3 = json.loads((REPO_ROOT / "benchmarks" / "phase3_v21_results.json").read_text())

plt.rcParams.update({
    "figure.facecolor": "#0b1120",
    "axes.facecolor": "#111827",
    "axes.edgecolor": "#334155",
    "axes.labelcolor": "#e2e8f0",
    "xtick.color": "#cbd5e1",
    "ytick.color": "#cbd5e1",
    "text.color": "#f8fafc",
    "grid.color": "#1e293b",
    "font.size": 10,
})

C_OLD = "#f43f5e"
C_NEW = "#10b981"
C_MID = "#38bdf8"

# 1. Performance Chart
fig, axes = plt.subplots(1, 3, figsize=(16, 5.2), dpi=160)
fig.suptitle("CHCS v2.0 (Baseline) vs CHCS v2.1.0 (Upgraded) — Performance Benchmarks (20k Patients, 20 Concurrent Clients)",
             fontsize=13, fontweight="bold", y=0.98)

ax = axes[0]
vals = [p1["api_load"]["throughput_rps"], p3["api_load"]["throughput_rps"]]
bars = ax.bar(["v2.0\n(1 replica)", "v2.1.0\n(3 replicas + Nginx + Redis)"], vals, color=[C_OLD, C_NEW], width=0.55)
ax.set_title("API Throughput (Higher is Better)", fontweight="bold")
ax.set_ylabel("Requests / second")
ax.grid(axis="y", linestyle="--", alpha=0.5)
for b, v in zip(bars, vals):
    ax.text(b.get_x() + b.get_width()/2, v + 8, f"{v:.1f} req/s", ha="center", fontweight="bold", fontsize=10)
ax.set_ylim(0, max(vals) * 1.2)

ax = axes[1]
labels = ["Mean", "p50", "p95", "p99"]
old_lat = [p1["api_load"]["overall_mean_ms"], p1["api_load"]["overall_p50_ms"], p1["api_load"]["overall_p95_ms"], p1["api_load"]["overall_p99_ms"]]
new_lat = [p3["api_load"]["overall_mean_ms"], p3["api_load"]["overall_p50_ms"], p3["api_load"]["overall_p95_ms"], p3["api_load"]["overall_p99_ms"]]
x = np.arange(len(labels))
w = 0.36
b1 = ax.bar(x - w/2, old_lat, w, label="v2.0 Baseline", color=C_OLD)
b2 = ax.bar(x + w/2, new_lat, w, label="v2.1.0 Upgraded", color=C_NEW)
ax.set_title("API Latency (Lower is Better)", fontweight="bold")
ax.set_ylabel("Milliseconds (ms)")
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.grid(axis="y", linestyle="--", alpha=0.5)
ax.legend(frameon=False)
for b in b1:
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 10, f"{b.get_height():.0f}", ha="center", fontsize=8.5)
for b in b2:
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 10, f"{b.get_height():.0f}", ha="center", fontsize=8.5)
ax.set_ylim(0, max(old_lat) * 1.18)

ax = axes[2]
q_labels = ["Active Rx\nJoin (30k)", "Patient Name\nSearch (20k)", "PostGIS\nADM2+ADM3"]
old_q = [p1["db_queries"]["prescriptions_active_join"]["mean_ms"], p1["db_queries"]["patient_search_by_name"]["mean_ms"], 0]
new_q = [p3["db_queries"]["prescriptions_active_join"]["mean_ms"], p3["db_queries"]["patient_search_by_name_bidx"]["mean_ms"], p3["db_queries"]["postgis_point_in_polygon_adm2_adm3"]["mean_ms"]]
x = np.arange(len(q_labels))
b1 = ax.bar(x - w/2, old_q, w, label="v2.0 Baseline", color=C_OLD)
b2 = ax.bar(x + w/2, new_q, w, label="v2.1.0 Indexed", color=C_NEW)
ax.set_title("Key DB Query Times (Lower is Better)", fontweight="bold")
ax.set_ylabel("Mean Query Time (ms)")
ax.set_xticks(x)
ax.set_xticklabels(q_labels)
ax.grid(axis="y", linestyle="--", alpha=0.5)
ax.legend(frameon=False)
for i, b in enumerate(b1):
    txt = f"{b.get_height():.2f}" if i < 2 else "N/A"
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.35, txt, ha="center", fontsize=8.5)
for b in b2:
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.35, f"{b.get_height():.2f}", ha="center", fontsize=8.5)
ax.set_ylim(0, max(old_q) * 1.22)

plt.tight_layout(rect=[0, 0, 1, 0.93])
plt.savefig(ASSETS / "chart_performance.png", dpi=160)
plt.close()

# 2. Quality, Mapping & Security Chart
fig, axes = plt.subplots(1, 3, figsize=(16, 5.2), dpi=160)
fig.suptitle("CHCS v2.0 vs CHCS v2.1.0 — Clinical Safety, PostGIS Mapping & Encryption Coverage",
             fontsize=13, fontweight="bold", y=0.98)

ax = axes[0]
s_labels = ["CHCS v2.0\n(12 rules)", "DDInter Open\n(alone)", "CHCS v2.1.0\n(130k DDInter + 30)"]
s_vals = [
    p1["clinical_safety"]["chcs_v2"]["accuracy_pct"],
    p1["clinical_safety"]["ddinter_alone"]["accuracy_pct"],
    p3["clinical_safety"]["chcs_v21"]["accuracy_pct"],
]
bars = ax.bar(s_labels, s_vals, color=[C_OLD, C_MID, C_NEW], width=0.55)
ax.set_title("Drug Interaction Accuracy (40 Pairs)", fontweight="bold")
ax.set_ylabel("Accuracy (%)")
ax.set_ylim(0, 115)
ax.grid(axis="y", linestyle="--", alpha=0.5)
for b, v in zip(bars, s_vals):
    ax.text(b.get_x() + b.get_width()/2, v + 2.5, f"{v:.1f}%", ha="center", fontweight="bold")

ax = axes[1]
m_labels = ["District Polygon\nAccuracy (ADM2)", "Upazila\nResolution (ADM3)"]
m_old = [p1["mapping"]["national_2500_outbreaks"]["district_accuracy_pct"], p1["mapping"]["national_2500_outbreaks"]["upazila_resolution_pct"]]
m_new = [p3["mapping"]["district_accuracy_pct"], p3["mapping"]["upazila_resolution_pct"]]
x = np.arange(len(m_labels))
b1 = ax.bar(x - w/2, m_old, w, label="v2.0 (No PostGIS)", color=C_OLD)
b2 = ax.bar(x + w/2, m_new, w, label="v2.1.0 (PostGIS BBS/OCHA)", color=C_NEW)
ax.set_title("GIS Mapping Accuracy (2,500 Outbreaks)", fontweight="bold")
ax.set_ylabel("Accuracy / Coverage (%)")
ax.set_xticks(x)
ax.set_xticklabels(m_labels)
ax.set_ylim(0, 115)
ax.grid(axis="y", linestyle="--", alpha=0.5)
ax.legend(frameon=False)
for b in b1:
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 2, f"{b.get_height():.1f}%", ha="center", fontsize=9)
for b in b2:
    ax.text(b.get_x() + b.get_width()/2, b.get_height() + 2, f"{b.get_height():.1f}%", ha="center", fontsize=9)

ax = axes[2]
e_labels = ["CHCS v2.0\n(10/20 fields,\nno key rotation)", "CHCS v2.1.0\n(20/20 fields +\nkey-ring rotation)"]
e_vals = [p1["encryption"]["coverage_pct"], p3["encryption"]["coverage_pct"]]
bars = ax.bar(e_labels, e_vals, color=[C_OLD, C_NEW], width=0.5)
ax.set_title("PII / PHI Encryption Coverage", fontweight="bold")
ax.set_ylabel("Sensitive Fields Encrypted (%)")
ax.set_ylim(0, 115)
ax.grid(axis="y", linestyle="--", alpha=0.5)
for b, v in zip(bars, e_vals):
    ax.text(b.get_x() + b.get_width()/2, v + 2.5, f"{v:.1f}%", ha="center", fontweight="bold")

plt.tight_layout(rect=[0, 0, 1, 0.93])
plt.savefig(ASSETS / "chart_quality_security.png", dpi=160)
plt.close()

# 3. Architecture Diagram PNG
fig, ax = plt.subplots(figsize=(14, 7.5), dpi=160)
ax.set_xlim(0, 14)
ax.set_ylim(0, 8)
ax.axis("off")
ax.set_facecolor("#0b1120")

ax.text(7, 7.55, "CHCS v2.1.0 — Multi-Database, Load-Balanced, PostGIS & Real-Time Architecture",
        ha="center", va="center", fontsize=14, fontweight="bold", color="#38bdf8")

def box(x, y, w, h, title, sub, edge="#38bdf8", fill="#111827"):
    rect = mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.12", linewidth=1.6, edgecolor=edge, facecolor=fill)
    ax.add_patch(rect)
    ax.text(x + w/2, y + h*0.64, title, ha="center", va="center", fontsize=10, fontweight="bold", color="#f8fafc")
    ax.text(x + w/2, y + h*0.28, sub, ha="center", va="center", fontsize=8, color="#cbd5e1")

box(0.4, 5.7, 3.6, 1.15, "React 18 PWA Frontend", "English / Bangla • Offline Sync SW\nPostGIS Map • Live Ambulance • ABDM Consent", "#22d3ee")
box(5.2, 5.7, 3.6, 1.15, "Ambulance Driver GPS", "Live GPS Telemetry (POST /location)\nWebSocket Stream (/api/v1/ambulances/ws)", "#f59e0b")
box(10.0, 5.7, 3.6, 1.15, "Rural Clinics & SMS", "Offline Batch Sync (/api/v1/sync/batch)\n160-char SMS OTP & QR Fallback", "#a78bfa")

box(3.2, 4.0, 7.6, 1.0, "Nginx 1.26 Load Balancer & TLS Gateway", "least_conn • HTTP/1.1 keepalive • WebSocket Upgrade • Gzip • Security Headers", "#10b981", "#064e3b")

box(0.6, 2.2, 3.8, 1.1, "FastAPI Replica api-1", "Asyncpg • DDInter 130k + 30 Rules\nAES-256-GCM Key-Ring (k1/k2)", "#38bdf8")
box(5.1, 2.2, 3.8, 1.1, "FastAPI Replica api-2", "PostGIS Validation • SOS Dispatch\nBlood Donors • Stock Alerts", "#38bdf8")
box(9.6, 2.2, 3.8, 1.1, "FastAPI Replica api-3", "FHIR R4 • HMAC QR Rx\nEarly-Warning Outbreak Engine", "#38bdf8")

box(0.4, 0.3, 4.1, 1.15, "PostgreSQL 17 + PostGIS 3.5", "Clinical Records (100% PII Encrypted)\n64 Districts + 544 Upazilas (GiST)", "#60a5fa", "#0f172a")
box(4.95, 0.3, 4.1, 1.15, "Isolated Audit & Consent DB", "PostgreSQL 17 (chcs_v21_audit)\nHash-Chained Audit • ABDM Consents", "#f43f5e", "#1f1220")
box(9.5, 0.3, 4.1, 1.15, "Redis 8.0 Cluster Cache", "Analytics Cache (30s TTL)\nDistributed Rate Limit • Live Fleet State", "#fb923c", "#1c140d")

arrow_kw = dict(arrowstyle="->", color="#64748b", lw=1.5)
for cx in [2.2, 7.0, 11.8]:
    ax.annotate("", xy=(7.0, 5.05), xytext=(cx, 5.65), arrowprops=arrow_kw)
for rx in [2.5, 7.0, 11.5]:
    ax.annotate("", xy=(rx, 3.35), xytext=(7.0, 3.95), arrowprops=arrow_kw)
for rx in [2.5, 7.0, 11.5]:
    for dx in [2.45, 7.0, 11.55]:
        ax.annotate("", xy=(dx, 1.5), xytext=(rx, 2.15), arrowprops=dict(arrowstyle="->", color="#334155", lw=1.0))

plt.tight_layout()
plt.savefig(ASSETS / "architecture_v21.png", dpi=160)
plt.close()
print("Charts and architecture diagram generated in", ASSETS)
