#!/usr/bin/env python3
"""Polite, low-rate comparison benchmark: CHCS DGDA Catalog vs Public Arogga Product Pages.

Rules followed strictly:
  - Respects robots.txt (Allow: /) and uses polite low-rate requests (~0.3s delay).
  - Samples 100 random medicine product URLs across public sitemaps (A-Z spread).
  - Compares brand, generic, strength, dosage form, manufacturer, and price IN MEMORY ONLY.
  - Stores ZERO Arogga product data in the repo; writes ONLY aggregate coverage & match % summary.
"""
from __future__ import annotations

import gzip
import json
import random
import re
import time
import urllib.request
from pathlib import Path

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]

V21 = REPO_ROOT
CATALOG_GZ = V21 / "v2" / "backend" / "data" / "dgda_catalog.json.gz"
OUT_SUMMARY = V21 / "benchmarks" / "arogga_comparison_summary.json"

HEADERS = {"User-Agent": "CHCS-Research-Benchmark/2.1 (polite academic catalog verification)"}
RNG = random.Random(42)

MED_RE = re.compile(
    r"/product/\d+/.*(?:tablet|capsule|syrup|injection|suspension|drop|cream|ointment|gel|inhaler|powder|solution)",
    re.IGNORECASE,
)
FORM_WORDS = [
    "tablet", "capsule", "syrup", "suspension", "injection", "cream", "ointment",
    "gel", "drop", "drops", "inhaler", "powder", "solution", "suppository", "lotion", "spray",
]
STRENGTH_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|gm|ml|iu|%)(?:/\d*(?:\.\d+)?\s*(?:ml|g))?\b", re.I)


