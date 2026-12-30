from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Tuple

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DDINTER_ASSET = DATA_DIR / "ddinter_compact.json.gz"
DGDA_CATALOG_ASSET = DATA_DIR / "dgda_catalog.json.gz"
RXNORM_MAP_ASSET = DATA_DIR / "rxnorm_inn_map.json"

# Baseline Bangladesh BAN <-> INN/DDInter synonym map (augmented at runtime by live NLM RxNorm map)
DRUG_SYNONYMS: Dict[str, str] = {
    "aspirin": "acetylsalicylic acid",
    "paracetamol": "acetaminophen",
    "lithium carbonate": "lithium",
    "salbutamol": "albuterol",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "frusemide": "furosemide",
    "lignocaine": "lidocaine",
    "pethidine": "meperidine",
    "glibenclamide": "glyburide",
    "co-amoxiclav": "amoxicillin",
}

ALLERGY_CLASS_MAP: Dict[str, List[str]] = {
    "penicillin": ["amoxicillin", "ampicillin", "penicillin", "piperacillin", "flucloxacillin", "cloxacillin"],
    "cephalosporin": ["ceftriaxone", "cefixime", "cefuroxime", "cephalexin", "ceftazidime"],
    "sulfa": ["sulfamethoxazole", "co-trimoxazole", "sulfasalazine", "celecoxib"],
    "nsaid": ["ibuprofen", "naproxen", "diclofenac", "ketorolac", "indomethacin", "meloxicam", "aspirin", "acetylsalicylic acid"],
    "aspirin": ["aspirin", "acetylsalicylic acid"],
    "macrolide": ["azithromycin", "clarithromycin", "erythromycin"],
    "fluoroquinolone": ["ciprofloxacin", "levofloxacin", "moxifloxacin"],
}

HIGH_ALERT_INTERACTIONS: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("acetylsalicylic acid", "warfarin"): ("Major", "High risk of major GI/intracranial bleeding."),
    ("acetylsalicylic acid", "ibuprofen"): ("Major", "NSAIDs blunt antiplatelet effect of aspirin and increase GI bleeding risk."),
    ("warfarin", "ibuprofen"): ("Major", "Concurrent NSAID + warfarin significantly increases bleeding risk."),
    ("warfarin", "naproxen"): ("Major", "Concurrent NSAID + warfarin significantly increases bleeding risk."),
    ("warfarin", "diclofenac"): ("Major", "Concurrent NSAID + warfarin significantly increases bleeding risk."),
    ("warfarin", "fluconazole"): ("Major", "CYP2C9 inhibition raises INR and severe bleeding risk."),
    ("warfarin", "metronidazole"): ("Major", "Inhibits warfarin metabolism, elevating INR and hemorrhage risk."),
    ("amiodarone", "warfarin"): ("Major", "Amiodarone inhibits warfarin clearance; reduce warfarin dose and monitor INR."),
    ("amiodarone", "digoxin"): ("Major", "Amiodarone doubles serum digoxin levels; high risk of digoxin toxicity/arrhythmia."),
    ("amiodarone", "azithromycin"): ("Major", "Additive QT-interval prolongation; risk of Torsades de Pointes."),
    ("nitroglycerin", "sildenafil"): ("Major", "Contraindicated: severe, potentially fatal hypotension."),
    ("isosorbide mononitrate", "sildenafil"): ("Major", "Contraindicated: severe, potentially fatal hypotension."),
    ("isosorbide dinitrate", "sildenafil"): ("Major", "Contraindicated: severe, potentially fatal hypotension."),
    ("fluoxetine", "tramadol"): ("Major", "High risk of serotonin syndrome and lowered seizure threshold."),
    ("fluoxetine", "phenelzine"): ("Major", "Contraindicated: life-threatening serotonin syndrome (SSRI + MAOI)."),
    ("linezolid", "sertraline"): ("Major", "Contraindicated: serotonin syndrome risk (reversible MAOI + SSRI)."),
    ("clarithromycin", "simvastatin"): ("Major", "CYP3A4 inhibition causes statin accumulation and rhabdomyolysis."),
    ("erythromycin", "simvastatin"): ("Major", "CYP3A4 inhibition causes statin accumulation and rhabdomyolysis."),
    ("diltiazem", "simvastatin"): ("Moderate", "CYP3A4 inhibition elevates simvastatin levels; cap dose or switch statin."),
    ("ibuprofen", "lithium"): ("Major", "NSAIDs reduce renal lithium clearance causing lithium toxicity."),
    ("ibuprofen", "methotrexate"): ("Major", "NSAIDs impair renal elimination of methotrexate causing severe toxicity."),
    ("ciprofloxacin", "theophylline"): ("Major", "CYP1A2 inhibition causes theophylline toxicity and seizures."),
    ("ciprofloxacin", "metformin"): ("Moderate", "Fluoroquinolones can cause severe dysglycemia (hypo/hyperglycemia) with metformin."),
    ("allopurinol", "azathioprine"): ("Major", "Xanthine oxidase inhibition causes severe myelosuppression."),
    ("amlodipine", "simvastatin"): ("Moderate", "Simvastatin exposure increases; limit simvastatin to 20 mg daily."),
    ("clopidogrel", "omeprazole"): ("Moderate", "CYP2C19 inhibition reduces antiplatelet activation of clopidogrel."),
    ("potassium chloride", "spironolactone"): ("Major", "Severe hyperkalemia risk; monitor serum potassium closely."),
    ("enalapril", "spironolactone"): ("Major", "Additive hyperkalemia risk."),
    ("losartan", "spironolactone"): ("Major", "Additive hyperkalemia risk."),
    ("ketoconazole", "simvastatin"): ("Major", "Contraindicated: severe rhabdomyolysis risk."),
}


