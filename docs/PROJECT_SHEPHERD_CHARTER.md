# Project Charter: Centralized Health Care System (CHCS) Bangladesh

## Executive Summary
**Project Name**: Centralized Health Care System (CHCS) Bangladesh  
**Lead Coordinator**: Project Shepherd Agent & Software Architect  
**Version**: 2.0 (Redesigned & Path Optimized)  
**Status**: ACTIVE & OPERATIONAL  

---

## 1. Problem Statement & Mission
Bangladesh's healthcare delivery across public, private, and rural sectors suffers from fragmented patient record siloes, high redundant out-of-pocket diagnostic costs (over 25% waste), and delayed epidemiological disease outbreak tracking. 

The CHCS platform establishes a national digital backbone providing:
- Universal Health Identity (UHID) resolved prefix-independently from National IDs (NID), Birth Certificates (BC), and Passports.
- Longitudinal medical record history accessible nationwide across hospitals and clinics.
- Zero-Knowledge Role-Based Access Control (RBAC) siloing for pharmacies (exposing medication item & dosage only, protecting diagnosis and clinical history privacy).
- Real-time Leaflet GIS epidemic density map tracking outbreak clusters across 64 districts.
- Hospital Performance & Grading Matrix (A+, A, B, N, Z rating tiers).

---

## 2. Project Architecture & Pathway Optimization

```
+-----------------------------------------------------------------------------------+
|                            SYSTEM PATHWAY ARCHITECTURE                            |
+-----------------------------------------------------------------------------------+
| [BASE_DIR Root] -> /home/oliul-taj/Downloads/CHCS                                 |
|                                                                                   |
|  [Entrypoint: app.py] <---> [Database: chcs.db] <---> [Data: bangladesh.geojson]   |
|          |                                                                        |
|          +---> GET  /                    -> landing.html                          |
|          +---> GET  /patient             -> patient.html (EHR, AI Nurse, OCR)     |
|          +---> GET  /hospital            -> hospital.html (Enrollment, OPD Ticket)|
|          +---> GET  /doctor              -> doctor.html (Encounter, Prescription) |
|          +---> GET  /pharmacy            -> pharmacy.html (RBAC POS Terminal)     |
|          +---> GET  /ministry            -> ministry.html (Leaflet GIS, Grading)  |
|          +---> API  /api/stats           -> System Statistics & Epidemic Summary  |
|          +---> API  /api/nid_verify      -> Identity Resolver Engine              |
|          +---> API  /api/register_patient-> Patient Enrollment (Minor Parent NID) |
|          +---> API  /api/search_patient  -> Complete Clinical Profile & History   |
|          +---> API  /api/pharmacy_prescriptions -> RBAC Siloed Prescription Data  |
|          +---> API  /api/outbreaks_geo   -> Live GIS Map Outbreak Coordinates     |
|          +---> API  /api/hospital_grade  -> Dynamic Performance Rating            |
+-----------------------------------------------------------------------------------+
```

---

## 3. Work Breakdown Structure & Deliverables

| Deliverable | Pathway Location | Status | Quality Verification |
|---|---|---|---|
| **Main Application Core** | `app.py` | ✅ Operational | Base directory path safety, SQLite transaction isolation, CORS enabled |
| **Local Setup Script** | `setup.sh` | ✅ Executable | Automatic venv management, browser tab orchestration, memory cleanup trap |
| **Bangladesh GeoJSON Data** | `data/bangladesh.geojson` | ✅ Verified | 64 District Polygons rendered via Leaflet.js |
| **Portal Web Templates** | `templates/*.html` (6 files) | ✅ Verified | Day/Night mode theme toggle (`data-theme`), responsive layout |
| **Identity Resolver Engine** | `app.py:resolve_identity` | ✅ Tested | Handles `1988102938475`, `NID-1988102938475`, `nid 1988...`, `EB-007` |
| **Pharmacy RBAC Endpoint** | `app.py:api_pharmacy_prescriptions` | ✅ Audited | Restricts clinical history, returns drug items & dosage only |
| **Dataset Schemas** | `data/registries/` | ✅ Complete | CSV files for NIDs, BCs, Passports, Doctors, Hospitals, Dispensaries |

---

## 4. Risk Mitigation & Quality Gates

1. **Path Safety & Portability**: All database and static asset references use `BASE_DIR = os.path.dirname(os.path.abspath(__file__))` to prevent environment path errors.
2. **Memory & Resource Optimization**: `setup.sh` utilizes shell `trap cleanup SIGINT SIGTERM EXIT` to automatically terminate background processes and delete virtual environment artifacts on terminal exit.
3. **Data Privacy**: RBAC siloing strictly separates clinical diagnostic charts from pharmacy dispensing queries.

---
*Signed by Project Shepherd & Software Architect*
