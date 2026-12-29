"""Slice 18: Procurement and Stores (D-161 to D-166)."""

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.approvals.models import ApprovalRequest
from apps.audit.models import AuditEvent
from apps.stores.models import StockMovement
from tests.approvals_helpers import new_department, url
from tests.conftest import PASSWORD, patch, post

pytestmark = pytest.mark.django_db

ST = "/api/v1/stores/"
PR = "/api/v1/procurement/"


@pytest.fixture
def world(staff):
    dept = new_department("KIT", "Kitchen")
    out = {"dept": dept}
    for key, role in (
        ("proc", "PROCUREMENT_OFFICER"),
        ("proc2", "PROCUREMENT_OFFICER"),
        ("store", "STOREKEEPER"),
        ("store2", "STOREKEEPER"),
        ("ed", "EXECUTIVE_DIRECTOR"),
        ("fin", "FINANCE_OFFICER"),
        ("hr", "HR_OFFICER"),
        ("sw", "SOCIAL_WELFARE_OFFICER"),
        ("aud", "INDEPENDENT_AUDITOR"),
    ):
        user, client = staff(role, username=f"{key}user")
        out[key], out[key + "c"] = user, client
    head, head_client = staff("FINANCE_OFFICER", username="headuser", department=dept)
    dept.head = head
    dept.save()
    out["head"], out["headc"] = head, head_client
    return out


def item(world, name="Maize flour", unit="kg", reorder=50, who="storec"):
    r = post(world[who], ST + "items/", {"name": name, "unit": unit, "reorder_level": reorder})
    assert r.status_code == 201, r.content
    return r.json()


def stock(world, item_id):
    return world["storec"].get(ST + f"items/{item_id}/").json()["stock"]


def receive_stock(world, item_id, qty):
    """Put stock in through the real route: requisition, approval, order, receipt."""
    req = requisition(world, item_id=item_id, quantity=qty)
    assert (
        post(
            world["headc"], url("requests", req["request_id"], "approve"), {"password": PASSWORD}
        ).status_code
        == 200
    )
    order = make_order(world, req)
    r = post(
        world["store2c"],
        PR + "receipts/",
        {"order": order["id"], "lines": [{"order_line": order["lines"][0]["id"], "quantity": qty}]},
    )
    assert r.status_code == 201, r.content
    return order


def requisition(world, item_id=None, quantity=100, who="storec", cost=1000, **extra):
    line = {"quantity": quantity, "estimated_unit_cost_tzs": cost}
    if item_id:
        line["item"] = item_id
    else:
        line.update(description="Cooking pots", unit="piece")
    r = post(
        world[who],
        PR + "requisitions/",
        {
            "department": str(world["dept"].pk),
            "justification": "Monthly food supply",
            "lines": [line],
            **extra,
        },
    )
    assert r.status_code == 201, r.content
    return {**r.json(), "request_id": r.json()["request_id"]}


def supplier(world, name="Moshi Traders"):
    r = post(world["procc"], PR + "suppliers/", {"name": name, "phone": "0700"})
    assert r.status_code == 201, r.content
    return r.json()


