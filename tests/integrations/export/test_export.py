"""Lakehouse export (SPEC.md §10.2, §11.5): no identity data, stable keys, incremental vs full."""

import datetime as dt

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from apps.integrations.export import storage
from apps.integrations.export.contracts import ENTITIES, Kind
from apps.integrations.export.pseudonym import participant_key
from apps.integrations.export.services import build_table, export_lakehouse
from apps.integrations.export.storage import UnsupportedExportURI
from apps.livelihoods.models import Disbursement
from apps.participants.models import Participant

from .conftest import BUSINESS_NAME, SECRET, VISIT_NOTES, read

pytestmark = pytest.mark.django_db

ENTITY_NAMES = [entity.name for entity in ENTITIES]

# Column names that would carry identity data, free text or a user reference.
FORBIDDEN_COLUMNS = {
    "first_name",
    "last_name",
    "full_name",
    "national_id",
    "phone_number",
    "email",
    "notes",
    "eligibility_answers",
    "participant_id",
    "member_id",
    "mentor_id",
    "recorded_by_id",
    "obtained_by_id",
    "triggered_by_id",
}


def today():
    return timezone.now().astimezone(dt.UTC).date()


def export(tmp_path, *, day=None, full=False, secret=SECRET):
    return export_lakehouse(day=day or today(), full=full, uri=tmp_path.as_uri(), secret=secret)


def all_text(tmp_path, day):
    """Every value of every exported file for `day`, as one string."""
    return " ".join(str(read(tmp_path, name, day).to_pylist()) for name in ENTITY_NAMES)


# --- what is written


def test_writes_one_file_per_entity_at_the_partition_path(world, tmp_path):
    results = export(tmp_path, full=True)

    assert [r.entity for r in results] == ENTITY_NAMES
    for name in ENTITY_NAMES:
        path = tmp_path / name / f"dt={today().isoformat()}" / "part-000.parquet"
        assert path.is_file(), name


def test_each_file_matches_its_contract_schema_and_metadata(world, tmp_path):
    export(tmp_path, full=True)

    for entity in ENTITIES:
        table = read(tmp_path, entity.name, today())
        assert table.schema.remove_metadata().equals(entity.schema), entity.name
        metadata = table.schema.metadata
        assert metadata[b"schema_version"] == str(entity.schema_version).encode()
        assert metadata[b"export_mode"] == b"full"
        assert metadata[b"entity"] == entity.name.encode()


def test_every_entity_has_a_row_and_a_programme_id(world, tmp_path):
    results = export(tmp_path, full=True)

    assert all(r.rows >= 1 for r in results), results
    programme_id = str(world.participant.household.programme_id)
    for name in ENTITY_NAMES:
        assert programme_id in read(tmp_path, name, today()).column("programme_id").to_pylist()


# --- no identity data (SPEC.md §8.5)


@pytest.mark.parametrize("entity", ENTITIES, ids=ENTITY_NAMES)
def test_no_contract_has_an_identity_or_user_column(entity):
    names = {column.name for column in entity.columns}

    assert not names & FORBIDDEN_COLUMNS


def test_participants_appear_only_as_participant_key():
    for entity in ENTITIES:
        for column in entity.columns:
            refers_to_participant = column.source in {"participant_id", "member_id"} or (
                entity.name == "participants" and column.source == "id"
            )
            if refers_to_participant:
                assert column.kind is Kind.KEY
                assert column.name == "participant_key"


def test_no_identity_value_appears_in_any_file(world, tmp_path):
    export(tmp_path, full=True)
    text = all_text(tmp_path, today())

    participant = world.participant
    for secret_value in (
        participant.first_name,
        participant.last_name,
        participant.code,
        str(participant.id),
        world.identity.national_id,
        world.identity.phone_number,
        VISIT_NOTES,
        BUSINESS_NAME,
        "Mentor Person",
    ):
        assert secret_value not in text, secret_value


# --- pseudonymous key


def test_participant_key_is_the_hmac_of_the_uuid_and_the_same_in_every_entity(world, tmp_path):
    export(tmp_path, full=True)
    expected = participant_key(world.participant.id, SECRET)

    for name in ("participants", "business_owners", "savings_group_memberships", "savings_entries"):
        assert read(tmp_path, name, today()).column("participant_key").to_pylist() == [expected]


def test_participant_key_is_stable_across_runs(world, tmp_path):
    first = export(tmp_path / "one", full=True)
    second = export(tmp_path / "two", full=True)

    assert [r.rows for r in first] == [r.rows for r in second]
    for name in ENTITY_NAMES:
        assert read(tmp_path / "one", name, today()).equals(read(tmp_path / "two", name, today()))


