"""Governance changes of 27 November 2026 (D-095 to D-099): the people directory, two-person
verification of reference figures, the designated Board representative, approval of two-factor
resets, and permission-based two-factor."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import board, twofactor
from apps.accounts.models import BoardRepresentative, TwoFactor, User, UserSession
from apps.audit.models import AuditEvent
from apps.core.models import ReferenceFigure, ReferenceFigureVerification
from apps.organisation.models import Department, Position, StaffAssignment
from apps.rbac.models import Permission, Role, RolePermission, UserRole
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, give_role, post, sign_in

REQ = "/api/v1/approvals/"
FIG = "/api/v1/dashboard/reference-figures/"


def enable_2fa(user):
    TwoFactor.objects.get_or_create(
        user=user, defaults={"secret_encrypted": "x", "confirmed_at": timezone.now()}
    )
    return user


@pytest.fixture
def people(staff):
    """Signed-in holders of the roles that matter here."""
    return {
        "admin": staff("ADMINISTRATOR", username="admin1"),
        "admin2": staff("ADMINISTRATOR", username="admin2"),
        "ed": staff("EXECUTIVE_DIRECTOR", username="director"),
        "chair": staff("BOARD_MEMBER", username="chair"),
        "member": staff("BOARD_MEMBER", username="member2"),
        "finance": staff("FINANCE_OFFICER", username="finance1"),
    }


# --- People directory (D-095) -------------------------------------------------------------------


@pytest.fixture
def organisation(make_user):
    dept = Department.objects.create(code="FINX", name="Finance Unit X")
    pos = Position.objects.create(department=dept, title="Accountant")
    person = make_user("secretname", full_name="Neema Accountant", department=dept)
    StaffAssignment.objects.create(
        user=person,
        position=pos,
        department=dept,
        is_primary=True,
        start_date=timezone.localdate(),
    )
    return person


def test_board_member_gets_only_name_position_department(staff, organisation):
    _user, client = staff("BOARD_MEMBER", username="boardone")
    r = client.get("/api/v1/organisation/people/?q=neema")
    assert r.status_code == 200
    assert r.json()["results"] == [
        {
            "id": str(organisation.pk),
            "full_name": "Neema Accountant",
            "position": "Accountant",
            "department": "Finance Unit X",
        }
    ]
    text = str(client.get("/api/v1/organisation/people/").json())
    assert "secretname" not in text and "@example.org" not in text


def test_board_member_cannot_search_by_username_or_reach_the_user_list(staff, organisation):
    _user, client = staff("BOARD_MEMBER", username="boardone")
    assert client.get("/api/v1/organisation/people/?q=secretname").json()["results"] == []
    assert client.get("/api/v1/organisation/people/?q=accountant").json()["count"] == 1
    assert client.get("/api/v1/users/").status_code == 403
    assert client.get(f"/api/v1/users/{organisation.pk}/").status_code == 403


def test_board_member_never_sees_usernames_anywhere_in_the_organisation_screens(
    staff, organisation
):
    _user, client = staff("BOARD_MEMBER", username="boardone")
    for path in ("people/", "assignments/", "tree/", "departments/", "positions/"):
        r = client.get(f"/api/v1/organisation/{path}")
        assert r.status_code == 200, path
        assert "secretname" not in r.content.decode(), path
    assert client.get("/api/v1/organisation/assignments/?q=secretname").json()["count"] == 0


@pytest.mark.parametrize("code", ["ADMINISTRATOR", "EXECUTIVE_DIRECTOR"])
def test_administrator_and_director_keep_full_search(staff, organisation, code):
    _user, client = staff(code, username="fullone")
    r = client.get("/api/v1/organisation/people/?q=secretname")
    assert r.json()["results"][0]["username"] == "secretname"
    assert client.get("/api/v1/users/?q=secretname").json()["count"] == 1


def test_new_role_with_only_organisation_view_gets_the_limited_directory(staff, organisation):
    role = Role.objects.create(code="OBSERVER", name="Observer")
    perm = Permission.objects.get(module="administration", action="VIEW")
    RolePermission.objects.create(role=role, permission=perm, scope="ALL")
    user, client = staff(username="observer1")
    UserRole.objects.create(user=user, role=role)
    results = client.get("/api/v1/organisation/people/?q=neema").json()["results"]
    assert set(results[0]) == {"id", "full_name", "position", "department"}


def test_department_scoped_user_view_stays_in_scope(staff, departments, make_user):
    role = Role.objects.create(code="DEPT_LEAD", name="Dept lead")
    for module, action in (("administration", "VIEW"), ("users", "VIEW")):
        RolePermission.objects.create(
            role=role,
            permission=Permission.objects.get(module=module, action=action),
            scope="ALL" if module == "administration" else "DEPARTMENT",
        )
    lead, client = staff(username="lead1", department=departments["A"])
    UserRole.objects.create(user=lead, role=role)
    make_user("inside", full_name="Inside Person", department=departments["A"])
    make_user("outside", full_name="Outside Person", department=departments["B"])
    names = [p["full_name"] for p in client.get("/api/v1/organisation/people/").json()["results"]]
    assert "Inside Person" in names and "Outside Person" not in names


# --- Reference figures (D-097) ------------------------------------------------------------------


def verify(client, key="total_children", evidence="Checked against the admissions register", **kw):
    return post(
        client,
        f"{FIG}{key}/verify/",
        {"evidence": evidence, "password": kw.get("password", PASSWORD)},
    )


def test_figures_start_unverified(people):
    _user, client = people["ed"]
    rows = client.get(FIG).json()["results"]
    assert {r["key"] for r in rows} >= {"total_children", "total_employees"}
    assert all(not r["is_verified"] for r in rows)
    assert rows[0]["waiting_for"] == ["Executive Director", "Independent reviewer"]


def test_two_different_people_must_both_verify(people):
    _ed, ed_client = people["ed"]
    _board, board_client = people["chair"]
    first = verify(ed_client)
    assert first.status_code == 200
    assert first.json()["is_verified"] is False
    assert first.json()["waiting_for"] == ["Independent reviewer"]
    second = verify(board_client)
    assert second.status_code == 200
    body = second.json()
    assert body["is_verified"] is True and body["verified_at"]
    assert {v["capacity"] for v in body["verifications"]} == {
        "EXECUTIVE_DIRECTOR",
        "INDEPENDENT_REVIEWER",
    }
    assert {v["by"] for v in body["verifications"]} == {
        User.objects.get(username="director").full_name,
        User.objects.get(username="chair").full_name,
    }
    assert ReferenceFigure.objects.get(pk="total_children").is_verified is True
    assert ReferenceFigure.objects.get(pk="total_employees").is_verified is False


def test_dashboard_labels_follow_verification(people):
    _ed, ed_client = people["ed"]
    _b, board_client = people["chair"]
    verify(ed_client)
    assert "not yet verified" in str(ed_client.get("/api/v1/dashboard/").json()).lower()
    verify(board_client)
    figure = ReferenceFigure.objects.get(pk="total_children")
    assert figure.is_verified and figure.verified_at


def test_one_person_cannot_give_both_verifications(staff):
    user, client = staff("EXECUTIVE_DIRECTOR", "BOARD_MEMBER", username="both")
    assert verify(client).status_code == 200
    assert verify(client).status_code == 403
    assert ReferenceFigure.objects.get(pk="total_children").is_verified is False


def test_only_the_director_and_board_members_can_verify(people, staff):
    for name in ("admin", "finance"):
        assert verify(people[name][1]).status_code == 403
    assert not ReferenceFigureVerification.objects.exists()


def test_second_director_style_duplicate_is_refused(people, staff):
    _u, other_ed = staff("EXECUTIVE_DIRECTOR", username="director2")
    assert verify(people["ed"][1]).status_code == 200
    assert verify(other_ed).status_code == 403  # the ED slot is already taken


def test_verification_needs_password_and_evidence(people):
    client = people["ed"][1]
    assert verify(client, password="wrong").status_code == 400
    assert verify(client, evidence="ok").status_code == 400
    assert not ReferenceFigureVerification.objects.exists()


def test_changing_a_number_voids_verification(people):
    verify(people["ed"][1])
    verify(people["chair"][1])
    r = post(
        people["admin"][1],
        f"{FIG}total_children/change/",
        {"value": 88, "reason": "Recount found three more children"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["value"] == 88 and body["is_verified"] is False and body["verifications"] == []
    assert ReferenceFigureVerification.objects.filter(voided_at__isnull=False).count() == 2
    assert AuditEvent.objects.filter(event_type="REFERENCE_FIGURE_CHANGED").count() == 1


def test_the_person_who_changed_the_number_cannot_be_the_reviewer(people):
    figure = ReferenceFigure.objects.get(pk="total_children")
    figure.last_changed_by = User.objects.get(username="chair")
    figure.save()
    assert verify(people["chair"][1]).status_code == 403
    assert verify(people["member"][1]).status_code == 200


def test_correcting_a_figure_is_permission_checked_and_needs_a_reason(people):
    assert (
        post(people["finance"][1], f"{FIG}total_children/change/", {"value": 9}).status_code == 403
    )
    admin = people["admin"][1]
    assert (
        post(admin, f"{FIG}total_children/change/", {"value": 9, "reason": "x"}).status_code == 400
    )
    assert (
        post(
            admin, f"{FIG}total_children/change/", {"value": 85, "reason": "same number!"}
        ).status_code
        == 400
    )


def test_verification_is_audited_with_capacity(people):
    verify(people["ed"][1])
    verify(people["chair"][1])
    events = AuditEvent.objects.filter(event_type="REFERENCE_FIGURE_VERIFIED").order_by("id")
    assert [e.metadata["capacity"] for e in events] == [
        "EXECUTIVE_DIRECTOR",
        "INDEPENDENT_REVIEWER",
    ]
    assert [e.metadata["fully_verified"] for e in events] == [False, True]


# --- Board representative (D-098) ---------------------------------------------------------------


def designate(client, user, **extra):
    data = {
        "action": "DESIGNATE",
        "user": str(user.pk),
        "kind": "PRIMARY",
        "reason": "The Board named its Chair as representative.",
    }
    data.update(extra)
    return post(client, REQ + "board-representative/", data)


def decide(client, request_id, what="approve", password=PASSWORD):
    return post(
        client, url("requests", request_id, what), {"comment": "Seen", "password": password}
    )


def make_rep(people, kind="PRIMARY", user_key="chair", **extra):
    r = designate(people["admin"][1], people[user_key][0], kind=kind, **extra)
    assert r.status_code == 201, r.content
    approver = "member" if user_key != "member" else "chair"
    assert decide(people[approver][1], r.json()["id"]).status_code == 200
    return BoardRepresentative.objects.get(request_number=r.json()["request_number"])


def test_administrator_asks_and_another_board_member_approves(people):
    r = designate(people["admin"][1], people["chair"][0])
    assert r.status_code == 201
    assert r.json()["status"] in ("SUBMITTED", "UNDER_REVIEW")
    assert BoardRepresentative.objects.count() == 0  # nothing until approved
    assert decide(people["member"][1], r.json()["id"]).status_code == 200
    row = BoardRepresentative.objects.get()
    assert row.user.username == "chair" and row.kind == "PRIMARY"
    assert row.request_number == r.json()["request_number"]
    assert row.designated_by.username == "admin1" and row.approved_by.username == "member2"
    assert board.is_active_representative(row.user)
    event = AuditEvent.objects.get(event_type="BOARD_REP_DESIGNATED")
    assert event.metadata["person"] == "chair" and event.metadata["requested_by"] == "admin1"


def test_the_executive_director_cannot_ask_or_approve(people):
    ed = people["ed"][1]
    assert designate(ed, people["chair"][0]).status_code == 403
    r = designate(people["admin"][1], people["chair"][0])
    assert decide(ed, r.json()["id"]).status_code in (403, 404)  # not an approver on this route
    assert BoardRepresentative.objects.count() == 0


def test_nobody_else_can_ask(people):
    assert designate(people["finance"][1], people["chair"][0]).status_code == 403


def test_the_nominee_cannot_approve_their_own_designation(people):
    r = designate(people["admin"][1], people["chair"][0])
    assert decide(people["chair"][1], r.json()["id"]).status_code in (403, 404)
    assert BoardRepresentative.objects.count() == 0


def test_board_member_cannot_nominate_themselves(people):
    assert designate(people["chair"][1], people["chair"][0]).status_code == 403


def test_only_a_current_board_member_who_is_not_the_director_can_be_designated(people, staff):
    assert designate(people["admin"][1], people["finance"][0]).status_code == 400
    assert designate(people["admin"][1], people["ed"][0]).status_code == 400
    both, _ = staff("EXECUTIVE_DIRECTOR", "BOARD_MEMBER", username="bothroles")
    assert designate(people["admin"][1], both).status_code == 400


def test_dates_and_overlaps_are_checked(people):
    today = timezone.localdate()
    bad = designate(
        people["admin"][1],
        people["chair"][0],
        effective_from=str(today),
        effective_to=str(today - timedelta(days=1)),
    )
    assert bad.status_code == 400
    make_rep(people)
    assert designate(people["admin"][1], people["member"][0]).status_code == 400  # same kind
    assert designate(people["admin"][1], people["member"][0], kind="ALTERNATE").status_code == 201


def test_a_scheduled_or_expired_designation_is_not_in_force(people):
    today = timezone.localdate()
    row = make_rep(people)
    row.effective_from = today + timedelta(days=3)
    row.save()
    assert not board.is_active_representative(row.user)
    row.effective_from = today - timedelta(days=10)
    row.effective_to = today - timedelta(days=1)
    row.save()
    assert not board.is_active_representative(row.user)
    row.effective_to = None
    row.save()
    assert board.is_active_representative(row.user)


def test_ending_a_designation_needs_the_board_and_is_audited(people):
    row = make_rep(people)
    r = post(
        people["admin"][1],
        REQ + "board-representative/",
        {"action": "END", "designation": str(row.pk), "reason": "The Chair stepped down."},
    )
    assert r.status_code == 201
    assert decide(people["ed"][1], r.json()["id"]).status_code in (403, 404)
    assert decide(people["member"][1], r.json()["id"]).status_code == 200
    row.refresh_from_db()
    assert row.ended_at and row.ended_by.username == "member2"
    assert not board.is_active_representative(row.user)
    assert AuditEvent.objects.filter(event_type="BOARD_REP_ENDED").count() == 1
    again = post(
        people["admin"][1],
        REQ + "board-representative/",
        {"action": "END", "designation": str(row.pk), "reason": "Ending it again now."},
    )
    assert again.status_code == 400


def test_list_shows_state_history(people):
    make_rep(people)
    rows = people["admin"][1].get(REQ + "board-representative/").json()["results"]
    assert rows[0]["state"] == "ACTIVE" and rows[0]["person"]["full_name"]


# --- Resetting two-factor by approval (D-099) ---------------------------------------------------


@pytest.fixture
def flagged(people):
    """Two-factor is required of these roles (D-085 #12); everyone in ``people`` has set it up,
    as they must have to be working."""
    Role.objects.filter(code__in=["FINANCE_OFFICER", "EXECUTIVE_DIRECTOR", "BOARD_MEMBER"]).update(
        requires_two_factor=True
    )
    for user, _client in people.values():
        enable_2fa(user)


def ask_reset(client, user, **extra):
    data = {
        "user": str(user.pk),
        "identity_check": "Met in person and checked the staff ID card",
        "reason": "Phone was lost on the bus.",
    }
    data.update(extra)
    return post(client, REQ + "two-factor-resets/", data)


def test_reset_of_a_required_person_goes_to_the_director(people, flagged):
    finance = enable_2fa(people["finance"][0])
    r = ask_reset(people["admin"][1], finance)
    assert r.status_code == 201, r.content
    assert r.json()["request_type"] == "TWO_FACTOR_RESET"
    rid = r.json()["id"]
    assert TwoFactor.objects.filter(user=finance).exists()  # nothing happens until approved
    assert decide(people["admin"][1], rid).status_code in (403, 404)  # requester
    assert decide(people["chair"][1], rid).status_code in (403, 404)  # not the route
    assert decide(people["ed"][1], rid, password="wrong").status_code == 400  # HIGH risk
    assert decide(people["ed"][1], rid).status_code == 200
    assert not TwoFactor.objects.filter(user=finance).exists()
    assert not UserSession.objects.filter(user=finance, ended_at__isnull=True).exists()
    event = AuditEvent.objects.get(event_type="TWO_FACTOR_RESET_APPROVED")
    assert event.metadata["approved_by"] == "director"
    assert event.metadata["requested_by"] == "admin1"
    assert "staff ID card" in event.metadata["identity_check"]


def test_a_reset_needs_identity_verification_in_words(people, flagged):
    finance = enable_2fa(people["finance"][0])
    assert ask_reset(people["admin"][1], finance, identity_check="").status_code == 400
    assert ask_reset(people["admin"][1], finance, identity_check="short").status_code == 400
    assert ask_reset(people["admin"][1], finance, reason="x").status_code == 400


def test_who_may_ask_and_for_whom(people, flagged):
    finance = enable_2fa(people["finance"][0])
    assert ask_reset(people["finance"][1], finance).status_code == 403  # no MANAGE_USERS
    assert ask_reset(people["ed"][1], finance).status_code == 403
    assert ask_reset(people["admin"][1], people["admin"][0]).status_code == 403  # self
    not_set_up = people["member"][0]
    TwoFactor.objects.filter(user=not_set_up).delete()
    assert ask_reset(people["admin"][1], not_set_up).status_code == 400  # nothing to reset


def test_a_person_who_does_not_need_two_factor_is_reset_directly(staff, people, flagged):
    keeper, _ = staff("STOREKEEPER", username="keeper1")
    enable_2fa(keeper)
    assert ask_reset(people["admin"][1], keeper).status_code == 400  # use the direct route
    direct = post(people["admin"][1], f"/api/v1/users/{keeper.pk}/reset-two-factor/", {})
    assert direct.status_code == 200
    assert not TwoFactor.objects.filter(user=keeper).exists()


def test_the_direct_reset_is_refused_for_anyone_who_must_use_two_factor(people, flagged):
    finance = enable_2fa(people["finance"][0])
    direct = post(people["admin"][1], f"/api/v1/users/{finance.pk}/reset-two-factor/", {})
    assert direct.status_code == 403
    assert TwoFactor.objects.filter(user=finance).exists()


def test_the_directors_own_reset_needs_the_board_representative(people, flagged):
    ed = enable_2fa(people["ed"][0])
    # no designated representative: it cannot even be submitted, and says why
    blocked = ask_reset(people["admin"][1], ed)
    assert blocked.status_code == 400
    assert "Nobody is available" in str(blocked.json())
    make_rep(people)
    r = ask_reset(people["admin"][1], ed)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert r.json()["payload"]["approver_kind"] == "Designated Board representative"
    assert decide(people["ed"][1], rid).status_code in (
        403,
        404,
    )  # the ED never approves their own reset
    assert decide(people["member"][1], rid).status_code in (
        403,
        404,
    )  # a Board Member who is not designated
    assert decide(people["chair"][1], rid).status_code == 200
    assert not TwoFactor.objects.filter(user=ed).exists()


def test_the_alternate_representative_can_also_approve(people, flagged):
    ed = enable_2fa(people["ed"][0])
    make_rep(people, kind="PRIMARY", user_key="chair")
    make_rep(people, kind="ALTERNATE", user_key="member")
    rid = ask_reset(people["admin"][1], ed).json()["id"]
    assert decide(people["member"][1], rid).status_code == 200


def test_a_representative_whose_designation_ended_cannot_approve(people, flagged):
    ed = enable_2fa(people["ed"][0])
    row = make_rep(people)
    rid = ask_reset(people["admin"][1], ed).json()["id"]
    row.ended_at = timezone.now()
    row.ended_by = people["admin"][0]
    row.save()
    r = decide(people["chair"][1], rid)
    assert r.status_code == 403
    assert TwoFactor.objects.filter(user=ed).exists()


def test_the_chairs_own_reset_goes_to_the_director_not_to_themselves(people, flagged):
    make_rep(people)
    chair = enable_2fa(people["chair"][0])
    rid = ask_reset(people["admin"][1], chair).json()["id"]
    assert decide(people["chair"][1], rid).status_code in (403, 404)
    assert decide(people["ed"][1], rid).status_code == 200


def test_a_second_open_request_for_the_same_person_is_refused(people, flagged):
    finance = enable_2fa(people["finance"][0])
    assert ask_reset(people["admin"][1], finance).status_code == 201
    assert ask_reset(people["admin2"][1], finance).status_code == 400


def test_a_rejected_reset_changes_nothing(people, flagged):
    finance = enable_2fa(people["finance"][0])
    rid = ask_reset(people["admin"][1], finance).json()["id"]
    r = post(
        people["ed"][1],
        url("requests", rid, "reject"),
        {"comment": "Not verified", "password": PASSWORD},
    )
    assert r.status_code == 200
    assert TwoFactor.objects.filter(user=finance).exists()
    assert not AuditEvent.objects.filter(event_type="TWO_FACTOR_RESET_APPROVED").exists()


# --- Permission-based two-factor (D-096) --------------------------------------------------------


@pytest.fixture
def strict(settings):
    settings.TCOS_PERMISSION_2FA = True


@pytest.mark.parametrize(
    "code",
    [
        "ADMINISTRATOR",
        "EXECUTIVE_DIRECTOR",
        "BOARD_MEMBER",
        "FINANCE_OFFICER",
        "HR_OFFICER",
        "MEDICAL_OFFICER",
        "SOCIAL_WELFARE_OFFICER",
        "EDUCATION_OFFICER",
        "PROJECT_MANAGER",
    ],
)
def test_sensitive_roles_require_two_factor_without_any_flag(strict, make_user, code):
    user = make_user()
    give_role(user, code)
    assert not Role.objects.get(code=code).requires_two_factor  # no flag: the permissions decide
    assert twofactor.required_reasons(user)
    assert twofactor.is_required(user)


@pytest.mark.parametrize("code", ["STOREKEEPER", "PROCUREMENT_OFFICER"])
def test_routine_roles_are_exempt_while_their_permissions_stay_routine(strict, make_user, code):
    user = make_user()
    give_role(user, code)
    assert twofactor.required_reasons(user) == []
    assert twofactor.is_required(user) is False


def test_a_new_role_cannot_bypass_the_rule(strict, make_user):
    role = Role.objects.create(code="NEW_ROLE", name="New role")
    user = make_user()
    UserRole.objects.create(user=user, role=role)
    assert twofactor.is_required(user) is False  # nothing sensitive yet
    for module in ("children", "medical", "hr", "finance", "audit", "social_welfare", "education"):
        RolePermission.objects.update_or_create(
            role=role,
            permission=Permission.objects.get(module=module, action="VIEW"),
            defaults={"scope": "OWN"},
        )
        assert twofactor.is_required(user), module
        RolePermission.objects.filter(role=role).delete()


def test_expanding_a_routine_role_makes_two_factor_mandatory(strict, make_user):
    user = make_user()
    give_role(user, "STOREKEEPER")
    assert not twofactor.is_required(user)
    RolePermission.objects.create(
        role=Role.objects.get(code="STOREKEEPER"),
        permission=Permission.objects.get(module="finance", action="VIEW"),
        scope="ALL",
    )
    assert twofactor.is_required(user)
    assert any("finance" in r for r in twofactor.required_reasons(user))


def test_privileged_actions_alone_are_enough(strict, make_user):
    role = Role.objects.create(code="EXPORTER", name="Exporter")
    RolePermission.objects.create(
        role=role,
        permission=Permission.objects.get(module="stores", action="EXPORT"),
        scope="ALL",
    )
    user = make_user()
    UserRole.objects.create(user=user, role=role)
    assert twofactor.is_required(user)


def test_expired_and_revoked_roles_do_not_count(strict, make_user):
    user = make_user()
    expired = give_role(user, "FINANCE_OFFICER", valid_to=timezone.localdate() - timedelta(days=1))
    assert not twofactor.is_required(user)
    expired.delete()
    revoked = give_role(user, "FINANCE_OFFICER")
    revoked.revoked_at = timezone.now()
    revoked.save()
    assert not twofactor.is_required(user)


def test_department_heads_and_the_board_representative_require_it(strict, make_user, people):
    head = make_user()
    dept = Department.objects.create(code="HD", name="Headed", head=head)
    assert any("department" in r for r in twofactor.required_reasons(head))
    dept.head = None
    dept.save()
    assert not twofactor.is_required(head)
    pos = Position.objects.create(
        department=dept, title="Head of X", is_department_head_position=True
    )
    StaffAssignment.objects.create(
        user=head,
        position=pos,
        department=dept,
        is_primary=True,
        start_date=timezone.localdate(),
    )
    assert twofactor.is_required(head)
    BoardRepresentative.objects.create(
        user=people["chair"][0],
        kind="PRIMARY",
        effective_from=timezone.localdate(),
        reason="Named by the Board",
        request_number="TCOS-REQ-2026-000001",
        designated_by=people["admin"][0],
        approved_by=people["member"][0],
    )
    assert any("Board representative" in r for r in twofactor.required_reasons(people["chair"][0]))


def test_account_flag_still_works_and_reasons_are_reported(strict, make_user):
    user = make_user()
    user.two_factor_required = True
    user.save()
    assert twofactor.required_reasons(user) == ["Required for this account"]


def test_an_unenrolled_sensitive_user_can_do_nothing_but_set_up(strict, staff):
    _user, client = staff("FINANCE_OFFICER", username="finance9")
    blocked = client.get("/api/v1/approvals/requests/")
    assert blocked.status_code == 403
    assert "two-factor" in blocked.content.decode().lower()
    me = client.get("/api/v1/auth/me/")
    assert me.status_code == 200
    status = client.get("/api/v1/auth/2fa/").json()
    assert status["required"] and status["setup_required"] and status["required_because"]
    assert client.post("/api/v1/auth/2fa/enrol/", {}, format="json").status_code in (200, 403)


def test_a_required_user_cannot_switch_two_factor_off(strict, staff):
    from tests.test_two_factor import BASE, code_for, enrol

    user, client = staff("FINANCE_OFFICER", username="finance8")
    secret, _codes = enrol(client, user)
    off = post(client, BASE + "disable/", {"password": PASSWORD, "code": code_for(secret, 0)})
    assert off.status_code in (400, 403)
    assert TwoFactor.objects.get(user=user).is_enabled


def test_a_sensitive_user_who_sets_it_up_then_works_normally(strict, staff, new_client):
    from tests.test_two_factor import LOGIN2, code_for, enrol

    user, client = staff("FINANCE_OFFICER", username="finance7")
    assert client.get("/api/v1/approvals/requests/").status_code == 403  # blocked until set up
    secret, _codes = enrol(client, user)
    assert client.get("/api/v1/approvals/requests/").status_code == 200
    fresh = new_client()
    assert sign_in(fresh, "finance7").json() == {"two_factor_required": True}
    assert post(fresh, LOGIN2, {"code": code_for(secret, 0)}).status_code == 200
    assert fresh.get("/api/v1/approvals/requests/").status_code == 200


def test_production_never_switches_the_rule_off():
    from pathlib import Path

    from config.settings import base

    assert base.TCOS_PERMISSION_2FA is True
    for name in ("dev.py", "prod.py"):
        source = (Path(base.__file__).parent / name).read_text()
        assert "TCOS_PERMISSION_2FA" not in source, name  # nothing overrides it
