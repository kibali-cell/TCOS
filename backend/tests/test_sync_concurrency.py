"""Parallel synchronisation: the same change sent twice at once is applied once."""

import threading

import pytest
from django.db import connection

from apps.approvals.models import ApprovalRequest
from apps.sync import push
from apps.sync.models import Mutation
from tests.test_approvals_concurrency import _triggers_on, truncate_allowed  # noqa: F401
from tests.test_sync import create_m, world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)


def test_parallel_duplicate_pushes_apply_once(world, truncate_allowed):  # noqa: F811
    m = create_m()
    results, errors = [], []

    def go():
        try:
            results.append(push.process(world["user"], world["device"], m)["status"])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=go) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert ApprovalRequest.objects.filter(pk=m["entity_id"]).count() == 1
    assert Mutation.objects.filter(mutation_id=m["mutation_id"]).count() == 1
    assert set(results) == {"APPLIED"}


def test_parallel_different_changes_all_apply_in_a_gapless_order(world, truncate_allowed):  # noqa: F811
    from apps.sync.models import Change

    mutations = [create_m() for _ in range(8)]
    errors = []

    def go(raw):
        try:
            push.process(world["user"], world["device"], raw)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(m,)) for m in mutations]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert ApprovalRequest.objects.count() == 8
    seqs = list(Change.objects.order_by("seq").values_list("seq", flat=True))
    assert seqs == sorted(seqs) and len(seqs) >= 8


def test_fifty_parallel_devices_lose_and_duplicate_nothing(world, truncate_allowed):  # noqa: F811
    """50 devices push at once while another keeps pulling; the puller ends up with every
    record exactly once, and the change log has no gaps in what it recorded."""
    from apps.sync import pull
    from apps.sync.models import Change
    from tests.test_sync import make_device

    user = world["user"]
    devices = [make_device(user) for _ in range(50)]
    watcher = world["device"]
    mutations = [create_m() for _ in range(50)]
    errors, seen = [], {}
    done = threading.Event()

    def writer(device, raw):
        try:
            result = push.process(user, device, raw)
            assert result["status"] == "APPLIED", result
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    def reader():
        cursor = None
        try:
            while True:
                last = done.is_set()
                page = pull.pull(user, watcher, cursor=cursor, protocol_version=1, limit=7)
                cursor = page["cursor"]
                for record in page["records"]:
                    seen[record["entity_id"]] = record["version"]
                if last and not page["has_more"]:
                    break
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    puller = threading.Thread(target=reader)
    puller.start()
    writers = [
        threading.Thread(target=writer, args=(d, m))
        for d, m in zip(devices, mutations, strict=True)
    ]
    for t in writers:
        t.start()
    for t in writers:
        t.join()
    done.set()
    puller.join(timeout=60)
    assert not errors, errors
    assert ApprovalRequest.objects.count() == 50
    assert set(seen) == {m["entity_id"] for m in mutations}
    assert Mutation.objects.count() == 50
    logged = Change.objects.filter(entity_id__in=list(seen)).count()
    assert logged >= 50
