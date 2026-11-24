# 0016. The dashboard follows the "Graduation MIS Wireframes" canvas

## Status

Accepted — 2026-11-24. Refines ADR 0015 (dashboard structure and permissions stay as decided there).

## Context

The wireframes canvas ("Graduation MIS Wireframes", 35 artboards: desktop 01–16, phone M01–M14, dark
variants) is the design of record. Joel asked for the dashboard to follow it to the detail, including
its responsive behaviour. The first dashboard (v0.7.0) used plain Pico CSS and Chart.js and did not.

The boards also show features and data the system did not have, and a few details that conflict
with SPEC.md or earlier ADRs.

## Decision

**Visual system.** One stylesheet, `static/css/app.css`, built from the boards' "Field Ledger" design
system (board 15) and the phone stylesheet the M-boards share: the same colour tokens, light and dark,
as CSS custom properties; Space Grotesk for headings and figures, Inter for text, JetBrains Mono for
codes, all vendored as WOFF2 under `static/vendor/fonts/`; the same radii, spacing, 44 px minimum
controls, 3 px focus ring and CSS-only motion, switched off under `prefers-reduced-motion`.

- **Pico CSS is removed.** Every element the boards draw is styled by `app.css`; Pico's element styles
  fought the design. This replaces the Pico line in SPEC.md §4.
- **Chart.js is removed.** The boards draw charts as CSS bars rendered by the server, with a table for
  every chart. This replaces the Chart.js line in SPEC.md §4 and §12.

**Responsive behaviour** (board 15, "Layout and responsiveness", and the phone sticky note):

- Over 820 px: dark side menu and sticky top bar.
- 641–820 px: the side menu becomes a top bar with a horizontally scrolling section list.
- Up to 640 px: the phone pattern. An app bar with the programme and a theme button, a bottom tab bar
  (role-dependent), tables become card lists, filters scroll sideways as chips, primary actions sit in
  a sticky bar. The More sheet opens with `#more` (CSS `:target`), so it needs no JavaScript.
- The same Django templates serve every width; where the boards use different markup on phones, the
  template holds both and CSS shows one.

**Theme.** System (default, follows `prefers-color-scheme`), light or dark, saved in a cookie and
rendered by the server on first paint, so there is no flash and no JavaScript is needed.

**Data added so the screens show real values** (migrations core 0007–0008, livelihoods 0002,
monitoring 0004, kobo 0002):

- `Programme.short_name`, `eligibility_threshold`, `seed_capital_tranches`,
  `seed_capital_tranche_amount` (the demo values are synthetic).
- `Business.status_changed_on`, set by `set_business_status`.
- `MentorVisit.source` (web form or Kobo) and the boards' five checklist items and wording.
- `RawSubmission.duplicate_count` and `last_duplicate_at`: duplicates are still never stored
  (ADR 0014); the first copy only counts them.
- `reveal_identity(reason=…)`: the reason chosen on board 05 is stored in the audit entry.

**Where the boards are not followed literally**, because they are sample content or would break a rule:

- Codes keep the SPEC.md §6 format (`KEN-2026-000123`); the boards' `KEN-B-000041` and `KAD-GRAD`
  are sample text. Names, figures and dates come from the database.
- Raw submission payloads (board 11) are shown with personal values (names, national ID, phone)
  replaced by `[hidden]`, keeping ADR 0014's protection while showing the structure support needs.
- The household graduation check shows the programme's active criteria only; the board's "Endline
  survey present" row is not an allowed metric (§6.4).
- "Meets weekly" (board 09) and "Online · last sync" (board 13) have no data behind them and are left
  out.
- Board 12's yellow "Open design decision" note was a note to the team, resolved by ADR 0011; it is not
  product text.

## Consequences

- The dashboard's look is defined in one CSS file and the templates; no build step, still under the
  100 KB page-weight budget on board 15.
- Dark mode works on desktop too, with the same tokens as the dark phone boards.
- The Government Viewer's "Group by" (board 12) returns fixed, full tables with suppression; ADR 0015's
  "no filters" rule is read as "no filters that select a subset", which grouping does not.

## Alternatives considered

- **Keep Pico and override it.** Fewer lines, but every component would carry two sets of rules.
- **Keep Chart.js.** Interactive charts, but heavier pages and a look that does not match the boards.
- **Separate phone templates.** Exact phone markup, but two templates to keep in step for every page.
