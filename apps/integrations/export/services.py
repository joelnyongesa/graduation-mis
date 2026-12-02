"""Lakehouse export: one Parquet file per entity per day (SPEC.md §10.2, ADR 0017)."""

import datetime as dt
import logging
from dataclasses import dataclass

import pyarrow as pa
import pyarrow.parquet as pq
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from .contracts import ENTITIES, Entity, converter
from .pseudonym import MIN_SECRET_LENGTH
from .storage import write_file

logger = logging.getLogger(__name__)

CHUNK_SIZE = 2000


@dataclass(frozen=True)
class EntityExport:
    entity: str
    rows: int
    uri: str


def export_path(entity: Entity, day: dt.date) -> str:
    """`<entity>/dt=YYYY-MM-DD/part-000.parquet`."""
    return f"{entity.name}/dt={day.isoformat()}/part-000.parquet"


def build_table(entity: Entity, *, day: dt.date, full: bool, secret: str) -> pa.Table:
    """The rows of `entity` changed on `day` (UTC), or all rows if `full`, as an Arrow table.

    Reads only the contract's columns, with one query per entity (related values come from joins
    in `values_list`). Rows are ordered by primary key so repeated runs write identical files.
    """
    queryset = entity.model._default_manager.all()
    if not full:
        start = dt.datetime.combine(day, dt.time.min, tzinfo=dt.UTC)
        queryset = queryset.filter(updated_at__gte=start, updated_at__lt=start + dt.timedelta(1))
    convert = [converter(column.kind, secret) for column in entity.columns]
    values: list[list[object]] = [[] for _ in entity.columns]
    rows = queryset.order_by("pk").values_list(*(c.source for c in entity.columns))
    for row in rows.iterator(chunk_size=CHUNK_SIZE):
        for index, value in enumerate(row):
            values[index].append(convert[index](value))
    arrays = [pa.array(v, type=c.type) for v, c in zip(values, entity.columns, strict=True)]
    return pa.Table.from_arrays(arrays, schema=entity.schema)


def parquet_bytes(
    table: pa.Table, entity: Entity, *, full: bool, exported_at: dt.datetime
) -> bytes:
    """`table` as a Parquet file, with the contract version and export mode in its metadata."""
    metadata = {
        "entity": entity.name,
        "schema_version": str(entity.schema_version),
        "export_mode": "full" if full else "incremental",
        "exported_at": exported_at.isoformat(),
    }
    buffer = pa.BufferOutputStream()
    pq.write_table(table.replace_schema_metadata(metadata), buffer)
    return bytes(buffer.getvalue().to_pybytes())


def export_lakehouse(*, day: dt.date, full: bool, uri: str, secret: str) -> list[EntityExport]:
    """Write one Parquet file per entity in ENTITIES to `uri` for `day`.

    Incremental by `updated_at` within `day` (UTC) unless `full`. Each file replaces any file
    already at its path, so a re-run for the same day is safe. A day with no changes still
    writes a file with no rows. Deleted rows are not exported. Participants appear only as a
    pseudonymous `participant_key` made with `secret` (SPEC.md §8.5).
    """
    if not uri:
        raise ImproperlyConfigured("EXPORT_URI is not set.")
    if len(secret) < MIN_SECRET_LENGTH:
        raise ImproperlyConfigured(
            f"EXPORT_PSEUDONYM_SECRET must be at least {MIN_SECRET_LENGTH} characters."
        )
    exported_at = timezone.now()
    results = []
    for entity in ENTITIES:
        table = build_table(entity, day=day, full=full, secret=secret)
        data = parquet_bytes(table, entity, full=full, exported_at=exported_at)
        written = write_file(uri, export_path(entity, day), data)
        results.append(EntityExport(entity.name, table.num_rows, written))
        logger.info("Exported %s rows of %s for %s", table.num_rows, entity.name, day)
    return results
