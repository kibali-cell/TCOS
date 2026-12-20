"""Slice 13: the Safeguarding module and the Safeguarding Lead role (D-126).

Creates the new permissions and role (only if missing) and adds the "may report a concern"
grant (safeguarding CREATE) to the seeded Social Welfare, Education and Medical roles. Edited
roles are otherwise left alone. Reverse removes only what this migration added.
"""

from django.db import migrations

from apps.rbac.seed import seed

REPORTERS = ("SOCIAL_WELFARE_OFFICER", "EDUCATION_OFFICER", "MEDICAL_OFFICER")


def forwards(apps, schema_editor):
    Permission = apps.get_model("rbac", "Permission")
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    seed(Permission, Role, RolePermission)
    permission = Permission.objects.get(module="safeguarding", action="CREATE")
    for role in Role.objects.filter(code__in=REPORTERS, is_system=True):
        RolePermission.objects.get_or_create(
            role=role, permission=permission, defaults={"scope": "ALL"}
        )


def backwards(apps, schema_editor):
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    Permission = apps.get_model("rbac", "Permission")
    RolePermission.objects.filter(
        role__code__in=REPORTERS, permission__module="safeguarding", permission__action="CREATE"
    ).delete()
    lead = Role.objects.filter(code="SAFEGUARDING_LEAD", is_system=True).first()
    if lead is not None:
        RolePermission.objects.filter(role=lead).delete()
        lead.delete()
    Permission.objects.filter(module="safeguarding").delete()


class Migration(migrations.Migration):
    dependencies = [("rbac", "0005_hr_narrowing_and_auditor")]
    operations = [migrations.RunPython(forwards, backwards)]
