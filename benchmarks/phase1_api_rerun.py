#!/usr/bin/env python3
import asyncio, json, os, statistics, subprocess, time
from pathlib import Path
import httpx
import shutil

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]


# uvicorn binary: override with CHCS_UVICORN, else the active environment's uvicorn.
UVICORN = os.environ.get("CHCS_UVICORN", shutil.which("uvicorn") or "uvicorn")

BASELINE_ROOT = Path(os.environ.get("CHCS_BASELINE_DIR", REPO_ROOT.parent / "chcs-baseline"))
OUT_JSON = (REPO_ROOT / "benchmarks" / "phase1_baseline_results.json")

async def run_load(base_url: str):
    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        r_reg = await client.post("/api/v1/auth/login", json={"email": "regulator@chcs.bd", "password": "ChcsV2!2026"})
        r_doc = await client.post("/api/v1/auth/login", json={"email": "doctor@chcs.bd", "password": "ChcsV2!2026"})
        h_reg = {"Authorization": f"Bearer {r_reg.json()['access_token']}"}
        h_doc = {"Authorization": f"Bearer {r_doc.json()['access_token']}"}

        endpoints = [
            ("GET", "/healthz", None, h_reg),
            ("GET", "/api/v1/analytics/overview", None, h_reg),
            ("GET", "/api/v1/analytics/outbreaks", None, h_reg),
            ("GET", "/api/v1/analytics/facilities", None, h_reg),
            ("POST", "/api/v1/clinical/safety-check", {
                "items": [
                    {"generic_name": "Warfarin", "strength": "5mg", "dosage_instruction": "1+0+0", "duration_days": 7, "quantity_prescribed": 7},
                    {"generic_name": "Aspirin", "strength": "75mg", "dosage_instruction": "1+0+0", "duration_days": 7, "quantity_prescribed": 7},
                ]
            }, h_doc),
        ]

        for m, p, b, h in endpoints:
            resp = await client.request(m, p, headers=h, json=b)
            print(f"  warmup {m} {p} -> {resp.status_code}")

        latencies = {ep[1]: [] for ep in endpoints}
        error_codes = {}
        sem = asyncio.Semaphore(20)

        async def one_req(m, p, b, h):
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.request(m, p, headers=h, json=b)
                    dt = (time.perf_counter() - t0) * 1000.0
                    if resp.status_code < 400:
                        latencies[p].append(dt)
                    else:
                        k = f"{p}:{resp.status_code}"
                        error_codes[k] = error_codes.get(k, 0) + 1
                except Exception as e:
                    k = f"{p}:{type(e).__name__}"
                    error_codes[k] = error_codes.get(k, 0) + 1

        t_start = time.perf_counter()
        tasks = [asyncio.create_task(one_req(*endpoints[i % len(endpoints)])) for i in range(400)]
        await asyncio.gather(*tasks)
        total_s = time.perf_counter() - t_start

        all_lats = sorted(x for v in latencies.values() for x in v)
        per_ep = {}
        for p, lats in latencies.items():
            lats.sort()
            if lats:
                per_ep[p] = {
                    "count": len(lats),
                    "mean_ms": round(statistics.mean(lats), 2),
                    "p50_ms": round(lats[len(lats)//2], 2),
                    "p95_ms": round(lats[int(len(lats)*0.95)], 2),
                    "p99_ms": round(lats[int(len(lats)*0.99)], 2),
                }
        return {
            "total_requests": 400,
            "concurrency": 20,
            "succeeded": len(all_lats),
            "errors": 400 - len(all_lats),
            "error_breakdown": error_codes,
            "total_seconds": round(total_s, 3),
            "throughput_rps": round(len(all_lats) / total_s, 2),
            "overall_mean_ms": round(statistics.mean(all_lats), 2),
            "overall_p50_ms": round(all_lats[len(all_lats)//2], 2),
            "overall_p95_ms": round(all_lats[int(len(all_lats)*0.95)], 2),
            "overall_p99_ms": round(all_lats[int(len(all_lats)*0.99)], 2),
            "per_endpoint": per_ep,
        }

env = os.environ.copy()
env["DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_baseline"
env["ENVIRONMENT"] = "test"
env["CHCS_ENV"] = "test"
env["CHCS_RATE_LIMIT_PER_MINUTE"] = "100000"
env["RATE_LIMIT_PER_MINUTE"] = "100000"
env["PYTHONPATH"] = str(BASELINE_ROOT / "v2" / "backend")

proc = subprocess.Popen(
    [UVICORN, "app.main:app", "--host", "127.0.0.1", "--port", "8100", "--log-level", "warning"],
    cwd=str(BASELINE_ROOT / "v2" / "backend"),
    env=env,
)
try:
    for _ in range(40):
        try:
            if httpx.get("http://127.0.0.1:8100/healthz", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    api_load = asyncio.run(run_load("http://127.0.0.1:8100"))
finally:
    proc.terminate()
    proc.wait(timeout=10)

data = json.loads(OUT_JSON.read_text())
data["api_load"] = api_load
OUT_JSON.write_text(json.dumps(data, indent=2))
print(json.dumps(api_load, indent=2))
