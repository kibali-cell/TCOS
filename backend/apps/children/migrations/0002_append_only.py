"""Database-level protection for the child case record (rule 5, D-126).

* case notes, safeguarding updates and plan reviews are append-only: UPDATE, DELETE and
  TRUNCATE are refused for every role. A mistake is corrected by a new note that points to it.
* children, concerns and care plans may be updated (status changes) but never deleted.
"""

from django.db import migrations

APPEND_ONLY = ["children_casenote", "children_concernupdate", "children_careplanreview"]
NO_DELETE = [
    "children_child",
    "children_safeguardingconcern",
    "children_careplan",
    "children_placement",
    "children_guardian",
]


def forward():
    sql = """
CREATE FUNCTION children_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
"""
    for table in APPEND_ONLY:
        sql += f"""
CREATE TRIGGER {table}_no_change BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION children_refuse_change();
CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table}
    FOR EACH STATEMENT EXECUTE FUNCTION children_refuse_change();
"""
    for table in NO_DELETE:
        sql += f"""
CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION children_refuse_change();
"""
    return sql


def reverse():
    sql = ""
    for table in APPEND_ONLY:
        sql += f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table};\n"
        sql += f"DROP TRIGGER IF EXISTS {table}_no_change ON {table};\n"
    for table in NO_DELETE:
        sql += f"DROP TRIGGER IF EXISTS {table}_no_delete ON {table};\n"
    sql += "DROP FUNCTION IF EXISTS children_refuse_change();\n"
    return sql


class Migration(migrations.Migration):
    dependencies = [("children", "0001_initial")]
    operations = [migrations.RunSQL(forward(), reverse())]
