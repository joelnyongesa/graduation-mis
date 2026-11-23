# 0012. Graduation engine and graduation record

## Status

Accepted — 2026-11-23

## Context

A household graduates when it meets the programme's graduation criteria (SPEC.md §6.4). Criteria are
configuration: each programme picks metrics from a fixed whitelist (`monthly_income`, `monthly_savings`,
`asset_value`, `food_secure`, `children_in_school`, `has_active_business`, `is_savings_group_member`), an
operator (`gte`, `lte`, `eq`, `is_true`) and, for numbers, a threshold.

§6.4 asks for a pure `evaluate_household` and a separate `graduate_household` that "applies the result
and records who triggered it", but leaves several rules open: what "latest survey" means, what happens
with missing data or no criteria, and where the record of graduation is kept.

## Decision

**Evaluation (`monitoring/graduation.py: evaluate_household`)**

- A household is eligible only if the programme has **at least one active criterion and every active
  criterion passes**. With no active criteria, nobody is eligible: a misconfigured programme must not
  graduate everyone.
- The **latest survey** is the one with the highest round: endline, then midline, then baseline. Rounds
  are the programme's own sequence; survey dates can be entered late.
- Survey metrics read the latest survey. With no survey at all, survey criteria are `missing` and fail.
- `children_in_school` may be empty (a household without school-age children). An `is_true` criterion on
  it is then `not_applicable` and **passes**. Any other missing value fails.
- `has_active_business`: a participant of the household owns a business whose status is `active`
  (`struggling` and `closed` do not count).
- `is_savings_group_member`: a participant of the household has an open savings-group membership
  (`left_on` is empty).
- Each metric and each operator is an explicit function in a dictionary. There is no `eval`, `exec` or
  attribute lookup by name, so configuration can never run code.
- The function only reads. It returns every criterion with its observed value and a status (`pass`,
  `fail`, `missing`, `not_applicable`), so staff can see why a household did or did not qualify.

**Graduation (`graduate_household`)**

- Requires a new capability, `GRADUATE_HOUSEHOLD`, held by Programme Admins and M&E Officers. §7 has no
  row for graduation; this ADR adds it.
- Locks the household row, evaluates again, and refuses a household that is not eligible, has already
  graduated, or has no enrolled or active participant left to graduate. Then sets every `enrolled` or `active` participant of the household to `graduated` (exited
  participants are left alone) and creates a `GraduationRecord`.
- `GraduationRecord` (new model, not listed in §6): `household` (unique: a household graduates once),
  `triggered_by`, `graduated_at`, and `result`, a JSON snapshot of the evaluation with money stored as
  strings. It holds no personal data beyond what the household record already identifies.

**Business scope for Field Mentors**

A business has no area of its own. It is in a Field Mentor's scope if **any owner's household** lies in
the mentor's area subtree. Mentors may record visits only for businesses in their scope.

## Consequences

- Reports such as "graduation rate per cohort" read `GraduationRecord` and participant status, not the
  audit log.
- The snapshot shows the evidence at the moment of graduation even if surveys or criteria change later.
- Changing criteria never un-graduates anyone; it only affects future evaluations.
- A business whose owners live in two areas is visible to the mentors of both areas.

## Alternatives considered

- **Status change plus audit log only.** No new model, but the evidence and the actor would have to be
  reconstructed from audit entries.
- **"Latest" by survey date.** Breaks when a baseline is entered after a midline.
- **Missing `children_in_school` fails.** Would block households with no school-age children.
- **`Business.area` field.** Simpler queries, but a new field outside §6 that can drift from where the
  owners live.
