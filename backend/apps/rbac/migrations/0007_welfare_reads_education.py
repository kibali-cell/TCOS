"""D-139: the seeded Social Welfare Officer role may read education progress (education VIEW).

Added only to the system-seeded role, only if missing; edited roles are otherwise left alone.
Reverse removes only that grant.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    Permission = apps.get_model("rbac", "Permission")
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    permission = Permission.objects.get(module="education", action="VIEW")
    for role in Role.objects.filter(code="SOCIAL_WELFARE_OFFICER", is_system=True):
        RolePermission.objects.get_or_create(
            role=role, permission=permission, defaults={"scope": "ALL"}
        )


def backwards(apps, schema_editor):
    RolePermission = apps.get_model("rbac", "RolePermission")
    RolePermission.objects.filter(
        role__code="SOCIAL_WELFARE_OFFICER",
        role__is_system=True,
        permission__module="education",
        permission__action="VIEW",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("rbac", "0006_safeguarding")]
    operations = [migrations.RunPython(forwards, backwards)]
