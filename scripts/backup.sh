#!/usr/bin/env bash
# TCOS backup: the whole PostgreSQL database (including the audit log, change log and sync
# history) and the private file store, each encrypted to the institution's backup PUBLIC key.
# The server holds only the public key, so a stolen backup or a stolen server cannot read the
# other's backups. Keep the matching PRIVATE key with the institution, away from the server.
#
# Required environment
#   DATABASE_URL                database to dump (owner connection), e.g. postgres://u:p@host/db
#   BACKUP_DIR                  where to write; one sub-folder per backup
#   TCOS_BACKUP_AGE_RECIPIENT   the public key (age1...) made with: age-keygen
# Optional
#   TCOS_PRIVATE_STORAGE_ROOT   file store to include (skipped when unset or missing)
#   BACKUP_KEEP_DAYS            delete this institution's older backups after N days (default 35)
#
# Needs: pg_dump, age, tar, sha256sum. Writes nothing secret to the screen.
set -euo pipefail
umask 077

: "${DATABASE_URL:?Set DATABASE_URL}"
: "${BACKUP_DIR:?Set BACKUP_DIR}"
: "${TCOS_BACKUP_AGE_RECIPIENT:?Set TCOS_BACKUP_AGE_RECIPIENT (an age public key, age1...)}"
case "$TCOS_BACKUP_AGE_RECIPIENT" in age1*) ;; *) echo "TCOS_BACKUP_AGE_RECIPIENT must be an age public key" >&2; exit 2 ;; esac
for tool in pg_dump age tar sha256sum; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
out="$BACKUP_DIR/tcos-$stamp"
mkdir -p "$out"

# --format=custom keeps triggers (the audit log's protection), sequences and constraints.
# Roles and grants are re-created by "manage.py setup_database_roles" after a restore.
pg_dump --format=custom --no-owner --no-privileges "$DATABASE_URL" \
  | age -r "$TCOS_BACKUP_AGE_RECIPIENT" > "$out/database.dump.age"

if [ -n "${TCOS_PRIVATE_STORAGE_ROOT:-}" ] && [ -d "$TCOS_PRIVATE_STORAGE_ROOT" ]; then
  tar -C "$TCOS_PRIVATE_STORAGE_ROOT" -cf - . \
    | age -r "$TCOS_BACKUP_AGE_RECIPIENT" > "$out/files.tar.age"
fi

( cd "$out" && sha256sum ./*.age > SHA256SUMS )
{
  echo "created_utc=$stamp"
  echo "database_dump=database.dump.age"
  [ -f "$out/files.tar.age" ] && echo "files=files.tar.age" || echo "files=none"
} > "$out/MANIFEST"

# Retention: only folders this script made, only older than the limit.
keep="${BACKUP_KEEP_DAYS:-35}"
find "$BACKUP_DIR" -maxdepth 1 -type d -name 'tcos-????????T??????Z' -mtime "+$keep" -exec rm -rf {} + 2>/dev/null || true

echo "Backup written: $out"
echo "Copy it off the server today (see docs/ADMIN_SETUP.md, Backups)."
