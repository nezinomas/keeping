from django.apps import AppConfig

APP_NAME = "bookkeeping"


class BookkeepingConfig(AppConfig):
    name = f"project.{APP_NAME}"

    def ready(self):
        from . import signals  # noqa: F401