def fetch_text(url: str, timeout: float = 12.0) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def norm_strength(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").lower()).replace("gm", "g")


def main():
    # 1. Load CHCS official DGDA catalog into fast brand lookup
    with gzip.open(CATALOG_GZ, "rt", encoding="utf-8") as gz:
        cat = json.load(gz)
    records = cat["records"]
    by_brand: dict[str, list[dict]] = {}
    for r in records:
        bf = norm(r["brand_name"])
        bb = re.sub(r"\s+\d+.*$", "", bf).strip()
        by_brand.setdefault(bf, []).append(r)
        if bb and len(bb) >= 2:
            by_brand.setdefault(bb, []).append(r)

    # 2. Collect candidate medicine URLs across multiple sitemaps for A-Z diversity
    pool = []
    for sm_idx in [1, 3, 5, 8, 12]:
        st, xml = fetch_text(f"https://www.arogga.com/sitemap/{sm_idx}.xml", timeout=15.0)
        if st == 200:
            urls = [m.group(1) for m in re.finditer(r"<loc>([^<]+)</loc>", xml)]
            meds = [u for u in urls if MED_RE.search(u)]
            pool.extend(meds)
        time.sleep(0.25)

    RNG.shuffle(pool)
    sample_urls = pool[:100]
    print(f"Sampled {len(sample_urls)} random medicine URLs from {len(pool)} public sitemap entries.")

    fetched = 0
    http_errors = 0
    matched_brand = 0
    field_hits = {
        "brand": 0,
        "generic": 0,
        "strength": 0,
        "dosage_form": 0,
        "manufacturer": 0,
        "price": 0,
    }
    arogga_has_price = 0

    for idx, url in enumerate(sample_urls, 1):
        st, html = fetch_text(url, timeout=12.0)
        if st in (403, 429):
            print(f"Stopping politely on HTTP {st} at item {idx}")
            http_errors += 1
            break
        if st != 200 or not html:
            http_errors += 1
            continue
        fetched += 1

        # Parse JSON-LD + <title> in memory only
        ld_m = re.search(r'<script type="application/ld\+json"[^>]*>([\s\S]*?)<\/script>', html, re.I)
        title_m = re.search(r"<title>([^<]+)</title>", html, re.I)
        if not ld_m:
            continue
        try:
            ld = json.loads(ld_m.group(1))
        except Exception:
            continue

        full_name = str(ld.get("name") or "")
        brand_title = (title_m.group(1).split(" price in ")[0].strip() if title_m else full_name.split()[0])
        mfr = str((ld.get("brand") or {}).get("name") or "")
        offers = ld.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        has_price = bool(offers.get("price"))
        if has_price:
            arogga_has_price += 1

        a_strengths = [norm_strength(m.group(0)) for m in STRENGTH_RE.finditer(full_name)]
        a_forms = [fw for fw in FORM_WORDS if re.search(rf"\b{fw}\b", full_name, re.I)]

        # Match against CHCS DGDA catalog
        key_full = norm(brand_title)
        key_base = re.sub(r"\s+\d+.*$", "", key_full).strip()
        cands = by_brand.get(key_full) or by_brand.get(key_base) or []
        if not cands:
            # Try first token of brand_title if >= 4 chars
            toks = key_full.split()
            if toks and len(toks[0]) >= 4:
                cands = by_brand.get(toks[0]) or []

        if cands:
            matched_brand += 1
            field_hits["brand"] += 1

            # Pick best matching candidate by strength/form/manufacturer
            best = cands[0]
            best_score = -1
            for c in cands:
                sc = 0
                c_str = norm_strength(c["strength"])
                if a_strengths and any(s in c_str or c_str in s for s in a_strengths if s):
                    sc += 2
                if a_forms and any(fw in c["dosage_form"].lower() for fw in a_forms):
                    sc += 2
                if mfr and norm(mfr).split()[0] in norm(c["manufacturer"]):
                    sc += 2
                if sc > best_score:
                    best_score = sc
                    best = c

            # Check each field match
            # Generic: any base ingredient appears in Arogga's full_name
            fn_low = norm(full_name)
            if any(ing in fn_low for ing in best["ingredients"] if len(ing) >= 4):
                field_hits["generic"] += 1
            # Strength
            c_str = norm_strength(best["strength"])
            if a_strengths and c_str and any(s in c_str or c_str in s for s in a_strengths):
                field_hits["strength"] += 1
            # Dosage form
            if a_forms and any(fw in best["dosage_form"].lower() for fw in a_forms):
                field_hits["dosage_form"] += 1
            # Manufacturer (first significant word match, e.g., "Square", "Beximco", "Incepta", "Hallmark")
            mfr_toks = [w for w in norm(mfr).split() if w not in ("ltd", "limited", "pharmaceuticals", "pharma", "plc", "the")]
            c_mfr_norm = norm(best["manufacturer"])
            if mfr_toks and any(t in c_mfr_norm for t in mfr_toks[:2]):
                field_hits["manufacturer"] += 1
            # Price: DGDA Allopathic export does not publish MRP -> unit_price_bdt is None (never invented)
            if best.get("unit_price_bdt") is not None and has_price:
                field_hits["price"] += 1

        time.sleep(0.28)

    summary = {
        "benchmark_date": "2026-12-30",
        "method": "Polite low-rate lookup of random public Arogga product pages (robots.txt Allow: /); zero Arogga data stored in repo.",
        "sample_requested": len(sample_urls),
        "pages_fetched_ok": fetched,
        "http_errors": http_errors,
        "chcs_catalog_coverage_count": matched_brand,
        "chcs_catalog_coverage_pct": round(100.0 * matched_brand / fetched, 1) if fetched else 0.0,
        "field_match_pct_of_matched": {
            k: round(100.0 * v / matched_brand, 1) if matched_brand else 0.0
            for k, v in field_hits.items()
        },
        "field_match_pct_of_all_sampled": {
            k: round(100.0 * v / fetched, 1) if fetched else 0.0
            for k, v in field_hits.items()
        },
        "arogga_pages_with_price": arogga_has_price,
        "price_note": "DGDA's official Allopathic export does not publish retail MRP; CHCS stores unit_price_bdt=null rather than inventing prices.",
    }
    OUT_SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("=== AROGGGA POLITE COMPARISON SUMMARY (AGGREGATE ONLY) ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
