#!/usr/bin/env python3
"""High-rate wrk load test on CHCS v2.1.0 (1 replica vs 3 replicas behind Nginx).

Measures real sustainable per-replica req/s and latency percentiles on this 8-core VM,
then derives a clearly labelled engineering projection for 1,000,000 req/s.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path
import shutil

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]


# uvicorn binary: override with CHCS_UVICORN, else the active environment's uvicorn.
UVICORN = os.environ.get("CHCS_UVICORN", shutil.which("uvicorn") or "uvicorn")

V21 = REPO_ROOT
OUT_JSON = V21 / "benchmarks" / "wrk_scale_results.json"


def parse_wrk(output: str) -> dict:
    rps = float(re.search(r"Requests/sec:\s+([\d.]+)", output).group(1))
    avg_m = re.search(r"Latency\s+([\d.]+)(us|ms|s)", output)
    p50_m = re.search(r"50%\s+([\d.]+)(us|ms|s)", output)
    p99_m = re.search(r"99%\s+([\d.]+)(us|ms|s)", output)
    non2xx = re.search(r"Non-2xx or 3xx responses:\s+(\d+)", output)

    def to_ms(m):
        if not m:
            return None
        val, unit = float(m.group(1)), m.group(2)
        if unit == "us":
            return round(val / 1000.0, 3)
        if unit == "s":
            return round(val * 1000.0, 2)
        return round(val, 2)

    return {
        "rps": round(rps, 2),
        "avg_ms": to_ms(avg_m),
        "p50_ms": to_ms(p50_m),
        "p99_ms": to_ms(p99_m),
        "non_2xx": int(non2xx.group(1)) if non2xx else 0,
    }


def run_wrk(url: str, token: str | None, conns: int = 64, threads: int = 4, dur: str = "8s") -> dict:
    cmd = ["wrk", f"-t{threads}", f"-c{conns}", f"-d{dur}", "--latency"]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return parse_wrk(r.stdout)


def main():
    nginx_conf = Path("/tmp/chcs_wrk_nginx.conf")
    nginx_conf.write_text("""
