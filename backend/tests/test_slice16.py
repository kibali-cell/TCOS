"""Slice 16: finance (D-141 to D-145)."""

from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError
from django.utils import timezone

from apps.approvals.models import ApprovalRequest, DelegationPolicy, TzsLimitPolicy
from apps.audit.models import AuditEvent
from apps.core import documents as store
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, csrf_token, patch, post

pytestmark = pytest.mark.django_db

FIN = "/api/v1/finance/"
TODAY = date.today()


def iso(days=0):
    return (TODAY + timedelta(days=days)).isoformat()


@pytest.fixture
def world(staff):
    out = {}
    for key, role in (
        ("fin", "FINANCE_OFFICER"),
        ("ed", "EXECUTIVE_DIRECTOR"),
        ("board", "BOARD_MEMBER"),
        ("sw", "SOCIAL_WELFARE_OFFICER"),
        ("edu", "EDUCATION_OFFICER"),
        ("med", "MEDICAL_OFFICER"),
        ("hr", "HR_OFFICER"),
        ("admin", "ADMINISTRATOR"),
    ):
        user, client = staff(role, username=f"{key}user")
        out[key], out[key + "c"] = user, client
    return out


def categories(world):
    rows = world["finc"].get(FIN + "categories/").json()["results"]
    return {(c["name"], c["kind"]): c["id"] for c in rows}


@pytest.fixture
def bank(world):
    r = post(
        world["finc"],
        FIN + "accounts/",
        {
            "name": "Main bank",
            "kind": "BANK",
            "opening_balance_tzs": 1_000_000,
            "opening_date": iso(-60),
        },
    )
    assert r.status_code == 201, r.content
    return r.json()


@pytest.fixture
def cash(world):
    r = post(
        world["finc"],
        FIN + "accounts/",
        {"name": "Cash box", "kind": "CASH", "opening_date": iso(-60)},
    )
    assert r.status_code == 201, r.content
    return r.json()


def income(world, account, amount=500_000, **extra):
    body = {
        "entry_date": iso(-1),
        "account": account["id"],
        "category": categories(world)[("Donations", "INCOME")],
        "amount_tzs": amount,
        "description": "Monthly donation (fictional)",
        **extra,
    }
    return post(world["finc"], FIN + "income/", body)


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def evidence(world, request_id, who="finc"):
    return world[who].post(
        "/api/v1/documents/",
        {
            "parent_type": "approvals.ApprovalRequest",
            "parent_id": str(request_id),
            "file": SimpleUploadedFile("bank-statement.pdf", PDF),
        },
        format="multipart",
        HTTP_X_CSRFTOKEN=csrf_token(world[who]),
    )


def booked_income(world, account, amount=500_000, **extra):
    """Raise income, attach evidence, have the Executive Director verify it; return the entry."""
    r = income(world, account, amount, **extra)
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    assert evidence(world, rid).status_code == 201
    assert approve(world, rid).status_code == 200
    rows = world["finc"].get(FIN + "entries/?kind=INCOME").json()["results"]
    return next(e for e in rows if e["amount_tzs"] == amount)


def pay(world, account, amount=100_000, cat="Food and supplies", **extra):
    body = {
        "kind": "EXPENSE",
        "entry_date": iso(-1),
        "account": account["id"],
        "category": categories(world)[(cat, "EXPENSE")],
        "amount_tzs": amount,
        "description": "Rice and beans (fictional)",
        "payee": "Local supplier",
        "reference": "INV-1",
        "non_procurement_reason": "UTILITIES",
        **extra,
    }
    return post(world["finc"], FIN + "payments/", body)


def approve(world, request_id, who="edc"):
    return post(world[who], url("requests", request_id, "approve"), {"password": PASSWORD})


def balance(world, account):
    rows = world["finc"].get(FIN + "accounts/").json()["results"]
    return next(a["balance_tzs"] for a in rows if a["id"] == account["id"])


# --- Who may do what --------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["swc", "educ", "medc", "hrc", "adminc"])
def test_other_roles_have_no_finance_access(world, bank, key):
    for path in ("accounts/", "entries/", "summary/", "pending/", "categories/"):
        assert world[key].get(FIN + path).status_code == 403
    assert income(world, bank).status_code == 201  # setup ran as finance
    assert post(world[key], FIN + "income/", {}).status_code == 403
    assert post(world[key], FIN + "accounts/", {}).status_code == 403
    assert world[key].get(FIN + "export/").status_code == 403


