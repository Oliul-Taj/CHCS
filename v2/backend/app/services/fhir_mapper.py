from __future__ import annotations

import json
from typing import Any, Dict, List

from app.models.entities import Encounter, LabOrder, Patient, Prescription


def capability_statement() -> Dict[str, Any]:
    return {
        "resourceType": "CapabilityStatement",
        "id": "chcs-v2-fhir-r4",
        "status": "active",
        "date": "2026-12-24",
        "publisher": "CHCS v2 Bangladesh Healthcare Network",
        "kind": "instance",
        "fhirVersion": "4.0.1",
        "format": ["json"],
        "rest": [
            {
                "mode": "server",
                "resource": [
                    {"type": "Patient", "interaction": [{"code": "read"}]},
                    {"type": "Encounter", "interaction": [{"code": "search-type"}]},
                    {"type": "MedicationRequest", "interaction": [{"code": "search-type"}]},
                    {"type": "Observation", "interaction": [{"code": "search-type"}]},
                    {"type": "DiagnosticReport", "interaction": [{"code": "search-type"}]},
                ],
            }
        ],
    }


def to_fhir_patient(p: Patient) -> Dict[str, Any]:
    return {
        "resourceType": "Patient",
        "id": p.id,
        "identifier": [
            {
                "system": "https://shr.dghs.gov.bd/uhid",
                "value": p.uhid,
            }
        ],
        "name": [{"use": "official", "text": p.full_name}],
        "gender": p.gender if p.gender in ("male", "female", "other") else "unknown",
        "birthDate": p.date_of_birth,
        "address": [{"district": p.district, "state": p.division, "country": "BD"}],
        "meta": {
            "profile": ["http://hl7.org/fhir/StructureDefinition/Patient"],
            "tag": [{"system": "https://chcs.bd/pdpa-2026", "code": "pii-encrypted-at-rest"}],
        },
    }


def to_fhir_encounter(e: Encounter, patient_uhid: str) -> Dict[str, Any]:
    return {
        "resourceType": "Encounter",
        "id": e.id,
        "status": "finished",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB", "display": "ambulatory"},
        "subject": {"reference": f"Patient/{e.patient_id}", "display": patient_uhid},
        "reasonCode": [{"text": e.chief_complaint}],
        "diagnosis": [
            {
                "condition": {
                    "display": e.diagnosis_summary or e.chief_complaint,
                },
                "rank": 1,
            }
        ]
        if (e.icd10_code or e.diagnosis_summary)
        else [],
        "period": {"start": e.created_at.isoformat() if e.created_at else None},
    }


def to_fhir_medication_requests(rx: Prescription) -> List[Dict[str, Any]]:
    results = []
    for item in rx.items:
        results.append(
            {
                "resourceType": "MedicationRequest",
                "id": item.id,
                "status": "completed" if rx.status == "dispensed" else "active",
                "intent": "order",
                "identifier": [{"system": "https://chcs.bd/rx", "value": rx.rx_number}],
                "medicationCodeableConcept": {
                    "coding": [
                        {
                            "system": "https://dgda.gov.bd/formulary",
                            "code": item.dgda_code or "UNMAPPED",
                            "display": f"{item.generic_name} {item.strength}".strip(),
                        }
                    ],
                    "text": f"{item.brand_name or item.generic_name} {item.strength}".strip(),
                },
                "subject": {"reference": f"Patient/{rx.patient_id}"},
                "dosageInstruction": [{"text": item.dosage_instruction}],
                "dispenseRequest": {
                    "quantity": {"value": item.quantity_prescribed, "unit": "unit"},
                    "expectedSupplyDuration": {"value": item.duration_days, "unit": "d"},
                },
                "authoredOn": rx.created_at.isoformat() if rx.created_at else None,
            }
        )
    return results


def to_fhir_observations(e: Encounter) -> List[Dict[str, Any]]:
    vitals = {}
    try:
        vitals = json.loads(e.vitals_json or "{}")
    except Exception:
        vitals = {}
    mapping = {
        "bp": ("85354-9", "Blood Pressure", "mmHg"),
        "heart_rate": ("8867-4", "Heart Rate", "beats/min"),
        "temp_c": ("8310-5", "Body Temperature", "Cel"),
        "spo2": ("2708-6", "Oxygen Saturation", "%"),
    }
    obs = []
    for key, val in vitals.items():
        if key in mapping and val not in (None, ""):
            code, display, unit = mapping[key]
            obs.append(
                {
                    "resourceType": "Observation",
                    "id": f"{e.id}-{key}",
                    "status": "final",
                    "code": {"coding": [{"system": "http://loinc.org", "code": code, "display": display}]},
                    "subject": {"reference": f"Patient/{e.patient_id}"},
                    "encounter": {"reference": f"Encounter/{e.id}"},
                    "valueString": f"{val} {unit}",
                }
            )
    return obs


def to_fhir_diagnostic_report(lab: LabOrder) -> Dict[str, Any]:
    return {
        "resourceType": "DiagnosticReport",
        "id": lab.id,
        "status": "final" if lab.status == "completed" else "registered",
        "code": {
            "coding": [{"system": "http://loinc.org", "code": lab.loinc_code or "0000-0", "display": lab.test_name}],
            "text": lab.test_name,
        },
        "subject": {"reference": f"Patient/{lab.patient_id}"},
        "encounter": {"reference": f"Encounter/{lab.encounter_id}"},
        "conclusion": f"{lab.result_value} {lab.result_unit}".strip() or "Pending laboratory result",
    }
