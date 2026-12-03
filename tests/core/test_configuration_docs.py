"""Every environment variable in an example file is documented (SPEC.md §13)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONFIGURATION_DOC = ROOT / "docs" / "CONFIGURATION.md"
EXAMPLE_FILES = [ROOT / ".env.example", ROOT / "deploy" / "compose" / ".env.example"]


def _variables(path: Path) -> list[str]:
    return re.findall(r"^([A-Z][A-Z0-9_]*)=", path.read_text(encoding="utf-8"), flags=re.MULTILINE)


@pytest.mark.parametrize("example", EXAMPLE_FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_every_example_variable_is_documented_in_configuration_md(example: Path) -> None:
    documented = CONFIGURATION_DOC.read_text(encoding="utf-8")
    variables = _variables(example)

    assert variables, f"{example} lists no variables"
    missing = [name for name in variables if f"`{name}`" not in documented]
    assert missing == [], f"Add these to docs/CONFIGURATION.md: {missing}"


def test_production_example_holds_every_development_django_variable() -> None:
    """The VM file must not forget a Django setting that the development file has."""
    # Set another way on the VM: DATABASE_URL by the Compose file, GIT_SHA at image build.
    set_elsewhere = {"POSTGRES_HOST_PORT", "DATABASE_URL", "GIT_SHA"}
    development = set(_variables(ROOT / ".env.example")) - set_elsewhere
    production = set(_variables(ROOT / "deploy" / "compose" / ".env.example"))

    assert sorted(development - production) == []
