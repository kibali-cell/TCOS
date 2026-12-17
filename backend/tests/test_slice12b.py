# ruff: noqa: F811
"""Slice 12b: the owner's final directions (D-116 to D-122), each proved by a test.

* HR sees staff and employment records, not the system user list, roles or security settings.
* An Independent Auditor may review held changes and figures, never their own work.
* An accepted held change keeps three separate identities in the audit trail.
* Two-factor follows permissions, so a donor with ordinary own-data access is exempt and any
  donor given sensitive, financial or administrative permissions is not.
"""

import importlib

import pytest

from apps.accounts import twofactor
from apps.approvals.models import ApprovalRequest
from apps.audit.models import AuditEvent
from apps.core.models import ReferenceFigure
from apps.devices.models import QuarantinedChange
from apps.rbac import permissions as rbac
from apps.rbac.models import Permission, Role, RolePermission, UserRole
from tests.conftest import PASSWORD, give_role, post
from tests.test_slice11 import decide_held, held, world  # noqa: F401

pytestmark = pytest.mark.django_db

FIG = "/api/v1/dashboard/reference-figures/"


@pytest.fixture
def strict(settings):
    settings.TCOS_PERMISSION_2FA = True


# --- D-121 HR Officer ---------------------------------------------------------------------------


def test_hr_keeps_staff_records_but_has_no_user_or_security_permissions(make_user):
    hr = make_user("hr.person")
    give_role(hr, "HR_OFFICER")
    assert rbac.can(hr, "hr", "VIEW") and rbac.can(hr, "hr", "EDIT")
    for action in ("VIEW", "CREATE", "EDIT", "DELETE", "MANAGE_USERS", "EXPORT"):
        assert not rbac.can(hr, "users", action)
    for module in ("administration", "audit", "devices", "sync_review"):
        assert not rbac.can(hr, module, "VIEW"), module


def test_hr_cannot_reach_the_user_list_roles_or_security_actions_over_the_api(staff, make_user):
    target = make_user("someone")
    _, hr = staff("HR_OFFICER", username="hr.one")
    assert hr.get("/api/v1/users/").status_code == 403
    assert hr.get(f"/api/v1/users/{target.pk}/").status_code == 403
    assert hr.get("/api/v1/rbac/roles/").status_code == 403
    assert post(hr, f"/api/v1/users/{target.pk}/send-reset-link/", {}).status_code == 403
    assert post(hr, f"/api/v1/users/{target.pk}/status/", {"status": "INACTIVE"}).status_code == 403
    assert hr.get("/api/v1/devices/").status_code == 403
    assert hr.get("/api/v1/devices/quarantine/").status_code == 403


def test_the_migration_removes_the_old_hr_user_list_grant_and_can_be_reversed():
    migration = importlib.import_module("apps.rbac.migrations.0005_hr_narrowing_and_auditor")
    from django.apps import apps as real_apps

    hr = Role.objects.get(code="HR_OFFICER")
    permission = Permission.objects.get(module="users", action="VIEW")
    RolePermission.objects.create(role=hr, permission=permission, scope="ALL")  # an old install
    migration.forwards(real_apps, None)
    assert not RolePermission.objects.filter(role=hr, permission=permission).exists()
    assert RolePermission.objects.filter(role=hr, permission__module="hr").exists()  # kept
    migration.backwards(real_apps, None)
    assert RolePermission.objects.filter(role=hr, permission=permission, scope="ALL").exists()


# --- D-120 Independent Auditor ------------------------------------------------------------------


def test_the_auditor_role_is_seeded_narrow_and_requires_two_factor(strict, make_user):
    role = Role.objects.get(code="INDEPENDENT_AUDITOR")
    assert role.is_system
    cells = {(g.permission.module, g.permission.action) for g in role.grants.all()}
    assert cells >= {("audit", "VIEW"), ("sync_review", "VIEW"), ("sync_review", "APPROVE")}
    assert not any(m in ("finance", "users", "medical", "children") for m, _ in cells)
    auditor = make_user("auditor.one")
    give_role(auditor, "INDEPENDENT_AUDITOR")
    assert twofactor.is_required(auditor)


