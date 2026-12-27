from __future__ import annotations

from typing import Any, Dict, List, Tuple

# Curated high-severity clinical drug-drug interaction matrix
DRUG_INTERACTIONS: List[Tuple[str, str, str, str]] = [
    ("warfarin", "aspirin", "HIGH", "Increased major bleeding risk (GI/intracranial). Consider alternative analgesia or monitor INR closely."),
    ("warfarin", "ibuprofen", "HIGH", "NSAIDs potentiate anticoagulation and irritate gastric mucosa. Avoid concomitant use."),
    ("warfarin", "naproxen", "HIGH", "NSAIDs increase bleeding risk with warfarin."),
    ("sildenafil", "nitroglycerin", "CRITICAL", "Life-threatening severe hypotension risk. Strictly contraindicated."),
    ("sildenafil", "isosorbide", "CRITICAL", "Severe hypotension risk with organic nitrates."),
    ("metformin", "contrast", "HIGH", "Risk of lactic acidosis. Hold metformin 48h around iodinated contrast procedures."),
    ("amlodipine", "simvastatin", "MODERATE", "Amlodipine increases simvastatin exposure; cap simvastatin at 20mg/day."),
    ("azithromycin", "amiodarone", "HIGH", "Additive QT-interval prolongation and torsades de pointes risk."),
    ("omeprazole", "clopidogrel", "MODERATE", "Omeprazole reduces CYP2C19 activation of clopidogrel; consider pantoprazole."),
    ("ciprofloxacin", "ibuprofen", "MODERATE", "Increased risk of CNS stimulation / seizures with fluoroquinolone + NSAID."),
    ("paracetamol", "acetaminophen", "MODERATE", "Duplicate therapy risk; verify total daily dose does not exceed 4g/day."),
    ("insulin", "ciprofloxacin", "MODERATE", "Fluoroquinolones can trigger dysglycemia (hypo/hyperglycemia). Monitor blood glucose."),
]


def check_prescription_safety(
    patient_allergies: List[str],
    items: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    """Checks drug-allergy conflicts and drug-drug interactions before e-Rx signing."""
    warnings: List[Dict[str, str]] = []
    norm_allergies = [a.strip().lower() for a in patient_allergies if a.strip()]
    generic_names = [str(it.get("generic_name", "")).strip().lower() for it in items]

    # 1. Drug-Allergy checks
    allergy_aliases = {
        "penicillin": ["amoxicillin", "ampicillin", "flucloxacillin", "co-amoxiclav"],
        "nsaid": ["ibuprofen", "naproxen", "diclofenac", "aspirin", "ketorolac"],
        "sulfa": ["sulfamethoxazole", "cotrimoxazole"],
        "aspirin": ["aspirin"],
    }
    for drug in generic_names:
        for allergy in norm_allergies:
            matched = allergy in drug
            if not matched:
                for key, members in allergy_aliases.items():
                    if key in allergy and any(m in drug for m in members):
                        matched = True
                        break
            if matched:
                warnings.append(
                    {
                        "type": "ALLERGY_CONFLICT",
                        "severity": "CRITICAL",
                        "drugs": drug,
                        "message": f"Patient has documented allergy '{allergy}' conflicting with '{drug}'.",
                    }
                )

    # 2. Drug-Drug Interaction checks
    seen_pairs = set()
    for i in range(len(generic_names)):
        for j in range(i + 1, len(generic_names)):
            d1, d2 = generic_names[i], generic_names[j]
            for a, b, severity, message in DRUG_INTERACTIONS:
                if (a in d1 and b in d2) or (b in d1 and a in d2):
                    pair_key = tuple(sorted((d1, d2)))
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        warnings.append(
                            {
                                "type": "DRUG_INTERACTION",
                                "severity": severity,
                                "drugs": f"{d1} + {d2}",
                                "message": message,
                            }
                        )

    return warnings
