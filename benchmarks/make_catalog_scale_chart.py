from pathlib import Path
#!/usr/bin/env python3
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]

plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold"})
fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2), dpi=160)
fig.patch.set_facecolor("#ffffff")

# Panel A: 100-Medicine Polite Arogga Comparison Benchmark
ax = axes[0]
fields = ["Brand\nName", "Dosage\nForm", "Manufac-\nturer", "Generic\nName", "Strength", "Catalog\nCoverage", "Retail Price\n(DGDA=null)"]
pct_matched = [100.0, 97.6, 97.6, 96.4, 79.5, 83.0, 0.0]
colors = ["#0f766e", "#0f766e", "#0f766e", "#0f766e", "#0284c7", "#2563eb", "#94a3b8"]
bars = ax.barh(fields[::-1], pct_matched[::-1], color=colors[::-1], height=0.62)
ax.set_xlim(0, 118)
ax.set_xlabel("Match / Coverage (%)")
ax.set_title("A. 100-Medicine Arogga Benchmark\n(Of 83 Matched; Coverage = 83/100)")
ax.grid(axis="x", linestyle="--", alpha=0.35)
for b, v in zip(bars, pct_matched[::-1]):
    ax.text(v + 1.8, b.get_y() + b.get_height()/2, f"{v:.1f}%", va="center", fontsize=9, fontweight="bold")

# Panel B: 220-Pair Held-Out Bangladeshi Brand-Name Safety Benchmark
ax = axes[1]
metrics = ["Accuracy", "Recall\n(Caught)", "Precision", "F1 Score"]
v20 = [50.0, 0.0, 0.0, 0.0]
v21 = [80.5, 60.9, 100.0, 75.7]
x = np.arange(len(metrics))
w = 0.35
b1 = ax.bar(x - w/2, v20, w, label="CHCS v2.0 (Baseline)", color="#cbd5e1", edgecolor="#64748b")
b2 = ax.bar(x + w/2, v21, w, label="CHCS v2.1.0 (DGDA+RxNorm+DDInter)", color="#0f766e")
ax.set_xticks(x)
ax.set_xticklabels(metrics)
ax.set_ylim(0, 118)
ax.set_ylabel("Score (%)")
ax.set_title("B. 220-Pair Held-Out Brand Safety\n(Zero Overlap With Curated Rules)")
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.legend(loc="upper left", fontsize=8.5, frameon=True)
for bars_grp in (b1, b2):
    for b in bars_grp:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width()/2, h + 2.0, f"{h:.1f}%", ha="center", fontsize=8.5, fontweight="bold")

# Panel C: Measured wrk Throughput (1 Replica vs 3 Replicas behind Nginx on 8-core VM)
ax = axes[2]
eps = ["/healthz\n(Stateless)", "Analytics Overview\n(JWT + Redis)", "DGDA 41.7k Search\n(Postgres pg_trgm)"]
r1 = [2746.86, 461.59, 80.76]
r3 = [7679.73, 1069.95, 78.87]
x = np.arange(len(eps))
b1 = ax.bar(x - w/2, r1, w, label="1 Replica (Direct)", color="#60a5fa")
b2 = ax.bar(x + w/2, r3, w, label="3 Replicas (Nginx least_conn)", color="#1d4ed8")
ax.set_yscale("log")
ax.set_ylim(20, 22000)
ax.set_xticks(x)
ax.set_xticklabels(eps, fontsize=9)
ax.set_ylabel("Requests / sec (log scale)")
ax.set_title("C. Measured wrk Load Test (8-Core VM)\n(1M req/s Projected, Not Tested on VM)")
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.legend(loc="upper right", fontsize=8.5, frameon=True)
for bars_grp in (b1, b2):
    for b in bars_grp:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width()/2, h * 1.15, f"{h:,.0f}", ha="center", fontsize=8.5, fontweight="bold")

fig.suptitle("CHCS v2.1.0 — Official DGDA Catalog (41,738 Medicines), Held-Out Brand Safety & Measured wrk Scaling", fontsize=12.5, fontweight="bold", y=0.99)
plt.tight_layout(rect=[0, 0, 1, 0.94])
out = str(REPO_ROOT / "report_assets" / "chart_catalog_and_scale.png")
plt.savefig(out, dpi=160)
print("Saved:", out)
