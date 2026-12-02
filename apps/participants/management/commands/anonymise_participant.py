"""Exit and anonymise one participant (SPEC.md §8.7). Cannot be undone.

    python manage.py anonymise_participant KEN-2026-000123 --reason moved_away --by me@example.org

Asks you to type the participant code again to confirm; `--yes` skips the question (for scripts).
`--by` must be a user with a membership that may enrol in the participant's programme: the change
is audit-logged in their name, exactly as if they had used the household page.
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core.models import User
from apps.participants.models import ExitReason, Participant
from apps.participants.services import anonymise_participant


class Command(BaseCommand):
    help = "Exit and anonymise a participant: names removed, identity deleted. Cannot be undone."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("code", help="Participant code, e.g. KEN-2026-000123")
        parser.add_argument("--reason", required=True, choices=ExitReason.values)
        parser.add_argument("--by", required=True, help="Email of the user doing this")
        parser.add_argument("--yes", action="store_true", help="Do not ask for confirmation")

    def handle(self, *args: Any, **options: Any) -> None:
        code = options["code"]
        participant = (
            Participant.objects.select_related("household__programme").filter(code=code).first()
        )
        if participant is None:
            raise CommandError(f"No participant with code {code}.")
        user = User.objects.filter(email__iexact=options["by"], is_active=True).first()
        if user is None:
            raise CommandError(f"No active user with email {options['by']}.")
        if not options["yes"]:
            self.stdout.write(
                f"This removes the names and identity data of {code} and cannot be undone."
            )
            if input("Type the participant code to confirm: ").strip() != code:
                raise CommandError("Not confirmed. Nothing was changed.")
        try:
            anonymise_participant(participant, options["reason"], by=user)
        except PermissionDenied as error:
            raise CommandError(
                f"{options['by']} may not exit participants of this programme."
            ) from error
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        self.stdout.write(
            self.style.SUCCESS(f"Participant {code} exited ({options['reason']}) and anonymised.")
        )