worker_processes 4;
pid /tmp/chcs_wrk_nginx.pid;
error_log /tmp/chcs_wrk_nginx_err.log warn;
events { worker_connections 2048; }
http {
    access_log off;
    client_body_temp_path /tmp/chcs_wrk_body;
    proxy_temp_path /tmp/chcs_wrk_proxy;
    fastcgi_temp_path /tmp/chcs_wrk_fcgi;
    uwsgi_temp_path /tmp/chcs_wrk_uwsgi;
    scgi_temp_path /tmp/chcs_wrk_scgi;
    upstream chcs_pool {
        least_conn;
        server 127.0.0.1:8301 max_fails=0;
        server 127.0.0.1:8302 max_fails=0;
        server 127.0.0.1:8303 max_fails=0;
        keepalive 128;
    }
    server {
        listen 127.0.0.1:8380;
        location / {
            proxy_pass http://chcs_pool;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
        }
    }
}
""")

    procs = []
    try:
        for idx, port in enumerate([8301, 8302, 8303], start=1):
            env = os.environ.copy()
            env["DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_v21"
            env["ASYNC_DATABASE_URL"] = "postgresql+asyncpg://postgres:chcs_dev@127.0.0.1:5432/chcs_v21"
            env["AUDIT_DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_v21_audit"
            env["REDIS_URL"] = "redis://127.0.0.1:6379/0"
            env["CHCS_ENV"] = "test"
            env["CHCS_RATE_LIMIT_ENABLED"] = "false"
            env["CHCS_REPLICA_ID"] = f"api-{idx}"
            env["PYTHONPATH"] = str(V21 / "v2" / "backend")
            p = subprocess.Popen(
                [UVICORN, "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "error", "--no-access-log"],
                cwd=str(V21 / "v2" / "backend"),
                env=env,
            )
            procs.append(p)

        for port in [8301, 8302, 8303]:
            for _ in range(40):
                try:
                    if urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1.0).status == 200:
                        break
                except Exception:
                    time.sleep(0.25)

        subprocess.run(["/usr/sbin/nginx", "-c", str(nginx_conf)], check=True)
        time.sleep(0.4)

        # Login to get JWT
        req = urllib.request.Request(
            "http://127.0.0.1:8380/api/v1/auth/login",
            data=json.dumps({"email": "regulator@chcs.bd", "password": "ChcsV2!2026"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            token = json.loads(r.read().decode())["access_token"]

        # Warmup Redis cache
        for ep in ["/api/v1/analytics/overview", "/api/v1/clinical/drugs?q=Napa"]:
            wreq = urllib.request.Request(f"http://127.0.0.1:8380{ep}", headers={"Authorization": f"Bearer {token}"})
            urllib.request.urlopen(wreq, timeout=10).read()

        print("[1/2] Running wrk against 1 single FastAPI replica (127.0.0.1:8301)...")
        single = {
            "healthz": run_wrk("http://127.0.0.1:8301/healthz", None, conns=48, threads=4, dur="8s"),
            "analytics_overview_cached": run_wrk("http://127.0.0.1:8301/api/v1/analytics/overview", token, conns=64, threads=4, dur="8s"),
            "dgda_drugs_search_41k_pg": run_wrk("http://127.0.0.1:8301/api/v1/clinical/drugs?q=Napa", token, conns=32, threads=4, dur="8s"),
        }

        print("[2/2] Running wrk against 3 FastAPI replicas behind Nginx (127.0.0.1:8380)...")
        cluster3 = {
            "healthz": run_wrk("http://127.0.0.1:8380/healthz", None, conns=72, threads=4, dur="8s"),
            "analytics_overview_cached": run_wrk("http://127.0.0.1:8380/api/v1/analytics/overview", token, conns=72, threads=4, dur="8s"),
            "dgda_drugs_search_41k_pg": run_wrk("http://127.0.0.1:8380/api/v1/clinical/drugs?q=Napa", token, conns=64, threads=4, dur="8s"),
        }

        # Verify Prometheus /metrics endpoint is live!
        with urllib.request.urlopen("http://127.0.0.1:8301/metrics", timeout=5) as mr:
            metrics_sample = mr.read().decode()[:400]

        # Transparent engineering projection for 1,000,000 req/s (NOT tested on this VM!)
        per_rep_cached = single["analytics_overview_cached"]["rps"]
        per_rep_db = single["dgda_drugs_search_41k_pg"]["rps"]
        # Realistic national health platform traffic mix at 1,000,000 req/s peak:
        #   - 60% CDN-absorbable static/public read traffic (drug catalog, GIS GeoJSON, public overview -> 600k req/s at edge)
        #   - 30% Authenticated Redis-cached API reads hitting origin (300k req/s)
        #   - 10% Uncached DB reads + writes hitting Postgres/PostGIS + Audit DB (100k req/s)
        origin_cached_rps = 300_000
        origin_db_rps = 100_000
        # Add 30% headroom for failover/autoscaling safety (1.3x)
        pods_for_cached = math.ceil((origin_cached_rps / max(per_rep_cached, 1)) * 1.3)
        pods_for_db = math.ceil((origin_db_rps / max(per_rep_db, 1)) * 1.3)
        total_api_pods = pods_for_cached + pods_for_db
        # Database sizing assumptions (explicitly stated):
        #   - Each tuned Postgres 17 + PgBouncer shard/node sustains ~12,000 indexed QPS (reads) / ~4,000 writes/s
        #   - 100k origin DB req/s = 70k DB reads + 30k DB writes
        citus_write_shards = math.ceil((30_000 / 4_000) * 1.5)   # ~12 primary shards
        pg_read_replicas = math.ceil((70_000 / 12_000) * 1.5)    # ~9 read replicas (or 1 per shard = 12)
        redis_cluster_shards = math.ceil((300_000 / 60_000) * 1.5)  # ~8 Redis primary shards (+ 8 replicas = 16 nodes)
        pgbouncer_pods = math.ceil(total_api_pods / 50)

        out = {
            "test_host": "Single Linux VM (8 vCPU, 15 GiB RAM, local Postgres 17 + Redis 8 + Nginx 1.26)",
            "measured_1_replica": single,
            "measured_3_replicas_nginx": cluster3,
            "prometheus_metrics_verified": "chcs_http_requests_total" in metrics_sample,
            "projection_1m_rps_NOT_TESTED": {
                "disclaimer": "Engineering projection extrapolated from measured single-replica wrk throughput on this 8-core VM. 1,000,000 req/s was NOT tested on this box.",
                "target_rps": 1_000_000,
                "assumptions": {
                    "cdn_edge_cache_share_pct": 60,
                    "origin_redis_cached_reads_rps": origin_cached_rps,
                    "origin_db_reads_and_writes_rps": origin_db_rps,
                    "measured_per_replica_cached_rps": per_rep_cached,
                    "measured_per_replica_db_rps": per_rep_db,
                    "headroom_factor": 1.3,
                    "assumed_pg_read_qps_per_node": 12000,
                    "assumed_pg_write_tps_per_shard": 4000,
                    "assumed_redis_ops_per_shard": 60000,
                },
                "projected_infrastructure": {
                    "cdn_edge_tier": "Cloudflare / CloudFront absorbing 600,000 req/s (60%)",
                    "api_pods_k8s_hpa": total_api_pods,
                    "pgbouncer_pods": pgbouncer_pods,
                    "postgres_citus_primary_shards": citus_write_shards,
                    "postgres_read_replicas": max(pg_read_replicas, citus_write_shards),
                    "audit_consent_db_nodes": "3-node HA Postgres cluster (primary + 2 streaming replicas)",
                    "redis_cluster_nodes": f"{redis_cluster_shards} primaries + {redis_cluster_shards} replicas ({redis_cluster_shards*2} nodes)",
                    "async_worker_pods": 24,
                },
            },
        }
        OUT_JSON.write_text(json.dumps(out, indent=2), encoding="utf-8")
        print("=== WRK HIGH-RATE LOAD TEST & 1M REQ/S PROJECTION ===")
        print(json.dumps(out, indent=2))
    finally:
        subprocess.run(["/usr/sbin/nginx", "-c", str(nginx_conf), "-s", "stop"], check=False)
        for p in procs:
            p.terminate()
            p.wait(timeout=10)


if __name__ == "__main__":
    main()
