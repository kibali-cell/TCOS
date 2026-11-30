from django.apps import AppConfig


class RbacTestAppConfig(AppConfig):
    name = "tests.rbac_testapp"
    label = "rbac_testapp"

    def ready(self):
        from apps.sync import registry
        from apps.sync.pending_only import pending_only_apply

        from . import ledger

        registry.register(
            registry.Policy(
                entity_type="rbac_testapp.LedgerEntry",
                model=self.get_model("LedgerEntry"),
                classification="CONFIDENTIAL",
                offline_read=True,
                conflict=registry.SERVER_WINS_MANUAL,
                scope=ledger.scope,
                serialize=ledger.serialize,
                operations=frozenset({"CREATE", "UPDATE"}),
                apply=pending_only_apply(
                    content_fields={"description", "amount_tzs"},
                    create=ledger.create,
                    update=ledger.update,
                ),
            )
        )
