"""Shared fixtures."""

import copy

import pytest

from apps.core.demo_data import DEMO_PROGRAMMES
from tests.factories import ProgrammeFactory


@pytest.fixture(params=sorted(DEMO_PROGRAMMES))
def programme(request, db):
    """Each test using this fixture runs once per demo programme (SPEC.md §11.7)."""
    return ProgrammeFactory(**copy.deepcopy(DEMO_PROGRAMMES[request.param]))