def test_participant_key_changes_with_the_secret(world):
    assert participant_key(world.participant.id, SECRET) != participant_key(
        world.participant.id, SECRET + "x"
    )
    assert len(participant_key(world.participant.id, SECRET)) == 64


# --- incremental vs full


def test_incremental_exports_only_rows_updated_that_day(world, tmp_path):
    yesterday = today() - dt.timedelta(days=1)
    Disbursement.objects.update(updated_at=timezone.now() - dt.timedelta(days=1))

    export(tmp_path, day=yesterday)

    assert read(tmp_path, "disbursements", yesterday).num_rows == 1
    assert read(tmp_path, "participants", yesterday).num_rows == 0
    assert read(tmp_path, "disbursements", yesterday).schema.metadata[b"export_mode"] == (
        b"incremental"
    )


def test_incremental_today_leaves_out_rows_changed_on_other_days(world, tmp_path):
    Disbursement.objects.update(updated_at=timezone.now() - dt.timedelta(days=3))

    export(tmp_path)

    assert read(tmp_path, "disbursements", today()).num_rows == 0
    assert read(tmp_path, "participants", today()).num_rows == 1


def test_full_exports_every_row_whatever_its_date(world, tmp_path):
    Participant.objects.update(updated_at=timezone.now() - dt.timedelta(days=400))

    export(tmp_path, day=today() - dt.timedelta(days=10), full=True)

    assert read(tmp_path, "participants", today() - dt.timedelta(days=10)).num_rows == 1


def test_a_day_without_changes_writes_empty_files_with_the_schema(world, tmp_path):
    day = dt.date(2020, 1, 1)

    results = export(tmp_path, day=day)

    assert all(r.rows == 0 for r in results)
    for entity in ENTITIES:
        assert read(tmp_path, entity.name, day).schema.remove_metadata().equals(entity.schema)


def test_anonymised_participant_is_exported_with_anonymised_at(world, tmp_path):
    Participant.objects.filter(pk=world.participant.pk).update(
        status="exited", exit_reason="consent_withdrawn", anonymised_at=timezone.now()
    )

    export(tmp_path)

    row = read(tmp_path, "participants", today()).to_pylist()[0]
    assert row["anonymised_at"] is not None
    assert row["status"] == "exited"


def test_a_rerun_replaces_the_file(world, tmp_path):
    export(tmp_path, full=True)
    export(tmp_path, full=True)

    assert read(tmp_path, "participants", today()).num_rows == 1


# --- configuration and storage


def test_refuses_a_missing_or_short_secret(tmp_path):
    with pytest.raises(ImproperlyConfigured):
        export(tmp_path, secret="")
    with pytest.raises(ImproperlyConfigured):
        export(tmp_path, secret="too-short")


def test_refuses_an_empty_uri():
    with pytest.raises(ImproperlyConfigured):
        export_lakehouse(day=today(), full=True, uri="", secret=SECRET)


@pytest.mark.parametrize("uri", ["s3://bucket/x", "gs://", "/plain/path"])
def test_refuses_an_unsupported_uri(uri):
    with pytest.raises(UnsupportedExportURI):
        storage.write_file(uri, "a/b.parquet", b"data")


def test_writes_to_cloud_storage_under_the_prefix(monkeypatch):
    uploads = {}

    class FakeBlob:
        def __init__(self, name):
            self.name = name

        def upload_from_string(self, data, content_type):
            uploads[self.name] = data

    class FakeBucket:
        def __init__(self, name):
            self.bucket_name = name

        def blob(self, name):
            return FakeBlob(f"{self.bucket_name}:{name}")

    class FakeClient:
        def bucket(self, name):
            return FakeBucket(name)

    monkeypatch.setattr(storage, "gcs_client", FakeClient)

    written = storage.write_file(
        "gs://lake/mis/", "participants/dt=2026-12-01/part-000.parquet", b"x"
    )

    assert written == "gs://lake/mis/participants/dt=2026-12-01/part-000.parquet"
    assert uploads == {"lake:mis/participants/dt=2026-12-01/part-000.parquet": b"x"}


@pytest.mark.parametrize("entity", ENTITIES, ids=ENTITY_NAMES)
def test_each_entity_is_read_in_one_query(world, entity, django_assert_num_queries):
    with django_assert_num_queries(1):
        build_table(entity, day=today(), full=True, secret=SECRET)
