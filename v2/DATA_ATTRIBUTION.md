# Data Attribution & Licences (CHCS v2.1.0)

*Last verified: 30 Dec 2026 (Asia/Dhaka, UTC+6)*

| Dataset | Official Source | Fetch Date | Records | Licence & Commercial Use Notes |
|---|---|---|---:|---|
| **DGDA Bangladesh Allopathic Medicine Registry** | Directorate General of Drug Administration (DGDA), Government of Bangladesh — `http://180.211.137.202:9310/Allopathic/Medicine_Information_Ajax.php?action=export` (linked from `https://dgdagov.info/`) | 2026-12-30 | 41,738 registered products (346 manufacturers, 1,787 base ingredients) | Public Bangladesh government regulatory registry. Published for public medicine verification. Prices (MRP) are not included in this export and are stored as `null` (never invented). |
| **NLM RxNorm** | U.S. National Library of Medicine REST API — `https://rxnav.nlm.nih.gov/REST/` | 2026-12-30 | 115 normalized Bangladesh BAN/INN generic mappings | Public U.S. Government / NLM RxNorm API (open for public/commercial normalization; UMLS Metathesaurus licence applies only if redistributing proprietary vocabularies like SNOMED/FDB, which CHCS does not). |
| **DDInter** | Xiong G, Yang Z, Yi J, et al. *DDInter: an online drug-drug interaction database.* Nucleic Acids Research, 2022; 50(D1):D1200-D1207. `https://ddinter.scbdd.com/terms/` | 2026-12-30 | 130,422 unique drug-drug interaction pairs (1,902 drugs) | **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0).** **NON-COMMERCIAL ONLY.** Suitable for academic, research, and non-commercial prototypes. **For commercial deployment of CHCS**, replace `ddinter_compact.json.gz` with a commercial-friendly DDI source (e.g., openFDA Drug Labels / DailyMed SPLs or a licensed clinical DDI database such as First Databank, Medi-Span, or Lexicomp). |
| **Bangladesh Administrative Boundaries (ADM2 & ADM3)** | Bangladesh Bureau of Statistics (BBS) / UN OCHA ROAP via geoBoundaries (`BGD-ADM2-16705992`, `BGD-ADM3-5055444`) & HDX COD-AB-BGD | 2026-12-30 | 64 districts (ADM2) + 544 upazilas (ADM3) | **Creative Commons Attribution 3.0 Intergovernmental Organisations (CC BY 3.0 IGO).** Commercial & non-commercial use permitted with attribution. |

## Project licence and non-commercial status

CHCS is a **non-commercial** project for now. It bundles DDInter drug-interaction data, which is licensed under **CC BY-NC-SA 4.0** (Attribution-NonCommercial-ShareAlike). Because of that data, any distribution or deployment of CHCS that includes the DDInter dataset must stay non-commercial and keep the attribution and share-alike terms. No separate code licence file has been added; the repository owner will choose one. A compatible choice would be **CC BY-NC-SA 4.0** itself, which matches the DDInter terms.
