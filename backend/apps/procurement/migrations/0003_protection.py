"""Suppliers, requisitions, orders and goods received notes are never deleted (D-162)."""

from django.db import migrations

TABLES = [
    "procurement_supplier",
    "procurement_requisition",
    "procurement_requisitionline",
    "procurement_purchaseorder",
    "procurement_orderline",
    "procurement_goodsreceipt",
    "procurement_receiptline",
]
SQL = """
CREATE FUNCTION procurement_refuse_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: records are never deleted', TG_TABLE_NAME;
END;
$$;
""" + "".join(
    f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON {t} "
    "FOR EACH ROW EXECUTE FUNCTION procurement_refuse_delete();\n"
    for t in TABLES
)
REVERSE = "".join(f"DROP TRIGGER IF EXISTS {t}_no_delete ON {t};\n" for t in TABLES) + (
    "DROP FUNCTION IF EXISTS procurement_refuse_delete();\n"
)


class Migration(migrations.Migration):
    dependencies = [("procurement", "0002_initial"), ("stores", "0002_protection")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
