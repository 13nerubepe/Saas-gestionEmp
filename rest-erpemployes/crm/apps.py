from django.apps import AppConfig


class CrmConfig(AppConfig):
    name = "crm"

    def ready(self):
        # Connects the receivers of agents.signals (US-07).
        from crm import receivers  # noqa: F401
