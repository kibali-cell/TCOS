"""The stock ledger is append-only (D-161); items are archived, never deleted."""

from django.db import migrations

SQL = """
CREATE FUNCTION stores_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
CREATE TRIGGER stores_stockmovement_no_change BEFORE UPDATE OR DELETE ON stores_stockmovement
    FOR EACH ROW EXECUTE FUNCTION stores_refuse_change();
CREATE TRIGGER stores_stockmovement_no_truncate BEFORE TRUNCATE ON stores_stockmovement
    FOR EACH STATEMENT EXECUTE FUNCTION stores_refuse_change();
CREATE TRIGGER stores_item_no_delete BEFORE DELETE ON stores_item
    FOR EACH ROW EXECUTE FUNCTION stores_refuse_change();
"""
REVERSE = """
DROP TRIGGER IF EXISTS stores_item_no_delete ON stores_item;
DROP TRIGGER IF EXISTS stores_stockmovement_no_truncate ON stores_stockmovement;
DROP TRIGGER IF EXISTS stores_stockmovement_no_change ON stores_stockmovement;
DROP FUNCTION IF EXISTS stores_refuse_change();
"""


class Migration(migrations.Migration):
    dependencies = [("stores", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
