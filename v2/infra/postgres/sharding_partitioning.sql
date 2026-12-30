-- CHCS v2.1.0 Production Partitioning & Horizontal Sharding DDL (PostgreSQL 17 / Citus)
-- 1. Native PostgreSQL 17 Hash Partitioning for Patients (scales to 100M+ citizens)
CREATE TABLE IF NOT EXISTS patients_partitioned (
    id VARCHAR(36) NOT NULL,
    uhid VARCHAR(40) NOT NULL,
    district VARCHAR(80) NOT NULL,
    blood_group VARCHAR(10) NOT NULL,
    identity_bidx VARCHAR(64) NOT NULL,
    full_name_enc TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id)
) PARTITION BY HASH (id);

DO $$
BEGIN
    FOR i IN 0..15 LOOP
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS patients_p%s PARTITION OF patients_partitioned FOR VALUES WITH (MODULUS 16, REMAINDER %s);',
            i, i
        );
    END LOOP;
END $$;

-- 2. Native Time-Range Partitioning for High-Volume Clinical Encounters (quarterly partitions)
CREATE TABLE IF NOT EXISTS encounters_partitioned (
    id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    tenant_id VARCHAR(36) NOT NULL,
    icd10_code VARCHAR(20) DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE TABLE IF NOT EXISTS encounters_2026_q4 PARTITION OF encounters_partitioned
    FOR VALUES FROM ('2026-10-01') TO ('2027-01-01');
CREATE TABLE IF NOT EXISTS encounters_2027_q1 PARTITION OF encounters_partitioned
    FOR VALUES FROM ('2027-01-01') TO ('2027-04-01');

-- 3. Optional Citus Multi-Node Sharding (uncomment when running on Citus cluster)
-- CREATE EXTENSION IF NOT EXISTS citus;
-- SELECT create_reference_table('bd_districts');
-- SELECT create_reference_table('bd_upazilas');
-- SELECT create_reference_table('drug_catalog');
-- SELECT create_distributed_table('patients', 'id');
-- SELECT create_distributed_table('encounters', 'patient_id', colocate_with => 'patients');
-- SELECT create_distributed_table('prescriptions', 'patient_id', colocate_with => 'patients');
-- SELECT create_distributed_table('epidemic_outbreaks', 'district');

-- 4. Full-text trigram GIN indexes for 41,738-medicine DGDA catalog search
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_drug_catalog_brand_trgm ON drug_catalog USING gin (brand_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_drug_catalog_generic_trgm ON drug_catalog USING gin (generic_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_drug_catalog_mfr_trgm ON drug_catalog USING gin (manufacturer gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_drug_catalog_dgda_trgm ON drug_catalog USING gin (dgda_code gin_trgm_ops);
