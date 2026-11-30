"""Database-level protection for the change log and the synchronisation history.

Both refuse UPDATE, DELETE and TRUNCATE for every role, like the audit log (and the
restricted application role has no such rights either: ``setup_database_roles``).
"""

from django.db import migrations

TABLES = {"sync_change": "change", "sync_event": "event"}


def forward():
    sql = ""
    for table, name in TABLES.items():
        sql += f"""
CREATE FUNCTION sync_{name}_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '{table} is append-only: % is not allowed', TG_OP;
END;
$$;
CREATE TRIGGER sync_{name}_no_row_change
    BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION sync_{name}_refuse_change();
CREATE TRIGGER sync_{name}_no_truncate
    BEFORE TRUNCATE ON {table}
    FOR EACH STATEMENT EXECUTE FUNCTION sync_{name}_refuse_change();
"""
    return sql


def reverse():
    sql = ""
    for table, name in TABLES.items():
        sql += f"""
DROP TRIGGER IF EXISTS sync_{name}_no_truncate ON {table};
DROP TRIGGER IF EXISTS sync_{name}_no_row_change ON {table};
DROP FUNCTION IF EXISTS sync_{name}_refuse_change();
"""
    return sql


class Migration(migrations.Migration):
    dependencies = [("sync", "0001_initial")]
    operations = [migrations.RunSQL(forward(), reverse())]
