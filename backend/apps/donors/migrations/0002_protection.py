"""Donor records are archived, never deleted; the communication log is never edited."""

from django.db import migrations

TABLES = ["donors_donor", "donors_pledge", "donors_contribution", "donors_communication"]
SQL = """
CREATE FUNCTION donors_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
""" + "".join(
    f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON {t} "
    "FOR EACH ROW EXECUTE FUNCTION donors_refuse_change();\n"
    for t in TABLES
) + (
    "CREATE TRIGGER donors_communication_no_update BEFORE UPDATE ON donors_communication "
    "FOR EACH ROW EXECUTE FUNCTION donors_refuse_change();\n"
)
REVERSE = (
    "DROP TRIGGER IF EXISTS donors_communication_no_update ON donors_communication;\n"
    + "".join(f"DROP TRIGGER IF EXISTS {t}_no_delete ON {t};\n" for t in TABLES)
    + "DROP FUNCTION IF EXISTS donors_refuse_change();"
)


class Migration(migrations.Migration):
    dependencies = [("donors", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
