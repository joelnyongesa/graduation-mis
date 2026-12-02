"""Delete rejected Kobo submissions older than a retention limit (ADR 0017).

    python manage.py purge_rejected_submissions [--days 90]

Rejected payloads may hold personal data that never reached the proper tables. Fix and reprocess
them within the limit; after it they are deleted. Runs nightly in production (Phase 9).
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.integrations.kobo.services import purge_rejected_submissions

DEFAULT_DAYS = 90


class Command(BaseCommand):
    help = "Delete rejected Kobo submissions received more than --days days ago."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--days", type=int, default=DEFAULT_DAYS, help=f"Default {DEFAULT_DAYS}"
        )

    def handle(self, *args: Any, **options: Any) -> None:
        days = options["days"]
        if days < 1:
            raise CommandError("--days must be at least 1.")
        deleted = purge_rejected_submissions(older_than_days=days)
        self.stdout.write(f"Deleted {deleted} rejected submissions older than {days} days.")
