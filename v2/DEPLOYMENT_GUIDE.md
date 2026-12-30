# CHCS v2.1.0 Production Deployment Guide

## 1. Quick Start (Single-Host Docker Compose)
```bash
cd v2
cp .env.example .env   # Set strong CHCS_JWT_SECRET, CHCS_FIELD_ENCRYPTION_KEY, POSTGRES_PASSWORD
docker compose up --build -d
curl http://localhost:8080/readyz
curl http://localhost:8080/metrics
```

## 2. Production Multi-Node Kubernetes Deployment
Manifests are located in `v2/infra/k8s/`:
```bash
kubectl apply -f v2/infra/k8s/api-deployment.yaml
kubectl apply -f v2/infra/k8s/pgbouncer-deployment.yaml
kubectl apply -f v2/infra/k8s/redis-cluster.yaml
kubectl apply -f v2/infra/k8s/ingress-cdn.yaml
```
Create `chcs-secrets` via External Secrets Operator / Vault (never commit secrets):
```bash
kubectl -n chcs-prod create secret generic chcs-secrets \
  --from-literal=POSTGRES_PASSWORD=... \
  --from-literal=POSTGRES_AUDIT_PASSWORD=... \
  --from-literal=CHCS_JWT_SECRET=... \
  --from-literal=CHCS_FIELD_ENCRYPTION_KEY=... \
  --from-literal=CHCS_QR_SIGNING_SECRET=...
```

## 3. Database Scaling (Read Replicas, PgBouncer & Sharding)
- **PgBouncer (`transaction` mode):** Multiplexes up to 10,000 API client connections onto 100 PostgreSQL backend connections per pooler pod.
- **Read Replicas:** Set `READ_REPLICA_URL` to a PgBouncer pool targeting streaming read replicas for analytics, drug catalog searches, and GIS queries.
- **Partitioning / Sharding:** Apply `v2/infra/postgres/sharding_partitioning.sql` for native PostgreSQL 17 hash/range partitioning or Citus multi-node horizontal sharding co-located by `patient_id`.
- **Isolated Audit & Consent DB:** Keep `AUDIT_DATABASE_URL` on a physically separate PostgreSQL cluster with append-only roles and independent encrypted backups (`v2/infra/scripts/encrypted_backup.sh`).

## 4. Observability (Prometheus & Grafana)
- Every API replica exposes `GET /metrics` (Prometheus text format: `chcs_http_requests_total`, `chcs_http_request_duration_ms_sum`, `chcs_redis_connected`).
- Kubernetes pods include `prometheus.io/scrape: "true"` annotations matched by `v2/infra/k8s/ingress-cdn.yaml`'s Prometheus ConfigMap.
- Recommended Grafana alert thresholds:
  - p95 latency > 250 ms for 5 min
  - 5xx error rate > 0.5% for 2 min
  - Redis disconnected (`chcs_redis_connected == 0`)
  - PgBouncer waiting clients > 50

## 5. Key Rotation & Encrypted Backups
- Rotate field encryption keys by adding `k3:...` to `CHCS_ENCRYPTION_KEY_RING` and setting `CHCS_ACTIVE_KEY_ID=k3`. Older `v2:k1:` and `v2:k2:` rows remain readable and can be re-encrypted offline with `rotate_ciphertext()`.
- Schedule `v2/infra/scripts/encrypted_backup.sh` via Kubernetes CronJob with offsite object-storage sync.

---

## Measured `wrk` Throughput (Single 8-Core VM) & Projected 1,000,000 req/s Capacity

> **Important:** The numbers below distinguish strictly between **measured results on a single 8-vCPU / 15 GiB Linux VM** and an **engineering projection for 1,000,000 req/s (NOT tested on this VM)**.

### Measured on Single 8-Core VM (`wrk -t4 -d8s --latency`)

| Endpoint | 1 Replica (Direct) | 3 Replicas (Nginx `least_conn`) | Scaling / Bottleneck Note |
|---|---:|---:|---|
| `GET /healthz` (stateless) | **2,746.86 req/s** (p50 15.9 ms, p99 95.4 ms, 0 err) | **7,679.73 req/s** (p50 8.8 ms, p99 47.7 ms, 0 err) | **2.80×** near-linear scaling |
| `GET /api/v1/analytics/overview` (JWT + Redis) | **461.59 req/s** (p50 132.8 ms, p99 212.9 ms, 0 err) | **1,069.95 req/s** (p50 63.1 ms, p99 326.9 ms) | **2.32×** scaling (PgBouncer eliminates auth-pool contention) |
| `GET /api/v1/clinical/drugs?q=Napa` (41,738-row Postgres `pg_trgm`) | **80.76 req/s** (p50 390.7 ms, p99 730.6 ms, 0 err) | **78.87 req/s** (p50 802.4 ms, p99 1,120 ms, 0 err) | **+51%** vs pre-index (53.4 req/s); single shared local Postgres CPU-bound → proves need for read replicas & sharding |

### Projected Infrastructure for 1,000,000 req/s Peak (Projection Only — Not Tested on This VM)

**Explicit assumptions:** 60% CDN edge cache hit rate (600k req/s absorbed at Cloudflare/CloudFront), 30% authenticated Redis-cached origin reads (300k req/s), 10% uncached DB reads & writes (100k req/s: 70k reads + 30k writes), 1.3× safety headroom, measured per-replica rates above, 12k read QPS / 4k write TPS per tuned Postgres shard, 60k ops/s per Redis Cluster primary.

| Tier | Projected Capacity / Count |
|---|---|
| CDN Edge (Cloudflare / CloudFront) | Absorbs **600,000 req/s** (60% static & cacheable public catalog/GIS reads) |
| Kubernetes API Pods (HPA) | **~2,455 pods** (autoscale across regional clusters; 1.3× headroom) |
| PgBouncer Pooler Pods | **50 pods** (transaction pooling, `max_client_conn=5000`) |
| PostgreSQL 17 + Citus Clinical Primary Shards | **12 primary shards** |
| PostgreSQL 17 Clinical Read Replicas | **12 streaming read replicas** (1 per shard) |
| Isolated Audit & Consent DB | **3-node HA Postgres cluster** (primary + 2 streaming replicas) |
| Redis Cluster | **16 nodes** (8 primaries + 8 replicas) |
| Async Background Workers | **24 worker pods** (SMS fallback, alerts, exports) |
