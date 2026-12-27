from __future__ import annotations

import hashlib
from typing import Any, Dict, Protocol

from app.core.config import get_settings


class OCRProvider(Protocol):
    name: str
    is_simulated: bool

    def extract(self, content: bytes, filename: str, document_type: str) -> Dict[str, Any]:
        ...


class SimulatedOCRProvider:
    """Deterministic demo OCR provider for local development and tests.

    All outputs are explicitly flagged with simulated=True so demo data is
    never mistaken for live OCR extraction.
    """

    name = "simulated-ocr-v2"
    is_simulated = True

    def extract(self, content: bytes, filename: str, document_type: str) -> Dict[str, Any]:
        lower = filename.lower()
        sha256_prefix = hashlib.sha256(content).hexdigest()[:16]
        base_meta = {
            "engine": self.name,
            "simulated": True,
            "mode": "simulated_demo",
            "warning": "Simulated OCR output for local evaluation. Configure a live OCR provider for clinical use.",
            "file_bytes": len(content),
            "file_sha256_prefix": sha256_prefix,
            "language_detected": "en+bn",
            "requires_human_verification": True,
        }

        if document_type == "lab_report" or "lab" in lower or "cbc" in lower:
            return {
                **base_meta,
                "confidence": 0.91,
                "document_type": "lab_report",
                "extracted_fields": {
                    "facility": "Popular Diagnostic Centre (Simulated Draft)",
                    "tests": [
                        {"name": "Hemoglobin (Hb)", "value": "13.2", "unit": "g/dL", "range": "13.0-17.0"},
                        {"name": "WBC Count", "value": "7.4", "unit": "x10^9/L", "range": "4.0-11.0"},
                        {"name": "Fasting Blood Glucose", "value": "6.1", "unit": "mmol/L", "range": "3.9-5.5"},
                    ],
                },
            }

        return {
            **base_meta,
            "confidence": 0.87,
            "document_type": "prescription",
            "extracted_fields": {
                "chief_complaint": "Fever & headache for 3 days (Simulated Draft)",
                "icd10_suggestion": "R50.9",
                "medications": [
                    {"generic_name": "Paracetamol", "strength": "500mg", "dosage": "1+1+1 after meal", "days": 5},
                    {"generic_name": "Omeprazole", "strength": "20mg", "dosage": "1+0+1 before meal", "days": 7},
                ],
            },
        }


def get_ocr_provider() -> OCRProvider:
    settings = get_settings()
    if settings.OCR_PROVIDER == "simulated":
        if not settings.is_local_dev_or_test:
            raise RuntimeError("Simulated OCR provider is disabled outside development/test environments")
        return SimulatedOCRProvider()
    raise RuntimeError(f"Unsupported OCR provider '{settings.OCR_PROVIDER}'. Configure a live provider adapter.")


def extract_document_structured(content: bytes, filename: str, document_type: str) -> Dict[str, Any]:
    provider = get_ocr_provider()
    return provider.extract(content, filename, document_type)
