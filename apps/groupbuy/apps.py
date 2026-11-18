"""AppConfig for MultiCart Community Group Buying."""
from django.apps import AppConfig


class GroupbuyConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.groupbuy"
    verbose_name = "Community Group Buying"
