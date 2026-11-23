# Graduation

This document is for programme staff and for the ICT team that supports the system. It explains how the
system decides whether a household can graduate, who can graduate it, and how to change the rules. The design
decisions are recorded in [ADR 0012](adr/0012-graduation-engine-and-record.md).

## What graduation means here

A household **graduates** when it meets every one of its programme's **graduation criteria**. Each programme
sets its own criteria in the Django admin. A criterion is a simple rule, for example "monthly income at least
6,000" or "is a savings group member".

The system does two separate things:

1. **Evaluate** a household (`apps/monitoring/graduation.py: evaluate_household`). This only reads data. It
   checks every active criterion and explains the result criterion by criterion. Nothing is saved.
2. **Graduate** a household (`graduate_household`). A permitted user asks the system to graduate an eligible
   household. This changes participant statuses and saves a graduation record.

## Metrics

A criterion tests one **metric**. Only the seven metrics below exist. They are fixed in code; configuration
cannot add new ones or point at any other field.

| Metric | Kind | What it reads |
|---|---|---|
| `monthly_income` | Number | Monthly income on the household's latest survey |
| `monthly_savings` | Number | Monthly savings on the latest survey |
| `asset_value` | Number | Asset value on the latest survey |
| `food_secure` | Yes/no | "Food secure" on the latest survey |
| `children_in_school` | Yes/no | "Children in school" on the latest survey. Empty means the household has no school-age children |
| `has_active_business` | Yes/no | Yes if any participant of the household owns a business whose status is **active**. `struggling` and `closed` businesses do not count |
| `is_savings_group_member` | Yes/no | Yes if any participant of the household has an **open** savings-group membership (no "left on" date) |

**Latest survey** means the survey with the **highest round**: endline, then midline, then baseline. The
survey date is not used, because surveys are sometimes entered late. A household with a midline and an
endline is judged on the endline, whatever the dates say.

Business and savings-group metrics read the **current** data, not a survey.

## Operators

| Operator | Meaning | Used with | Value |
|---|---|---|---|
| `gte` | at least (≥) | Number metrics | Required |
| `lte` | at most (≤) | Number metrics | Required |
| `eq` | equal to (=) | Number metrics | Required |
| `is_true` | is true | Yes/no metrics | Must be empty |

A value exactly at the threshold passes `gte` and `lte`. For example, an income of 3000.00 passes
"at least 3000.00".

## Criterion statuses

Each criterion gets one status:

| Status | Meaning | Counts as |
|---|---|---|
| `pass` | The observed value meets the rule | Pass |
| `fail` | The observed value does not meet the rule | Fail |
| `missing` | There is no data to judge, for example the household has no survey at all | Fail |
| `not_applicable` | `children_in_school` is empty on the latest survey: the household has no school-age children | **Pass** |

Only `children_in_school` can be `not_applicable`. Any other missing value is `missing` and fails. If the
household has no survey at all, `children_in_school` is `missing` too.

## When a household is eligible

A household is **eligible** when:

- the programme has **at least one active criterion**, and
- **every** active criterion passes (`pass` or `not_applicable`).

If the programme has **no active criteria, nobody is eligible**. A programme that has not been configured
yet must not graduate everyone.

Inactive criteria are ignored. Criteria of other programmes are ignored.

## Who can graduate a household

Graduating needs the `GRADUATE_HOUSEHOLD` capability. **Programme Admins** and **M&E Officers** have it.
Field Mentors and Government Viewers do not. SPEC.md §7 has no row for graduation; ADR 0012 adds this
capability.

## What graduating does

`graduate_household` runs in one database transaction. It:

1. Checks the user has `GRADUATE_HOUSEHOLD` in the household's programme. Otherwise it is refused.
2. Locks the household row, so two people cannot graduate the same household at the same moment.
3. Refuses a household that has already graduated. A household graduates once.
4. Evaluates the household **again**, using the data as it is now. It refuses a household that is not
   eligible.
5. Sets every **enrolled** or **active** participant of the household to **graduated**. **Exited**
   participants are left as they are. If no participant is enrolled or active, it is refused.
6. Creates a `GraduationRecord` with the household, the user who triggered it, the time, and a JSON
   snapshot of the evaluation (every criterion with its threshold, observed value and status; money stored
   as text, for example `"3500.50"`).

