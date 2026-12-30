#!/usr/bin/env python3
"""Chart for benchmarks/compare_ddinter.py. Usage: python3 benchmarks/plot_compare_ddinter.py"""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
res = json.loads((ROOT / "benchmarks" / "compare_ddinter_results.json").read_text())
names = ["CHCS v2", "DDInter lookup"]
fig, ax = plt.subplots(figsize=(7.5, 4.2))
w = 0.36
b1 = ax.bar([-w / 2, 1 - w / 2], [res[n]["accuracy_pct"] for n in names], w, label="accuracy", color="#1565c0")
b2 = ax.bar([w / 2, 1 + w / 2], [res[n]["recall_pct"] for n in names], w, label="known interactions found (recall)", color="#90a4ae")
for bars in (b1, b2):
    for b in bars:
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{b.get_height():.1f}%", ha="center", va="bottom", fontsize=9)
ax.set_xticks([0, 1], names)
ax.set_ylabel("%")
ax.set_ylim(0, 110)
ax.set_title(f"Drug-drug interaction check on {res['pairs']} labelled drug pairs ({res['known_interactions']} known interactions)")
ax.legend(loc="upper left")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(ROOT / "assets" / "compare-ddinter.png", dpi=130)
print("wrote assets/compare-ddinter.png")
