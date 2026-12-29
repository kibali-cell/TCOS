# ruff: noqa: F811
"""Procurement decisions of 22 Dec 2026 (D-167 to D-171): tolerance approval, quotations,
payment link to purchase orders, role separation."""

from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditEvent
from apps.rbac.models import Role
from apps.rbac.services import assign_role
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, csrf_token, post
from tests.test_slice18 import (  # noqa: F401  (world is a fixture)
    PR,
    approved,
    attach_quote,
    quote_for,
    requisition,
    supplier,
    world,
)

pytestmark = pytest.mark.django_db
FIN = "/api/v1/finance/"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def order_body(req, sup, price=1000, **extra):
    return {
        "requisition": req["id"],
        "supplier": sup["id"],
        "prices": [{"line": ln["id"], "unit_cost_tzs": price} for ln in req["lines"]],
        **extra,
    }


def quote(world, req, sup, amount, kind="WRITTEN", doc=True, note=""):
    r = post(
        world["procc"],
        PR + "quotations/",
        {
            "requisition": req["id"],
            "supplier": sup["id"],
            "kind": kind,
            "amount_tzs": amount,
            "quoted_on": "2026-12-01",
            "note": note,
        },
    )
    assert r.status_code == 201, r.content
    if doc and kind == "WRITTEN":
        attach_quote(world, r.json()["id"])
    return r.json()


def decide(world, request_id, who="headc", action="approve"):
    body = {"password": PASSWORD} | ({"comment": "No"} if action == "reject" else {})
    return post(world[who], url("requests", request_id, action), body)


# --- Quotations (D-168) ----------------------------------------------------------------------


def test_up_to_100000_one_market_price_check_is_enough(world):
    req = approved(world)  # 100,000
    sup = supplier(world)
    assert post(world["procc"], PR + "orders/", order_body(req, sup)).status_code == 400
    # a market check needs a description of the check
    bad = post(
        world["procc"],
        PR + "quotations/",
        {
            "requisition": req["id"],
            "supplier": sup["id"],
            "kind": "MARKET_CHECK",
            "amount_tzs": 100_000,
            "quoted_on": "2026-12-01",
        },
    )
    assert bad.status_code == 400
    quote(world, req, sup, 100_000, "MARKET_CHECK", note="Moshi central market, 1 Dec")
    assert post(world["procc"], PR + "orders/", order_body(req, sup)).status_code == 201


def test_a_written_quotation_needs_its_document(world):
    req = approved(world)
    sup = supplier(world)
    quote(world, req, sup, 100_000, doc=False)
    r = post(world["procc"], PR + "orders/", order_body(req, sup))
    assert r.status_code == 400 and "Attach the written quotation" in r.content.decode()


def test_between_100001_and_500000_two_written_quotations_are_needed(world):
    req = approved(world, quantity=300)  # 300,000
    a, b = supplier(world, "A"), supplier(world, "B")
    quote(world, req, a, 300_000)
    r = post(world["procc"], PR + "orders/", order_body(req, a))
    assert r.status_code == 400 and "2 written" in r.content.decode()
    # a market check does not count above TZS 100,000
    quote(world, req, b, 310_000, "MARKET_CHECK", note="Checked the shop on the road")
    assert post(world["procc"], PR + "orders/", order_body(req, a)).status_code == 400
    c = supplier(world, "C")
    quote(world, req, c, 320_000)
    assert post(world["procc"], PR + "orders/", order_body(req, a)).status_code == 201


def test_above_500000_three_written_quotations_are_needed(world):
    req = approved(world, quantity=600)  # 600,000
    a, b, c = supplier(world, "A"), supplier(world, "B"), supplier(world, "C")
    quote(world, req, a, 600_000)
    quote(world, req, b, 610_000)
    r = post(world["procc"], PR + "orders/", order_body(req, a))
    assert r.status_code == 400 and "3 written" in r.content.decode()
    quote(world, req, c, 620_000)
    assert post(world["procc"], PR + "orders/", order_body(req, a)).status_code == 201


def test_choosing_a_dearer_supplier_needs_a_reason_and_the_supplier_must_have_quoted(world):
    req = approved(world, quantity=300)
    a, b, outsider = supplier(world, "A"), supplier(world, "B"), supplier(world, "Z")
    quote(world, req, a, 300_000)
    quote(world, req, b, 280_000)
    r = post(world["procc"], PR + "orders/", order_body(req, outsider))
    assert r.status_code == 400 and "has not quoted" in r.content.decode()
    assert post(world["procc"], PR + "orders/", order_body(req, a)).status_code == 400
    ok = post(
        world["procc"],
        PR + "orders/",
        order_body(req, a, selection_note="Delivers to the village; the other does not"),
    )
    assert ok.status_code == 201 and "village" in ok.json()["selection_note"]