def test_board_and_executive_director_read_but_do_not_record(world, bank):
    for key in ("boardc", "edc"):
        assert world[key].get(FIN + "accounts/").status_code == 200
        assert world[key].get(FIN + "entries/").status_code == 200
        assert post(world[key], FIN + "income/", {}).status_code == 403
        assert post(world[key], FIN + "payments/", {}).status_code == 403
        assert (
            post(
                world[key], FIN + "accounts/", {"name": "x", "kind": "CASH", "opening_date": iso()}
            ).status_code
            == 403
        )
    assert world["edc"].get(FIN + "export/").status_code == 200
    assert world["boardc"].get(FIN + "export/").status_code == 403


# --- Accounts, categories, income -------------------------------------------------------------


def test_accounts_and_categories_validate(world, bank):
    assert (
        post(
            world["finc"],
            FIN + "accounts/",
            {"name": "main BANK", "kind": "BANK", "opening_date": iso()},
        ).status_code
        == 400
    )
    assert (
        post(
            world["finc"], FIN + "accounts/", {"name": "Z", "kind": "BANK", "opening_date": iso(5)}
        ).status_code
        == 400
    )
    assert (
        post(
            world["finc"],
            FIN + "accounts/",
            {"name": "Z", "kind": "BANK", "opening_balance_tzs": -1, "opening_date": iso()},
        ).status_code
        == 400
    )
    assert (
        post(
            world["finc"], FIN + "categories/", {"name": "Transport", "kind": "EXPENSE"}
        ).status_code
        == 400
    )
    assert (
        post(
            world["finc"], FIN + "categories/", {"name": "Uniforms", "kind": "EXPENSE"}
        ).status_code
        == 201
    )
    names = {c[0] for c in categories(world)}
    assert {"Donations", "Salaries", "Uniforms"} <= names


def test_income_is_not_official_until_independently_verified(world, bank):
    r = income(world, bank, 250_000)
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    assert balance(world, bank) == 1_000_000  # nothing is booked yet
    assert world["finc"].get(FIN + "entries/?kind=INCOME").json()["count"] == 0
    # the person who recorded it cannot verify it
    own = post(world["finc"], url("requests", rid, "approve"), {"password": PASSWORD})
    assert own.status_code in (400, 403, 404)
    # without evidence even the verifier cannot confirm it
    refused = approve(world, rid)
    assert refused.status_code == 400 and "Attach" in refused.content.decode()
    assert balance(world, bank) == 1_000_000
    assert evidence(world, rid).status_code == 201
    assert approve(world, rid).status_code == 200
    assert balance(world, bank) == 1_250_000
    entry = world["finc"].get(FIN + "entries/?kind=INCOME").json()["results"][0]
    assert entry["number"].startswith(f"TXN-{TODAY.year}-") and entry["approved_by"] is not None
    event = AuditEvent.objects.filter(event_type="FINANCE_ENTRY_POSTED").latest("occurred_at")
    assert event.metadata["amount_tzs"] == 250_000


def test_a_rejected_income_entry_never_reaches_the_ledger(world, bank):
    rid = income(world, bank, 90_000).json()["request_id"]
    done = post(
        world["edc"], url("requests", rid, "reject"), {"comment": "No proof", "password": PASSWORD}
    )
    assert done.status_code == 200
    assert balance(world, bank) == 1_000_000
    assert world["finc"].get(FIN + "entries/?kind=INCOME").json()["count"] == 0


def test_income_validation(world, bank):
    assert income(world, bank, 0).status_code == 400
    assert income(world, bank, -5).status_code == 400
    assert income(world, bank, entry_date=iso(3)).status_code == 400
    assert income(world, bank, entry_date=iso(-90)).status_code == 400  # before the account existed
    assert income(world, bank, description=" ").status_code == 400
    expense_cat = categories(world)[("Utilities", "EXPENSE")]
    assert income(world, bank, category=expense_cat).status_code == 400
    assert income(world, {"id": "00000000-0000-4000-8000-000000000000"}).status_code == 400