@lru_cache(maxsize=1)
def load_ddinter_db() -> Dict[str, str]:
    if not DDINTER_ASSET.exists():
        return {}
    with gzip.open(DDINTER_ASSET, "rt", encoding="utf-8") as gz:
        return json.load(gz)


@lru_cache(maxsize=1)
def load_rxnorm_map() -> Dict[str, Dict[str, str]]:
    if not RXNORM_MAP_ASSET.exists():
        return {}
    return json.loads(RXNORM_MAP_ASSET.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_dgda_brand_index() -> Dict[str, List[str]]:
    if not DGDA_CATALOG_ASSET.exists():
        return {}
    with gzip.open(DGDA_CATALOG_ASSET, "rt", encoding="utf-8") as gz:
        data = json.load(gz)
    return data.get("brand_to_ingredients", {})


_STRENGTH_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|gm|ml|iu|%|units?)\b", re.IGNORECASE)
_TRAILING_NUM_RE = re.compile(r"\s+\d+(?:\.\d+)?(?:\s*(?:mg|mcg|g|ml|iu|%))?.*$", re.IGNORECASE)
_SALT_RE = re.compile(
    r"\s+(?:hydrochloride|hcl|sodium|potassium|calcium|maleate|besylate|besilate|mesylate|tartrate|fumarate|citrate|sulfate|sulphate|phosphate|acetate|succinate|monohydrate|dihydrate|trihydrate|carbonate|chloride|bp|usp|inn)$",
    re.IGNORECASE,
)


