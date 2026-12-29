"""Quotations are never deleted (D-168)."""

from django.db import migrations

SQL = (
    "CREATE TRIGGER procurement_quotation_no_delete BEFORE DELETE ON procurement_quotation "
    "FOR EACH ROW EXECUTE FUNCTION procurement_refuse_delete();"
)
REVERSE = "DROP TRIGGER IF EXISTS procurement_quotation_no_delete ON procurement_quotation;"


class Migration(migrations.Migration):
    dependencies = [("procurement", "0004_d167_to_d170")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