# --- Money going out needs approval -----------------------------------------------------------


def test_an_expense_is_only_a_request_until_it_is_approved(world, bank):
    r = pay(world, bank, 100_000)
    assert r.status_code == 201, r.content
    assert balance(world, bank) == 1_000_000  # nothing posted yet
    assert world["finc"].get(FIN + "entries/").json()["count"] == 0
    pending = world["finc"].get(FIN + "pending/").json()["results"]
    assert len(pending) == 1 and pending[0]["amount_tzs"] == 100_000
    # The requester can never approve their own request.
    assert approve(world, r.json()["request_id"], "finc").status_code in (403, 404)
    assert world["finc"].get(FIN + "entries/").json()["count"] == 0
    done = approve(world, r.json()["request_id"])
    assert done.status_code == 200, done.content
    assert balance(world, bank) == 900_000
    entry = world["finc"].get(FIN + "entries/").json()["results"][0]
    assert entry["kind"] == "EXPENSE" and entry["approved_by"] and entry["recorded_by"]
    assert entry["approved_by"] != entry["recorded_by"]
    assert world["finc"].get(FIN + "pending/").json()["results"] == []


def test_a_rejected_payment_posts_nothing(world, bank):
    rid = pay(world, bank).json()["request_id"]
    rejected = post(
        world["edc"],
        url("requests", rid, "reject"),
        {"password": PASSWORD, "comment": "Not budgeted"},
    )
    assert rejected.status_code == 200, rejected.content
    assert balance(world, bank) == 1_000_000
    assert world["finc"].get(FIN + "entries/").json()["count"] == 0


def test_an_account_can_never_go_below_zero(world, bank):
    assert pay(world, bank, 1_000_001).status_code == 400
    first = pay(world, bank, 700_000).json()["request_id"]
    second = pay(world, bank, 700_000).json()["request_id"]  # each fits alone
    assert approve(world, first).status_code == 200
    refused = approve(world, second)
    assert refused.status_code == 400  # checked again at the moment of approval
    assert balance(world, bank) == 300_000
    assert ApprovalRequest.objects.get(pk=second).status != "APPROVED"


def test_payment_validation(world, bank, cash):
    assert pay(world, bank, 0).status_code == 400
    assert pay(world, bank, entry_date=iso(2)).status_code == 400
    assert pay(world, bank, category=categories(world)[("Donations", "INCOME")]).status_code == 400
    assert pay(world, bank, description="").status_code == 400
    assert pay(world, bank, category=None).status_code == 400


def test_a_transfer_moves_money_between_accounts_after_approval(world, bank, cash):
    body = {
        "kind": "TRANSFER",
        "entry_date": iso(),
        "account": bank["id"],
        "to_account": cash["id"],
        "amount_tzs": 200_000,
        "description": "Petty cash top-up",
    }
    assert (
        post(world["finc"], FIN + "payments/", {**body, "to_account": bank["id"]}).status_code
        == 400
    )
    assert post(world["finc"], FIN + "payments/", {**body, "to_account": None}).status_code == 400
    r = post(world["finc"], FIN + "payments/", body)
    assert r.status_code == 201, r.content
    assert approve(world, r.json()["request_id"]).status_code == 200
    assert balance(world, bank) == 800_000 and balance(world, cash) == 200_000
    summary = world["finc"].get(FIN + "summary/?from=" + iso(-5)).json()
    assert summary["income_tzs"] == 0 and summary["expense_tzs"] == 0  # transfers are neither


# --- Reversals --------------------------------------------------------------------------------


def posted_expense(world, bank, amount=100_000):
    rid = pay(world, bank, amount).json()["request_id"]
    assert approve(world, rid).status_code == 200
    return world["finc"].get(FIN + "entries/").json()["results"][0]


