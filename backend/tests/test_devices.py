"""Slice 8: device registry, enrolment, proof of possession, revocation, quarantine."""

import base64
import uuid
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from django.utils import timezone

from apps.accounts.models import UserSession
from apps.audit.models import AuditEvent
from apps.devices import proof
from apps.devices.models import DeviceEnrolmentCode, QuarantinedChange
from apps.rbac.models import Role, UserRole
from tests.conftest import patch, post, sign_in

D = "/api/v1/devices/"


class Key:
    """What the browser's non-extractable Web Crypto key does, for tests."""

    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        der = self.private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.public = base64.b64encode(der).decode()

    def sign(self, message: bytes) -> str:
        r, s = decode_dss_signature(self.private.sign(message, ec.ECDSA(hashes.SHA256())))
        return base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()


def give(user, code):
    UserRole.objects.create(user=user, role=Role.objects.get(code=code))
    return user


@pytest.fixture
def admin(make_user):
    return give(make_user("admin1"), "ADMINISTRATOR")


@pytest.fixture
def admin2(make_user):
    return give(make_user("admin2"), "ADMINISTRATOR")


@pytest.fixture
def director(make_user):
    return give(make_user("director"), "EXECUTIVE_DIRECTOR")


@pytest.fixture
def staff(make_user):
    return make_user("staff1")


def browser(new_client, username):
    client = new_client()
    assert sign_in(client, username).status_code == 200
    return client


def register(client, user, name="Finance phone", kind="SMARTPHONE"):
    r = post(client, D, {"name": name, "device_type": kind, "assigned_user": str(user.pk)})
    assert r.status_code == 201, r.content
    return r.json()["device"]["id"], r.json()["enrolment_code"]


def enrol(client, code, key=None, code_for_signature=None):
    key = key or Key()
    normal = (
        proof.normalise
        if False
        else "".join(c for c in (code_for_signature or code).upper() if c.isalnum())
    )
    r = post(
        client,
        D + "enrol/",
        {
            "code": code,
            "public_key": key.public,
            "signature": key.sign(proof.enrol_message(normal)),
        },
    )
    return r, key


def prove(client, device_id, key):
    ch = post(client, D + "challenge/", {"device_id": device_id}).json()
    msg = proof.checkin_message(uuid.UUID(device_id), ch["nonce"])
    return {"device_id": device_id, "challenge_id": ch["challenge_id"], "signature": key.sign(msg)}


@pytest.fixture
def enrolled(new_client, admin, staff):
    """An enrolled phone: (device_id, key, user browser, admin browser)."""
    ac = browser(new_client, "admin1")
    device_id, code = register(ac, staff)
    uc = browser(new_client, "staff1")
    r, key = enrol(uc, code)
    assert r.status_code == 201, r.content
    return device_id, key, uc, ac


# --- Registration, codes, enrolment -----------------------------------------------------------


def test_only_authorised_people_can_register(new_client, staff, make_user):
    other = make_user("plain")
    for username in ("staff1", "plain"):
        c = browser(new_client, username)
        r = post(c, D, {"name": "x", "device_type": "TABLET"})
        assert r.status_code == 403
        assert c.get(D).status_code == 403
    assert new_client().get(D).status_code == 401
    assert other


def test_the_director_may_not_register_but_may_view(new_client, director, staff):
    c = browser(new_client, "director")
    assert c.get(D).status_code == 200
    assert post(c, D, {"name": "x", "device_type": "TABLET"}).status_code == 403


