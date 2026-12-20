"""Database-level protection for the medical record (rule 5, D-130).

* consultations, immunisations and measurements are append-only: UPDATE, DELETE and TRUNCATE
  are refused for every role. A mistake is corrected by a new entry that points at the old one.
* the medical profile and medicine courses may be updated (audited) but never deleted.
"""

from django.db import migrations

APPEND_ONLY = ["medical_consultation", "medical_immunisation", "medical_measurement"]
NO_DELETE = ["medical_medicalprofile", "medical_medication"]


def forward():
    sql = """
CREATE FUNCTION medical_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
"""
    for table in APPEND_ONLY:
        sql += f"""
CREATE TRIGGER {table}_no_change BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION medical_refuse_change();
CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table}
    FOR EACH STATEMENT EXECUTE FUNCTION medical_refuse_change();
"""
    for table in NO_DELETE:
        sql += f"""
CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION medical_refuse_change();
"""
    return sql


def reverse():
    sql = ""
    for table in APPEND_ONLY:
        sql += f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table};\n"
        sql += f"DROP TRIGGER IF EXISTS {table}_no_change ON {table};\n"
    for table in NO_DELETE:
        sql += f"DROP TRIGGER IF EXISTS {table}_no_delete ON {table};\n"
    return sql + "DROP FUNCTION IF EXISTS medical_refuse_change();\n"


class Migration(migrations.Migration):
    dependencies = [("medical", "0001_initial")]
    operations = [migrations.RunSQL(forward(), reverse())]
