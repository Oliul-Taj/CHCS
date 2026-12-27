from __future__ import annotations

from typing import Tuple


def compute_hospital_grade(
    *,
    avg_wait_minutes: float,
    infection_control_score: float,
    prescription_completeness_pct: float,
    pdpa_consent_coverage_pct: float,
    license_valid: bool,
) -> Tuple[float, str]:
    """Objective, verifiable operational quality scoring formula (no random numbers).

    Weights:
    - Infection Control: 30%
    - Prescription Completeness: 25%
    - PDPA 2026 Consent Coverage: 20%
    - Wait Time SLA (<=15 min = 100, >=90 min = 0): 15%
    - Active DGHS/Facility License: 10%
    """
    wait_score = max(0.0, min(100.0, 100.0 - ((avg_wait_minutes - 15.0) / 75.0) * 100.0))
    license_score = 100.0 if license_valid else 0.0

    composite = (
        0.30 * max(0.0, min(100.0, infection_control_score))
        + 0.25 * max(0.0, min(100.0, prescription_completeness_pct))
        + 0.20 * max(0.0, min(100.0, pdpa_consent_coverage_pct))
        + 0.15 * wait_score
        + 0.10 * license_score
    )
    composite = round(composite, 2)

    if not license_valid:
        grade = "D"
    elif composite >= 90:
        grade = "A+"
    elif composite >= 80:
        grade = "A"
    elif composite >= 68:
        grade = "B"
    elif composite >= 55:
        grade = "C"
    else:
        grade = "D"

    return composite, grade
