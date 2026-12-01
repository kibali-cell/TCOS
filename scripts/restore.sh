#!/usr/bin/env bash
# TCOS restore into a FRESH, EMPTY database (and an empty file store).
#
#   scripts/restore.sh <backup-folder>
#
# Required environment
#   TARGET_DATABASE_URL   an existing EMPTY database to restore into (owner connection)
#   AGE_IDENTITY_FILE     the backup PRIVATE key file (kept by the institution)
# Optional
#   TARGET_STORAGE_ROOT   an empty folder to restore the private files into
#   MANAGE                command that runs Django's manage.py (default: python backend/manage.py)
#                         with DATABASE_URL pointing at the target; set TCOS_APP_DB_PASSWORD too
#                         to re-create the restricted application role.
#
# It refuses to touch a database that already has tables. After restoring it re-creates the
# restricted application role, prepares synchronisation for the restore, and runs the checks.
set -euo pipefail
umask 077

backup="${1:?Usage: restore.sh <backup-folder>}"
: "${TARGET_DATABASE_URL:?Set TARGET_DATABASE_URL (an empty database)}"
: "${AGE_IDENTITY_FILE:?Set AGE_IDENTITY_FILE (the backup private key)}"
manage="${MANAGE:-python backend/manage.py}"
for tool in pg_restore psql age tar sha256sum; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done

echo "1. Checking the backup files are complete and unchanged..."
( cd "$backup" && sha256sum --check --quiet SHA256SUMS )

echo "2. Checking the target database is empty..."
tables="$(psql "$TARGET_DATABASE_URL" -Atc "select count(*) from information_schema.tables where table_schema='public'")"
if [ "$tables" != "0" ]; then
  echo "Refusing: the target database already has $tables tables. Restore into an empty database." >&2
  exit 3
fi

echo "3. Restoring the database..."
age -d -i "$AGE_IDENTITY_FILE" "$backup/database.dump.age" \
  | pg_restore --no-owner --no-privileges --exit-on-error -d "$TARGET_DATABASE_URL"

if [ -f "$backup/files.tar.age" ]; then
  : "${TARGET_STORAGE_ROOT:?Set TARGET_STORAGE_ROOT to restore the files}"
  mkdir -p "$TARGET_STORAGE_ROOT"
  if [ -n "$(ls -A "$TARGET_STORAGE_ROOT")" ]; then
    echo "Refusing: $TARGET_STORAGE_ROOT is not empty." >&2; exit 3
  fi
  echo "4. Restoring the files..."
  age -d -i "$AGE_IDENTITY_FILE" "$backup/files.tar.age" | tar -C "$TARGET_STORAGE_ROOT" -xf -
else
  echo "4. No files in this backup."
fi

echo "5. Re-creating the restricted application role, preparing devices to resynchronise, checking..."
export DATABASE_URL="$TARGET_DATABASE_URL"
[ -n "${TARGET_STORAGE_ROOT:-}" ] && export TCOS_PRIVATE_STORAGE_ROOT="$TARGET_STORAGE_ROOT"
if [ -n "${TCOS_APP_DB_PASSWORD:-}" ]; then $manage setup_database_roles; fi
$manage sync_after_restore
$manage verify_restore
echo "Restore finished and verified. Start the application against this database."