def test_a_supplier_can_quote_only_once_and_the_policy_is_visible_as_provisional(world):
    req = approved(world)
    sup = supplier(world)
    quote(world, req, sup, 100_000)
    dup = post(
        world["procc"],
        PR + "quotations/",
        {
            "requisition": req["id"],
            "supplier": sup["id"],
            "kind": "WRITTEN",
            "amount_tzs": 99_000,
            "quoted_on": "2026-12-01",
        },
    )
    assert dup.status_code == 400
    p = world["procc"].get(PR + "policy/").json()
    assert p["provisional"] is True and p["two_quotations_up_to_tzs"] == 500_000
    assert post(world["storec"], PR + "quotations/", {}).status_code == 403


def test_purchases_cannot_be_split_to_stay_under_a_threshold(world):
    sup = supplier(world, "Same supplier")
    first = approved(world)  # 100,000: one quotation is enough
    quote(world, first, sup, 100_000)
    assert post(world["procc"], PR + "orders/", order_body(first, sup)).status_code == 201
    second = approved(world)  # alone also 100,000, but together TZS 200,000
    quote(world, second, sup, 100_000)
    r = post(world["procc"], PR + "orders/", order_body(second, sup))
    assert r.status_code == 400 and "added together" in r.content.decode()
    other = supplier(world, "Other")
    quote(world, second, other, 101_000)
    assert post(world["procc"], PR + "orders/", order_body(second, sup)).status_code == 201


# --- Tolerance and exceptions (D-167, D-168) --------------------------------------------------


def test_an_order_above_the_tolerance_needs_approval_before_it_is_placed(world):
    req = approved(world)  # 100,000, ceiling 110,000
    sup = supplier(world)
    quote_for(world, req, sup, amount=120_000)
    assert post(world["procc"], PR + "orders/", order_body(req, sup, 1200)).status_code == 400
    ask = {"requisition": req["id"], "requested_total_tzs": 120_000, "justification": "Price rise"}
    assert post(world["storec"], PR + "orders/variance/", ask).status_code == 403
    small = post(world["procc"], PR + "orders/variance/", {**ask, "requested_total_tzs": 105_000})
    assert small.status_code == 400  # inside the tolerance already
    r = post(world["procc"], PR + "orders/variance/", ask)
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    assert post(world["procc"], PR + "orders/", order_body(req, sup, 1200)).status_code == 400
    assert decide(world, rid, who="procc").status_code in (
        400,
        403,
        404,
    )  # cannot decide own request
    assert decide(world, rid).status_code == 200
    assert post(world["procc"], PR + "orders/", order_body(req, sup, 1300)).status_code == 400
    assert post(world["procc"], PR + "orders/", order_body(req, sup, 1200)).status_code == 201


def test_a_refused_variance_leaves_the_order_blocked(world):
    req = approved(world)
    sup = supplier(world)
    quote_for(world, req, sup, amount=120_000)
    rid = post(
        world["procc"],
        PR + "orders/variance/",
        {"requisition": req["id"], "requested_total_tzs": 130_000, "justification": "Price rise"},
    ).json()["request_id"]
    assert decide(world, rid, action="reject").status_code == 200
    assert post(world["procc"], PR + "orders/", order_body(req, sup, 1200)).status_code == 400


def test_an_emergency_exception_is_decided_by_the_executive_director(world):
    req = approved(world, quantity=600)  # would need three written quotations
    sup = supplier(world)
    ask = {"requisition": req["id"], "kind": "EMERGENCY", "justification": "Short"}
    assert post(world["procc"], PR + "orders/exception/", ask).status_code == 400
    ask["justification"] = "Water pump failed; children have no water, no time for quotations"
    r = post(world["procc"], PR + "orders/exception/", ask)
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    assert post(world["procc"], PR + "orders/", order_body(req, sup)).status_code == 400
    assert decide(world, rid).status_code in (400, 403, 404)  # not the department head
    assert decide(world, rid, who="edc").status_code == 200
    assert post(world["procc"], PR + "orders/", order_body(req, sup)).status_code == 201
    assert AuditEvent.objects.filter(event_type="PROCUREMENT_EXCEPTION_REQUESTED").exists()


# --- Payment control (D-169, D-170) -----------------------------------------------------------


@pytest.fixture
def bank(world):
    r = post(
        world["finc"],
        FIN + "accounts/",
        {
            "name": "Main bank",
            "kind": "BANK",
            "opening_balance_tzs": 5_000_000,
            "opening_date": "2026-01-01",
        },
    )
    assert r.status_code == 201, r.content
    return r.json()


def expense_category(world):
    rows = world["finc"].get(FIN + "categories/").json()["results"]
    return next(c["id"] for c in rows if c["kind"] == "EXPENSE")


def pay(world, bank, amount, **extra):
    return post(
        world["finc"],
        FIN + "payments/",
        {
            "kind": "EXPENSE",
            "entry_date": date.today().isoformat(),
            "account": bank["id"],
            "category": expense_category(world),
            "amount_tzs": amount,
            "description": "Supplier payment (fictional)",
            **extra,
        },
    )


def invoice(world, request_id):
    r = world["finc"].post(
        "/api/v1/documents/",
        {
            "parent_type": "approvals.ApprovalRequest",
            "parent_id": str(request_id),
            "file": SimpleUploadedFile("invoice.pdf", PDF),
        },
        format="multipart",
        HTTP_X_CSRFTOKEN=csrf_token(world["finc"]),
    )
    assert r.status_code == 201, r.content


