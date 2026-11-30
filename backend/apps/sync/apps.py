from django.apps import AppConfig


class SyncConfig(AppConfig):
    name = "apps.sync"
    label = "sync"
    verbose_name = "Synchronisation"

    def ready(self):
        from . import changelog, policies

        policies.register_all()
        changelog.connect_signals()
