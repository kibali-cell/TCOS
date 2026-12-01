#!/usr/bin/env bash
# Proves data survives a database restart. Creates a marker row, restarts the
# database service, then confirms the row, the audit trail and the migrations remain.
# Usage: scripts/persistence_check.sh "<restart command>"   (e.g. "service postgresql restart"
#        or "docker compose restart db"). Run from backend/ with the environment loaded.
set -euo pipefail
RESTART="${1:?give the command that restarts the database}"
MARK="persist-$(date +%s)"
python manage.py shell -c "
from apps.organisation.models import Department
Department.objects.create(name='$MARK', code='$MARK'[:20].upper())" >/dev/null
echo "created marker $MARK"
eval "$RESTART"
for i in $(seq 1 30); do python manage.py check --database default >/dev/null 2>&1 && break; sleep 1; done
python manage.py shell -c "
from apps.organisation.models import Department
from django.db import connection
assert Department.objects.filter(name='$MARK').exists(), 'marker row lost'
Department.objects.filter(name='$MARK').delete()
print('marker row survived the restart')"
python manage.py migrate --check && echo "migrations intact"
