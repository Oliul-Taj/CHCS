#!/usr/bin/env python3
"""Build CHCS v2.1 Real Medicine Catalog from Official DGDA Bangladesh + NLM RxNorm + DDInter.

Sources (zero commercial scraping, zero invented records):
  1. Official DGDA Bangladesh Registered Allopathic Medicine List
     (http://180.211.137.202:9310/Allopathic/Medicine_Information_Ajax.php?action=export)
  2. US NLM RxNorm REST API (https://rxnav.nlm.nih.gov/REST/) for generic/INN normalization
  3. Open DDInter dataset (https://ddinter.scbdd.com) for drug-drug interaction coverage check
"""
from __future__ import annotations

import csv
import gzip
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path("/workspace/chcs-v21")
RAW_CSV = ROOT / "data" / "dgda" / "dgda_allopathic_raw.csv"
DDINTER_GZ = ROOT / "v2" / "backend" / "data" / "ddinter_compact.json.gz"
OUT_CATALOG_GZ = ROOT / "v2" / "backend" / "data" / "dgda_catalog.json.gz"
OUT_RXNORM_JSON = ROOT / "v2" / "backend" / "data" / "rxnorm_inn_map.json"
OUT_STATS_JSON = ROOT / "data" / "dgda" / "dgda_build_stats.json"

# Regex to split "Generic Name With Strength" into generic(s) and strength
STRENGTH_START_RE = re.compile(
    r"\s+(?=\d+(?:\.\d+)?\s*(?:mg|mcg|ug|µg|g|gm|kg|ml|l|mm|iu|u|%|w/v|v/v|w/w|mmol|meq|million|billion|unit|units|drop|drops|puff|actuation)\b)",
    re.IGNORECASE,
)
SALT_SUFFIXES = [
    " hydrochloride", " hcl", " sodium", " potassium", " calcium", " maleate",
    " besylate", " besilate", " mesylate", " mesilate", " tartrate", " fumarate",
    " citrate", " sulfate", " sulphate", " phosphate", " acetate", " succinate",
    " monohydrate", " dihydrate", " trihydrate", " anhydrous", " bp", " usp", " inn",
    " dipropionate", " propionate", " valerate", " furoate", " nitrate", " bromide",
    " chloride", " carbonate", " bicarbonate", " gluconate", " lactate", " stearate",
    " palmitate", " hemifumarate", " dihydrochloride", " sesquihydrate", " hemihydrate",
    " disodium", " trisodium", " tromethamine", " meglumine", " olamine", " esylate",
    " tosylate", " xinafoate", " axetil", " proxetil", " medoxomil", " cilexetil",
    " pivoxil", " alafenamide", " disoproxil",
]


def strip_salt(name: str) -> str:
    s = re.sub(r"\([^)]*\)", "", name).strip().lower()
    s = re.sub(r"\s+", " ", s)
    changed = True
    while changed:
        changed = False
        for suf in SALT_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf) + 2:
                s = s[: -len(suf)].strip()
                changed = True
    return s


def parse_generic_and_strength(raw: str) -> tuple[str, str, list[str]]:
    raw = (raw or "").strip()
    if not raw:
        return "", "", []
    m = STRENGTH_START_RE.search(raw)
    if m:
        gen_part = raw[: m.start()].strip(" ,;-")
        str_part = raw[m.start() :].strip()
    else:
        gen_part = raw
        str_part = ""
    # Split combination generics on "+" or "/"
    parts = [p.strip() for p in re.split(r"\s*\+\s*", gen_part) if p.strip()]
    ingredients = []
    for p in parts:
        base = strip_salt(p)
        if base and base not in ingredients:
            ingredients.append(base)
    return gen_part, str_part, ingredients


