"""Process stored Kobo submissions again, e.g. after fixing an area code (SPEC.md §10.1).

    python manage.py reprocess_submissions --status rejected [--form <slug>]

Processed submissions are never touched.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from apps.integrations.kobo.models import RawSubmission, SubmissionStatus
from apps.integrations.kobo.services import reprocess_submission


class Command(BaseCommand):
    help = "Reprocess received or rejected Kobo submissions."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--status",
            required=True,
            choices=[SubmissionStatus.RECEIVED, SubmissionStatus.REJECTED],
            help="Which submissions to reprocess",
        )
        parser.add_argument("--form", help="Only this form slug")

    def handle(self, *args: Any, **options: Any) -> None:
        submissions = RawSubmission.objects.filter(status=options["status"]).select_related(
            "mapping__programme"
        )
        if options["form"]:
            submissions = submissions.filter(form_slug=options["form"])
        processed = rejected = 0
        for submission in submissions.order_by("created_at"):
            reprocess_submission(submission)
            if submission.status == SubmissionStatus.PROCESSED:
                processed += 1
            else:
                rejected += 1
        self.stdout.write(f"{processed} processed, {rejected} still rejected.")