def attach_quote(world, quotation_id, who="procc"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from tests.conftest import csrf_token

    client = world[who]
    r = client.post(
        "/api/v1/documents/",
        {
            "parent_type": "procurement_quotation",
            "parent_id": quotation_id,
            "file": SimpleUploadedFile("quote.pdf", b"%PDF-1.4\n%%EOF\n"),
        },
        format="multipart",
        HTTP_X_CSRFTOKEN=csrf_token(client),
    )
    assert r.status_code == 201, r.content


def quote_for(world, req, sup, amount=100_000, extra=2, who="procc"):
    """Three written quotations (with documents) so any order tier is satisfied; the chosen
    supplier is the lowest."""
    names = [sup] + [supplier(world, name=f"Rival {i} {req['number']}") for i in range(extra)]
    for i, s in enumerate(names):
        r = post(
            world[who],
            PR + "quotations/",
            {
                "requisition": req["id"],
                "supplier": s["id"],
                "kind": "WRITTEN",
                "amount_tzs": amount + i * 1000,
                "quoted_on": "2026-12-01",
            },
        )
        assert r.status_code == 201, r.content
        attach_quote(world, r.json()["id"], who)


def make_order(world, req, price=None, who="procc"):
    sup = supplier(world, name=f"Sup {req['number']}")
    quote_for(world, req, sup)
    prices = [
        {
            "line": ln["id"],
            "unit_cost_tzs": price if price is not None else ln["estimated_unit_cost_tzs"],
        }
        for ln in req["lines"]
    ]
    r = post(
        world[who],
        PR + "orders/",
        {"requisition": req["id"], "supplier": sup["id"], "prices": prices},
    )
    assert r.status_code == 201, r.content
    return r.json()


# --- Stores ---------------------------------------------------------------------------------


def test_storekeeper_adds_items_with_codes_and_low_stock_flags(world):
    a = item(world)
    assert (
        a["code"] == "ITM-0001" and a["stock"] == 0 and a["low"] is True
    )  # nothing held, below the reorder level
    assert item(world, "Rice")["code"] == "ITM-0002"
    assert (
        post(world["storec"], ST + "items/", {"name": "maize flour", "unit": "kg"}).status_code
        == 400
    )
    assert AuditEvent.objects.filter(event_type="STORES_ITEM_ADDED").count() == 2


@pytest.mark.parametrize("key", ["hrc", "swc", "finc"])
def test_people_without_stores_rights_see_and_change_nothing(world, key):
    item(world)
    assert world[key].get(ST + "items/").status_code == 403
    assert post(world[key], ST + "items/", {"name": "x", "unit": "y"}).status_code == 403
    assert post(world[key], ST + "issue/", {}).status_code == 403
    assert post(world[key], ST + "adjustments/", {}).status_code == 403


def test_procurement_officer_can_read_stores_but_not_change_stock(world):
    i = item(world)
    assert world["procc"].get(ST + "items/").status_code == 200
    assert (
        post(
            world["procc"],
            ST + "issue/",
            {"item": i["id"], "quantity": 1, "department": str(world["dept"].pk), "reason": "x"},
        ).status_code
        == 403
    )
    assert post(world["procc"], ST + "items/", {"name": "x", "unit": "y"}).status_code == 403


def test_issue_reduces_stock_and_is_refused_beyond_what_is_held(world):
    i = item(world)
    receive_stock(world, i["id"], 100)
    assert stock(world, i["id"]) == 100
    body = {
        "item": i["id"],
        "quantity": 30,
        "department": str(world["dept"].pk),
        "reason": "March meals",
    }
    r = post(world["storec"], ST + "issue/", body)
    assert r.status_code == 201 and r.json()["quantity"] == -30
    assert stock(world, i["id"]) == 70
    assert post(world["storec"], ST + "issue/", {**body, "quantity": 71}).status_code == 400
    assert post(world["storec"], ST + "issue/", {**body, "reason": ""}).status_code == 400
    assert stock(world, i["id"]) == 70
    assert world["storec"].get(ST + "items/?low=1").json()["results"] == []  # 70 > 50: not low
    post(world["storec"], ST + "issue/", {**body, "quantity": 30})
    assert [x["code"] for x in world["storec"].get(ST + "items/?low=1").json()["results"]] == [
        i["code"]
    ]


def test_returns_add_stock_back(world):
    i = item(world)
    receive_stock(world, i["id"], 10)
    post(
        world["storec"],
        ST + "issue/",
        {"item": i["id"], "quantity": 4, "department": str(world["dept"].pk), "reason": "x"},
    )
    assert (
        post(world["storec"], ST + "return/", {"item": i["id"], "quantity": 2}).status_code == 201
    )
    assert stock(world, i["id"]) == 8


def test_the_stock_ledger_cannot_be_changed_even_in_the_database(world):
    i = item(world)
    receive_stock(world, i["id"], 5)
    for sql in (
        "UPDATE stores_stockmovement SET quantity = 99",
        "DELETE FROM stores_stockmovement",
        "DELETE FROM stores_item",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)
    assert StockMovement.objects.count() == 1


def test_a_stock_adjustment_needs_executive_director_approval(world):
    i = item(world)
    receive_stock(world, i["id"], 20)
    r = post(
        world["storec"],
        ST + "adjustments/",
        {"item": i["id"], "quantity": -5, "reason": "Damaged by rain in store"},
    )
    assert r.status_code == 201, r.content
    assert stock(world, i["id"]) == 20  # nothing changes yet
    rid = r.json()["request_id"]
    assert ApprovalRequest.objects.get(pk=rid).risk_level == "HIGH"
    assert post(
        world["storec"], url("requests", rid, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    assert post(
        world["headc"], url("requests", rid, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    assert (
        post(world["edc"], url("requests", rid, "approve"), {"password": PASSWORD}).status_code
        == 200
    )
    assert stock(world, i["id"]) == 15
    m = StockMovement.objects.filter(kind="ADJUSTMENT").get()
    assert m.recorded_by_id == world["store"].pk and m.approved_by_id == world["ed"].pk


def test_adjustment_validation_and_rejection(world):
    i = item(world)
    receive_stock(world, i["id"], 10)
    body = {"item": i["id"], "quantity": -3, "reason": "Count short by three bags"}
    assert post(world["storec"], ST + "adjustments/", {**body, "quantity": 0}).status_code == 400
    assert (
        post(world["storec"], ST + "adjustments/", {**body, "reason": "short"}).status_code == 400
    )
    assert post(world["storec"], ST + "adjustments/", {**body, "quantity": -11}).status_code == 400
    rid = post(world["storec"], ST + "adjustments/", body).json()["request_id"]
    done = post(
        world["edc"],
        url("requests", rid, "reject"),
        {"comment": "Recount first", "password": PASSWORD},
    )
    assert done.status_code == 200 and stock(world, i["id"]) == 10
    assert AuditEvent.objects.filter(event_type="STORES_ADJUSTMENT_NOT_APPROVED").count() == 1


# --- Suppliers and requisitions -----------------------------------------------------------


def test_suppliers_need_the_procurement_key(world):
    assert post(world["storec"], PR + "suppliers/", {"name": "X"}).status_code == 403
    s = supplier(world)
    assert post(world["procc"], PR + "suppliers/", {"name": "moshi traders"}).status_code == 400
    r = patch(world["procc"], PR + f"suppliers/{s['id']}/", {"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert world["storec"].get(PR + "suppliers/").status_code == 200


@pytest.mark.unratified_limits
def test_a_requisition_goes_to_the_department_head_and_cannot_be_self_approved(world):
    req = requisition(world)
    assert req["status"] == "PENDING" and req["estimated_total_tzs"] == 100_000
    row = ApprovalRequest.objects.get(pk=req["request_id"])
    assert row.risk_level == "HIGH" and row.amount_tzs == 100_000  # limits unratified
    assert post(
        world["storec"], url("requests", row.pk, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    assert (
        post(world["headc"], url("requests", row.pk, "approve"), {"password": PASSWORD}).status_code
        == 200
    )
    listed = world["procc"].get(PR + "requisitions/?status=APPROVED").json()["results"]
    assert [r["number"] for r in listed] == [req["number"]]


def test_requisition_validation_and_who_may_raise_one(world):
    dept = str(world["dept"].pk)
    base = {"department": dept, "justification": "Need"}
    assert post(world["storec"], PR + "requisitions/", {**base, "lines": []}).status_code == 400
    bad = {"quantity": 1, "estimated_unit_cost_tzs": 0, "description": "x", "unit": "y"}
    assert (
        post(world["storec"], PR + "requisitions/", {**base, "lines": [bad]}).status_code == 400
    )  # zero cost
    assert (
        post(
            world["storec"],
            PR + "requisitions/",
            {**base, "lines": [{"quantity": 1, "estimated_unit_cost_tzs": 5}]},
        ).status_code
        == 400
    )
    good = {"quantity": 2, "estimated_unit_cost_tzs": 500, "description": "Pots", "unit": "piece"}
    assert post(world["hrc"], PR + "requisitions/", {**base, "lines": [good]}).status_code == 403
    assert post(world["procc"], PR + "requisitions/", {**base, "lines": [good]}).status_code == 201


def test_a_rejected_requisition_cannot_be_ordered(world):
    req = requisition(world)
    post(
        world["headc"],
        url("requests", req["request_id"], "reject"),
        {"comment": "No", "password": PASSWORD},
    )
    sup = supplier(world)
    r = post(
        world["procc"],
        PR + "orders/",
        {
            "requisition": req["id"],
            "supplier": sup["id"],
            "prices": [{"line": req["lines"][0]["id"], "unit_cost_tzs": 1000}],
        },
    )
    assert r.status_code == 400 and "approved" in r.content.decode()


# --- Orders and receipts --------------------------------------------------------------------


def approved(world, **kw):
    req = requisition(world, **kw)
    assert (
        post(
            world["headc"], url("requests", req["request_id"], "approve"), {"password": PASSWORD}
        ).status_code
        == 200
    )
    return req


def test_an_order_follows_an_approved_requisition_with_a_price_tolerance(world):
    req = approved(world)  # estimate TZS 100,000
    sup = supplier(world)
    quote_for(world, req, sup)
    line = req["lines"][0]["id"]

    def order(price, who="procc"):
        return post(
            world[who],
            PR + "orders/",
            {
                "requisition": req["id"],
                "supplier": sup["id"],
                "prices": [{"line": line, "unit_cost_tzs": price}],
            },
        )

    assert order(1200).status_code == 400  # 20% over the estimate
    assert order(1000, who="storec").status_code == 403
    ok = order(1100)  # exactly 10% over is allowed
    assert (
        ok.status_code == 201
        and ok.json()["total_tzs"] == 110_000
        and ok.json()["number"].startswith("PO-")
    )
    assert order(1000).status_code == 400  # one order per requisition
    assert world["procc"].get(PR + "requisitions/").json()["results"][0]["status"] == "ORDERED"


def test_the_person_who_raised_a_requisition_cannot_place_its_order(world):
    req = approved(world, who="procc")
    sup = supplier(world)
    quote_for(world, req, sup, who="proc2c")
    body = {
        "requisition": req["id"],
        "supplier": sup["id"],
        "prices": [{"line": req["lines"][0]["id"], "unit_cost_tzs": 1000}],
    }
    assert post(world["procc"], PR + "orders/", body).status_code == 400
    assert post(world["proc2c"], PR + "orders/", body).status_code == 201


def test_the_person_who_placed_an_order_cannot_receive_it(world):
    i = item(world)
    req = approved(world, item_id=i["id"], quantity=10)
    order = make_order(world, req)
    body = {"order": order["id"], "lines": [{"order_line": order["lines"][0]["id"], "quantity": 5}]}
    assert post(world["procc"], PR + "receipts/", body).status_code == 403  # no stores key
    assert post(world["storec"], PR + "receipts/", body).status_code == 201  # not the orderer


def test_receiving_adds_stock_tracks_partial_delivery_and_blocks_over_receipt(world):
    i = item(world)
    req = approved(world, item_id=i["id"], quantity=10)
    order = make_order(world, req)
    ln = order["lines"][0]["id"]
    first = post(
        world["store2c"],
        PR + "receipts/",
        {
            "order": order["id"],
            "delivery_note": "DN-77",
            "lines": [{"order_line": ln, "quantity": 6}],
        },
    )
    assert first.status_code == 201 and first.json()["status"] == "PARTLY_RECEIVED"
    assert stock(world, i["id"]) == 6
    assert (
        post(
            world["store2c"],
            PR + "receipts/",
            {"order": order["id"], "lines": [{"order_line": ln, "quantity": 5}]},
        ).status_code
        == 400
    )
    assert (
        post(
            world["store2c"],
            PR + "receipts/",
            {"order": order["id"], "lines": [{"order_line": ln, "quantity": 0}]},
        ).status_code
        == 400
    )
    last = post(
        world["store2c"],
        PR + "receipts/",
        {"order": order["id"], "lines": [{"order_line": ln, "quantity": 4}]},
    )
    assert last.json()["status"] == "RECEIVED" and stock(world, i["id"]) == 10
    assert (
        post(
            world["store2c"],
            PR + "receipts/",
            {"order": order["id"], "lines": [{"order_line": ln, "quantity": 1}]},
        ).status_code
        == 400
    )
    refs = set(StockMovement.objects.values_list("reference", flat=True))
    assert all(r.startswith("GRN-") for r in refs)
    assert AuditEvent.objects.filter(event_type="PROCUREMENT_GOODS_RECEIVED").count() == 2


def test_goods_that_are_not_stock_items_are_receipted_without_touching_stock(world):
    req = approved(world)  # "Cooking pots": no stock item
    order = make_order(world, req)
    r = post(
        world["storec"],
        PR + "receipts/",
        {"order": order["id"], "lines": [{"order_line": order["lines"][0]["id"], "quantity": 100}]},
    )
    assert r.status_code == 201 and r.json()["status"] == "RECEIVED"
    assert StockMovement.objects.count() == 0


def test_an_order_with_nothing_received_can_be_cancelled_once(world):
    req = approved(world)
    order = make_order(world, req)
    assert post(world["storec"], PR + f"orders/{order['id']}/cancel/", {}).status_code == 403
    assert (
        post(world["procc"], PR + f"orders/{order['id']}/cancel/", {}).json()["status"]
        == "CANCELLED"
    )
    assert post(world["procc"], PR + f"orders/{order['id']}/cancel/", {}).status_code == 400
    r = post(
        world["storec"],
        PR + "receipts/",
        {"order": order["id"], "lines": [{"order_line": order["lines"][0]["id"], "quantity": 1}]},
    )
    assert r.status_code == 400


def test_a_started_delivery_blocks_cancellation(world):
    req = approved(world)
    order = make_order(world, req)
    post(
        world["storec"],
        PR + "receipts/",
        {"order": order["id"], "lines": [{"order_line": order["lines"][0]["id"], "quantity": 1}]},
    )
    assert post(world["procc"], PR + f"orders/{order['id']}/cancel/", {}).status_code == 400


def test_orders_cannot_be_deleted_in_the_database(world):
    req = approved(world)
    make_order(world, req)
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM procurement_purchaseorder")


def test_procurement_pages_are_closed_to_other_roles(world):
    for key in ("hrc", "swc"):
        for path in ("suppliers/", "requisitions/", "orders/"):
            assert world[key].get(PR + path).status_code == 403


def test_order_documents_need_the_procurement_key(world):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from tests.conftest import csrf_token

    order = make_order(world, approved(world))

    def upload(client):
        return client.post(
            "/api/v1/documents/",
            {
                "parent_type": "purchase_order",
                "parent_id": order["id"],
                "file": SimpleUploadedFile("quote.pdf", b"%PDF-1.4\n%%EOF\n"),
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf_token(client),
        )

    assert upload(world["hrc"]).status_code in (403, 404)
    assert upload(world["procc"]).status_code == 201


def test_department_choices_are_names_only(world):
    for base in (ST, PR):
        r = world["storec"].get(base + "departments/")
        assert r.status_code == 200 and set(r.json()["results"][0]) == {"id", "name"}
        assert world["hrc"].get(base + "departments/").status_code == 403
