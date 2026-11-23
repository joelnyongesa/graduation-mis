"""Tests for apps.core.suppression (small-number suppression, SPEC.md §7)."""

import itertools

import pytest

from apps.core.suppression import SUPPRESSION_THRESHOLD, Cell, SuppressedTable, suppress


def _hidden_labels(table: SuppressedTable) -> list[str]:
    return [cell.label for cell in table.rows if cell.suppressed]


def test_default_threshold_is_five() -> None:
    assert SUPPRESSION_THRESHOLD == 5


def test_table_with_no_small_counts_is_shown_in_full() -> None:
    table = suppress({"female": 10, "male": 7})
    assert table == SuppressedTable(
        rows=(
            Cell(label="female", value=10, suppressed=False),
            Cell(label="male", value=7, suppressed=False),
        ),
        total=17,
        total_suppressed=False,
    )


def test_two_small_rows_are_hidden_without_secondary_suppression() -> None:
    table = suppress({"a": 2, "b": 3, "c": 10})
    assert _hidden_labels(table) == ["a", "b"]
    assert table.rows[2] == Cell(label="c", value=10, suppressed=False)
    assert table.total == 15
    assert table.total_suppressed is False


def test_single_small_row_triggers_secondary_suppression_of_next_smallest() -> None:
    table = suppress({"a": 3, "b": 20, "c": 8})
    assert _hidden_labels(table) == ["a", "c"]
    assert table.rows[1].value == 20
    assert table.total == 31


def test_secondary_suppression_tie_is_broken_by_label_ascending() -> None:
    table = suppress({"zulu": 6, "alpha": 6, "mike": 2})
    assert _hidden_labels(table) == ["alpha", "mike"]
    assert table.rows[0] == Cell(label="zulu", value=6, suppressed=False)


def test_secondary_suppression_never_picks_a_zero_row() -> None:
    table = suppress({"a": 0, "b": 4, "c": 9})
    assert table.rows[0] == Cell(label="a", value=0, suppressed=False)
    assert _hidden_labels(table) == ["b", "c"]
    assert table.total == 13


def test_single_small_row_with_all_other_rows_zero_hides_the_total() -> None:
    # The only non-zero row is small, so the total equals it and must be hidden too; nothing
    # else needs to be hidden because zero rows reveal nobody.
    table = suppress({"a": 3, "b": 0, "c": 0})
    assert _hidden_labels(table) == ["a"]
    assert table.rows[1].value == 0
    assert table.rows[2].value == 0
    assert table.total is None
    assert table.total_suppressed is True


def test_zero_counts_are_shown() -> None:
    table = suppress({"a": 0, "b": 0})
    assert _hidden_labels(table) == []
    assert [cell.value for cell in table.rows] == [0, 0]
    assert table.total == 0
    assert table.total_suppressed is False


def test_count_exactly_at_threshold_is_shown() -> None:
    table = suppress({"a": 5, "b": 5})
    assert _hidden_labels(table) == []
    assert table.total == 10


def test_total_under_threshold_is_suppressed() -> None:
    table = suppress({"a": 2, "b": 2})
    assert _hidden_labels(table) == ["a", "b"]
    assert table.total is None
    assert table.total_suppressed is True


def test_single_row_under_threshold_hides_row_and_total() -> None:
    table = suppress({"only": 4})
    assert table.rows == (Cell(label="only", value=None, suppressed=True),)
    assert table.total is None
    assert table.total_suppressed is True


def test_empty_input_gives_no_rows_and_a_zero_total() -> None:
    assert suppress({}) == SuppressedTable(rows=(), total=0, total_suppressed=False)


def test_row_order_follows_input_order() -> None:
    counts = {"ward-3": 9, "ward-1": 12, "ward-2": 30}
    table = suppress(counts)
    assert [cell.label for cell in table.rows] == ["ward-3", "ward-1", "ward-2"]


def test_negative_count_raises_value_error() -> None:
    with pytest.raises(ValueError, match="negative"):
        suppress({"a": 10, "b": -1})


@pytest.mark.parametrize("threshold", [0, -1])
def test_threshold_below_one_raises_value_error(threshold: int) -> None:
    with pytest.raises(ValueError, match="threshold"):
        suppress({"a": 10}, threshold=threshold)


def test_custom_threshold_changes_what_counts_as_small() -> None:
    table = suppress({"a": 8, "b": 10, "c": 12}, threshold=10)
    # 8 is small at threshold 10; secondary suppression then hides the next smallest (10).
    assert _hidden_labels(table) == ["a", "b"]
    assert table.total == 30


def test_threshold_of_one_suppresses_nothing() -> None:
    table = suppress({"a": 1, "b": 0}, threshold=1)
    assert _hidden_labels(table) == []
    assert table.total == 1


_LABELS = ("a", "b", "c", "d")


@pytest.mark.parametrize("size", [1, 2, 3, 4])
def test_exhaustive_tables_never_leak_a_small_count(size: int) -> None:
    threshold = SUPPRESSION_THRESHOLD
    for values in itertools.product(range(8), repeat=size):
        counts = dict(zip(_LABELS[:size], values, strict=True))
        table = suppress(counts)

        for cell in table.rows:
            original = counts[cell.label]
            # (a) every small count is hidden.
            if 0 < original < threshold:
                assert cell.suppressed, counts
            # (c) shown values equal the input.
            if not cell.suppressed:
                assert cell.value == original, counts
            else:
                assert cell.value is None, counts

        # (b) with a shown total, exactly one hidden row could be recovered by subtraction.
        if not table.total_suppressed:
            assert table.total == sum(values), counts
            assert len(_hidden_labels(table)) != 1, counts
        else:
            assert table.total is None, counts
