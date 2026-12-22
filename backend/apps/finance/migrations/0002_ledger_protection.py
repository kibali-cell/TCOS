"""The ledger is append-only (rule 5, D-141); accounts and categories are never deleted.
Also seeds a starting list of categories, which the Finance Officer may extend (never required
to use). Salaries is marked as payroll so the TZS policy can treat it as always high risk."""

from django.db import migrations

SQL = """
CREATE FUNCTION finance_refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
CREATE TRIGGER finance_ledgerentry_no_change BEFORE UPDATE OR DELETE ON finance_ledgerentry
    FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();
CREATE TRIGGER finance_ledgerentry_no_truncate BEFORE TRUNCATE ON finance_ledgerentry
    FOR EACH STATEMENT EXECUTE FUNCTION finance_refuse_change();
CREATE TRIGGER finance_account_no_delete BEFORE DELETE ON finance_account
    FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();
CREATE TRIGGER finance_category_no_delete BEFORE DELETE ON finance_category
    FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();
"""
REVERSE = """
DROP TRIGGER IF EXISTS finance_category_no_delete ON finance_category;
DROP TRIGGER IF EXISTS finance_account_no_delete ON finance_account;
DROP TRIGGER IF EXISTS finance_ledgerentry_no_truncate ON finance_ledgerentry;
DROP TRIGGER IF EXISTS finance_ledgerentry_no_change ON finance_ledgerentry;
DROP FUNCTION IF EXISTS finance_refuse_change();
"""

STARTING = [
    ("Donations", "INCOME", ""),
    ("Grants", "INCOME", ""),
    ("Fundraising", "INCOME", ""),
    ("Other income", "INCOME", ""),
    ("Food and supplies", "EXPENSE", ""),
    ("Utilities", "EXPENSE", ""),
    ("School costs", "EXPENSE", ""),
    ("Medical costs", "EXPENSE", ""),
    ("Salaries", "EXPENSE", "PAYROLL"),
    ("Transport", "EXPENSE", ""),
    ("Maintenance", "EXPENSE", ""),
    ("Other expenses", "EXPENSE", ""),
]


def seed(apps, schema_editor):
    Category = apps.get_model("finance", "Category")
    if not Category.objects.exists():
        for name, kind, risk in STARTING:
            Category.objects.create(name=name, kind=kind, risk_kind=risk)


class Migration(migrations.Migration):
    dependencies = [("finance", "0001_initial")]
    operations = [
        migrations.RunSQL(SQL, REVERSE),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