def test_an_auditor_can_review_held_changes_and_the_reviewer_may_not_be_the_author(
    world, held, staff, make_user
):
    _, auditor = staff("INDEPENDENT_AUDITOR", username="auditor.two")
    assert auditor.get("/api/v1/users/").status_code == 403  # sees nothing else
    assert decide_held(auditor, held["create"], note="").status_code == 400  # a reason is needed
    assert decide_held(auditor, held["create"]).status_code == 200
    # The owner of the device can never review it, even if she is made an auditor too.
    give_role(world["user"], "INDEPENDENT_AUDITOR")
    assert decide_held(world["c"], held["submit"]).status_code in (401, 403)
    row = QuarantinedChange.objects.get(pk=held["submit"].pk)
    assert row.review_status == "PENDING"


def test_the_independent_reviewer_of_a_figure_can_be_an_auditor_but_not_the_preparer(people_12b):
    figure = ReferenceFigure.objects.get(pk="total_children")
    figure.last_changed_by = people_12b["auditor"][0]
    figure.save()
    assert verify(people_12b["auditor"][1]).status_code == 403  # prepared it themselves
    figure.last_changed_by = people_12b["admin"][0]
    figure.save()
    assert verify(people_12b["ed"][1]).status_code == 200  # the Director's own half
    second = verify(people_12b["auditor"][1])
    assert second.status_code == 200 and second.json()["is_verified"] is True
    capacities = {v["capacity"] for v in second.json()["verifications"]}
    assert capacities == {"EXECUTIVE_DIRECTOR", "INDEPENDENT_REVIEWER"}


def test_an_auditor_who_is_also_the_director_cannot_be_the_independent_reviewer(people_12b):
    from apps.dashboard.figures import capacities_open_to

    both = people_12b["ed"][0]
    give_role(both, "INDEPENDENT_AUDITOR")
    figure = ReferenceFigure.objects.get(pk="total_children")
    assert capacities_open_to(both, figure) == ["EXECUTIVE_DIRECTOR"]  # never the reviewer
    assert capacities_open_to(people_12b["auditor"][0], figure) == ["INDEPENDENT_REVIEWER"]


@pytest.fixture
def people_12b(staff):
    return {
        "admin": staff("ADMINISTRATOR", username="admin12b"),
        "ed": staff("EXECUTIVE_DIRECTOR", username="director12b"),
        "auditor": staff("INDEPENDENT_AUDITOR", username="auditor12b"),
    }


def verify(client, key="total_children"):
    return post(
        client,
        f"{FIG}{key}/verify/",
        {"evidence": "Checked against the admissions register", "password": PASSWORD},
    )


# --- D-116 three audit identities ---------------------------------------------------------------


def test_an_accepted_held_change_is_the_authors_and_the_audit_names_three_parties(
    world, held, staff
):
    _, auditor = staff("INDEPENDENT_AUDITOR", username="auditor.three")
    assert decide_held(auditor, held["create"]).status_code == 200
    request = ApprovalRequest.objects.get(pk=held["rid"])
    assert request.requester_id == world["user"].pk  # the author, never the reviewer
    reviewer = auditor_user("auditor.three")
    event = AuditEvent.objects.get(
        event_type="QUARANTINE_APPLIED", object_id=str(held["create"].pk)
    )
    meta = event.metadata
    assert event.actor_id == reviewer.pk  # who clicked: the approver
    assert meta["original_author"] == str(world["user"].pk)
    assert meta["approved_by"] == str(reviewer.pk)
    assert meta["applied_by"].startswith("system")
    assert meta["device"] == str(world["device"].pk) and meta["change_id"] == str(held["create"].pk)
    assert meta["outcome"] in ("APPLIED", "MERGED") and meta["approved_at"]
    assert len({meta["original_author"], meta["approved_by"], meta["applied_by"]}) == 3


