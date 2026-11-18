"""AppConfig for MultiCart Circular Commerce."""
from django.apps import AppConfig


class CircularConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.circular"
    verbose_name = "Circular Commerce & Trade-In"