def _normalize_single_generic(term: str) -> str:
    s = _STRENGTH_RE.sub("", term or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    for _ in range(3):
        s2 = _SALT_RE.sub("", s).strip()
        if s2 == s:
            break
        s = s2
    if s in DRUG_SYNONYMS:
        return DRUG_SYNONYMS[s]
    rx = load_rxnorm_map().get(s)
    if rx and rx.get("rxnorm_name"):
        return rx["rxnorm_name"]
    return s


def resolve_prescription_item(item: Dict[str, Any]) -> Tuple[str, List[str]]:
    """Resolves a prescription item (brand name OR generic name, including combinations) to normalized INN ingredients."""
    brand_idx = load_dgda_brand_index()
    raw_generic = str(item.get("generic_name") or "").strip()
    raw_brand = str(item.get("brand_name") or "").strip()
    display = raw_brand or raw_generic

    # 1. Try brand-name resolution via official 41,738-medicine DGDA catalog
    for cand in [raw_brand, raw_generic]:
        if not cand:
            continue
        low = cand.strip().lower()
        base = _TRAILING_NUM_RE.sub("", low).strip()
        if low in brand_idx:
            return display, [_normalize_single_generic(x) for x in brand_idx[low]]
        if base in brand_idx:
            return display, [_normalize_single_generic(x) for x in brand_idx[base]]

    # 2. Fallback: parse generic name directly (supports multi-ingredient "A + B")
    src = raw_generic or raw_brand
    parts = [p.strip() for p in re.split(r"\s*\+\s*", src) if p.strip()]
    ings = [_normalize_single_generic(p) for p in parts if p]
    return display, [i for i in ings if i]


def normalize_drug_name(raw: str) -> str:
    _, ings = resolve_prescription_item({"generic_name": raw})
    return ings[0] if ings else _normalize_single_generic(raw)


def get_interaction_engine_stats() -> Dict[str, Any]:
    ddi = load_ddinter_db()
    brands = load_dgda_brand_index()
    rx = load_rxnorm_map()
    return {
        "dgda_brand_index_entries": len(brands),
        "rxnorm_normalized_generics": len(rx),
        "ddinter_pairs": len(ddi),
        "curated_high_alert_rules": len(HIGH_ALERT_INTERACTIONS),
        "allergy_classes": len(ALLERGY_CLASS_MAP),
        "ddinter_license": "CC BY-NC-SA 4.0 (Non-Commercial Only; commercial use requires alternative DDI source)",
        "source_attribution": "DGDA Bangladesh Official Allopathic Registry + NLM RxNorm + DDInter (CC BY-NC-SA 4.0) + CHCS High-Alert Rules",
    }


def check_prescription_safety(
    patient_allergies: List[str],
    items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Checks brand- or generic-name prescriptions for allergy conflicts + DDInter (130,422 pairs) + high-alert rules."""
    warnings: List[Dict[str, Any]] = []
    norm_allergies = [a.strip().lower() for a in (patient_allergies or []) if a and a.strip()]
    ddi_db = load_ddinter_db()

    # Flatten each prescription item to (display_name, normalized_ingredient)
    resolved: List[Tuple[str, str]] = []
    for item in items:
        display, ings = resolve_prescription_item(item)
        if not display or not ings:
            continue
        for norm in ings:
            resolved.append((display, norm))
            for allergy in norm_allergies:
                class_members = ALLERGY_CLASS_MAP.get(allergy, [allergy])
                if norm in class_members or any(m in norm for m in class_members):
                    warnings.append({
                        "type": "ALLERGY_CONFLICT",
                        "severity": "critical",
                        "drug": display,
                        "resolved_generic": norm,
                        "allergy": allergy,
                        "message": f"Allergy alert: {display} ({norm}) conflicts with documented {allergy} allergy.",
                    })

    seen_pairs = set()
    for i in range(len(resolved)):
        for j in range(i + 1, len(resolved)):
            raw_a, a = resolved[i]
            raw_b, b = resolved[j]
            if a == b:
                continue
            pair = (a, b) if a < b else (b, a)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)

            if pair in HIGH_ALERT_INTERACTIONS:
                lvl, msg = HIGH_ALERT_INTERACTIONS[pair]
                warnings.append({
                    "type": "DRUG_INTERACTION",
                    "severity": "critical" if lvl == "Major" else "moderate",
                    "level": lvl,
                    "source": "CHCS_HIGH_ALERT",
                    "drugs": [raw_a, raw_b],
                    "resolved_generics": [a, b],
                    "message": f"{lvl} interaction ({raw_a} [{a}] + {raw_b} [{b}]): {msg}",
                })
                continue

            key = f"{pair[0]}|{pair[1]}"
            ddi_level = ddi_db.get(key)
            if ddi_level in ("Major", "Moderate", "Minor"):
                warnings.append({
                    "type": "DRUG_INTERACTION",
                    "severity": "critical" if ddi_level == "Major" else ("moderate" if ddi_level == "Moderate" else "low"),
                    "level": ddi_level,
                    "source": "DDInter",
                    "drugs": [raw_a, raw_b],
                    "resolved_generics": [a, b],
                    "message": f"{ddi_level} DDInter interaction between {raw_a} ({a}) and {raw_b} ({b}).",
                })

    return warnings
