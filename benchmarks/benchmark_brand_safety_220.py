#!/usr/bin/env python3
"""Held-out 220-pair Bangladeshi Brand-Name Prescription Safety Benchmark.

Uses ONLY real DGDA-registered Bangladeshi brand names from dgda_catalog.json.gz.
Explicitly excludes pairs in CHCS's 30 curated high-alert rules to avoid overfitting
and gives an honest accuracy/recall/precision/F1 measurement on brand-name prescriptions.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import random
import sys
import time
from pathlib import Path

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]

V21 = REPO_ROOT
BASE = Path(os.environ.get("CHCS_BASELINE_DIR", REPO_ROOT.parent / "chcs-baseline"))
CAT_GZ = V21 / "v2" / "backend" / "data" / "dgda_catalog.json.gz"
OUT_CSV = V21 / "benchmarks" / "brand_drug_pairs_220.csv"
OUT_JSON = V21 / "benchmarks" / "brand_safety_220_results.json"

# Import v2.1 engine
sys.path.insert(0, str(V21 / "v2" / "backend"))
from app.services.clinical_safety import (  # noqa: E402
    HIGH_ALERT_INTERACTIONS,
    check_prescription_safety as v21_check,
    load_ddinter_db,
)

# Import v2.0 baseline engine dynamically
import importlib.util  # noqa: E402


spec = importlib.util.spec_from_file_location(
    "v20_safety", BASE / "v2" / "backend" / "app" / "services" / "clinical_safety.py"
)
v20_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v20_mod)
v20_check = v20_mod.check_prescription_safety

RNG = random.Random(2026)

# Standard pharmacology reference interaction pairs (BNF / FDA clinical labels)
# HELD OUT from CHCS's 30 curated HIGH_ALERT_INTERACTIONS!
HELD_OUT_KNOWN_INTERACTIONS = [
    # Anticoagulants / Antiplatelets + NSAIDs / SSRIs / Antibiotics / PPIs
    ("warfarin", "ciprofloxacin"), ("warfarin", "azithromycin"), ("warfarin", "clarithromycin"),
    ("warfarin", "erythromycin"), ("warfarin", "omeprazole"), ("warfarin", "esomeprazole"),
    ("warfarin", "fluoxetine"), ("warfarin", "sertraline"), ("warfarin", "paracetamol"),
    ("warfarin", "atorvastatin"), ("warfarin", "simvastatin"), ("warfarin", "rosuvastatin"),
    ("warfarin", "rifampicin"), ("warfarin", "carbamazepine"), ("warfarin", "phenytoin"),
    ("warfarin", "celecoxib"), ("warfarin", "meloxicam"), ("warfarin", "ketorolac"),
    ("clopidogrel", "esomeprazole"), ("clopidogrel", "fluoxetine"), ("clopidogrel", "naproxen"),
    ("clopidogrel", "diclofenac"), ("clopidogrel", "ibuprofen"), ("clopidogrel", "warfarin"),
    ("rivaroxaban", "ketoconazole"), ("rivaroxaban", "clarithromycin"), ("rivaroxaban", "carbamazepine"),
    ("rivaroxaban", "ibuprofen"), ("rivaroxaban", "naproxen"), ("rivaroxaban", "aspirin"),
    # Cardiovascular / Antihypertensives / Digoxin / Beta-blockers / CCBs
    ("digoxin", "verapamil"), ("digoxin", "diltiazem"), ("digoxin", "clarithromycin"),
    ("digoxin", "azithromycin"), ("digoxin", "erythromycin"), ("digoxin", "furosemide"),
    ("digoxin", "hydrochlorothiazide"), ("digoxin", "spironolactone"), ("digoxin", "itraconazole"),
    ("verapamil", "atenolol"), ("verapamil", "metoprolol"), ("verapamil", "propranolol"),
    ("verapamil", "bisoprolol"), ("verapamil", "simvastatin"), ("verapamil", "atorvastatin"),
    ("diltiazem", "metoprolol"), ("diltiazem", "atenolol"), ("diltiazem", "propranolol"),
    ("diltiazem", "atorvastatin"), ("diltiazem", "carbamazepine"),
    ("enalapril", "ibuprofen"), ("enalapril", "diclofenac"), ("enalapril", "naproxen"),
    ("ramipril", "ibuprofen"), ("ramipril", "diclofenac"), ("ramipril", "spironolactone"),
    ("ramipril", "potassium chloride"), ("losartan", "ibuprofen"), ("losartan", "diclofenac"),
    ("losartan", "naproxen"), ("valsartan", "ibuprofen"), ("valsartan", "spironolactone"),
    ("furosemide", "gentamicin"), ("furosemide", "ibuprofen"), ("furosemide", "diclofenac"),
    ("furosemide", "lithium"), ("hydrochlorothiazide", "lithium"),
    # Statins + CYP3A4 inhibitors / fibrates / colchicine
    ("atorvastatin", "clarithromycin"), ("atorvastatin", "itraconazole"), ("atorvastatin", "fluconazole"),
    ("atorvastatin", "gemfibrozil"), ("atorvastatin", "colchicine"), ("atorvastatin", "rifampicin"),
    ("simvastatin", "itraconazole"), ("simvastatin", "fluconazole"), ("simvastatin", "gemfibrozil"),
    ("simvastatin", "colchicine"), ("rosuvastatin", "gemfibrozil"), ("rosuvastatin", "cyclosporine"),
    # CNS / Anticonvulsants / Benzodiazepines / Opioids / Antidepressants
    ("carbamazepine", "clarithromycin"), ("carbamazepine", "erythromycin"), ("carbamazepine", "fluconazole"),
    ("carbamazepine", "valproic acid"), ("carbamazepine", "alprazolam"), ("carbamazepine", "diazepam"),
    ("phenytoin", "fluconazole"), ("phenytoin", "omeprazole"), ("phenytoin", "ciprofloxacin"),
    ("phenytoin", "valproic acid"), ("phenytoin", "rifampicin"),
    ("alprazolam", "ketoconazole"), ("alprazolam", "itraconazole"), ("alprazolam", "clarithromycin"),
    ("midazolam", "clarithromycin"), ("midazolam", "fluconazole"), ("diazepam", "omeprazole"),
    ("fluoxetine", "ibuprofen"), ("fluoxetine", "naproxen"), ("fluoxetine", "diclofenac"),
    ("sertraline", "ibuprofen"), ("sertraline", "tramadol"), ("sertraline", "aspirin"),
    ("escitalopram", "tramadol"), ("escitalopram", "omeprazole"), ("amitriptyline", "tramadol"),
    # Antimicrobials / TB / Antifungals / Antidiabetics / Immunosuppressants
    ("rifampicin", "fluconazole"), ("rifampicin", "itraconazole"), ("rifampicin", "amlodipine"),
    ("rifampicin", "nifedipine"), ("rifampicin", "metoprolol"), ("rifampicin", "prednisolone"),
    ("isoniazid", "phenytoin"), ("isoniazid", "carbamazepine"), ("isoniazid", "paracetamol"),
    ("ciprofloxacin", "tizanidine"), ("ciprofloxacin", "prednisolone"), ("ciprofloxacin", "ibuprofen"),
    ("levofloxacin", "prednisolone"), ("levofloxacin", "amiodarone"), ("moxifloxacin", "amiodarone"),
    ("metronidazole", "lithium"), ("fluconazole", "glibenclamide"), ("fluconazole", "glimepiride"),
    ("clarithromycin", "colchicine"), ("clarithromycin", "domperidone"), ("ketoconazole", "domperidone"),
    ("methotrexate", "naproxen"), ("methotrexate", "diclofenac"), ("methotrexate", "aspirin"),
    ("methotrexate", "omeprazole"), ("methotrexate", "amoxicillin"),
]

# Known clinically safe / non-interacting common Bangladeshi co-prescriptions (verified against DDInter = no interaction)
SAFE_DRUG_POOL = [
    "paracetamol", "amoxicillin", "cefixime", "cetirizine", "fexofenadine", "montelukast",
    "salbutamol", "omeprazole", "pantoprazole", "metformin", "amlodipine", "losartan",
    "atorvastatin", "azithromycin", "metronidazole", "albendazole", "ranitidine",
    "loratadine", "levocetirizine", "folic acid", "zinc sulfate", "ascorbic acid",
    "domperidone", "ondansetron", "cefuroxime", "cephalexin", "flucloxacillin",
]


def main():
    with gzip.open(CAT_GZ, "rt", encoding="utf-8") as gz:
        cat = json.load(gz)
    ddi = load_ddinter_db()

    # Map normalized single-ingredient generic -> list of real DGDA Bangladeshi brand names
    gen_to_brands: dict[str, list[str]] = {}
    for rec in cat["records"]:
        ings = rec.get("normalized_ingredients") or []
        if len(ings) != 1:
            continue
        g = ings[0]
        # Also index by original base ingredient name
        b = rec["brand_name"].strip()
        if len(b) >= 3 and not b.lower().startswith(g[:6]):  # prefer distinct trade names, not just generic names!
            gen_to_brands.setdefault(g, []).append(b)
        for orig in rec.get("ingredients") or []:
            if len(b) >= 3 and not b.lower().startswith(orig[:6]):
                gen_to_brands.setdefault(orig, []).append(b)

    # Deduplicate brand lists
    for k in gen_to_brands:
        gen_to_brands[k] = sorted(set(gen_to_brands[k]))

    # Build 110 held-out POSITIVE brand-name pairs (excluding all 30 HIGH_ALERT_INTERACTIONS!)
    pos_rows = []
    used_gen_pairs = set()
    for a, b in HELD_OUT_KNOWN_INTERACTIONS:
        pair = (a, b) if a < b else (b, a)
        if pair in HIGH_ALERT_INTERACTIONS or pair in used_gen_pairs:
            continue
        ba_list = gen_to_brands.get(a) or []
        bb_list = gen_to_brands.get(b) or []
        if not ba_list or not bb_list:
            continue
        used_gen_pairs.add(pair)
        pos_rows.append({
            "brand_a": RNG.choice(ba_list),
            "generic_a": a,
            "brand_b": RNG.choice(bb_list),
            "generic_b": b,
            "known_interaction": "yes",
        })
        if len(pos_rows) >= 110:
            break

    # Build 110 NEGATIVE (safe) brand-name pairs (verified no interaction in DDInter or high-alert)
    neg_rows = []
    avail_safe = [g for g in SAFE_DRUG_POOL if gen_to_brands.get(g)]
    all_safe_pairs = []
    for i in range(len(avail_safe)):
        for j in range(i + 1, len(avail_safe)):
            a, b = avail_safe[i], avail_safe[j]
            pair = (a, b) if a < b else (b, a)
            # Check normalized synonym names too
            na = "acetaminophen" if a == "paracetamol" else ("albuterol" if a == "salbutamol" else a)
            nb = "acetaminophen" if b == "paracetamol" else ("albuterol" if b == "salbutamol" else b)
            npair = (na, nb) if na < nb else (nb, na)
            if pair in HIGH_ALERT_INTERACTIONS or npair in HIGH_ALERT_INTERACTIONS:
                continue
            if f"{pair[0]}|{pair[1]}" in ddi or f"{npair[0]}|{npair[1]}" in ddi:
                continue
            all_safe_pairs.append((a, b))

    RNG.shuffle(all_safe_pairs)
    for a, b in all_safe_pairs[:110]:
        neg_rows.append({
            "brand_a": RNG.choice(gen_to_brands[a]),
            "generic_a": a,
            "brand_b": RNG.choice(gen_to_brands[b]),
            "generic_b": b,
            "known_interaction": "no",
        })

    dataset = pos_rows + neg_rows
    RNG.shuffle(dataset)

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["brand_a", "generic_a", "brand_b", "generic_b", "known_interaction"])
        w.writeheader()
        w.writerows(dataset)

    # Evaluate BOTH v2.0 (baseline) and v2.1.0 (DGDA brand->generic + RxNorm + DDInter) using ONLY brand_name!
    truth = [r["known_interaction"] == "yes" for r in dataset]
    pred_v20 = []
    pred_v21 = []

    t0 = time.perf_counter()
    for r in dataset:
        items = [{"brand_name": r["brand_a"], "generic_name": r["brand_a"]},
                 {"brand_name": r["brand_b"], "generic_name": r["brand_b"]}]
        pred_v20.append(any(w["type"] == "DRUG_INTERACTION" for w in v20_check([], items)))
    t_v20 = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    for r in dataset:
        items = [{"brand_name": r["brand_a"]}, {"brand_name": r["brand_b"]}]
        pred_v21.append(any(w["type"] == "DRUG_INTERACTION" for w in v21_check([], items)))
    t_v21 = (time.perf_counter() - t1) * 1000.0

    def score(pred):
        tp = sum(p and t for p, t in zip(pred, truth))
        fp = sum(p and not t for p, t in zip(pred, truth))
        fn = sum((not p) and t for p, t in zip(pred, truth))
        tn = sum((not p) and not t for p, t in zip(pred, truth))
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        return {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy_pct": round(100.0 * (tp + tn) / len(truth), 1),
            "recall_pct": round(100.0 * rec, 1),
            "precision_pct": round(100.0 * prec, 1),
            "f1_pct": round(100.0 * f1, 1),
        }

    out = {
        "total_brand_pairs": len(dataset),
        "positive_known_interactions": len(pos_rows),
        "negative_safe_pairs": len(neg_rows),
        "held_out_from_curated_rules": True,
        "sample_pairs": dataset[:6],
        "chcs_v20_baseline_brand_check": {**score(pred_v20), "elapsed_ms": round(t_v20, 2)},
        "chcs_v21_dgda_brand_check": {**score(pred_v21), "elapsed_ms": round(t_v21, 2)},
    }
    OUT_JSON.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("=== 220 HELD-OUT DGDA BRAND-NAME PRESCRIPTION BENCHMARK ===")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
