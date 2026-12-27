-- =============================================================================
-- CHCS v2 PostgreSQL 16 Row-Level Security (RLS) & Audit Immutability
-- Apply AFTER running Alembic migrations (alembic upgrade head).
-- =============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'encounters')
       OR NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'prescriptions')
       OR NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'audit_events') THEN
        RAISE EXCEPTION 'Required tables do not exist yet. Run alembic upgrade head before applying schema_rls.sql.';
    END IF;
END $$;

-- Tenant isolation policies (session variables set per request via set_pg_rls_context)
ALTER TABLE encounters ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_encounters ON encounters;
CREATE POLICY tenant_isolation_encounters ON encounters
    USING (
        current_setting('app.current_role', true) IN ('regulator', 'patient')
        OR tenant_id::text = current_setting('app.current_tenant_id', true)
    );

ALTER TABLE prescriptions ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_prescriptions ON prescriptions;
CREATE POLICY tenant_isolation_prescriptions ON prescriptions
    USING (
        current_setting('app.current_role', true) IN ('regulator', 'patient', 'pharmacy')
        OR tenant_id::text = current_setting('app.current_tenant_id', true)
    );

-- Append-only enforcement trigger for SHA-256 hash-chained audit ledger
CREATE OR REPLACE FUNCTION prevent_audit_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only (PDPA 2026 immutability requirement)';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_no_update_delete ON audit_events;
CREATE TRIGGER trg_audit_no_update_delete
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();
