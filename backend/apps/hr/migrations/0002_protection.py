"""Employees, their personal tier and leave are never deleted (D-151). Seeds starting leave
types; the entitlement figures are starting values for the Home to confirm, not legal advice."""

from django.db import migrations

SQL = """
CREATE FUNCTION hr_refuse_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is protected: records are never deleted', TG_TABLE_NAME;
END;
$$;
CREATE TRIGGER hr_employee_no_delete BEFORE DELETE ON hr_employee
    FOR EACH ROW EXECUTE FUNCTION hr_refuse_delete();
CREATE TRIGGER hr_employeesensitive_no_delete BEFORE DELETE ON hr_employeesensitive
    FOR EACH ROW EXECUTE FUNCTION hr_refuse_delete();
CREATE TRIGGER hr_leaverequest_no_delete BEFORE DELETE ON hr_leaverequest
    FOR EACH ROW EXECUTE FUNCTION hr_refuse_delete();
"""
REVERSE = """
DROP TRIGGER IF EXISTS hr_leaverequest_no_delete ON hr_leaverequest;
DROP TRIGGER IF EXISTS hr_employeesensitive_no_delete ON hr_employeesensitive;
DROP TRIGGER IF EXISTS hr_employee_no_delete ON hr_employee;
DROP FUNCTION IF EXISTS hr_refuse_delete();
"""

STARTING = [
    ("Annual leave", 28),
    ("Sick leave", None),
    ("Maternity leave", None),
    ("Paternity leave", None),
    ("Compassionate leave", None),
    ("Unpaid leave", None),
]


def seed(apps, schema_editor):
    LeaveType = apps.get_model("hr", "LeaveType")
    if not LeaveType.objects.exists():
        for name, days in STARTING:
            LeaveType.objects.create(name=name, annual_days=days)


class Migration(migrations.Migration):
    dependencies = [("hr", "0001_initial")]
    operations = [
        migrations.RunSQL(SQL, REVERSE),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
