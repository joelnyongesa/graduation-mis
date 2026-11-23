from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = "apps.api"
    label = "api"
    verbose_name = "API"

    def ready(self) -> None:
        # Registers the API key scheme with drf-spectacular.
        from . import schema  # noqa: F401
