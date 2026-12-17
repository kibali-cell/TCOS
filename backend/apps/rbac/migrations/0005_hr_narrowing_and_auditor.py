"""Owner decisions D-120 and D-121.

* Adds the Independent Auditor role (created only if missing).
* Removes the system user-list grant (``users`` VIEW, scope ALL) from the seeded HR Officer role.
  HR keeps the ``hr`` module. This is a deliberate narrowing the owner asked for; it only touches
  that one grant on the seeded role, so any other edits an administrator made are kept. The
  change is recorded in docs/DECISIONS.md. Reverse restores the grant.
"""

from django.db import migrations

from apps.rbac.seed import seed


def forwards(apps, schema_editor):
    Permission = apps.get_model("rbac", "Permission")
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    seed(Permission, Role, RolePermission)
    hr = Role.objects.filter(code="HR_OFFICER", is_system=True).first()
    if hr is not None:
        RolePermission.objects.filter(
            role=hr, permission__module="users", permission__action="VIEW"
        ).delete()


def backwards(apps, schema_editor):
    Permission = apps.get_model("rbac", "Permission")
    Role = apps.get_model("rbac", "Role")
    RolePermission = apps.get_model("rbac", "RolePermission")
    hr = Role.objects.filter(code="HR_OFFICER", is_system=True).first()
    if hr is not None:
        permission = Permission.objects.get(module="users", action="VIEW")
        RolePermission.objects.get_or_create(
            role=hr, permission=permission, defaults={"scope": "ALL"}
        )


class Migration(migrations.Migration):
    dependencies = [("rbac", "0004_device_permissions")]
    operations = [migrations.RunPython(forwards, backwards)]