def test_code_is_shown_once_and_only_its_hash_is_stored(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    device_id, code = register(ac, staff)
    row = DeviceEnrolmentCode.objects.get(device_id=device_id)
    assert code not in row.code_hash and len(row.code_hash) == 64
    detail = ac.get(f"{D}{device_id}/").json()
    assert "enrolment_code" not in detail and code not in str(detail)
    assert ac.get(D).json()["results"][0]["status"] == "PENDING_ENROLMENT"


def test_enrolment_marks_active_stores_only_the_public_key_and_audits(enrolled):
    device_id, key, uc, ac = enrolled
    d = ac.get(f"{D}{device_id}/").json()
    assert d["status"] == "ACTIVE" and d["lease_expires_at"] and d["key_fingerprint"]
    assert key.public not in str(d)
    assert AuditEvent.objects.filter(event_type="DEVICE_ENROLLED").count() == 1


def test_code_is_single_use(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    _, code = register(ac, staff)
    uc = browser(new_client, "staff1")
    assert enrol(uc, code)[0].status_code == 201
    again, _ = enrol(uc, code)
    assert again.status_code == 400
    assert AuditEvent.objects.filter(event_type="DEVICE_ENROLMENT_FAILED", success=False).exists()


def test_wrong_and_expired_codes_fail_the_same_way(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    device_id, code = register(ac, staff)
    uc = browser(new_client, "staff1")
    wrong, _ = enrol(uc, "AAAA-BBBB-CCCC")
    DeviceEnrolmentCode.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    expired, _ = enrol(uc, code)
    assert wrong.status_code == expired.status_code == 400
    assert wrong.json()["error"]["details"] == expired.json()["error"]["details"]


def test_new_code_retires_the_old_one(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    device_id, old = register(ac, staff)
    new = post(ac, f"{D}{device_id}/code/").json()["enrolment_code"]
    uc = browser(new_client, "staff1")
    assert enrol(uc, old)[0].status_code == 400
    assert enrol(uc, new)[0].status_code == 201


def test_signature_by_another_key_is_refused_at_enrolment(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    _, code = register(ac, staff)
    uc = browser(new_client, "staff1")
    mine, other = Key(), Key()
    normal = "".join(c for c in code if c.isalnum())
    r = post(
        uc,
        D + "enrol/",
        {
            "code": code,
            "public_key": mine.public,
            "signature": other.sign(proof.enrol_message(normal)),
        },
    )
    assert r.status_code == 400


def test_a_different_user_cannot_enrol_a_device_assigned_to_someone_else(
    new_client, admin, staff, make_user
):
    make_user("intruder")
    ac = browser(new_client, "admin1")
    _, code = register(ac, staff)
    ic = browser(new_client, "intruder")
    assert enrol(ic, code)[0].status_code == 400


def test_bad_public_key_is_rejected(new_client, admin, staff):
    ac = browser(new_client, "admin1")
    _, code = register(ac, staff)
    uc = browser(new_client, "staff1")
    r = post(uc, D + "enrol/", {"code": code, "public_key": "not-a-key", "signature": "AAAA"})
    assert r.status_code == 400


# --- Proof of possession ----------------------------------------------------------------------


def test_check_in_renews_the_lease(new_client, enrolled):
    device_id, key, uc, ac = enrolled
    from apps.devices.models import Device

    Device.objects.filter(pk=device_id).update(lease_expires_at=timezone.now() + timedelta(hours=1))
    anon = new_client()
    r = post(anon, D + "check-in/", prove(anon, device_id, key))
    assert r.status_code == 200 and r.json()["can_sync"] is True and r.json()["wipe"] is False
    d = Device.objects.get(pk=device_id)
    assert d.lease_expires_at > timezone.now() + timedelta(days=6)


def test_request_signed_with_a_different_key_is_rejected(new_client, enrolled):
    device_id, _key, _uc, _ac = enrolled
    anon = new_client()
    r = post(anon, D + "check-in/", prove(anon, device_id, Key()))
    assert r.status_code == 403
    assert AuditEvent.objects.filter(event_type="DEVICE_PROOF_REFUSED").exists()


def test_challenge_is_single_use(new_client, enrolled):
    device_id, key, _uc, _ac = enrolled
    anon = new_client()
    body = prove(anon, device_id, key)
    assert post(anon, D + "check-in/", body).status_code == 200
    assert post(anon, D + "check-in/", body).status_code == 403


def test_unknown_device_gets_a_challenge_but_cannot_prove(db, new_client):
    anon = new_client()
    ghost = str(uuid.uuid4())
    assert post(anon, D + "challenge/", {"device_id": ghost}).status_code == 200
    assert post(anon, D + "check-in/", prove(anon, ghost, Key())).status_code == 403


def test_challenge_is_throttled(db, new_client):
    anon, ghost = new_client(), str(uuid.uuid4())
    codes = [post(anon, D + "challenge/", {"device_id": ghost}).status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and 429 in codes[10:]


def test_expired_challenge_is_refused(new_client, enrolled):
    from apps.devices.models import DeviceChallenge

    device_id, key, _uc, _ac = enrolled
    anon = new_client()
    body = prove(anon, device_id, key)
    DeviceChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert post(anon, D + "check-in/", body).status_code == 403


# --- Sessions, offline mode, logout -----------------------------------------------------------


def test_unregistered_browser_is_never_offline_enabled(new_client, staff):
    c = browser(new_client, "staff1")
    me = c.get("/api/v1/auth/me/").json()["device"]
    assert me["offline_allowed"] is False and me["registered"] is False


def test_linking_a_session_enables_offline_and_logout_keeps_data(new_client, enrolled):
    device_id, key, uc, _ac = enrolled
    # enrolment already linked the enrolling session
    assert uc.get("/api/v1/auth/me/").json()["device"]["offline_allowed"] is True
    out = post(uc, "/api/v1/auth/logout/").json()
    assert out == {"clear_local_data": False, "clear_key_material": True}
    fresh = browser(new_client, "staff1")
    assert fresh.get("/api/v1/auth/me/").json()["device"]["offline_allowed"] is False
    r = post(fresh, D + "link-session/", prove(fresh, device_id, key))
    assert r.status_code == 200
    assert fresh.get("/api/v1/auth/me/").json()["device"]["offline_allowed"] is True


def test_logout_on_unregistered_browser_clears_local_data(new_client, staff):
    c = browser(new_client, "staff1")
    assert post(c, "/api/v1/auth/logout/").json()["clear_local_data"] is True


def test_another_user_cannot_link_a_session_to_someones_device(new_client, enrolled, make_user):
    device_id, key, _uc, _ac = enrolled
    make_user("other")
    oc = browser(new_client, "other")
    assert post(oc, D + "link-session/", prove(oc, device_id, key)).status_code == 403


# --- Revocation, suspension, reactivation -----------------------------------------------------


def test_revoking_ends_sessions_at_once_and_every_endpoint_refuses(new_client, enrolled):
    device_id, key, uc, ac = enrolled
    assert uc.get("/api/v1/auth/me/").status_code == 200
    assert post(ac, f"{D}{device_id}/revoke/", {"reason": "Phone lost"}).status_code == 200
    for url in (
        "/api/v1/auth/me/",
        "/api/v1/approvals/requests/",
        "/api/v1/dashboard/",
        D + "mine/",
    ):
        assert uc.get(url).status_code == 401, url
    assert not UserSession.objects.filter(device_id=device_id, ended_at__isnull=True).exists()
    assert UserSession.objects.filter(device_id=device_id, ended_reason="DEVICE_BLOCKED").exists()
    # the person can still sign in elsewhere, but not use the device
    fresh = browser(new_client, "staff1")
    assert post(fresh, D + "link-session/", prove(fresh, device_id, key)).status_code == 403


def test_revocation_needs_a_reason_and_is_audited(new_client, enrolled):
    device_id, _key, _uc, ac = enrolled
    assert post(ac, f"{D}{device_id}/revoke/", {"reason": ""}).status_code == 400
    assert post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"}).status_code == 200
    ev = AuditEvent.objects.get(event_type="DEVICE_REVOKED")
    assert ev.metadata["reason"] == "Lost" and ev.metadata["sessions_ended"] >= 1
    assert post(ac, f"{D}{device_id}/revoke/", {"reason": "again"}).status_code == 409


def test_executive_director_can_revoke_but_ordinary_staff_cannot(new_client, enrolled, director):
    device_id, _key, uc, _ac = enrolled
    assert post(uc, f"{D}{device_id}/revoke/", {"reason": "x"}).status_code == 403
    dc = browser(new_client, "director")
    assert post(dc, f"{D}{device_id}/revoke/", {"reason": "Policy"}).status_code == 200


def test_wipe_is_delivered_and_acknowledged(new_client, enrolled):
    device_id, key, _uc, ac = enrolled
    from apps.devices.models import Device

    post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    anon = new_client()
    r = post(anon, D + "check-in/", prove(anon, device_id, key))
    assert r.json()["wipe"] is True and r.json()["can_sync"] is False
    assert Device.objects.get(pk=device_id).wipe_acknowledged_at is None
    body = prove(anon, device_id, key)
    post(anon, D + "check-in/", {**body, "wiped": True})
    assert Device.objects.get(pk=device_id).wipe_acknowledged_at is not None
    assert AuditEvent.objects.filter(event_type="DEVICE_WIPE_ACKNOWLEDGED").exists()


def test_revoked_device_never_gets_its_lease_renewed(new_client, enrolled):
    device_id, key, _uc, ac = enrolled
    from apps.devices.models import Device

    post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    before = Device.objects.get(pk=device_id).lease_expires_at
    anon = new_client()
    post(anon, D + "check-in/", prove(anon, device_id, key))
    assert Device.objects.get(pk=device_id).lease_expires_at == before


def test_revoked_device_cannot_be_reactivated(new_client, enrolled, admin2):
    device_id, _key, _uc, _ac = enrolled
    a2 = browser(new_client, "admin2")
    post(a2, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    r = post(a2, f"{D}{device_id}/reactivate/", {"identity_check": "Checked passport in person"})
    assert r.status_code == 409


def test_user_can_suspend_own_device_and_not_someone_elses(new_client, enrolled, make_user):
    device_id, key, uc, _ac = enrolled
    make_user("other")
    oc = browser(new_client, "other")
    assert post(oc, f"{D}mine/{device_id}/suspend/").status_code == 404
    r = post(uc, f"{D}mine/{device_id}/suspend/")
    assert r.status_code == 200 and r.json()["status"] == "SUSPENDED"
    assert uc.get("/api/v1/auth/me/").status_code == 401  # its session ended
    anon = new_client()
    state = post(anon, D + "check-in/", prove(anon, device_id, key)).json()
    assert state["locked"] is True and state["can_sync"] is False and state["wipe"] is False


def test_reactivation_needs_an_identity_note_an_administrator_and_a_different_person(
    new_client, enrolled, admin2, make_user
):
    device_id, _key, uc, ac = enrolled
    post(uc, f"{D}mine/{device_id}/suspend/")
    assert post(ac, f"{D}{device_id}/reactivate/", {"identity_check": "short"}).status_code == 400
    # director cannot (no APPROVE on devices)
    give(make_user("director"), "EXECUTIVE_DIRECTOR")
    dc = browser(new_client, "director")
    assert (
        post(
            dc, f"{D}{device_id}/reactivate/", {"identity_check": "Seen in person with ID"}
        ).status_code
        == 403
    )
    r = post(
        ac, f"{D}{device_id}/reactivate/", {"identity_check": "Seen in person with staff ID card"}
    )
    assert r.status_code == 200 and r.json()["status"] == "ACTIVE"
    ev = AuditEvent.objects.get(event_type="DEVICE_REACTIVATED")
    assert "staff ID card" in ev.metadata["identity_check"]


def test_an_administrator_cannot_reactivate_their_own_device(new_client, admin, admin2):
    a1 = browser(new_client, "admin1")
    device_id, code = register(a1, admin)
    assert enrol(a1, code)[0].status_code == 201
    post(a1, f"{D}mine/{device_id}/suspend/")
    a1 = browser(new_client, "admin1")
    r = post(a1, f"{D}{device_id}/reactivate/", {"identity_check": "Checked by myself in person"})
    assert r.status_code == 403
    a2 = browser(new_client, "admin2")
    assert (
        post(
            a2, f"{D}{device_id}/reactivate/", {"identity_check": "Seen in person, ID card"}
        ).status_code
        == 200
    )


# --- Lease ------------------------------------------------------------------------------------


def test_expired_lease_forces_wipe_and_reauthentication(new_client, enrolled):
    device_id, key, _uc, ac = enrolled
    from apps.devices.models import Device

    Device.objects.filter(pk=device_id).update(
        lease_expires_at=timezone.now() - timedelta(minutes=1)
    )
    anon = new_client()
    state = post(anon, D + "check-in/", prove(anon, device_id, key)).json()
    assert state["status"] == "EXPIRED" and state["wipe"] is True and state["can_sync"] is False
    assert AuditEvent.objects.filter(event_type="DEVICE_EXPIRED").exists()
    assert ac.get(f"{D}{device_id}/").json()["status"] == "EXPIRED"


def test_extend_lease_is_bounded_and_audited(new_client, enrolled):
    device_id, _key, _uc, ac = enrolled
    assert post(ac, f"{D}{device_id}/extend-lease/", {"days": 0}).status_code == 400
    assert post(ac, f"{D}{device_id}/extend-lease/", {"days": 31}).status_code == 400
    assert post(ac, f"{D}{device_id}/extend-lease/", {"days": 3}).status_code == 200
    assert AuditEvent.objects.filter(event_type="DEVICE_LEASE_EXTENDED").exists()


# --- Account events end device sessions -------------------------------------------------------


def test_deactivating_a_user_revokes_their_devices(new_client, enrolled, staff):
    device_id, _key, uc, ac = enrolled
    from apps.accounts.models import User

    r = post(
        ac, f"/api/v1/users/{staff.pk}/status/", {"status": User.Status.INACTIVE, "reason": "Left"}
    )
    assert r.status_code == 200, r.content
    assert ac.get(f"{D}{device_id}/").json()["status"] == "REVOKED"
    assert uc.get("/api/v1/auth/me/").status_code == 401


def test_password_reset_ends_device_sessions(new_client, enrolled, staff):
    from apps.accounts import services

    _device_id, _key, uc, _ac = enrolled
    services.end_all_sessions(staff, UserSession.EndReason.PASSWORD_CHANGED)
    assert uc.get("/api/v1/auth/me/").status_code == 401


# --- History and listing ----------------------------------------------------------------------


def test_history_and_filters(new_client, enrolled):
    device_id, _key, _uc, ac = enrolled
    h = ac.get(f"{D}{device_id}/history/").json()["results"]
    assert {e["event_type"] for e in h} >= {"DEVICE_REGISTERED", "DEVICE_ENROLLED"}
    assert ac.get(D + "?status=ACTIVE").json()["count"] == 1
    assert ac.get(D + "?status=REVOKED").json()["count"] == 0
    assert ac.get(D + "?search=finance").json()["count"] == 1
    assert patch(ac, f"{D}{device_id}/", {"name": "Renamed"}).json()["name"] == "Renamed"


def test_users_see_only_their_own_devices(new_client, enrolled, make_user):
    make_user("other")
    oc = browser(new_client, "other")
    assert oc.get(D + "mine/").json()["results"] == []
    _id, _key, uc, _ac = enrolled
    assert len(uc.get(D + "mine/").json()["results"]) == 1
    assert "key_fingerprint" not in str(uc.get(D + "mine/").json())


# --- Quarantine -------------------------------------------------------------------------------


def _change(**extra):
    return {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": "approvals.ApprovalRequest",
        "operation": "CREATE",
        "payload": {"title": "Offline request"},
        **extra,
    }


def test_changes_from_a_revoked_device_are_held_not_applied(new_client, enrolled):
    from apps.approvals.models import ApprovalRequest

    device_id, key, _uc, ac = enrolled
    post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    anon = new_client()
    change = _change()
    body = {**prove(anon, device_id, key), "changes": [change]}
    r = post(anon, D + "quarantine/send/", body)
    assert r.status_code == 200 and r.json() == {"held": 1, "already_held": 0}
    assert QuarantinedChange.objects.get().review_status == "PENDING"
    assert ApprovalRequest.objects.count() == 0
    again = post(anon, D + "quarantine/send/", {**prove(anon, device_id, key), "changes": [change]})
    assert again.json() == {"held": 0, "already_held": 1}
    assert QuarantinedChange.objects.count() == 1


def test_an_active_device_cannot_use_the_quarantine_route(new_client, enrolled):
    device_id, key, _uc, _ac = enrolled
    anon = new_client()
    r = post(anon, D + "quarantine/send/", {**prove(anon, device_id, key), "changes": [_change()]})
    assert r.status_code == 409


def test_quarantine_needs_proof_and_valid_input(new_client, enrolled):
    device_id, key, _uc, ac = enrolled
    post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    anon = new_client()
    assert (
        post(
            anon, D + "quarantine/send/", {**prove(anon, device_id, Key()), "changes": [_change()]}
        ).status_code
        == 403
    )
    assert (
        post(
            anon,
            D + "quarantine/send/",
            {**prove(anon, device_id, key), "changes": [{"mutation_id": "bad"}]},
        ).status_code
        == 400
    )
    big = _change(payload={"x": "y" * 70000})
    assert (
        post(
            anon, D + "quarantine/send/", {**prove(anon, device_id, key), "changes": [big]}
        ).status_code
        == 400
    )


@pytest.fixture
def held(new_client, enrolled):
    device_id, key, uc, ac = enrolled
    post(ac, f"{D}{device_id}/revoke/", {"reason": "Lost"})
    anon = new_client()
    post(anon, D + "quarantine/send/", {**prove(anon, device_id, key), "changes": [_change()]})
    return QuarantinedChange.objects.get(), uc, ac


def test_reviewer_must_be_independent(new_client, held, admin2):
    row, uc, ac = held
    url = f"{D}quarantine/{row.pk}/decide/"
    body = {"decision": "DISCARDED", "note": "Not trusted"}
    # the administrator who registered and revoked the device
    assert post(ac, url, body).status_code == 403
    assert post(ac, url, body).json()["error"]["code"] == "reviewer_not_independent"
    # the device's own user lost their session with the device, and has no permission anyway
    assert post(uc, url, body).status_code == 401
    a2 = browser(new_client, "admin2")
    r = post(a2, url, body)
    assert r.status_code == 200 and r.json()["review_status"] == "DISCARDED"
    assert AuditEvent.objects.filter(event_type="QUARANTINE_DECIDED").exists()
    assert post(a2, url, body).status_code == 409


def test_quarantine_list_is_permission_checked(new_client, held, admin2, staff):
    row, uc, _ac = held
    assert uc.get(D + "quarantine/").status_code == 401
    plain = browser(new_client, "staff1")
    assert plain.get(D + "quarantine/").status_code == 403
    a2 = browser(new_client, "admin2")
    assert a2.get(D + "quarantine/").json()["count"] == 1
    assert (
        post(
            a2, f"{D}quarantine/{row.pk}/decide/", {"decision": "ACCEPTED", "note": ""}
        ).status_code
        == 400
    )
    post(a2, f"{D}quarantine/{row.pk}/decide/", {"decision": "DISCARDED", "note": "Not genuine"})
    assert a2.get(D + "quarantine/").json()["count"] == 0
    assert a2.get(D + "quarantine/?status=ALL").json()["count"] == 1


def test_accepting_a_change_that_cannot_be_applied_leaves_it_held(new_client, held, admin2):
    """Accept applies through the push checks. This held change has no valid record id and a
    payload the server would refuse, so it stays held and nothing is created."""
    from apps.approvals.models import ApprovalRequest

    row, _uc, _ac = held
    a2 = browser(new_client, "admin2")
    r = post(a2, f"{D}quarantine/{row.pk}/decide/", {"decision": "ACCEPTED", "note": "Genuine"})
    assert r.status_code == 400
    assert ApprovalRequest.objects.count() == 0
    row.refresh_from_db()
    assert row.review_status == "PENDING" and row.applied_at is None