def test_a_refused_apply_and_a_discard_also_name_the_original_author(world, held, staff):
    _, auditor = staff("INDEPENDENT_AUDITOR", username="auditor.four")
    assert decide_held(auditor, held["submit"]).status_code == 400  # record does not exist yet
    refused = AuditEvent.objects.get(event_type="QUARANTINE_APPLY_REFUSED")
    assert refused.metadata["original_author"] == str(world["user"].pk)
    assert refused.metadata["approved_by"] == str(auditor_user("auditor.four").pk)
    assert decide_held(auditor, held["create"], decision="DISCARDED").status_code == 200
    discarded = AuditEvent.objects.get(event_type="QUARANTINE_DECIDED")
    assert discarded.metadata["original_author"] == str(world["user"].pk)
    assert discarded.metadata["approved_by"] == str(auditor_user("auditor.four").pk)
    assert not ApprovalRequest.objects.exists()


def auditor_user(username):
    from apps.accounts.models import User

    return User.objects.get(username=username)


# --- D-122 donors and two-factor, by permission --------------------------------------------------


def donor_role(code, *cells):
    role = Role.objects.create(code=code, name=code.title())
    for module, action, scope in cells:
        RolePermission.objects.create(
            role=role, permission=Permission.objects.get(module=module, action=action), scope=scope
        )
    return role


def test_an_ordinary_donor_with_only_their_own_giving_is_not_required_to_use_two_factor(
    strict, make_user
):
    role = donor_role("DONOR_ORDINARY", ("donors", "VIEW", "OWN"))
    donor = make_user("donor.one")
    UserRole.objects.create(user=donor, role=role)
    assert twofactor.required_reasons(donor) == []
    assert twofactor.is_required(donor) is False


@pytest.mark.parametrize(
    "cells",
    [
        [("donors", "VIEW", "OWN"), ("finance", "VIEW", "ALL")],  # sensitive financial records
        [("donors", "VIEW", "OWN"), ("users", "MANAGE_USERS", "ALL")],  # administrative function
        [("donors", "VIEW", "OWN"), ("audit", "VIEW", "ALL")],  # privileged data
        [("donors", "VIEW", "OWN"), ("donors", "EXPORT", "ALL")],  # exporting data
        [("donors", "VIEW", "OWN"), ("administration", "VIEW", "ALL")],
    ],
)
def test_a_donor_account_with_sensitive_permissions_must_use_two_factor(strict, make_user, cells):
    role = donor_role("DONOR_PLUS", *cells)
    donor = make_user("donor.two")
    UserRole.objects.create(user=donor, role=role)
    assert twofactor.is_required(donor)
    assert twofactor.required_reasons(donor)


def test_the_rule_ignores_the_role_name(strict, make_user):
    """A role called anything is judged by what it can do (D-096, D-122)."""
    harmless = donor_role("FINANCE_DONOR_FRIENDS", ("donors", "VIEW", "OWN"))
    risky = donor_role("DONOR", ("donors", "VIEW", "OWN"), ("finance", "EDIT", "ALL"))
    a, b = make_user("name.a"), make_user("name.b")
    UserRole.objects.create(user=a, role=harmless)
    UserRole.objects.create(user=b, role=risky)
    assert not twofactor.is_required(a)  # a scary name does not matter
    assert twofactor.is_required(b)  # a plain name does not hide a risky permission


def test_a_donor_who_gains_a_sensitive_permission_later_becomes_subject_to_the_rule(
    strict, make_user
):
    role = donor_role("DONOR_GROWS", ("donors", "VIEW", "OWN"))
    donor = make_user("donor.three")
    UserRole.objects.create(user=donor, role=role)
    assert not twofactor.is_required(donor)
    RolePermission.objects.create(
        role=role, permission=Permission.objects.get(module="finance", action="VIEW"), scope="ALL"
    )
    assert twofactor.is_required(donor)
    assert twofactor.setup_blocked(donor)  # must set it up before doing anything else