def query_rxnorm_inn(term: str) -> dict | None:
    """Queries public NLM RxNorm REST API to normalize a generic/BAN name to RxCUI + RxNorm ingredient name."""
    try:
        q = urllib.parse.quote(term)
        url = f"https://rxnav.nlm.nih.gov/REST/rxcui.json?name={q}&search=2"
        with urllib.request.urlopen(url, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        ids = data.get("idGroup", {}).get("rxnormId") or []
        if not ids:
            return None
        rxcui = ids[0]
        p_url = f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/properties.json"
        with urllib.request.urlopen(p_url, timeout=6) as resp:
            pdata = json.loads(resp.read().decode("utf-8"))
        props = pdata.get("properties") or {}
        if props.get("name"):
            return {"rxcui": rxcui, "rxnorm_name": props["name"].lower(), "tty": props.get("tty", "")}
    except Exception:
        return None
    return None


def main():
    t0 = time.perf_counter()
    # Load DDInter drug vocabulary
    with gzip.open(DDINTER_GZ, "rt", encoding="utf-8") as gz:
        ddi = json.load(gz)
    ddi_drugs = set()
    for k in ddi.keys():
        a, b = k.split("|", 1)
        ddi_drugs.add(a)
        ddi_drugs.add(b)
    print(f"DDInter vocabulary: {len(ddi_drugs)} unique drugs across {len(ddi)} pairs")

    # Parse all 41,794 official DGDA rows
    records = []
    ing_counter = Counter()
    companies = set()
    dar_seen = set()

    with open(RAW_CSV, encoding="utf-8", errors="replace") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            company = (row.get("Company") or "").strip()
            trade = (row.get("Trade Name") or "").strip()
            gen_raw = (row.get("Generic Name With Strength") or "").strip()
            form = (row.get("Dosage Form") or "").strip()
            dar = (row.get("DAR No") or "").strip()
            if not trade or not gen_raw:
                continue
            gen_part, str_part, ingredients = parse_generic_and_strength(gen_raw)
            if not dar or dar in dar_seen:
                dar = f"{dar}-{len(records)+1}" if dar else f"DGDA-ROW-{len(records)+1}"
            dar_seen.add(dar)
            companies.add(company)
            for ing in ingredients:
                ing_counter[ing] += 1
            records.append({
                "dar_no": dar,
                "brand_name": trade,
                "generic_name": gen_part,
                "strength": str_part[:60],
                "dosage_form": form[:60],
                "manufacturer": company[:120],
                "ingredients": ingredients,
                "unit_price_bdt": None,  # Not published in DGDA Allopathic export; never invented
            })

    print(f"Parsed {len(records)} official DGDA registered allopathic medicines across {len(companies)} manufacturers and {len(ing_counter)} unique base ingredients.")

    # Query NLM RxNorm for top 80 most common Bangladesh ingredients NOT already exact-matched in DDInter
    # (plus known BAN/INN pairs) to verify & map via live RxNorm REST API!
    rxnorm_map = {}
    candidates = [ing for ing, _ in ing_counter.most_common(400) if ing not in ddi_drugs][:80]
    # Also ensure key Bangladesh BAN terms are always verified through RxNorm
    for must in ["paracetamol", "aspirin", "salbutamol", "frusemide", "glibenclamide", "lignocaine",
                 "pethidine", "adrenaline", "noradrenaline", "amlodipine", "metformin", "warfarin",
                 "clarithromycin", "simvastatin", "omeprazole", "azithromycin", "ciprofloxacin",
                 "metronidazole", "fluconazole", "ibuprofen", "diclofenac", "lithium", "methotrexate",
                 "theophylline", "allopurinol", "azathioprine", "diltiazem", "amiodarone", "digoxin",
                 "tramadol", "fluoxetine", "sertraline", "linezolid", "sildenafil", "nitroglycerin",
                 "isosorbide mononitrate", "spironolactone", "losartan", "enalapril", "clopidogrel",
                 "atorvastatin", "rosuvastatin", "cefixime", "ceftriaxone", "amoxicillin", "levofloxacin",
                 "montelukast", "domperidone", "pantoprazole", "esomeprazole", "rabeprazole", "fexofenadine"]:
        if must not in candidates:
            candidates.append(must)

    print(f"Querying official NLM RxNorm REST API for {len(candidates)} Bangladesh generics...")
    rxnorm_hits = 0
    for term in candidates:
        res = query_rxnorm_inn(term)
        if res:
            rxnorm_map[term] = res
            rxnorm_hits += 1

    print(f"RxNorm normalized {rxnorm_hits}/{len(candidates)} generics via live NLM API.")
    OUT_RXNORM_JSON.write_text(json.dumps(rxnorm_map, indent=2), encoding="utf-8")

    # Apply RxNorm INN normalization to each record's ingredients and build brand -> ingredients index
    brand_to_ingredients: dict[str, list[str]] = {}
    matched_ddi_records = 0
    for rec in records:
        norm_ings = []
        for ing in rec["ingredients"]:
            rx = rxnorm_map.get(ing)
            if rx and rx["rxnorm_name"] in ddi_drugs:
                n = rx["rxnorm_name"]
            elif ing in ddi_drugs:
                n = ing
            elif rx:
                n = rx["rxnorm_name"]
            else:
                n = ing
            if n not in norm_ings:
                norm_ings.append(n)
        rec["normalized_ingredients"] = norm_ings
        if any(n in ddi_drugs for n in norm_ings):
            matched_ddi_records += 1

        # Index brand name (full lowercase + base name without trailing strength numbers)
        b_full = rec["brand_name"].strip().lower()
        b_base = re.sub(r"\s+\d+(?:\.\d+)?(?:\s*(?:mg|mcg|g|ml|iu|%))?.*$", "", b_full, flags=re.I).strip()
        if b_full and b_full not in brand_to_ingredients:
            brand_to_ingredients[b_full] = norm_ings
        if b_base and len(b_base) >= 3 and b_base not in brand_to_ingredients:
            brand_to_ingredients[b_base] = norm_ings

    payload = {
        "source": "Directorate General of Drug Administration (DGDA), Government of Bangladesh",
        "source_url": "http://180.211.137.202:9310/Allopathic/Medicine_Information_Ajax.php?action=export",
        "fetched_date": "2026-12-30",
        "record_count": len(records),
        "brand_index_count": len(brand_to_ingredients),
        "ddinter_mapped_records": matched_ddi_records,
        "brand_to_ingredients": brand_to_ingredients,
        "records": records,
    }
    with gzip.open(OUT_CATALOG_GZ, "wt", encoding="utf-8") as gz:
        json.dump(payload, gz, separators=(",", ":"))

    stats = {
        "total_dgda_records": len(records),
        "unique_manufacturers": len(companies),
        "unique_base_ingredients": len(ing_counter),
        "rxnorm_verified_generics": rxnorm_hits,
        "brand_index_entries": len(brand_to_ingredients),
        "records_mapped_to_ddinter": matched_ddi_records,
        "ddinter_mapping_pct": round(100.0 * matched_ddi_records / len(records), 2),
        "catalog_gz_kb": round(OUT_CATALOG_GZ.stat().st_size / 1024.0, 1),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
    OUT_STATS_JSON.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("=== DGDA + RXNORM BUILD STATS ===")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
