"""Protects grading scales (D-140) and seeds the three usual assessment types.

* grade bands cannot be changed or deleted, and scales cannot be deleted: a new scale version
  replaces the old one, so every stored grade can be traced to the scale that produced it.
  (Only a scale's ``is_active`` flag may change, to retire it.)
* seeded assessment types: Examination, Test, Assignment (only if there are none).
"""

from django.db import migrations

SQL = """
CREATE TRIGGER education_gradeband_no_change BEFORE UPDATE OR DELETE ON education_gradeband
    FOR EACH ROW EXECUTE FUNCTION education_refuse_change();
CREATE TRIGGER education_gradeband_no_truncate BEFORE TRUNCATE ON education_gradeband
    FOR EACH STATEMENT EXECUTE FUNCTION education_refuse_change();
CREATE TRIGGER education_gradescale_no_delete BEFORE DELETE ON education_gradescale
    FOR EACH ROW EXECUTE FUNCTION education_refuse_change();
CREATE TRIGGER education_assessmenttype_no_delete BEFORE DELETE ON education_assessmenttype
    FOR EACH ROW EXECUTE FUNCTION education_refuse_change();
"""
REVERSE = """
DROP TRIGGER IF EXISTS education_assessmenttype_no_delete ON education_assessmenttype;
DROP TRIGGER IF EXISTS education_gradescale_no_delete ON education_gradescale;
DROP TRIGGER IF EXISTS education_gradeband_no_truncate ON education_gradeband;
DROP TRIGGER IF EXISTS education_gradeband_no_change ON education_gradeband;
"""


def seed_types(apps, schema_editor):
    AssessmentType = apps.get_model("education", "AssessmentType")
    if not AssessmentType.objects.exists():
        for name in ("Examination", "Test", "Assignment"):
            AssessmentType.objects.create(name=name)


class Migration(migrations.Migration):
    dependencies = [("education", "0003_grading")]
    operations = [
        migrations.RunSQL(SQL, REVERSE),
        migrations.RunPython(seed_types, migrations.RunPython.noop),
    ]