Every status change is audit-logged with the triggering user as the actor, even when it runs outside a web
request (for example from `seed_demo`). The log line names the household code only, never a person.

Graduation records are read-only in the Django admin. Later changes to surveys or criteria do not change a
record, and never un-graduate anyone. The snapshot shows the evidence as it was on the day.

## Worked example (hand-checked)

This example is checked by an automated test,
`test_documented_graduation_example_matches_docs` in `tests/monitoring/test_graduation.py`. The test
builds exactly this household and these criteria. **If the example here or the engine changes, the test
fails**, so the two cannot drift apart. The amounts are in the programme's currency; the test runs for both
demo programmes.

### The programme's criteria

| # | Metric | Operator | Threshold |
|---|---|---|---|
| 1 | `monthly_income` | at least (≥) | 3000.00 |
| 2 | `monthly_savings` | at least (≥) | 500.00 |
| 3 | `asset_value` | at least (≥) | 15000.00 |
| 4 | `food_secure` | is true | — |
| 5 | `children_in_school` | is true | — |
| 6 | `has_active_business` | is true | — |
| 7 | `is_savings_group_member` | is true | — |

### The household

One participant. Two surveys:

| Field | Baseline (10 Feb 2025) | Midline (10 Nov 2025) |
|---|---|---|
| Monthly income | 1200.00 | 3000.00 |
| Monthly savings | 0.00 | 450.00 |
| Asset value | 5000.00 | 18000.00 |
| Food secure | No | Yes |
| Children in school | Yes | Empty (no school-age children) |

The participant also owns a business with status **active**, and has an **open** savings-group membership
(joined 1 Feb 2026, not left).

### Evaluation after the midline

The latest round is the **midline**, so the baseline is not used. The engine lists criteria in alphabetical
order of metric:

| Criterion | Threshold | Observed | Status | Why |
|---|---|---|---|---|
| `asset_value` ≥ | 15000.00 | 18000.00 | pass | 18000.00 is at least 15000.00 |
| `children_in_school` is true | — | empty | not_applicable | No school-age children; counts as a pass |
| `food_secure` is true | — | yes | pass | Food secure on the midline |
| `has_active_business` is true | — | yes | pass | The participant owns an active business |
| `is_savings_group_member` is true | — | yes | pass | The membership has no "left on" date |
| `monthly_income` ≥ | 3000.00 | 3000.00 | pass | Exactly at the threshold, which passes |
| `monthly_savings` ≥ | 500.00 | 450.00 | **fail** | 450.00 is less than 500.00 |

One criterion fails, so the household is **not eligible**. Graduating it would be refused.

### Evaluation after the endline

The household then has an endline survey (10 Jul 2026):

| Field | Endline |
|---|---|
| Monthly income | 3400.00 |
| Monthly savings | 600.00 |
| Asset value | 21000.00 |
| Food secure | Yes |
| Children in school | Empty |

The endline is now the latest round. Savings of 600.00 meet "at least 500.00", income 3400.00 and assets
21000.00 still pass, and the other criteria are unchanged. Every criterion passes, so the household is
**eligible**.

## Changing the criteria

Criteria are programme configuration. Change them in the Django admin, under **Graduation criteria**.

- **Add** a criterion: choose the programme, the metric, the operator and, for number metrics, the value.
- **Change** a threshold: edit the criterion's value. This affects future evaluations only.
- **Retire** a criterion: untick **Active**. Criteria cannot be deleted in the admin; unticking keeps the
  history clear and the audit log complete.
- The operator must fit the metric: yes/no metrics use "is true" with no value; number metrics use ≥, ≤ or =
  with a value that is not negative. The admin shows an error next to the field, and the **database refuses**
  a criterion that breaks these rules, even outside the admin.
- Every change is audit-logged.

Before changing criteria on a live programme, agree the change with the programme's M&E lead. Households
already graduated keep their graduation.

### Demo programmes

The demo programmes (Kenya and Kaduna) get seven criteria each from `seed_demo`. The thresholds are
**synthetic values** in `apps/core/demo_data.py` (`DEMO_LIVELIHOODS`), chosen only so the demo shows a mix
of graduated and not-yet-eligible households. They are **not** the policy of any real programme.
