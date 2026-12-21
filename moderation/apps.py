from django.apps import AppConfig


class ModerationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "moderation"

    def ready(self):
        import moderation.checks  # noqa: F401
        import moderation.signals  # noqa: F401
