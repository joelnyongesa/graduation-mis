"""Give a Kobo form mapping a new ingest token and print it once (ADR 0014).

    python manage.py rotate_ingest_token --form ken-household-enrolment

Paste the token into the form's Kobo REST service as the X-Ingest-Token header.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.integrations.kobo.models import FormMapping
from apps.integrations.kobo.services import set_ingest_token


class Command(BaseCommand):
    help = "Set a new ingest token for a Kobo form mapping; prints it once."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--form", required=True, help="Form slug")

    def handle(self, *args: Any, **options: Any) -> None:
        mapping = FormMapping.objects.filter(form_slug=options["form"]).first()
        if mapping is None:
            raise CommandError(f"No form mapping with slug {options['form']!r}.")
        token = set_ingest_token(mapping)
        self.stdout.write(f"New ingest token for {mapping.form_slug}; the old one no longer works.")
        self.stdout.write("Store it now; it cannot be shown again:")
        self.stdout.write(token)
