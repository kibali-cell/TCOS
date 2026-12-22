"""D-147: the Finance Approver role (created if missing; existing roles untouched).
Reverse removes only that role and its grants."""

from django.db import migrations

from apps.rbac.seed import seed


def forwards(apps, schema_editor):
    seed(
        apps.get_model("rbac", "Permission"),
        apps.get_model("rbac", "Role"),
        apps.get_model("rbac", "RolePermission"),
    )


def backwards(apps, schema_editor):
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    role = Role.objects.filter(code="FINANCE_APPROVER", is_system=True).first()
    if role is not None:
        RolePermission.objects.filter(role=role).delete()
        role.delete()


class Migration(migrations.Migration):
    dependencies = [("rbac", "0007_welfare_reads_education")]
    operations = [migrations.RunPython(forwards, backwards)]
