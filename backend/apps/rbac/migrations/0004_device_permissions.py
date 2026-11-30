"""Slice 8: add the devices and sync_review permissions, and give them to the roles that hold
them by default (Administrator and Executive Director).

Seeding never touches an existing role's grants, so installs created before Slice 8 need this
additive step. It only ADDS grants that are missing; it never changes or removes anything an
owner edited. Reverse is a no-op (never delete grants silently).
"""

from django.db import migrations

from apps.rbac.seed import default_grants, seed

ROLES = ("ADMINISTRATOR", "EXECUTIVE_DIRECTOR")
MODULES = ("devices", "sync_review")


def forwards(apps, schema_editor):
    Permission = apps.get_model("rbac", "Permission")
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    seed(Permission, Role, RolePermission)  # creates the missing permissions only
    for code in ROLES:
        role = Role.objects.filter(code=code).first()
        if role is None:
            continue
        for module, action, scope in default_grants(code):
            if module not in MODULES:
                continue
            permission = Permission.objects.get(module=module, action=action)
            RolePermission.objects.get_or_create(
                role=role, permission=permission, defaults={"scope": scope}
            )


class Migration(migrations.Migration):
    dependencies = [("rbac", "0003_slice7")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
