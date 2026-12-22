"""Slice 16: finance (D-141 to D-145)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError
from django.utils import timezone

from apps.approvals.models import ApprovalRequest, TzsLimitPolicy
from apps.audit.models import AuditEvent
from apps.core import documents as store
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, patch, post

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


def test_income_is_recorded_directly_and_changes_the_balance(world, bank):
    r = income(world, bank, 250_000)
    assert r.status_code == 201, r.content
    assert r.json()["number"].startswith(f"TXN-{TODAY.year}-") and r.json()["approved_by"] is None
    assert balance(world, bank) == 1_250_000
    event = AuditEvent.objects.filter(event_type="FINANCE_ENTRY_POSTED").latest("occurred_at")
    assert event.metadata["amount_tzs"] == 250_000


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
    inc = income(world, bank, 400_000).json()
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
    income(world, bank)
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
    income(world, bank, 300_000)
    posted_expense(world, bank, 120_000)
    s = world["finc"].get(FIN + "summary/?from=" + iso(-5)).json()
    assert s["income_tzs"] == 300_000 and s["expense_tzs"] == 120_000 and s["net_tzs"] == 180_000
    assert s["income_by_category"] == [{"category": "Donations", "total_tzs": 300_000}]
    assert s["expense_by_category"] == [{"category": "Food and supplies", "total_tzs": 120_000}]


def test_entries_can_be_searched_and_filtered(world, bank):
    income(world, bank, 100_000, description="Church collection (fictional)")
    posted_expense(world, bank)
    assert world["finc"].get(FIN + "entries/?kind=INCOME").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?q=church").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?q=INV-1").json()["count"] == 1
    assert world["finc"].get(FIN + "entries/?from=" + iso(5)).json()["count"] == 0
    assert world["finc"].get(FIN + "entries/?from=garbage").status_code == 400


def test_export_is_audited_and_blocks_spreadsheet_formulas(world, bank):
    income(world, bank, 100_000, description='=HYPERLINK("http://example.com")', payee="+cmd")
    r = world["finc"].get(FIN + "export/")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    text = r.content.decode()
    assert "'=HYPERLINK" in text and "'+cmd" in text and ",=HYPERLINK" not in text
    event = AuditEvent.objects.filter(event_type="FINANCE_EXPORTED").get()
    assert event.metadata["rows"] == 1 and event.actor_id == world["fin"].pk


def test_receipts_attach_only_with_finance_rights(world, bank):
    e = income(world, bank).json()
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
    income(world, account, 100_000)
    after = world["edc"].get("/api/v1/dashboard/").json()["finance"]
    figures = {f["key"]: f["value"] for f in after["figures"]}
    assert figures["money_held"] == 600_000 and figures["month_income"] in (0, 100_000)


def test_finance_tables_are_confidential_and_online_only():
    from django.apps import apps

    for model in apps.get_app_config("finance").get_models():
        policy = model.SYNC_POLICY
        assert policy["classification"] == "CONFIDENTIAL"
        assert policy["offline_read"] is False and policy["offline_write"] is False
