"""Small-number suppression for Government Viewer aggregates (SPEC.md §7, ADR 0011).

Government Viewers see counts, never individual records. A count that is very small (for example
"2 participants in this village are female") can still point to real people, so small counts are
hidden and shown as "<5" in the UI. This module decides which numbers in a table must be hidden.
It is pure Python: give it a mapping of label -> count and it returns what may be shown.

The rules, applied in this order:

1. Bad input is refused. A negative count, or a threshold below 1, raises ``ValueError``.
2. Primary suppression. Any row whose count is between 1 and ``threshold - 1`` is hidden.
   A count of 0 is shown, because it identifies nobody. A count exactly equal to the threshold
   is shown.
3. The total (the sum of all rows) follows the same rule: hidden if between 1 and
   ``threshold - 1``.
4. Secondary suppression. If the total is shown and exactly one row is hidden, a reader could
   work out the hidden number as "total minus the rows I can see". To stop that, the smallest
   non-zero row that is still shown is hidden too (if two rows tie, the one whose label sorts
   first alphabetically is chosen, so the result is always the same). Such a row always exists:
   if every other row were 0, the total would equal the hidden count and rule 3 would hide it.
5. An empty mapping gives no rows and a shown total of 0.

Known limitation: this function only protects a single table. It does not stop "differencing"
across two separately filtered queries (for example, the count for a whole ward minus the count
for all but one of its villages). Callers that offer free-form filtering must keep that in mind.
"""

from collections.abc import Mapping
from dataclasses import dataclass

SUPPRESSION_THRESHOLD = 5


@dataclass(frozen=True)
class Cell:
    """One row of a suppressed table. ``value`` is ``None`` when the row is suppressed."""

    label: str
    value: int | None
    suppressed: bool


@dataclass(frozen=True)
class SuppressedTable:
    """The result of :func:`suppress`. Rows keep the order of the input mapping."""

    rows: tuple[Cell, ...]
    total: int | None
    total_suppressed: bool


def _is_small(count: int, threshold: int) -> bool:
    return 0 < count < threshold


def suppress(
    counts: Mapping[str, int], *, threshold: int = SUPPRESSION_THRESHOLD
) -> SuppressedTable:
    """Apply primary and secondary small-number suppression to ``counts``.

    See the module docstring for the rules. Raises ``ValueError`` for a negative count or a
    threshold below 1.
    """
    if threshold < 1:
        raise ValueError("threshold must be at least 1")
    for label, count in counts.items():
        if count < 0:
            raise ValueError(f"count for {label!r} must not be negative")

    hidden = {label for label, count in counts.items() if _is_small(count, threshold)}
    total = sum(counts.values())
    total_hidden = _is_small(total, threshold)

    if not total_hidden and len(hidden) == 1:
        # Never empty: the total is at least `threshold` but the hidden row is below it, so some
        # other row must be non-zero.
        candidates = [
            (count, label) for label, count in counts.items() if label not in hidden and count > 0
        ]
        hidden.add(min(candidates)[1])

    rows = tuple(
        Cell(label=label, value=None, suppressed=True)
        if label in hidden
        else Cell(label=label, value=count, suppressed=False)
        for label, count in counts.items()
    )
    return SuppressedTable(
        rows=rows,
        total=None if total_hidden else total,
        total_suppressed=total_hidden,
    )