def test_a_mistake_is_undone_by_an_approved_reversal_never_by_editing(world, bank):
    e = posted_expense(world, bank)
    assert patch(world["finc"], f"{FIN}entries/{e['id']}/", {"amount_tzs": 1}).status_code == 405
    r = post(world["finc"], f"{FIN}entries/{e['id']}/reverse/", {"reason": "Paid twice by mistake"})
    assert r.status_code == 201, r.content
    assert balance(world, bank) == 900_000  # not yet
    assert (
        post(world["finc"], f"{FIN}entries/{e['id']}/reverse/", {"reason": "again"}).status_code
        == 400
    )  # open one
    assert approve(world, r.json()["request_id"]).status_code == 200
    assert balance(world, bank) == 1_000_000
    entries = world["finc"].get(FIN + "entries/").json()["results"]
    reversal = next(x for x in entries if x["reverses"])
    assert reversal["reverses"] == e["number"]
    original = world["finc"].get(f"{FIN}entries/{e['id']}/").json()
    assert original["is_reversed"] is True
    assert (
        post(world["finc"], f"{FIN}entries/{e['id']}/reverse/", {"reason": "x"}).status_code == 400
    )
    assert (
        post(world["finc"], f"{FIN}entries/{reversal['id']}/reverse/", {"reason": "x"}).status_code
        == 400
    )
    summary = world["finc"].get(FIN + "summary/?from=" + iso(-5)).json()
    assert summary["expense_tzs"] == 0  # the reversal nets it out


def test_a_reversal_that_would_overdraw_is_refused(world, bank):
    inc = booked_income(world, bank, 400_000)
    posted = pay(world, bank, 1_300_000)
    assert posted.status_code == 201
    assert approve(world, posted.json()["request_id"]).status_code == 200  # leaves 100,000
    assert (
        post(
            world["finc"], f"{FIN}entries/{inc['id']}/reverse/", {"reason": "Wrong donor"}
        ).status_code
        == 400
    )


# --- Risk comes from the TZS policy -----------------------------------------------------------


def _policy(world, ratified, always_high=()):
    policy = TzsLimitPolicy.objects.filter(state="ACTIVE").first()
    if policy is None:
        policy = TzsLimitPolicy.objects.create(
            version_number=1, state="ACTIVE", low_max=50_000, medium_max=500_000
        )
    extra = (
        {"ratified_by": world["ed"], "ratified_at": timezone.now()}
        if ratified
        else {"ratified_by": None, "ratified_at": None}
    )
    TzsLimitPolicy.objects.filter(pk=policy.pk).update(
        is_ratified=ratified,
        low_max=50_000,
        medium_max=500_000,
        always_high=list(always_high),
        **extra,
    )


@pytest.mark.unratified_limits
def test_every_payment_is_high_risk_until_the_limits_are_ratified(world, bank):
    _policy(world, False)
    rid = pay(world, bank, 1_000).json()["request_id"]
    assert ApprovalRequest.objects.get(pk=rid).risk_level == "HIGH"


def test_once_ratified_the_risk_follows_the_tiers(world, bank):
    _policy(world, True)
    low = pay(world, bank, 10_000).json()["request_id"]
    mid = pay(world, bank, 100_000).json()["request_id"]
    high = pay(world, bank, 900_000).json()["request_id"]
    levels = [ApprovalRequest.objects.get(pk=x).risk_level for x in (low, mid, high)]
    assert levels == ["LOW", "MEDIUM", "HIGH"]


def test_salary_payments_are_always_high_risk(world, bank):
    _policy(world, True, always_high=["PAYROLL"])
    rid = pay(world, bank, 1_000, cat="Salaries").json()["request_id"]
    assert ApprovalRequest.objects.get(pk=rid).risk_level == "HIGH"


# --- The ledger cannot be altered -------------------------------------------------------------


def test_the_ledger_and_accounts_are_protected_in_the_database(world, bank):
    booked_income(world, bank)
    for sql in (
        "UPDATE finance_ledgerentry SET amount_tzs = 1",
        "DELETE FROM finance_ledgerentry",
        "DELETE FROM finance_account",
        "DELETE FROM finance_category",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)


def test_closing_an_account_needs_it_to_be_empty(world, bank, cash):
    assert (
        patch(world["finc"], f"{FIN}accounts/{bank['id']}/", {"is_active": False}).status_code
        == 400
    )
    closed = patch(world["finc"], f"{FIN}accounts/{cash['id']}/", {"is_active": False})
    assert closed.status_code == 200 and closed.json()["is_active"] is False
    assert income(world, cash).status_code == 400  # a closed account takes nothing


# --- Reports, export, documents, dashboard ----------------------------------------------------


