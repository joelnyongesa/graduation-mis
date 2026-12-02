# 0015. Dashboard: server-rendered pages, one capability per view

## Status

Accepted — 2026-11-23. Assets and look superseded by ADR 0016 (Pico CSS and Chart.js removed).

## Context

SPEC.md §12 lists the dashboard pages: login, programme switcher, overview (enrolled, active
businesses, savings total, disbursed total, graduation rate per cohort), households, businesses and
savings groups (list and detail), the mentor visit form, and a support view of raw submissions. §7 says
who may see what, and ADR 0010 requires a view test for each ❌ once the views exist. ADR 0002 rules
out a SPA; pages must read without JavaScript and work on a phone over a slow connection.

Joel asked for the phase to be written straight through, so this ADR was written with the code.

## Decision

**Structure.** One app, `apps/dashboard`. Function views; each one calls `access(request, code,
capability)`, which returns 404 for an unknown programme code, 403 without the capability, and switches
display to the programme's timezone (a middleware resets to UTC at the start of every request). Records
come from the existing `*_for_user` selectors, so Field Mentor area scoping is the same code the API and
tests already cover. Templates only hide links the views would refuse anyway.

**Capabilities per page.**

| Page | Capability | Notes |
|---|---|---|
| Overview, charts | `view_dashboard` | Mentors: own areas. Government Viewers: suppressed. |
| Households, businesses, savings groups | `view_participant_names` | Mentors: own areas; out-of-area detail pages are 404. |
| Masked national ID and phone | `view_identity_masked` | Last three characters only. |
| Reveal (POST) | `reveal_identity` | Audit-logged `access` entry; response `Cache-Control: no-store`. |
| Mentor visit form | `record_mentor_visit` | Only businesses in the mentor's areas. |
| Households CSV | `export_csv` | Codes and numbers only: no names, IDs or phones. |
| Participants-per-area CSV | `export_aggregates` | Suppressed for Government Viewers. |
| Kobo submissions | `edit_programme_config` | Programme Admins; statuses and failing fields, never payload values. |

**❌ without a dashboard view.** Editing programme configuration, managing memberships, enrolling
participants and recording disbursements have no dashboard pages in v1: configuration and memberships are
managed in the Django admin (superusers), enrolment arrives through Kobo, and disbursements are recorded
through the service (seed data, a future form). Their ❌ stay proven at the permission layer (Phase 3).

**Small-number suppression on the overview** (extends ADR 0011). For Government Viewers, a count of 1–4 is
shown as `<5`. For each cohort, the graduate count is also hidden when the number *not* graduated is 1–4
(otherwise "17 of 20 graduated" reveals the 3 who did not), and the rate is shown only when neither count
is hidden. Money totals are hidden when the viewer's whole scope has fewer than 5 participants. Charts
receive `null` for hidden values; every chart has a table with the same figures.

**HTMX as an enhancement.** Filter forms are ordinary GET forms; HTMX submits them on change and swaps
only the results table (`request.htmx` → partial template). Without JavaScript the same URL returns the
full page. Reveal works the same way (fragment or full page).

**Assets.** Pico CSS 2.0.6, HTMX 2.0.4 and Chart.js 4.4.7 are vendored in `static/vendor/`; one small
`static/css/app.css` and `static/js/charts.js`. Light, dark or automatic theme is a cookie, applied as
Pico's `data-theme`.

**Sign-in.** Django's `LoginView` at `/accounts/login/`. In demo mode (ADR 0007) the page shows one button
per demo role; each submits the normal login form. The admin keeps its own login for superusers.

## Consequences

- Every page is a few queries regardless of rows (tested with query-count bounds).
- The overview reuses the suppression rules, so Government Viewer dashboards and CSVs agree.
- A Programme Admin can fix and reprocess rejected Kobo submissions without Django admin access.
- Differencing risk (ADR 0011): Government Viewers cannot filter, so they cannot subtract one filtered
  total from another; if filters are added for them later, suppression must be revisited.

## Alternatives considered

- **Class-based generic views.** Less code per list, but the permission call and partial switch would be
  hidden in mixins; explicit functions are easier to audit and teach.
- **A JSON API plus client-side rendering.** Ruled out by ADR 0002.
- **Showing raw payloads to admins.** Useful for debugging, but enrolment payloads hold personal data; the
  per-field error is enough to fix the cause.
