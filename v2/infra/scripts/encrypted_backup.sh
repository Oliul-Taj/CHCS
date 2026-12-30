#!/usr/bin/env bash
set -euo pipefail
BACKUP_DIR="${BACKUP_DIR:-/var/backups/chcs}"
: "${CHCS_BACKUP_PASSPHRASE:?Set CHCS_BACKUP_PASSPHRASE}"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

for DB in chcs_v21 chcs_v21_audit; do
  OUT="$BACKUP_DIR/${DB}_${TS}.sql.gz.enc"
  pg_dump -h "${PGHOST:-127.0.0.1}" -U "${PGUSER:-postgres}" "$DB" \
    | gzip -9 \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:CHCS_BACKUP_PASSPHRASE -out "$OUT"
  sha256sum "$OUT" >> "$BACKUP_DIR/SHA256SUMS_${TS}.txt"
  echo "Encrypted backup written: $OUT"
done
