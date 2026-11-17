"""Core app configuration and SQLite concurrency optimization."""
from django.apps import AppConfig
from django.db.backends.signals import connection_created


def configure_sqlite_pragma(sender, connection, **kwargs):
    """Enable WAL mode and foreign keys on SQLite connections for better concurrency and integrity."""
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=20000;")


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core & Platform Settings"

    def ready(self):
        connection_created.connect(configure_sqlite_pragma)
