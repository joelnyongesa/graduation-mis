# 0011. Small-number suppression for Government Viewer aggregates

## Status

Accepted — 2026-11-23

## Context

Government Viewers see aggregates only (SPEC.md §7). In a small village, "1 participant, female, born
1970, exited" can identify a person even without a name. §7 therefore requires that any group with fewer
than 5 participants is shown as "<5".

Hiding small groups alone is not enough. If a table shows a total and every group but one, the hidden
group is the total minus the others:

| Ward | Participants |
|---|---|
| Ward A | 120 |
| Ward B | <5 |
| **Total** | **123** |

Anyone can work out that Ward B has 3.

## Decision

`apps/core/suppression.py` provides one pure function, `suppress(counts)`, applied to every aggregate a
Government Viewer sees:

1. **Primary suppression.** A count from 1 to 4 is hidden. A count of 0 is shown: it identifies nobody.
   Exactly 5 is shown.
2. **Total.** The total is hidden when it is from 1 to 4.
3. **Secondary suppression.** If the total is shown and exactly one group is hidden, the smallest
   non-zero group that is still shown is hidden too (ties broken alphabetically by label, so the output
   is always the same). Such a group always exists: if every other group were 0, the total would equal
   the hidden count and rule 2 would already hide it. After this, no hidden value can be recovered from
   the total and the shown values within one table.

Programme Admins and M&E Officers see exact figures; Field Mentors see exact figures for their own areas
(they can already see names there). Suppression is applied only for aggregate-only roles.

The threshold (5) is a constant, not configuration: lowering it is a data protection decision that needs
an ADR, not a setting change.

## Consequences

- Tables shown to Government Viewers sometimes hide a group that is not small. That is the cost of
  secondary suppression.
- Presentation ("<5") is the template's job; the function returns `None` plus a `suppressed` flag.
- **Known remaining risk — differencing across queries.** Someone who can run two differently filtered
  queries (for example "all cohorts" and "all cohorts except 2026") can subtract the results. One table
  cannot prevent this. It must be addressed when Phase 7 adds dashboard filters, by offering only fixed
  filter combinations to Government Viewers, or by rounding. This ADR will be updated then.
- Sums (savings, disbursements) shown per group are suppressed using the participant count of the group,
  so a group of fewer than 5 never shows a money total either. This is applied when those aggregates are
  built (Phases 4 and 7).

## Alternatives considered

- **Primary suppression only** (exactly what §7 says). Simple, but the example above leaks.
- **Hide the total whenever any group is hidden.** Simple and safe within one table, but often removes
  the most useful number.
- **Rounding or random noise** (e.g. round to the nearest 5). Protects against differencing too, but
  totals stop adding up and the numbers are harder to explain to programme staff. Reconsider in Phase 7.