def placed_order(world):
    req = approved(world)
    sup = supplier(world, "Invoice Ltd")
    quote_for(world, req, sup)
    r = post(world["procc"], PR + "orders/", order_body(req, sup))
    assert r.status_code == 201, r.content
    return r.json()


def receive(world, order, qty=100, **extra):
    return post(
        world["store2c"],
        PR + "receipts/",
        {
            "order": order["id"],
            "lines": [{"order_line": order["lines"][0]["id"], "quantity": qty}],
            **extra,
        },
    )


def test_every_expense_names_a_purchase_order_or_says_why_it_is_not_a_purchase(world, bank):
    assert pay(world, bank, 50_000).status_code == 400
    assert pay(world, bank, 50_000, non_procurement_reason="OTHER").status_code == 400
    assert pay(world, bank, 50_000, non_procurement_reason="UTILITIES").status_code == 201


def test_a_normal_payment_needs_receipt_confirmation_and_the_supplier_invoice(world, bank):
    order = placed_order(world)
    po = {"purchase_order": order["id"]}
    r = pay(world, bank, 110_000 - 10_000, **po)  # nothing received yet
    assert r.status_code == 400 and "exception" in r.content.decode().lower()
    assert receive(world, order).status_code == 201
    r = pay(world, bank, 100_000, **po)
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    refused = decide(world, rid, who="edc")  # no invoice attached yet
    assert refused.status_code == 400 and "invoice" in refused.content.decode().lower()
    invoice(world, rid)
    assert decide(world, rid, who="edc").status_code == 200
    entry = world["finc"].get(FIN + "entries/").json()["results"][0]
    assert entry["purchase_order"] == order["id"]
    # the order total is the limit: nothing more can be paid against it
    assert pay(world, bank, 1, **po).status_code == 400


def test_payments_against_one_order_cannot_exceed_it_even_while_requests_are_open(world, bank):
    order = placed_order(world)
    receive(world, order)
    assert pay(world, bank, 60_000, purchase_order=order["id"]).status_code == 201
    r = pay(world, bank, 60_000, purchase_order=order["id"])
    assert r.status_code == 400 and "order total" in r.content.decode()


def test_advance_and_part_delivery_payments_need_a_documented_exception_and_ed_approval(
    world, bank
):
    order = placed_order(world)
    po = {"purchase_order": order["id"]}
    assert pay(world, bank, 30_000, exception_type="ADVANCE", **po).status_code == 400
    r = pay(
        world,
        bank,
        30_000,
        exception_type="ADVANCE",
        exception_reason="Supplier requires 30% deposit before cutting the timber",
        **po,
    )
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    invoice(world, rid)
    from apps.approvals.models import ApprovalRequest

    route = ApprovalRequest.objects.get(pk=rid).route
    assert any("exception" in (s.get("label") or "").lower() for s in route)
    assert ApprovalRequest.objects.get(pk=rid).payload["exception_type"] == "ADVANCE"
    assert decide(world, rid, who="edc").status_code == 200


def test_a_reported_discrepancy_turns_the_payment_into_an_exception(world, bank):
    order = placed_order(world)
    r = receive(world, order, discrepancy_note="Three bags torn, flour spilled")
    assert r.status_code == 201
    assert world["procc"].get(PR + f"orders/{order['id']}/").json()["has_discrepancy"] is True
    assert AuditEvent.objects.filter(event_type="PROCUREMENT_DISCREPANCY_REPORTED").exists()
    assert pay(world, bank, 100_000, purchase_order=order["id"]).status_code == 400
    ok = pay(
        world,
        bank,
        90_000,
        purchase_order=order["id"],
        exception_type="DISCREPANCY",
        exception_reason="Supplier agreed to credit the torn bags; paying the balance",
    )
    assert ok.status_code == 201, ok.content


def test_a_cancelled_order_cannot_be_paid(world, bank):
    order = placed_order(world)
    assert post(world["procc"], PR + f"orders/{order['id']}/cancel/", {}).status_code == 200
    assert pay(world, bank, 10_000, purchase_order=order["id"]).status_code == 400


# --- Role separation (D-170) ------------------------------------------------------------------


def test_one_person_cannot_hold_both_procurement_officer_and_storekeeper(world, staff):
    admin, _ = staff("ADMINISTRATOR", username="adminuser")
    buyer, _ = staff("PROCUREMENT_OFFICER", username="buyer")
    keeper, _ = staff("STOREKEEPER", username="keeper")
    from rest_framework.exceptions import ValidationError

    with pytest.raises(ValidationError):
        assign_role(admin, buyer, Role.objects.get(code="STOREKEEPER"))
    with pytest.raises(ValidationError):
        assign_role(admin, keeper, Role.objects.get(code="PROCUREMENT_OFFICER"))
    other, _ = staff("HR_OFFICER", username="someone")
    assert assign_role(admin, other, Role.objects.get(code="STOREKEEPER"))
