"""Load the synthetic demo programmes (Kenya and Kaduna). See apps/core/demo.py and ADR 0007."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core import demo


class Command(BaseCommand):
    help = (
        "Create or update the two demo programmes with synthetic households and one demo "
        "account per role. Safe to run again: existing households are kept."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--households",
            type=int,
            default=300,
            help="Households to create in each programme that has none (default 300).",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete the demo programmes and accounts first. Needs DEMO_MODE or DEBUG.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["households"] < 1:
            raise CommandError("--households must be at least 1.")
        try:
            if options["reset"]:
                demo.reset()
                self.stdout.write("Deleted the demo programmes and demo accounts.")
            summary = demo.seed(households=options["households"])
        except demo.DemoError as exc:
            raise CommandError(str(exc)) from exc
        for code, count in summary.households_created.items():
            self.stdout.write(self.style.SUCCESS(f"{code}: created {count} households."))
        for code in summary.skipped:
            self.stdout.write(f"{code}: already has households; left them unchanged.")
        for code, lv in summary.livelihoods.items():
            self.stdout.write(
                self.style.SUCCESS(
                    f"{code}: created {lv.businesses} businesses and {lv.savings_groups} savings "
                    f"groups; {lv.graduated} households graduated."
                )
            )
