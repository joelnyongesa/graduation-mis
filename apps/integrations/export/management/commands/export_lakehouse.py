"""Write the day's changes as Parquet files for the analytics lakehouse (SPEC.md §10.2).

    python manage.py export_lakehouse [--date YYYY-MM-DD] [--full]

Default date: yesterday in UTC. Writes `<entity>/dt=YYYY-MM-DD/part-000.parquet` under EXPORT_URI.
In production this runs nightly as a Cloud Run Job started by Cloud Scheduler.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from apps.integrations.export.services import export_lakehouse
from apps.integrations.export.storage import UnsupportedExportURI


def _date(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError as error:
        raise CommandError(f"--date must be YYYY-MM-DD, not {value!r}") from error


class Command(BaseCommand):
    help = "Export one Parquet file per entity to EXPORT_URI."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--date", type=_date, help="Day to export (UTC); default yesterday")
        parser.add_argument(
            "--full", action="store_true", help="Every row, not only those changed that day"
        )

    def handle(self, *args: Any, **options: Any) -> None:
        day = options["date"] or timezone.now().astimezone(dt.UTC).date() - dt.timedelta(1)
        try:
            results = export_lakehouse(
                day=day,
                full=options["full"],
                uri=settings.EXPORT_URI,
                secret=settings.EXPORT_PSEUDONYM_SECRET,
            )
        except (ImproperlyConfigured, UnsupportedExportURI) as error:
            raise CommandError(str(error)) from error
        for result in results:
            self.stdout.write(f"{result.entity}: {result.rows} rows -> {result.uri}")
        mode = "full" if options["full"] else "incremental"
        self.stdout.write(self.style.SUCCESS(f"Exported {len(results)} entities ({mode}, {day})."))
