# ruff: noqa: F811
"""Slice 19: donors (D-172 to D-176)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit.models import AuditEvent
from apps.donors.models import Communication, Donor
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, patch, post
from tests.test_slice16 import (  # noqa: F401
    FIN,
    approve,
    balance,
    bank,
    categories,
    evidence,
    income,
    world,
)

pytestmark = pytest.mark.django_db
DN = "/api/v1/donors/"
TODAY = date.today()


@pytest.fixture
def dw(world, staff):
    user, client = staff("DONOR_RELATIONS_OFFICER", username="donoruser")
    world["donor"], world["donorc"] = user, client
    return world


def donor(world, **extra):
    body = {"kind": "ORGANISATION", "name": f"Friends of Tuleeni {Donor.objects.count()}"}
    return post(world["donorc"], DN + "donors/", body | extra)


def gift(world, d, amount=250_000, **extra):
    body = {
        "donor": d["id"],
        "amount_tzs": amount,
        "received_on": TODAY.isoformat(),
        "method": "Bank transfer",
    }
    return post(world["donorc"], DN + "contributions/", body | extra)


# --- Permissions and privacy ------------------------------------------------------------------


def test_only_donor_staff_can_write_and_viewers_cannot_write(dw):
    assert donor(dw).status_code == 201
    for key in ("finc", "boardc", "edc"):
        assert dw[key].get(DN + "donors/").status_code == 200
        assert post(dw[key], DN + "donors/", {"kind": "INDIVIDUAL", "name": "X"}).status_code == 403
    for key in ("swc", "educ", "medc", "hrc"):
        assert dw[key].get(DN + "donors/").status_code == 403


def test_the_donor_officer_has_no_finance_access(dw):
    assert dw["donorc"].get(FIN + "summary/").status_code == 403
    assert post(dw["donorc"], FIN + "income/", {}).status_code == 403


def test_donor_details_are_not_written_to_the_audit_log(dw):
    d = donor(dw, name="Quiet Donor Ltd", email="private@example.org", phone="+255700000000").json()
    assert d["email"] == "private@example.org"
    text = " ".join(str(e.metadata) for e in AuditEvent.objects.filter(event_type="DONOR_ADDED"))
    assert "Quiet Donor" not in text and "private@" not in text and "+2557" not in text
    assert d["number"] in text


def test_the_list_hides_contact_details(dw):
    donor(dw, email="private@example.org")
    row = dw["donorc"].get(DN + "donors/").json()["results"][0]
    assert "email" not in row and "phone" not in row and "notes" not in row


def test_duplicate_donor_names_are_refused_and_archiving_hides_a_donor(dw):
    d = donor(dw, name="Same Name").json()
    assert donor(dw, name="same name").status_code == 400
    assert patch(dw["donorc"], DN + f"donors/{d['id']}/", {"is_archived": True}).status_code == 200
    assert dw["donorc"].get(DN + "donors/").json()["count"] == 0
    assert gift(dw, d).status_code == 400  # no gifts for an archived donor


def test_donor_rows_cannot_be_deleted_and_the_communication_log_cannot_be_edited(dw):
    d = donor(dw).json()
    post(
        dw["donorc"],
        DN + "communications/",
        {
            "donor": d["id"],
            "kind": "THANK_YOU",
            "channel": "EMAIL",
            "sent_on": TODAY.isoformat(),
            "summary": "Thanked for the gift",
        },
    )
    for sql in (
        "DELETE FROM donors_donor",
        "DELETE FROM donors_communication",
        "UPDATE donors_communication SET summary = 'x'",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql)
    assert Communication.objects.count() == 1


# --- Contact consent ---------------------------------------------------------------------------


def test_appeals_and_reports_need_the_donors_consent_but_thanks_do_not(dw):
    d = donor(dw).json()
    base = {
        "donor": d["id"],
        "channel": "EMAIL",
        "sent_on": TODAY.isoformat(),
        "summary": "Annual update",
    }
    assert post(dw["donorc"], DN + "communications/", base | {"kind": "APPEAL"}).status_code == 400
    assert (
        post(dw["donorc"], DN + "communications/", base | {"kind": "THANK_YOU"}).status_code == 201
    )
    patch(dw["donorc"], DN + f"donors/{d['id']}/", {"consent_to_contact": True})
    ok = post(dw["donorc"], DN + "communications/", base | {"kind": "IMPACT_REPORT"})
    assert ok.status_code == 201
    detail = dw["donorc"].get(DN + f"donors/{d['id']}/").json()
    assert detail["consent_recorded_on"] == TODAY.isoformat()
    assert len(detail["communications"]) == 2


# --- Pledges -----------------------------------------------------------------------------------


def test_pledges_track_what_has_been_confirmed_and_can_be_cancelled_with_a_reason(dw):
    d = donor(dw).json()
    r = post(
        dw["donorc"],
        DN + "pledges/",
        {
            "donor": d["id"],
            "amount_tzs": 1_000_000,
            "pledged_on": (TODAY - timedelta(days=30)).isoformat(),
            "due_date": (TODAY - timedelta(days=1)).isoformat(),
        },
    )
    assert r.status_code == 201, r.content
    p = r.json()
    assert p["outstanding_tzs"] == 1_000_000 and p["received_tzs"] == 0
    bad = post(
        dw["donorc"],
        DN + "pledges/",
        {
            "donor": d["id"],
            "amount_tzs": 5,
            "pledged_on": TODAY.isoformat(),
            "due_date": (TODAY - timedelta(days=3)).isoformat(),
        },
    )
    assert bad.status_code == 400
    assert dw["donorc"].get(DN + "summary/").json()["pledges_overdue"] == 1
    assert (
        post(dw["donorc"], DN + f"pledges/{p['id']}/cancel/", {"reason": "short"}).status_code
        == 400
    )
    done = post(
        dw["donorc"], DN + f"pledges/{p['id']}/cancel/", {"reason": "Donor withdrew the pledge"}
    )
    assert done.status_code == 200 and done.json()["outstanding_tzs"] == 0
    assert gift(dw, d, pledge=p["id"]).status_code == 400  # cancelled pledge


def test_restricted_gifts_must_name_their_purpose_and_inherit_a_restricted_pledge(dw):
    d = donor(dw).json()
    assert gift(dw, d, restricted=True).status_code == 400
    ok = gift(dw, d, restricted=True, designated_purpose="School fees")
    assert ok.status_code == 201 and ok.json()["designated_purpose"] == "School fees"
    p = post(
        dw["donorc"],
        DN + "pledges/",
        {
            "donor": d["id"],
            "amount_tzs": 500_000,
            "pledged_on": TODAY.isoformat(),
            "restricted": True,
            "designated_purpose": "Water project",
        },
    ).json()
    g = gift(dw, d, pledge=p["id"]).json()
    assert g["restricted"] is True and g["designated_purpose"] == "Water project"


# --- Gifts become real only through Finance ---------------------------------------------------


def test_a_gift_is_not_counted_until_finance_verifies_and_posts_the_income(dw, bank):
    d = donor(dw).json()
    g = gift(dw, d, 250_000).json()
    assert g["status"] == "RECORDED"
    assert dw["donorc"].get(DN + "summary/").json()["confirmed_tzs"] == 0
    # wrong amount is refused
    assert income(dw, bank, 100_000, contribution=g["id"]).status_code == 400
    r = income(dw, bank, 250_000, contribution=g["id"])
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    mid = dw["donorc"].get(DN + f"donors/{d['id']}/").json()["contributions"][0]
    assert mid["status"] == "AWAITING" and mid["income_request_id"] == rid
    # one income request per gift
    assert income(dw, bank, 250_000, contribution=g["id"]).status_code == 400
    assert dw["donorc"].get(DN + "summary/").json()["confirmed_tzs"] == 0
    assert evidence(dw, rid).status_code == 201
    assert approve(dw, rid).status_code == 200
    done = dw["donorc"].get(DN + f"donors/{d['id']}/").json()["contributions"][0]
    assert done["status"] == "CONFIRMED" and done["ledger_entry_number"].startswith("TXN-")
    s = dw["donorc"].get(DN + "summary/").json()
    assert s["confirmed_tzs"] == 250_000 and s["unrestricted_tzs"] == 250_000
    assert balance(dw, bank) == 1_250_000
    assert AuditEvent.objects.filter(event_type="DONOR_CONTRIBUTION_CONFIRMED").exists()
    # confirmed money cannot be voided from the donor side
    assert (
        post(
            dw["donorc"], DN + f"contributions/{g['id']}/void/", {"reason": "mistake made"}
        ).status_code
        == 400
    )


def test_a_refused_income_releases_the_gift_for_a_new_attempt(dw, bank):
    d = donor(dw).json()
    g = gift(dw, d, 90_000).json()
    rid = income(dw, bank, 90_000, contribution=g["id"]).json()["request_id"]
    done = post(
        dw["edc"], url("requests", rid, "reject"), {"comment": "No proof", "password": PASSWORD}
    )
    assert done.status_code == 200
    row = dw["donorc"].get(DN + f"donors/{d['id']}/").json()["contributions"][0]
    assert row["status"] == "RECORDED" and row["income_request_id"] is None
    assert income(dw, bank, 90_000, contribution=g["id"]).status_code == 201


def test_a_gift_not_yet_sent_to_finance_can_be_voided_with_a_reason(dw, bank):
    d = donor(dw).json()
    g = gift(dw, d).json()
    assert (
        post(dw["donorc"], DN + f"contributions/{g['id']}/void/", {"reason": "oops"}).status_code
        == 400
    )
    ok = post(
        dw["donorc"], DN + f"contributions/{g['id']}/void/", {"reason": "Recorded twice by mistake"}
    )
    assert ok.status_code == 200 and ok.json()["status"] == "VOIDED"
    assert income(dw, bank, 250_000, contribution=g["id"]).status_code == 400
    assert gift(dw, d, received_on=(TODAY + timedelta(days=2)).isoformat()).status_code == 400
