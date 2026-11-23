"""Create a read-only API key for one programme and print it once (ADR 0013).

    python manage.py create_api_key --programme KEN-GRAD --name "Lakehouse loader"

Only a hash is stored: copy the printed key straight into the client's secret store.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.api.models import ProgrammeAPIKey
from apps.core.models import Programme


class Command(BaseCommand):
    help = "Create a read-only API key bound to one programme; prints the key once."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--programme", required=True, help="Programme code, e.g. KEN-GRAD")
        parser.add_argument("--name", required=True, help="Who or what uses the key")

    def handle(self, *args: Any, **options: Any) -> None:
        programme = Programme.objects.filter(code=options["programme"], is_active=True).first()
        if programme is None:
            raise CommandError(f"No active programme with code {options['programme']!r}.")
        api_key, key = ProgrammeAPIKey.objects.create_key(name=options["name"], programme=programme)
        self.stdout.write(f"Created API key {api_key.prefix} for {programme.code}.")
        self.stdout.write("Store it now; it cannot be shown again:")
        self.stdout.write(key)
