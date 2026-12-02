"""Each docs/data-contracts/<entity>.md lists exactly the columns contracts.py exports."""

import re
from pathlib import Path

import pytest

from apps.integrations.export.contracts import ENTITIES

DOCS = Path(__file__).resolve().parents[3] / "docs" / "data-contracts"
COLUMN_ROW = re.compile(r"^\| `(\w+)` \| ([^|]+) \| (yes|no) \|", re.MULTILINE)
VERSION = re.compile(r"\*\*schema_version:\*\* (\d+)")


@pytest.mark.parametrize("entity", ENTITIES, ids=[e.name for e in ENTITIES])
def test_contract_doc_matches_the_code(entity):
    text = (DOCS / f"{entity.name}.md").read_text(encoding="utf-8")
    rows = COLUMN_ROW.findall(text)

    assert [name for name, _type, _null in rows] == [c.name for c in entity.columns]
    assert [null == "yes" for _n, _t, null in rows] == [c.nullable for c in entity.columns]
    version = VERSION.search(text)
    assert version is not None
    assert int(version.group(1)) == entity.schema_version


def test_every_contract_doc_has_an_entity():
    documented = {path.stem for path in DOCS.glob("*.md")} - {"README"}

    assert documented == {entity.name for entity in ENTITIES}
