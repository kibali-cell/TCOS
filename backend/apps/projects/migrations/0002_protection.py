"""Project records are never deleted; the progress log is never edited."""

from django.db import migrations

TABLES = ["projects_project", "projects_milestone", "projects_progressnote"]
SQL = """
CREATE FUNCTION projects_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
""" + "".join(
    f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON {t} "
    "FOR EACH ROW EXECUTE FUNCTION projects_refuse_change();\n"
    for t in TABLES
) + (
    "CREATE TRIGGER projects_progressnote_no_update BEFORE UPDATE ON projects_progressnote "
    "FOR EACH ROW EXECUTE FUNCTION projects_refuse_change();\n"
)
REVERSE = (
    "DROP TRIGGER IF EXISTS projects_progressnote_no_update ON projects_progressnote;\n"
    + "".join(f"DROP TRIGGER IF EXISTS {t}_no_delete ON {t};\n" for t in TABLES)
    + "DROP FUNCTION IF EXISTS projects_refuse_change();"
)


class Migration(migrations.Migration):
    dependencies = [("projects", "0001_slice20")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
