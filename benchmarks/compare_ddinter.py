#!/usr/bin/env python3
"""CHCS v2 prescription interaction check vs a DDInter database lookup, on the same drug pairs.

benchmarks/drug_pairs.csv lists common drug pairs with a hand label (known_interaction yes/no)
based on standard interaction warnings. Each pair is written as a two-item prescription, with the
strength added to the name (e.g. "Warfarin 5mg") as it appears on a prescription.

DDInter (https://ddinter.scbdd.com) is an open drug-drug interaction database. The lookup flags a
pair when DDInter lists it as Major, Moderate or Minor. Download the eight CSV files
(saved as ddinter_A.csv ... ddinter_V.csv) from https://ddinter.scbdd.com/download/ into one folder.

Usage: python3 benchmarks/compare_ddinter.py --ddinter /path/to/ddinter_folder
"""
import argparse, csv, glob, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "v2" / "backend"))
from app.services.clinical_safety import check_prescription_safety  # noqa: E402

# Names used on prescriptions in Bangladesh that DDInter lists under another name.
SYNONYMS = {"aspirin": "acetylsalicylic acid", "paracetamol": "acetaminophen"}
STRENGTH = {"warfarin": "5mg", "aspirin": "75mg"}


def load_ddinter(folder):
    lev = {}
    for f in sorted(glob.glob(str(Path(folder) / "ddinter_*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            lev[frozenset((r["Drug_A"].lower(), r["Drug_B"].lower()))] = r["Level"]
    if not lev:
        sys.exit("no ddinter_*.csv files found in " + folder)
    return lev


def ddinter_flags(lev, a, b):
    a, b = SYNONYMS.get(a, a), SYNONYMS.get(b, b)
    return lev.get(frozenset((a, b))) in ("Major", "Moderate", "Minor")


def chcs_flags(a, b):
    items = [{"generic_name": f"{a.title()} {STRENGTH.get(a, '10mg')}"},
             {"generic_name": f"{b.title()} {STRENGTH.get(b, '20mg')}"}]
    return any(w["type"] == "DRUG_INTERACTION" for w in check_prescription_safety([], items))


def metrics(pred, truth):
    tp = sum(p and t for p, t in zip(pred, truth))
    fp = sum(p and not t for p, t in zip(pred, truth))
    fn = sum((not p) and t for p, t in zip(pred, truth))
    tn = sum((not p) and not t for p, t in zip(pred, truth))
    prec = tp / (tp + fp) if tp + fp else 0
    rec = tp / (tp + fn) if tp + fn else 0
    return {"true_positives": tp, "false_positives": fp, "missed": fn, "true_negatives": tn,
            "accuracy_pct": round(100 * (tp + tn) / len(truth), 1),
            "recall_pct": round(100 * rec, 1), "precision_pct": round(100 * prec, 1),
            "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ddinter", required=True)
    a = ap.parse_args()
    lev = load_ddinter(a.ddinter)
    rows = list(csv.DictReader(open(ROOT / "benchmarks" / "drug_pairs.csv", encoding="utf-8")))
    truth = [r["known_interaction"] == "yes" for r in rows]
    t0 = time.perf_counter(); chcs = [chcs_flags(r["drug_a"], r["drug_b"]) for r in rows]; t_chcs = time.perf_counter() - t0
    t0 = time.perf_counter(); ddi = [ddinter_flags(lev, r["drug_a"], r["drug_b"]) for r in rows]; t_ddi = time.perf_counter() - t0
    res = {"pairs": len(rows), "known_interactions": sum(truth),
           "CHCS v2": {**metrics(chcs, truth), "ms": round(t_chcs * 1000, 2)},
           "DDInter lookup": {**metrics(ddi, truth), "ms": round(t_ddi * 1000, 2)},
           "per_pair": [{"pair": f"{r['drug_a']} + {r['drug_b']}", "known": t, "chcs": c, "ddinter": d}
                        for r, t, c, d in zip(rows, truth, chcs, ddi)]}
    (ROOT / "benchmarks" / "compare_ddinter_results.json").write_text(json.dumps(res, indent=2))
    print(f"{len(rows)} drug pairs, {sum(truth)} with a known interaction")
    print(f"{'method':18}{'accuracy':>10}{'recall':>9}{'precision':>11}{'missed':>8}{'false alarms':>14}")
    for name in ("CHCS v2", "DDInter lookup"):
        v = res[name]
        print(f"{name:18}{str(v['accuracy_pct']) + '%':>10}{str(v['recall_pct']) + '%':>9}{str(v['precision_pct']) + '%':>11}{v['missed']:>8}{v['false_positives']:>14}")
    for p in res["per_pair"]:
        if p["chcs"] != p["known"] or p["ddinter"] != p["known"]:
            print(f"  {p['pair']:42} known={p['known']!s:5} CHCS={p['chcs']!s:5} DDInter={p['ddinter']}")


if __name__ == "__main__":
    main()
