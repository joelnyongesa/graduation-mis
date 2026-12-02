"""What the lakehouse export writes: one contract per entity (SPEC.md §10.2).

Each entity lists its columns, their Parquet types and where each value comes from. Only the
columns listed here are ever read from the database, so a field can reach an export only by being
added to this file. `docs/data-contracts/<entity>.md` documents each contract, and a test checks the
two agree. Changing a contract bumps its `schema_version` and the CHANGELOG.

Never exported (SPEC.md §8.5, ADR 0017): participant names, national IDs, phone numbers,
participant UUIDs and codes (replaced by `participant_key`), household, business and
savings-group codes (they share the participant code format, ADR 0017), eligibility answers,
mentor-visit notes, business and savings-group names, and every reference to a user.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from json import dumps
from typing import Any

import pyarrow as pa
from django.db.models import Model

from apps.core.models import AdminArea, Programme
from apps.livelihoods.models import (
    Business,
    BusinessOwner,
    Disbursement,
    SavingsEntry,
    SavingsGroup,
    SavingsGroupMembership,
)
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey
from apps.participants.models import Cohort, Household, Participant

from .pseudonym import participant_key


class Kind(StrEnum):
    """How a database value becomes a Parquet value."""

    PLAIN = "plain"  # as is
    UUID = "uuid"  # UUID -> string
    KEY = "key"  # participant UUID -> pseudonymous participant_key
    JSON = "json"  # dict -> JSON text, keys sorted


@dataclass(frozen=True)
class Column:
    name: str
    type: pa.DataType
    source: str  # field path for QuerySet.values_list(), e.g. "household__programme_id"
    kind: Kind = Kind.PLAIN
    nullable: bool = False


@dataclass(frozen=True)
class Entity:
    name: str
    model: type[Model]
    schema_version: int
    columns: tuple[Column, ...]

    @property
    def schema(self) -> pa.Schema:
        return pa.schema([pa.field(c.name, c.type, nullable=c.nullable) for c in self.columns])


MONEY = pa.decimal128(14, 2)
TIMESTAMP = pa.timestamp("us", tz="UTC")


def _id(name: str = "id", source: str = "id", *, nullable: bool = False) -> Column:
    return Column(name, pa.string(), source, Kind.UUID, nullable)


def _key(source: str) -> Column:
    return Column("participant_key", pa.string(), source, Kind.KEY)


def _text(name: str, source: str | None = None) -> Column:
    return Column(name, pa.string(), source or name)


def _int(name: str, *, nullable: bool = False) -> Column:
    return Column(name, pa.int32(), name, nullable=nullable)


def _date(name: str, *, nullable: bool = False) -> Column:
    return Column(name, pa.date32(), name, nullable=nullable)


def _money(name: str, *, nullable: bool = False) -> Column:
    return Column(name, MONEY, name, nullable=nullable)


def _bool(name: str, *, nullable: bool = False) -> Column:
    return Column(name, pa.bool_(), name, nullable=nullable)


def _entity(name: str, model: type[Model], programme: str, *columns: Column) -> Entity:
    """An entity with `programme_id` first and the two timestamps last."""
    return Entity(
        name=name,
        model=model,
        schema_version=1,
        columns=(
            _id("programme_id", programme),
            *columns,
            Column("created_at", TIMESTAMP, "created_at"),
            Column("updated_at", TIMESTAMP, "updated_at"),
        ),
    )


ENTITIES: tuple[Entity, ...] = (
    _entity(
        "programmes",
        Programme,
        "id",
        _text("code"),
        _text("name"),
        _text("short_name"),
        _text("country_code"),
        _text("currency"),
        _text("timezone"),
        Column("admin_level_names", pa.list_(pa.string()), "admin_level_names"),
        _int("eligibility_threshold", nullable=True),
        _int("seed_capital_tranches"),
        _money("seed_capital_tranche_amount", nullable=True),
        _bool("is_active"),
    ),
    _entity(
        "admin_areas",
        AdminArea,
        "programme_id",
        _id(),
        _id("parent_id", "parent_id", nullable=True),
        _int("level"),
        _text("name"),
        _text("code"),
    ),
    _entity(
        "cohorts",
        Cohort,
        "programme_id",
        _id(),
        _text("name"),
        _date("start_date"),
        _date("end_date"),
    ),
    _entity(
        "households",
        Household,
        "programme_id",
        _id(),
        _id("area_id", "area_id"),
        _int("size"),
        _int("eligibility_score"),
    ),
    _entity(
        "participants",
        Participant,
        "household__programme_id",
        _key("id"),
        _id("household_id", "household_id"),
        _id("cohort_id", "cohort_id"),
        _text("sex"),
        _int("year_of_birth"),
        _text("status"),
        _text("exit_reason"),
        Column("anonymised_at", TIMESTAMP, "anonymised_at", nullable=True),
    ),
    _entity(
        "businesses",
        Business,
        "programme_id",
        _id(),
        _text("type"),
        _date("start_date"),
        _text("status"),
        _date("status_changed_on", nullable=True),
    ),
    _entity(
        "business_owners",
        BusinessOwner,
        "business__programme_id",
        _id(),
        _id("business_id", "business_id"),
        _key("participant_id"),
    ),
    _entity(
        "disbursements",
        Disbursement,
        "business__programme_id",
        _id(),
        _id("business_id", "business_id"),
        _int("tranche_number"),
        _money("amount"),
        _date("disbursed_on"),
    ),
    _entity(
        "savings_groups",
        SavingsGroup,
        "programme_id",
        _id(),
        _id("area_id", "area_id"),
        _date("formed_on"),
    ),
    _entity(
        "savings_group_memberships",
        SavingsGroupMembership,
        "group__programme_id",
        _id(),
        _id("group_id", "group_id"),
        _key("participant_id"),
        _date("joined_on"),
        _date("left_on", nullable=True),
    ),
    _entity(
        "savings_entries",
        SavingsEntry,
        "group__programme_id",
        _id(),
        _id("group_id", "group_id"),
        _key("member_id"),
        _text("entry_type"),
        _money("amount"),
        _date("entry_date"),
    ),
    _entity(
        "mentor_visits",
        MentorVisit,
        "business__programme_id",
        _id(),
        _id("business_id", "business_id"),
        _date("visited_on"),
        Column("checklist", pa.string(), "checklist", Kind.JSON),
        _text("source"),
    ),
    _entity(
        "outcome_surveys",
        OutcomeSurvey,
        "household__programme_id",
        _id(),
        _id("household_id", "household_id"),
        _text("round"),
        _date("conducted_on"),
        _money("monthly_income"),
        _money("monthly_savings"),
        _money("asset_value"),
        _bool("food_secure"),
        _bool("children_in_school", nullable=True),
    ),
    _entity(
        "graduation_records",
        GraduationRecord,
        "household__programme_id",
        _id(),
        _id("household_id", "household_id"),
        Column("graduated_at", TIMESTAMP, "graduated_at"),
        Column("result", pa.string(), "result", Kind.JSON),
    ),
)


def converter(kind: Kind, secret: str) -> Callable[[Any], Any]:
    """The function that turns one database value of `kind` into its exported value."""
    converters: dict[Kind, Callable[[Any], Any]] = {
        Kind.PLAIN: lambda value: value,
        Kind.UUID: lambda value: None if value is None else str(value),
        Kind.KEY: lambda value: participant_key(value, secret),
        Kind.JSON: lambda value: dumps(value, sort_keys=True, default=str),
    }
    return converters[kind]