def test_summary_lists_income_and_expense_by_category(world, bank):
    booked_income(world, bank, 300_000)
    posted_expense(world, bank, 120_000)
    s = world["finc"].get(FIN + "summary/?from=" + iso(-5)).json()
    assert s["income_tzs"] == 300_000 and s["expense_tzs"] == 120_000 and s["net_tzs"] == 180_000
    assert s["income_by_category"] == [{"category": "Donations", "total_tzs": 300_000}]
    assert s["expense_by_category"] == [{"category": "Food and supplies", "total_tzs": 120_000}]


def test_entries_can_be_searched_and_filtered(world, bank):
    booked_income(world, bank, 100_000, description="Church collection (fictional)")
    posted_expense(world, bank)
    assert world["finc"].get(FIN + "entries/?kind=INCOME").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?q=church").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?q=INV-1").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?from=" + iso(5)).json()["count"] == 0
    assert world["finc"].get(FIN + "entries/?from=garbage").status_code == 400


def test_export_is_audited_and_blocks_spreadsheet_formulas(world, bank):
    booked_income(
        world, bank, 100_000, description='=HYPERLINK("http://example.com")', payee="+cmd"
    )
    r = world["finc"].get(FIN + "export/")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    text = r.content.decode()
    assert "'=HYPERLINK" in text and "'+cmd" in text and ",=HYPERLINK" not in text
    event = AuditEvent.objects.filter(event_type="FINANCE_EXPORTED").get()
    assert event.metadata["rows"] == 1 and event.actor_id == world["fin"].pk


def test_receipts_attach_only_with_finance_rights(world, bank):
    e = booked_income(world, bank)
    policy = store.PARENTS["ledger_entry"]
    assert policy.can_view(world["fin"], e["id"]) and policy.can_attach(world["fin"], e["id"])
    assert policy.can_view(world["ed"], e["id"]) and not policy.can_attach(world["ed"], e["id"])
    for key in ("sw", "edu", "med", "hr", "admin"):
        assert not policy.can_view(world[key], e["id"])


def test_the_dashboard_shows_live_totals_once_accounts_exist(world):
    before = world["edc"].get("/api/v1/dashboard/").json()["finance"]
    assert before["figures"] == []
    account = post(
        world["finc"],
        FIN + "accounts/",
        {
            "name": "Main bank",
            "kind": "BANK",
            "opening_balance_tzs": 500_000,
            "opening_date": iso(-30),
        },
    ).json()
    booked_income(world, account, 100_000)
    after = world["edc"].get("/api/v1/dashboard/").json()["finance"]
    figures = {f["key"]: f["value"] for f in after["figures"]}
    assert figures["money_held"] == 600_000 and figures["month_income"] in (0, 100_000)


def test_finance_tables_are_confidential_and_online_only():
    from django.apps import apps

    for model in apps.get_app_config("finance").get_models():
        policy = model.SYNC_POLICY
        assert policy["classification"] == "CONFIDENTIAL"
        assert policy["offline_read"] is False and policy["offline_write"] is False


# --- Delegation of payment approval (D-147, D-148) --------------------------------------------


def _active_delegation(world):
    return DelegationPolicy.objects.create(
        version_number=1,
        state="ACTIVE",
        tier1_max=200_000,
        tier2_max=2_000_000,
        tier3_max=10_000_000,
        reason="Test",
        ratified_by=world["board"],
        ratified_at=timezone.now(),
    )


def _route_roles(request_id):
    row = ApprovalRequest.objects.get(pk=request_id)
    return [e.get("role_codes") or [e["type"]] for e in row.route]


@pytest.mark.unratified_limits
def test_without_a_ratified_delegation_payments_keep_the_fallback_and_stay_high_risk(world, bank):
    rid = pay(world, bank, 50_000).json()["request_id"]
    row = ApprovalRequest.objects.get(pk=rid)
    assert all(e.get("source") != "DELEGATION" for e in row.route)
    assert row.risk_level == "HIGH"  # limits are unratified in this app until the Board acts


