"""Reproducible benchmark for CHCS v2 prescription safety checking."""
import json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "v2" / "backend"))
from app.services.clinical_safety import check_prescription_safety

NS = [100, 500, 1000, 2500, 5000]
ALLERGIES = ["Penicillin", "Sulfa"]
RX_ITEMS = [
    {"generic_name": "Amoxicillin 500mg"},
    {"generic_name": "Warfarin 5mg"},
    {"generic_name": "Aspirin 75mg"},
    {"generic_name": "Omeprazole 20mg"},
    {"generic_name": "Clopidogrel 75mg"},
]

def run():
    for _ in range(500):
        check_prescription_safety(ALLERGIES, RX_ITEMS)
    rows = []
    for n in NS:
        t0 = time.perf_counter()
        for _ in range(n):
            check_prescription_safety(ALLERGIES, RX_ITEMS)
        ms = (time.perf_counter() - t0) * 1000.0
        rows.append({"n": n, "ms": round(ms, 2), "rate_per_s": round(n / (ms / 1000.0), 1)})
    print(json.dumps(rows, indent=2))

if __name__ == "__main__":
    run()
