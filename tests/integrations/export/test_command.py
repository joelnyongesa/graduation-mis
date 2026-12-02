import datetime as dt
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone

from .conftest import read

pytestmark = pytest.mark.django_db


def run(*args):
    out = StringIO()
    call_command("export_lakehouse", *args, stdout=out)
    return out.getvalue()


def test_defaults_to_yesterday_in_utc(world, tmp_path):
    yesterday = timezone.now().astimezone(dt.UTC).date() - dt.timedelta(days=1)

    with override_settings(EXPORT_URI=tmp_path.as_uri()):
        output = run()

    assert read(tmp_path, "participants", yesterday).num_rows == 0
    assert f"Exported 14 entities (incremental, {yesterday})." in output


def test_full_export_for_a_given_date_reports_rows_per_entity(world, tmp_path):
    with override_settings(EXPORT_URI=tmp_path.as_uri()):
        output = run("--date", "2026-12-01", "--full")

    assert read(tmp_path, "participants", dt.date(2026, 12, 1)).num_rows == 1
    assert "participants: 1 rows -> file://" in output
    assert "/participants/dt=2026-12-01/part-000.parquet" in output
    assert "(full, 2026-12-01)" in output


def test_output_holds_no_names(world, tmp_path):
    with override_settings(EXPORT_URI=tmp_path.as_uri()):
        output = run("--full")

    assert world.participant.first_name not in output


def test_rejects_a_bad_date():
    with pytest.raises(CommandError, match="YYYY-MM-DD"):
        run("--date", "01/12/2026")


def test_explains_missing_configuration(tmp_path):
    with override_settings(EXPORT_URI=""), pytest.raises(CommandError, match="EXPORT_URI"):
        run()
    with (
        override_settings(EXPORT_URI=tmp_path.as_uri(), EXPORT_PSEUDONYM_SECRET="short"),
        pytest.raises(CommandError, match="EXPORT_PSEUDONYM_SECRET"),
    ):
        run()


def test_explains_an_unsupported_uri():
    with override_settings(EXPORT_URI="s3://bucket"), pytest.raises(CommandError, match="gs://"):
        run()
