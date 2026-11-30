"""Every model declares a sync policy, and what it declares matches the registry."""

import pytest
from django.apps import apps

from apps.sync import registry

SKIP = {"auth", "contenttypes", "sessions", "admin"}


def _flags(model):
    policy = model.SYNC_POLICY
    if isinstance(policy, str):
        return {"offline_read": False, "offline_write": False}
    return policy


def test_every_model_declares_a_sync_policy():
    missing = [
        m._meta.label
        for m in apps.get_models()
        if m._meta.app_label not in SKIP and not hasattr(m, "SYNC_POLICY")
    ]
    assert missing == [], f"Models with no SYNC_POLICY (CLAUDE.md rule 16): {missing}"


def test_a_model_that_is_offline_is_registered_and_agrees():
    for model in apps.get_models():
        if model._meta.app_label in SKIP:
            continue
        flags = _flags(model)
        policy = registry.for_model(model)
        if flags.get("offline_read") or flags.get("offline_write"):
            assert policy is not None, f"{model._meta.label} is offline but not registered"
            assert policy.offline_read == flags["offline_read"], model._meta.label
            assert policy.offline_write == flags["offline_write"], model._meta.label
            assert policy.classification == flags["classification"], model._meta.label
        else:
            assert policy is None or not (policy.offline_read or policy.offline_write), (
                f"{model._meta.label} is online-only but registered as offline"
            )


def test_nothing_child_sensitive_is_registered():
    assert all(p.classification != "CHILD_SENSITIVE" for p in registry.all_policies())


@pytest.mark.parametrize("label", ["accounts.User", "audit.AuditEvent", "devices.Device"])
def test_sensitive_models_are_online_only(label):
    assert registry.get(label) is None
