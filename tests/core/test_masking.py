"""Tests for apps.core.masking."""

import pytest

from apps.core.masking import MASK, mask_value


def test_mask_constant_is_five_bullets() -> None:
    assert MASK == "•••••"


def test_long_value_shows_only_last_three_characters() -> None:
    assert mask_value("12345678") == "•••••678"


def test_four_character_value_shows_last_three_characters() -> None:
    assert mask_value("1234") == "•••••234"


@pytest.mark.parametrize("value", ["1", "12", "123"])
def test_value_of_three_characters_or_fewer_is_fully_hidden(value: str) -> None:
    assert mask_value(value) == "•••"


def test_empty_value_stays_empty() -> None:
    assert mask_value("") == ""


def test_unicode_value_is_masked_by_character_not_byte() -> None:
    assert mask_value("ÄÖÜßéñ") == "•••••ßéñ"


def test_masked_value_never_contains_the_hidden_prefix() -> None:
    masked = mask_value("+254700123456")
    assert masked == "•••••456"
    assert "254700" not in masked