@pytest.mark.parametrize(
    "amount,expected",
    [
        (200_000, [["DEPARTMENT_HEAD"]]),
        (200_001, [["DEPARTMENT_HEAD"], ["FINANCE_APPROVER"]]),
        (2_000_000, [["DEPARTMENT_HEAD"], ["FINANCE_APPROVER"]]),
        (2_000_001, [["EXECUTIVE_DIRECTOR"], ["FINANCE_APPROVER"]]),
        (10_000_000, [["EXECUTIVE_DIRECTOR"], ["FINANCE_APPROVER"]]),
        (10_000_001, [["BOARD_MEMBER"]]),
    ],
)
def test_the_route_follows_the_ratified_amount_tiers(world, amount, expected):
    from apps.approvals.models import ApprovalRequest as R
    from apps.approvals.services import delegation_tier, finance_route

    policy = _active_delegation(world)
    tier = delegation_tier(amount, policy)
    fake = R(amount_tzs=amount, payload={})
    assert [e.get("role_codes") or [e["type"]] for e in finance_route(fake)] == expected
    assert tier in (1, 2, 3, 4)


def test_out_of_budget_spending_is_escalated_one_level(world):
    from apps.approvals.services import delegation_tier

    policy = _active_delegation(world)
    assert delegation_tier(100_000, policy, True) == 2
    assert delegation_tier(5_000_000, policy, True) == 4
    assert delegation_tier(50_000_000, policy, True) == 4


def test_an_out_of_budget_payment_needs_a_note(world, bank):
    assert pay(world, bank, out_of_budget=True).status_code == 400
    ok = pay(world, bank, out_of_budget=True, budget_note="Roof repair after storm")
    assert ok.status_code == 201, ok.content
    payload = ApprovalRequest.objects.get(pk=ok.json()["request_id"]).payload
    assert payload["out_of_budget"] is True and payload["budget_note"]


def test_only_the_board_can_make_a_delegation_proposal_active(world):
    r = post(
        world["adminc"], "/api/v1/approvals/delegation/propose/", {"reason": "Proposed structure"}
    )
    assert r.status_code == 201, r.content
    rid = r.json()["id"]
    state = world["adminc"].get("/api/v1/approvals/delegation/").json()
    assert state["active"] is None and state["pending"] is not None  # proposing activates nothing
    assert post(
        world["edc"], url("requests", rid, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    assert DelegationPolicy.objects.filter(state="ACTIVE").count() == 0
    assert (
        post(world["boardc"], url("requests", rid, "approve"), {"password": PASSWORD}).status_code
        == 200
    )
    active = world["adminc"].get("/api/v1/approvals/delegation/").json()["active"]
    assert active["tier1_max"] == 200_000 and active["tier3_max"] == 10_000_000
    assert AuditEvent.objects.filter(event_type="FINANCE_DELEGATION_ACTIVATED").count() == 1


def test_people_without_administration_rights_may_not_propose_a_delegation(world):
    for key in ("finc", "swc", "hrc"):
        assert post(
            world[key], "/api/v1/approvals/delegation/propose/", {"reason": "x"}
        ).status_code in (403, 404)


def test_a_rejected_delegation_proposal_is_never_active(world):
    rid = post(
        world["adminc"], "/api/v1/approvals/delegation/propose/", {"reason": "Proposed"}
    ).json()["id"]
    done = post(
        world["boardc"],
        url("requests", rid, "reject"),
        {"comment": "Not yet", "password": PASSWORD},
    )
    assert done.status_code == 200
    assert DelegationPolicy.objects.filter(state="ACTIVE").count() == 0
    assert DelegationPolicy.objects.filter(state="REJECTED").count() == 1


@pytest.mark.unratified_limits
def test_proposing_tzs_limits_does_not_activate_them(world, bank):
    _policy(world, False)
    assert TzsLimitPolicy.objects.filter(state="ACTIVE", is_ratified=True).count() == 0
    rid = pay(world, bank, 1_000).json()["request_id"]
    assert ApprovalRequest.objects.get(pk=rid).risk_level == "HIGH"


def test_the_finance_approver_role_can_decide_but_not_record(staff, world):
    _, client = staff("FINANCE_APPROVER", username="fapprover")
    assert client.get(FIN + "accounts/").status_code == 200
    assert post(client, FIN + "income/", {}).status_code == 403
    assert post(client, FIN + "payments/", {}).status_code == 403
