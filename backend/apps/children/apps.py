from django.apps import AppConfig


class ChildrenConfig(AppConfig):
    name = "apps.children"
    label = "children"
    verbose_name = "Child profiles and social welfare"

    def ready(self):
        from . import documents  # noqa: F401  (registers the document parent policy)
